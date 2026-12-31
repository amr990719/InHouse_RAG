"""Wiring: the only place that maps config to adapters. Adapters are imported lazily."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from typing import Any
from uuid import UUID

from langchain_core.language_models import BaseChatModel

from app.agents.policy import CreditPolicy
from app.agents.registry import AgentRegistry
from app.core.config import Settings
from app.core.crypto import FernetCipher, KeyCipher
from app.domain.billing import Limit
from app.domain.models import AgentConfig, AgentKind, OrgKind, collection_name
from app.domain.tenancy import DataSource
from app.guardrails.input import BasicInputGuardrail, InputGuardrail
from app.guardrails.model import CHECKS, ModelInputGuardrail
from app.guardrails.output import BasicOutputGuardrail
from app.ports.agents import EmbeddingProvider
from app.ports.auth import AuthProvider
from app.ports.billing_repos import (
    PaymentRepo,
    PlanRepo,
    RequestRepo,
    SubscriptionRepo,
    UsageCounterRepo,
)
from app.ports.file_storage import FileStorage
from app.ports.repositories import (
    AccessRepo,
    AgentConfigRepo,
    ChatRepo,
    DocumentEmbeddingRepo,
    DocumentRepo,
    EmbeddingModelRepo,
    GroupRepo,
    OrgRepo,
    OutboxRepo,
    UsageRepo,
    UserRepo,
)
from app.ports.tenancy import (
    AuditRepo,
    FilesFactory,
    OperatorRepo,
    TenantRepo,
    VectorStoreFactory,
)
from app.ports.vector_store import VectorStore
from app.services.access import AccessService
from app.services.access_admin import AccessAdminService
from app.services.agents import AgentService
from app.services.billing import LedgerService
from app.services.chat_runs import ChatRunner
from app.services.credits import CreditService
from app.services.data_sources import DataSourceService
from app.services.documents import DocumentService
from app.services.embedding_models import EmbeddingModelService
from app.services.group_embeddings import GroupEmbeddingService
from app.services.plans import PlanService
from app.services.tenancy import TenantService
from app.services.tenant_admin import TenantAdminService
from app.services.tenant_settings import TenantSettingsService
from app.workflows.chat import SYSTEM_PROMPT, ChatDeps, build_chat_graph


@dataclass
class Billing:
    plans: PlanService
    ledger: LedgerService
    credits: CreditService
    subs: SubscriptionRepo


@dataclass
class Tuning:
    """The chunking agent's settings and the model it may use for a tenant."""

    enabled: bool
    questions: int
    max_seconds: int
    model_for: Callable[[UUID], Awaitable[tuple[BaseChatModel, str] | None]]


@dataclass
class Container:
    users: UserRepo
    groups: GroupRepo
    orgs: OrgRepo
    documents: DocumentRepo
    agent_configs: AgentConfigRepo
    usage: UsageRepo
    outbox: OutboxRepo
    chats: ChatRepo
    access: AccessService
    vector_store: VectorStore
    file_storage: FileStorage
    auth: AuthProvider
    vector_collection: str
    cipher: KeyCipher
    registry: AgentRegistry
    agent_service: AgentService
    credit_policy: CreditPolicy
    embeddings: EmbeddingProvider
    document_service: DocumentService
    chat_graph: Any
    runner: ChatRunner
    structure_model: Callable[[], BaseChatModel] | None
    tenants: TenantService
    vectors: VectorStoreFactory
    files: FilesFactory
    billing: Billing
    data_sources: DataSourceService
    tenant_settings: TenantSettingsService
    tenant_admin: TenantAdminService
    embedding_registry: Any  # adapters.agents.embeddings.EmbeddingRegistry
    audit: AuditRepo
    embedding_models: EmbeddingModelService
    group_embeddings: GroupEmbeddingService
    doc_embeddings: DocumentEmbeddingRepo
    access_admin: AccessAdminService
    tuning: Tuning
    rules: AccessRepo


def _unknown(kind: str, value: str) -> ValueError:
    return ValueError(f"No adapter {value!r} for {kind}")


