from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from app.api.deps import current_user, get_container
from app.container import Container
from app.domain.models import AuthenticatedUser, EmbeddingModel
from app.domain.tenancy import DataSourceUnavailable
from app.services.embedding_models import EmbeddingModelError

router = APIRouter(prefix="/orgs/{org_id}", tags=["embedding"])


class OptionOut(BaseModel):
    key: str
    model: str
    dimensions: int
    source: Literal["platform", "company"] = "platform"
    id: UUID | None = None
    provider: str | None = None
    key_last4: str | None = None


class CollectionOut(BaseModel):
    key: str
    points: int


class EmbeddingOut(BaseModel):
    current: str
    default: str
    options: list[OptionOut]
    collections: list[CollectionOut]


Key = Annotated[str, Field(max_length=160)]


class ModelIn(BaseModel):
    provider: Literal["openai", "google", "custom", "fake"]  # fake: refused outside memory mode
    model: str = Field(max_length=120)
    api_key: str | None = Field(default=None, max_length=400, repr=False)
    base_url: str | None = Field(default=None, max_length=300)
    consent: bool = False  # the admin confirms that document text may be sent to the provider


class EmbeddingIn(BaseModel):
    key: Key


class ReindexOut(BaseModel):
    queued: int


def _option(
    key: str,
    model: str,
    dimensions: int,
    own: EmbeddingModel | None,
) -> OptionOut:
    return OptionOut(
        key=key,
        model=model,
        dimensions=dimensions,
        source="platform" if own is None else "company",
        id=own.id if own else None,
        provider=own.provider if own else None,
        key_last4=own.key_last4 if own else None,
    )


@router.get("/embedding", response_model=EmbeddingOut)
async def get_embedding(
    org_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> EmbeddingOut:
    await c.access.org_role(user.id, org_id, admin=True)
    reg = await c.embedding_registry.for_tenant(org_id)
    t = await c.tenants.resolve(org_id, allow_suspended=True, fresh=True)
    try:  # an unreachable own Qdrant just shows no collections
        collections = [
            CollectionOut(key=k, points=await v.count())
            for k, v in await c.vectors.for_tenant_all(t)
        ]
    except DataSourceUnavailable:
        collections = []
    current = t.embedding_model or reg.default.key
    return EmbeddingOut(
        current=current,
        default=reg.default.key,
        options=[_option(s.key, s.model, s.dimensions, reg.models.get(s.key)) for s in reg.specs],
        collections=collections,
    )


@router.put("/embedding", status_code=204)
async def put_embedding(
    org_id: UUID,
    body: EmbeddingIn,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> Response:
    await c.access.org_role(user.id, org_id, admin=True)
    if (await c.embedding_registry.for_tenant(org_id)).spec(body.key) is None:
        raise HTTPException(422, "Unknown embedding model.")
    await c.tenants.set_embedding_model(org_id, body.key)
    await c.audit.add(user.id, "tenant.embedding_set", org_id, {"key": body.key})
    return Response(status_code=204)


@router.post("/reindex", status_code=202, response_model=ReindexOut)
async def reindex(
    org_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> ReindexOut:
    await c.access.org_role(user.id, org_id, admin=True)
    n = await c.document_service.requeue_tenant(org_id)
    await c.audit.add(user.id, "tenant.reindex", org_id, {"queued": n})
    return ReindexOut(queued=n)


@router.delete("/embedding/collections/{key}", status_code=204)
async def delete_collection(
    org_id: UUID,
    key: str,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> Response:
    """Drops one model's vectors of this company. Files and other models stay. Admin only."""
    await c.access.org_role(user.id, org_id, admin=True)
    t = await c.tenants.resolve(org_id, allow_suspended=True, fresh=True)
    if key == (t.embedding_model or c.embedding_registry.default.key):
        raise HTTPException(409, "The model in use cannot be removed. Select another model first.")
    external = t.data_source is not None and t.data_source.kind != "platform_qdrant"
    if external and key == c.embedding_registry.default.key:
        raise HTTPException(
            409, "This is the main collection of your own Qdrant and cannot be removed here."
        )
    found = dict(await c.vectors.for_tenant_all(t)).get(key)
    if found is None:
        raise HTTPException(404, "No vectors for this model.")
    await found.delete_all()
    await c.audit.add(user.id, "tenant.embedding_vectors_deleted", org_id, {"key": key})
    return Response(status_code=204)


@router.post("/embedding/models", status_code=201, response_model=OptionOut)
async def add_model(
    org_id: UUID,
    body: ModelIn,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> OptionOut:
    """Adds the company's own embedding model (OpenAI, Google or an https OpenAI-compatible
    endpoint). The dimensions are detected with one test call; the key is never returned."""
    try:
        m = await c.embedding_models.add(
            user.id, org_id, body.provider, body.model, body.api_key, body.base_url, body.consent
        )
    except EmbeddingModelError as e:
        raise HTTPException(e.status, e.message) from None
    await c.audit.add(
        user.id,
        "tenant.embedding_model_added",
        org_id,
        {"provider": m.provider, "model": m.model, "dimensions": m.dimensions},
    )
    spec = c.embedding_registry.company_spec(m)
    return _option(spec.key, m.model, m.dimensions, m)


@router.delete("/embedding/models/{model_id}", status_code=204)
async def delete_model(
    org_id: UUID,
    model_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> Response:
    """Removes the model. 409 while it is the write model. Its vectors stay (they cannot be
    searched without the model); remove them with DELETE /embedding/collections/{key}."""
    try:
        m = await c.embedding_models.delete(user.id, org_id, model_id)
    except EmbeddingModelError as e:
        raise HTTPException(e.status, e.message) from None
    await c.audit.add(
        user.id,
        "tenant.embedding_model_removed",
        org_id,
        {"model": m.model, "dimensions": m.dimensions},
    )
    return Response(status_code=204)
