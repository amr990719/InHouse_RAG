import asyncio
from collections import OrderedDict
from collections.abc import Callable
from datetime import datetime
from functools import partial
from uuid import UUID

from app.adapters.tenancy.bound import BoundVectors
from app.domain.models import EmbeddingSpec, parse_key, parse_tenant_collection, tenant_collection
from app.domain.tenancy import DataSource, DataSourceUnavailable, TenantContext
from app.ports.tenancy import TenantVectors
from app.ports.vector_store import VectorStore

CacheKey = tuple[UUID, datetime]


class VectorFactory:
    """Builds TenantVectors. No data source (or `platform_qdrant`): the tenant's own collection
    `t_{tenant}__{model}__{dims}` on the platform store, created on first use. `qdrant`: the
    tenant's own server. A failing data source raises DataSourceUnavailable, never a fallback.
    The legacy shared collection is not reachable from here."""

    def __init__(
        self,
        platform: VectorStore,
        embedding_model: str,
        dimensions: int,
        make_store: Callable[[DataSource], VectorStore],
        cache_size: int = 32,
    ) -> None:
        self._platform = platform
        self._model, self._dims = embedding_model, dimensions
        self._default_key = EmbeddingSpec("", embedding_model, dimensions).key
        self._make = make_store
        self._size = cache_size
        self._closing: set[asyncio.Task[None]] = set()
        self._stores: OrderedDict[CacheKey, VectorStore] = OrderedDict()
        self._ready: set[tuple[int, str]] = set()  # (store identity, collection) ensured

    def _store(self, ds: DataSource) -> VectorStore:
        key = (ds.id, ds.updated_at)  # an edited data source gets a fresh client
        if key in self._stores:
            self._stores.move_to_end(key)
            return self._stores[key]
        for old in [k for k in self._stores if k[0] == ds.id]:  # edited source: drop old clients
            self._close(self._stores.pop(old))
        store = self._stores[key] = self._make(ds)
        while len(self._stores) > self._size:
            self._close(self._stores.popitem(last=False)[1])
        return store

    def _close(self, store: VectorStore) -> None:
        aclose = getattr(store, "aclose", None)  # optional: only network clients have one
        if aclose is not None:
            task = asyncio.get_running_loop().create_task(aclose())
            self._closing.add(task)
            task.add_done_callback(self._closing.discard)

    def _bound(
        self, store: VectorStore, name: str, dims: int, ctx: TenantContext, external: bool
    ) -> BoundVectors:
        ready = (id(store), name)

        async def recover() -> None:  # another pod dropped the collection: create it again
            self._ready.discard(ready)
            await store.ensure_collection(name, dims)
            self._ready.add(ready)

        return BoundVectors(
            store, name, ctx.tenant_id, external=external, recover=recover,
            # a tenant's own server is never dropped from: only its points are deleted
            on_drop=None if external else partial(self._ready.discard, ready),
        )  # fmt: skip

    async def for_tenant(
        self, ctx: TenantContext, spec: EmbeddingSpec | None = None
    ) -> BoundVectors:
        ds = ctx.data_source
        if ds is None or ds.kind == "platform_qdrant":
            model, dims = (spec.model, spec.dimensions) if spec else (self._model, self._dims)
            store, external = self._platform, False
            collection = tenant_collection(ctx.tenant_id, model, dims)
        else:
            store, collection, dims, external = (
                self._store(ds),
                ds.collection,
                ds.embedding_dimensions,
                True,
            )
            if spec is not None and spec.key != self._default_key:
                # every other model gets its own collection next to the customer's main one
                collection, dims = f"{ds.collection}__{spec.key}", spec.dimensions
        ready = (id(store), collection)
        if ready not in self._ready:
            try:
                await store.ensure_collection(collection, dims)
            except Exception as e:
                if not external:
                    raise
                raise DataSourceUnavailable("The data source is not reachable.") from e
            self._ready.add(ready)
        return self._bound(store, collection, dims, ctx, external)

    async def for_tenant_all(self, ctx: TenantContext) -> list[tuple[str, TenantVectors]]:
        ds = ctx.data_source
        if ds is not None and ds.kind != "platform_qdrant":
            ext: list[tuple[str, TenantVectors]] = [(self._default_key, await self.for_tenant(ctx))]
            store, prefix = self._store(ds), f"{ds.collection}__"
            try:
                names = sorted(await store.list_collections(prefix))
            except Exception as e:
                raise DataSourceUnavailable("The data source is not reachable.") from e
            for name in names:  # only the ones we created; the customer's others are never touched
                key = parse_key(name.removeprefix(prefix)) if name.startswith(prefix) else None
                if key is not None:
                    dims = int(key.rsplit("__", 1)[1])
                    ext.append((key, self._bound(store, name, dims, ctx, True)))
            return ext
        hex_ = ctx.tenant_id.hex
        out: list[tuple[str, TenantVectors]] = []
        for name in sorted(await self._platform.list_collections(f"t_{hex_}__")):
            parsed = parse_tenant_collection(name)
            if parsed is None or parsed[0] != hex_:
                continue
            dims = int(parsed[1].rsplit("__", 1)[1])
            out.append((parsed[1], self._bound(self._platform, name, dims, ctx, False)))
        return out
