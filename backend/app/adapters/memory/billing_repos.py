from collections import defaultdict
from datetime import UTC, datetime
from uuid import UUID

from app.domain.billing import Payment, Plan, Subscription, SubscriptionRequest

DEFAULT_PLANS = [
    Plan("free", "Free", 3, 50, 200, 1, 100),
    Plan("standard", "Standard", allow_byo_vector_db=True, allow_custom_llm=True,
         price_per_seat_cents=1500),
]  # fmt: skip


class MemoryPlanRepo:
    def __init__(self, plans: list[Plan] | None = None) -> None:
        self.plans = plans or list(DEFAULT_PLANS)

    async def list(self) -> list[Plan]:
        return list(self.plans)


class MemorySubscriptionRepo:
    def __init__(self) -> None:
        self.subs: dict[UUID, Subscription] = {}

    async def get(self, tenant_id: UUID) -> Subscription | None:
        return self.subs.get(tenant_id)

    async def save(self, sub: Subscription) -> None:
        self.subs[sub.tenant_id] = sub


class MemoryPaymentRepo:
    def __init__(self) -> None:
        self.rows: list[Payment] = []

    async def add(self, payment: Payment) -> None:
        self.rows.append(payment)

    async def list(self, tenant_id: UUID) -> list[Payment]:
        return sorted(
            (p for p in self.rows if p.tenant_id == tenant_id),
            key=lambda p: p.created_at, reverse=True,
        )  # fmt: skip


class MemoryRequestRepo:
    def __init__(self) -> None:
        self.rows: dict[UUID, SubscriptionRequest] = {}

    async def add(self, req: SubscriptionRequest) -> None:
        self.rows[req.id] = req

    async def get(self, request_id: UUID) -> SubscriptionRequest | None:
        return self.rows.get(request_id)

    async def save(self, req: SubscriptionRequest) -> None:
        self.rows[req.id] = req

    async def list(
        self, tenant_id: UUID | None = None, status: str | None = None
    ) -> list[SubscriptionRequest]:
        rows = (
            r
            for r in self.rows.values()
            if tenant_id in (None, r.tenant_id) and status in (None, r.status)
        )
        return sorted(rows, key=lambda r: r.created_at, reverse=True)


class MemoryUsageCounterRepo:
    def __init__(self) -> None:
        self.credits: defaultdict[tuple[UUID, str], float] = defaultdict(float)

    @staticmethod
    def _period() -> str:
        return datetime.now(UTC).strftime("%Y-%m")

    async def consume(self, tenant_id: UUID, credits: float, limit: float | None) -> bool:
        key = (tenant_id, self._period())
        if limit is not None and self.credits[key] + credits > limit:
            return False
        self.credits[key] += credits
        return True

    async def used(self, tenant_id: UUID) -> float:
        return self.credits[(tenant_id, self._period())]
