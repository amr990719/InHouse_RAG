from typing import Protocol
from uuid import UUID

from app.domain.billing import Payment, Plan, Subscription, SubscriptionRequest


class PlanRepo(Protocol):
    async def list(self) -> list[Plan]: ...


class SubscriptionRepo(Protocol):
    async def get(self, tenant_id: UUID) -> Subscription | None: ...
    async def save(self, sub: Subscription) -> None:
        """Insert or replace the tenant's row."""
        ...


class PaymentRepo(Protocol):
    async def add(self, payment: Payment) -> None: ...
    async def list(self, tenant_id: UUID) -> list[Payment]:
        """Newest first."""
        ...


class RequestRepo(Protocol):
    async def add(self, req: SubscriptionRequest) -> None: ...
    async def get(self, request_id: UUID) -> SubscriptionRequest | None: ...
    async def save(self, req: SubscriptionRequest) -> None: ...
    async def list(
        self, tenant_id: UUID | None = None, status: str | None = None
    ) -> list[SubscriptionRequest]:
        """Newest first."""
        ...


class UsageCounterRepo(Protocol):
    async def consume(self, tenant_id: UUID, credits: float, limit: float | None) -> bool:
        """Atomic. False (nothing changed) if the month's total would pass `limit`; None = no
        limit. Negative credits give credits back."""
        ...

    async def used(self, tenant_id: UUID) -> float: ...