def build_billing(
    s: Settings, sb: Any, groups: GroupRepo, documents: DocumentRepo, orgs: OrgRepo,
    policy: CreditPolicy, audit: AuditRepo,
) -> Billing:  # fmt: skip
    plan_repo: PlanRepo
    subs: SubscriptionRepo
    payments: PaymentRepo
    requests: RequestRepo
    counters: UsageCounterRepo
    if s.data_store == "memory":
        from app.adapters.memory import billing_repos as m

        plan_repo, subs, payments = (
            m.MemoryPlanRepo(),
            m.MemorySubscriptionRepo(),
            m.MemoryPaymentRepo(),
        )
        requests, counters = m.MemoryRequestRepo(), m.MemoryUsageCounterRepo()
    elif s.data_store == "supabase":
        from app.adapters.supabase import billing_repos as b

        plan_repo, subs = b.SupabasePlanRepo(sb), b.SupabaseSubscriptionRepo(sb)
        payments, requests = b.SupabasePaymentRepo(sb), b.SupabaseRequestRepo(sb)
        counters = b.SupabaseUsageCounterRepo(sb)
    else:
        raise _unknown("DATA_STORE", s.data_store)
    plans = PlanService(
        plan_repo, subs, counters, groups, documents, orgs,
        enforce=s.enforce_plans, grace_days=s.tenant_grace_days,
    )  # fmt: skip
    return Billing(
        plans, LedgerService(payments, requests, subs, plans, orgs, audit),
        CreditService(plans, counters, policy), subs,
    )  # fmt: skip


def build_audit(s: Settings, sb: Any, users: UserRepo) -> tuple[AuditRepo, OperatorRepo]:
    if s.data_store == "memory":
        from app.adapters.memory.tenants import MemoryAuditRepo, MemoryOperatorRepo

        return MemoryAuditRepo(), MemoryOperatorRepo(users)
    from app.adapters.supabase.tenants import SupabaseAuditRepo, SupabaseOperatorRepo

    return SupabaseAuditRepo(sb), SupabaseOperatorRepo(sb)


def build_tenant_admin(
    s: Settings, sb: Any, tenants: TenantService, tenant_repo: TenantRepo, users: UserRepo,
    orgs: OrgRepo, outbox: OutboxRepo, agent_configs: AgentConfigRepo, registry: AgentRegistry,
    cipher: KeyCipher, make_store: Callable[[DataSource], VectorStore], billing: Billing,
    auth: AuthProvider, audit: AuditRepo, operators: OperatorRepo, vectors: VectorStoreFactory,
) -> tuple[DataSourceService, TenantSettingsService, TenantAdminService]:  # fmt: skip

    async def plan_gate(tenant_id: UUID) -> None:
        await billing.plans.check(tenant_id, Limit.BYO_VECTOR_DB)

    return (
        DataSourceService(
            tenant_repo, tenants, cipher, make_store, s.embedding_dimensions, s.environment,
            plan_gate, s.internal_data_domain,
        ),
        TenantSettingsService(tenants, agent_configs, registry),
        TenantAdminService(
            tenants, orgs, users, outbox, audit, operators, billing.subs, billing.plans, auth,
            vectors,
        ),
    )  # fmt: skip


def own_model(registry: AgentRegistry) -> AgentConfig | None:
    """The platform's own model, the GPU one first. Text sent to it stays on our machines."""
    kinds = (AgentKind.PLATFORM_GPU, AgentKind.LOCAL)
    return next((c for k in kinds for c in registry.platform_configs() if c.kind == k), None)


def build_guardrail(s: Settings, registry: AgentRegistry) -> InputGuardrail:
    rules, config = BasicInputGuardrail(), own_model(registry)
    if s.guard_model_check == "off" or config is None:
        return rules
    if s.guard_model_check not in CHECKS:
        raise _unknown("GUARD_MODEL_CHECK", s.guard_model_check)
    model = registry.provider_for(config).chat_model(purpose="router")
    return ModelInputGuardrail(rules, model, s.guard_model_check)


def build_tuning(
    s: Settings, registry: AgentRegistry, tenants: TenantService, orgs: OrgRepo
) -> Tuning:
    kinds = {
        "local": (AgentKind.PLATFORM_GPU, AgentKind.LOCAL),
        "managed": (AgentKind.MANAGED,),
        "off": (),
    }
    if s.autopilot_model not in kinds:
        raise _unknown("AUTOPILOT_MODEL", s.autopilot_model)
    configs = [c for k in kinds[s.autopilot_model] for c in registry.platform_configs()
               if c.kind == k]  # fmt: skip

    async def model_for(tenant_id: UUID) -> tuple[BaseChatModel, str] | None:
        if not configs:
            return None
        config = configs[0]
        if config.kind == AgentKind.MANAGED:  # sends document text out: the company must allow it
            org = await orgs.get(tenant_id)
            tenant = await tenants.resolve(tenant_id, allow_suspended=True)
            if (org is None or org.kind == OrgKind.COMPANY) and (
                tenant.egress_policy == "platform_only"
            ):
                return None
        return registry.provider_for(config).chat_model(purpose="router"), config.model

    return Tuning(bool(configs), s.autopilot_questions, s.autopilot_max_seconds, model_for)


