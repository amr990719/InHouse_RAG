from uuid import UUID, uuid4

from app.agents.errors import AgentQuotaError
from app.agents.policy import CreditPolicy
from app.agents.usage import UsageCallback
from app.domain.models import AgentKind, AgentTask, UsageRecord
from app.ports.agents import AgentProvider
from app.ports.billing_repos import UsageCounterRepo
from app.ports.repositories import UsageRepo
from app.services.plans import PlanService


async def record_usage(
    usage: UsageRepo,
    policy: CreditPolicy,
    *,
    user_id: UUID,
    agent: AgentProvider,
    task: AgentTask,
    callback: UsageCallback,
) -> UsageRecord:
    record = UsageRecord(
        id=uuid4(),
        user_id=user_id,
        agent_config_id=UUID(agent.id),
        task=task,
        input_tokens=callback.input_tokens,
        output_tokens=callback.output_tokens,
        credits=policy.credits_for(agent.kind, callback.input_tokens, callback.output_tokens),
    )
    await usage.record(record)
    return record


RESERVE_CREDITS = 1.0  # held before a paid answer, settled to the real cost afterwards


class QuotaExceeded(AgentQuotaError):
    """Code `quota_exceeded` in the chat's SSE error event."""


class CreditService:
    def __init__(
        self, plans: PlanService, counters: UsageCounterRepo, policy: CreditPolicy
    ) -> None:
        self._plans, self._counters, self._policy = plans, counters, policy

    async def reserve(self, tenant_id: UUID, kind: AgentKind) -> float:
        """Atomically holds credits before the model runs. Free kinds (local, BYOK) hold nothing.
        Without ENFORCE_PLANS the credits are counted but never refused."""
        if self._policy.credits_for(kind, 1000, 0) <= 0:
            return 0.0
        maximum = (await self._plans.effective(tenant_id)).plan.monthly_credits
        if not await self._counters.consume(
            tenant_id, RESERVE_CREDITS, maximum if self._plans.enforce else None
        ):
            raise QuotaExceeded("Your monthly credits are used up. Upgrade your plan to continue.")
        return RESERVE_CREDITS

    async def settle(self, tenant_id: UUID, reserved: float, actual: float) -> None:
        if delta := actual - reserved:
            await self._counters.consume(tenant_id, delta, None)
