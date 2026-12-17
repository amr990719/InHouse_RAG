"""A tenant's own Qdrant: attach, test, retire and periodic health checks.

The API key is encrypted with the same KeyCipher as agent keys and never returned (only key_last4).
A source that fails its probe is never saved as healthy, and a down source never falls back to the
platform store (see VectorFactory)."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import replace
from uuid import UUID, uuid4

from app.core.crypto import KeyCipher, last4
from app.core.net_guard import UnsafeURLError, check_url, is_internal
from app.domain.models import ChunkRecord, SearchFilters, collection_name, utcnow
from app.domain.tenancy import DataSource, DataSourceRecord
from app.ports.tenancy import TenantRepo
from app.ports.vector_store import VectorStore
from app.services.tenancy import TenantService

log = logging.getLogger(__name__)

# Hook for package C: `PlanService.check(tenant, Limit.BYO_VECTOR_DB)`. None until wired.
PlanGate = Callable[[UUID], Awaitable[None]]


class DataSourceUnhealthy(Exception):
    """The probe failed. `code` is a fixed string safe to return."""

    code = "data_source_unhealthy"

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class DataSourceService:
    def __init__(
        self,
        repo: TenantRepo,
        tenants: TenantService,
        cipher: KeyCipher,
        make_store: Callable[[DataSource], VectorStore],
        dimensions: int,
        environment: str,
        plan_gate: PlanGate | None = None,
        internal_domain: str = "",
    ) -> None:
        self._internal = internal_domain
        self._repo, self._tenants, self._cipher = repo, tenants, cipher
        self._make, self._dims, self._env, self._gate = (
            make_store,
            dimensions,
            environment,
            plan_gate,
        )

    async def get(self, tenant_id: UUID) -> DataSourceRecord | None:
        return await self._repo.get_source(tenant_id)

    async def attach(
        self,
        tenant_id: UUID,
        url: str,
        api_key: str | None,
        collection: str | None = None,
        *,
        check_plan: bool = True,
        internal: bool = False,
    ) -> DataSourceRecord:
        """Raises UnsafeURLError (bad URL), DataSourceUnhealthy (probe failed) or the plan error."""
        if check_plan and self._gate:
            await self._gate(tenant_id)
        if internal:  # operator-only: a Qdrant on our private network, never a tenant-typed URL
            if not is_internal(url, self._internal):
                raise UnsafeURLError("Internal sources must be under INTERNAL_DATA_DOMAIN.")
        else:
            await asyncio.to_thread(check_url, url, self._env)
        current = await self._repo.get_source(tenant_id)
        if api_key:
            encrypted: bytes | None = self._cipher.encrypt(api_key)
            tail = last4(api_key)
        else:  # keep the stored key when it is not sent again
            encrypted = current.source.encrypted_api_key if current else None
            tail = current.key_last4 if current else ""
        ds = DataSource(
            id=current.source.id if current else uuid4(),
            kind="qdrant",
            url=url.strip(),
            collection=(collection or "").strip() or self._collection(tenant_id),
            embedding_dimensions=self._dims,
            updated_at=utcnow(),
            encrypted_api_key=encrypted,
        )
        reason = await self.probe(ds)
        if reason:
            raise DataSourceUnhealthy(reason)
        saved = await self._repo.save_source(
            DataSourceRecord(tenant_id, ds, tail, "healthy", utcnow(), None)
        )
        self._tenants.invalidate(tenant_id)
        return saved

    async def test(self, tenant_id: UUID) -> DataSourceRecord | None:
        rec = await self._repo.get_source(tenant_id)
        return await self._check(rec) if rec else None

    async def retire(self, tenant_id: UUID) -> None:
        await self._repo.retire_source(tenant_id)
        self._tenants.invalidate(tenant_id)

    def _collection(self, tenant_id: UUID) -> str:
        return collection_name(f"t_{tenant_id}", self._dims)

    async def probe(self, ds: DataSource) -> str | None:
        """None when healthy, else a fixed reason code. Scratch collection: create, upsert, search,
        delete; then the tenant's collection must have the platform's vector size if it exists."""
        try:
            store = self._make(ds)
        except Exception:
            return "unreachable"
        scratch = f"probe_{uuid4().hex}"
        try:
            if ds.kind == "platform_qdrant":
                return None
            tenant, vec = uuid4(), [1.0] + [0.0] * (self._dims - 1)
            chunk = ChunkRecord(
                chunk_id=uuid4(), document_id=uuid4(), group_id=uuid4(), owner_id=tenant,
                text="probe", vector=vec,
            )  # fmt: skip
            await store.ensure_collection(scratch, self._dims)
            await store.upsert(scratch, [chunk])
            hits = await store.search(scratch, vec, filters=SearchFilters(owner_id=tenant), limit=1)
            if not hits:
                return "probe_failed"
            existing = await store.dimensions(ds.collection)
            if existing is not None and existing != ds.embedding_dimensions:
                return "dimension_mismatch"
            return None
        except Exception:
            return "unreachable"
        finally:
            try:
                await store.drop_collection(scratch)
            except Exception:
                log.warning("probe collection cleanup failed")
            aclose = getattr(store, "aclose", None)
            if aclose is not None:  # the probe client is not the cached one
                await aclose()

    async def _check(self, rec: DataSourceRecord) -> DataSourceRecord:
        reason = await self.probe(rec.source)
        status = "unhealthy" if reason else "healthy"
        await self._repo.mark_health(rec.source.id, status, reason)
        return replace(rec, status=status, last_error=reason, last_checked_at=utcnow())

    async def check_all(self) -> int:
        """One round of health checks over every linked qdrant source. Returns how many."""
        sources = [r for r in await self._repo.list_sources() if r.source.kind == "qdrant"]
        for rec in sources:
            try:
                await self._check(rec)
            except Exception:
                log.exception("health check failed to record")
        return len(sources)

    async def run_health_loop(self, stop: asyncio.Event, interval: float = 300.0) -> None:
        """Start from the app lifespan next to the outbox worker (main.py)."""
        while not stop.is_set():
            try:
                await self.check_all()
            except Exception:
                log.exception("data source health round failed")
            try:
                await asyncio.wait_for(stop.wait(), interval)
            except TimeoutError:
                pass