async def build_container(s: Settings) -> Container:
    if s.aws_bearer_token_bedrock:
        from app.adapters.agents.bedrock import use_api_key

        use_api_key(s.aws_bearer_token_bedrock)

    sb: Any = None
    if "supabase" in (s.data_store, s.file_storage, s.auth_provider):
        if not (s.supabase_url and s.supabase_secret_key):
            raise ValueError("SUPABASE_URL and SUPABASE_SECRET_KEY must be set")
        from app.adapters.supabase.client import create_service_client

        sb = await create_service_client(s)

    users: UserRepo
    groups: GroupRepo
    orgs: OrgRepo
    documents: DocumentRepo
    agent_configs: AgentConfigRepo
    usage: UsageRepo
    outbox: OutboxRepo
    chats: ChatRepo
    tenant_repo: TenantRepo
    doc_embeddings: DocumentEmbeddingRepo
    rules: AccessRepo
    if s.data_store == "memory":
        from app.adapters.memory import repositories as mem

        db = mem.MemoryDB()
        users, groups = mem.MemoryUserRepo(db), mem.MemoryGroupRepo(db)
        documents, agent_configs = mem.MemoryDocumentRepo(db), mem.MemoryAgentConfigRepo(db)
        emb_models: EmbeddingModelRepo = mem.MemoryEmbeddingModelRepo(db)
        usage, outbox = mem.MemoryUsageRepo(db), mem.MemoryOutboxRepo(db)
        chats, orgs = mem.MemoryChatRepo(db), mem.MemoryOrgRepo(db)
        doc_embeddings, rules = mem.MemoryDocumentEmbeddingRepo(db), mem.MemoryAccessRepo(db)
        from app.adapters.memory.tenants import MemoryTenantRepo

        tenant_repo = MemoryTenantRepo()
    elif s.data_store == "supabase":
        from app.adapters.supabase import repositories as sr

        users, groups = sr.SupabaseUserRepo(sb), sr.SupabaseGroupRepo(sb)
        documents, agent_configs = sr.SupabaseDocumentRepo(sb), sr.SupabaseAgentConfigRepo(sb)
        emb_models = sr.SupabaseEmbeddingModelRepo(sb)
        usage, outbox = sr.SupabaseUsageRepo(sb), sr.SupabaseOutboxRepo(sb)
        chats, orgs = sr.SupabaseChatRepo(sb), sr.SupabaseOrgRepo(sb)
        doc_embeddings, rules = sr.SupabaseDocumentEmbeddingRepo(sb), sr.SupabaseAccessRepo(sb)
        from app.adapters.supabase.tenants import SupabaseTenantRepo

        tenant_repo = SupabaseTenantRepo(sb)
    else:
        raise _unknown("DATA_STORE", s.data_store)

    vector_store: VectorStore
    make_store: Callable[[DataSource], VectorStore]
    if s.vector_store == "memory":
        from app.adapters.memory.vector_store import MemoryVectorStore

        vector_store = MemoryVectorStore()
        own: dict[Any, VectorStore] = {}  # one in-memory store per tenant data source

        def make_store(ds: DataSource) -> VectorStore:
            return own.setdefault((ds.id, ds.updated_at), MemoryVectorStore())
    elif s.vector_store == "qdrant":
        from app.adapters.qdrant.vector_store import create_qdrant_store
        from app.core.net_guard import is_internal

        vector_store = create_qdrant_store(s.qdrant_url, s.qdrant_api_key)

        def make_store(ds: DataSource) -> VectorStore:
            key = (
                FernetCipher(s.inhouse_master_key).decrypt(ds.encrypted_api_key)
                if ds.encrypted_api_key
                else ""
            )
            # net_guard checks and pins every request to the tenant-supplied URL.
            internal = is_internal(ds.url, s.internal_data_domain)
            return create_qdrant_store(ds.url, key, guard_env=None if internal else s.environment)
    else:
        raise _unknown("VECTOR_STORE", s.vector_store)

    file_storage: FileStorage
    if s.file_storage == "memory":
        from app.adapters.memory.file_storage import MemoryFileStorage

        file_storage = MemoryFileStorage()
    elif s.file_storage == "supabase":
        from app.adapters.supabase.storage import SupabaseFileStorage

        file_storage = SupabaseFileStorage(sb)
    else:
        raise _unknown("FILE_STORAGE", s.file_storage)

    auth: AuthProvider
    if s.auth_provider == "memory":
        from app.adapters.memory.auth import MemoryAuthProvider

        auth = MemoryAuthProvider()
    elif s.auth_provider == "supabase":
        from app.adapters.supabase.auth import SupabaseAuthProvider

        auth = SupabaseAuthProvider(s, sb)
    else:
        raise _unknown("AUTH_PROVIDER", s.auth_provider)

    # Legacy shared collection: never written or created here; kept only for migrate-vectors/report.
    collection = collection_name(s.embedding_model, s.embedding_dimensions)

    from app.adapters.agents.factory import make_provider_factory
    from app.adapters.tenancy.bound import FilesFactory as BoundFilesFactory
    from app.adapters.tenancy.factory import VectorFactory

    tenants = TenantService(tenant_repo)
    vectors = VectorFactory(vector_store, s.embedding_model, s.embedding_dimensions, make_store)
    files = BoundFilesFactory(file_storage)

    cipher = FernetCipher(s.inhouse_master_key)
    factory = make_provider_factory(s.ollama_base_url)
    access = AccessService(orgs, groups, rules)
    registry = AgentRegistry(agent_configs, groups, orgs, cipher, factory, s, tenants)
    credit_policy = CreditPolicy.from_settings(s)
    audit, operators = build_audit(s, sb, users)
    billing = build_billing(s, sb, groups, documents, orgs, credit_policy, audit)
    agent_service = AgentService(
        agent_configs, registry, access, cipher, factory, s.environment, billing.plans
    )
    from app.adapters.agents.embeddings import (
        EmbeddingRegistry,
        build_company_embeddings,
        build_embedding_provider,
    )

    embeddings = build_embedding_provider(s)
    embedding_registry = EmbeddingRegistry(
        s, models=emb_models, cipher=cipher, tenants=tenants, orgs=orgs
    )
    group_embeddings = GroupEmbeddingService(
        groups, documents, doc_embeddings, tenants, embedding_registry, vectors, outbox, access
    )
    chat_graph = build_chat_graph(
        ChatDeps(
            group_keys=group_embeddings.keys_for,
            registry=registry,
            embedding_catalog=embedding_registry,
            tenants=tenants,
            vectors=vectors,
            usage=usage,
            credit_policy=credit_policy,
            input_guardrail=build_guardrail(s, registry),
            output_guardrail=BasicOutputGuardrail(SYSTEM_PROMPT),
            retrieval_limit=s.retrieval_limit,
            show_sources=s.answer_sources,
            max_context_chars=s.retrieval_max_chars,
            credits=billing.credits,
            documents=documents,
        )
    )
    # Pages are read for their structure by the platform's local model only: no document text is
    # sent to an outside provider while indexing.
    local = own_model(registry)
    structure_model = (
        (lambda: registry.provider_for(local).chat_model(purpose="router")) if local else None
    )
    return Container(
        users, groups, orgs, documents, agent_configs, usage, outbox, chats, access, vector_store,
        file_storage, auth, collection, cipher, registry, agent_service, credit_policy, embeddings,
        DocumentService(access, documents, tenants, files, s.max_upload_bytes, billing.plans),
        chat_graph,
        ChatRunner(chats, chat_graph), structure_model, tenants, vectors, files,
        billing,
        *build_tenant_admin(
            s, sb, tenants, tenant_repo, users, orgs, outbox, agent_configs, registry, cipher,
            make_store, billing, auth, audit, operators, vectors,
        ),
        embedding_registry, audit,
        EmbeddingModelService(
            emb_models, orgs, access, tenants, cipher, s, embedding_registry,
            partial(build_company_embeddings, environment=s.environment),
        ),
        group_embeddings, doc_embeddings,
        AccessAdminService(access, rules, orgs, groups, documents, audit),
        build_tuning(s, registry, tenants, orgs), rules,
    )  # fmt: skip
