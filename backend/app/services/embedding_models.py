import asyncio
from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

from langchain_core.embeddings import Embeddings

from app.agents.errors import AgentValidationError, agent_errors
from app.core.config import Settings
from app.core.crypto import KeyCipher, last4
from app.domain.models import DuplicateEmbeddingModel, EmbeddingModel, EmbeddingSpec, OrgKind
from app.ports.repositories import EmbeddingModelRepo, OrgRepo
from app.services.access import AccessService
from app.services.agents import validate_base_url
from app.services.tenancy import TenantService

PROVIDERS = ("openai", "google", "custom")
MAX_MODELS = 10
DUPLICATE = "This embedding model is already available."
CONSENT = "Confirm that your document text may be sent to this provider."


class EmbeddingModelError(Exception):
    """An expected refusal with an HTTP status and a fixed, safe message."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


class EmbeddingModelService:
    def __init__(
        self,
        models: EmbeddingModelRepo,
        orgs: OrgRepo,
        access: AccessService,
        tenants: TenantService,
        cipher: KeyCipher,
        settings: Settings,
        registry: Any,  # adapters.agents.embeddings.EmbeddingRegistry (specs, forget)
        build: Callable[[str, str, str | None, str | None], Embeddings],
    ) -> None:
        self._models, self._orgs, self._access, self._tenants = models, orgs, access, tenants
        self._cipher, self._s, self._registry, self._build = cipher, settings, registry, build

    async def add(
        self,
        actor: UUID,
        org_id: UUID,
        provider: str,
        model: str,
        api_key: str | None,
        base_url: str | None,
        consent: bool = False,
    ) -> EmbeddingModel:
        await self._access.org_role(actor, org_id, admin=True)
        org = await self._orgs.get(org_id)
        personal = org is not None and org.kind == OrgKind.PERSONAL  # unknown org: fail closed
        if not personal and not consent:  # the admin's own consent for this model
            raise EmbeddingModelError(422, CONSENT)
        fake = provider == "fake" and self._s.data_store == "memory"
        if provider not in PROVIDERS and not fake:
            raise AgentValidationError(f"Unsupported provider: {provider}")
        model = model.strip()
        slug = EmbeddingSpec("", model, 0).key.removesuffix("__0")
        if not slug:
            raise EmbeddingModelError(422, "The model name needs letters or digits.")
        own = await self._models.list(org_id)
        if len(own) >= MAX_MODELS:
            raise EmbeddingModelError(409, f"At most {MAX_MODELS} company models are allowed.")
        taken = [s.key for s in self._registry.specs] + [m.key for m in own]
        if any(k.rsplit("__", 1)[0] == slug for k in taken):  # before the probe: it costs a call
            raise EmbeddingModelError(409, DUPLICATE)
        if provider == "custom":
            if not base_url:
                raise AgentValidationError("A base URL is required for a custom endpoint.")
            await asyncio.to_thread(validate_base_url, base_url, self._s.environment)
        else:
            base_url = None
            if provider in ("openai", "google") and not api_key:
                raise AgentValidationError("An API key is required.")
        embeddings = self._build(provider, model, api_key, base_url)
        with agent_errors():  # fixed messages, never provider text
            dims = len(await embeddings.aembed_query("dimension probe"))
        key = EmbeddingSpec("", model, dims).key
        if key in taken:
            raise EmbeddingModelError(409, DUPLICATE)
        row = EmbeddingModel(
            id=uuid4(),
            org_id=org_id,
            provider=provider,
            model=model,
            dimensions=dims,
            key=key,
            base_url=base_url,
            encrypted_api_key=self._cipher.encrypt(api_key) if api_key else None,
            key_last4=last4(api_key) if api_key else None,
        )
        try:
            return await self._models.add(row)
        except DuplicateEmbeddingModel:  # lost a race with another request
            raise EmbeddingModelError(409, DUPLICATE) from None

    async def delete(self, actor: UUID, org_id: UUID, model_id: UUID) -> EmbeddingModel:
        await self._access.org_role(actor, org_id, admin=True)
        m = await self._models.get(org_id, model_id)
        if m is None:
            raise EmbeddingModelError(404, "Embedding model not found.")
        t = await self._tenants.resolve(org_id, allow_suspended=True, fresh=True)
        if t.embedding_model == m.key:
            raise EmbeddingModelError(
                409, "The model in use cannot be removed. Select another model first."
            )
        await self._models.delete(org_id, model_id)
        self._registry.forget(model_id)
        return m
