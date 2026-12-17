"""Credit policy as configuration. Default: managed agents cost credits, others are free."""

from dataclasses import dataclass, field

from app.core.config import Settings
from app.domain.models import AgentKind


@dataclass(frozen=True)
class CreditPolicy:
    credits_per_1k_tokens: dict[AgentKind, float] = field(default_factory=dict)

    def credits_for(self, kind: AgentKind, input_tokens: int, output_tokens: int) -> float:
        rate = self.credits_per_1k_tokens.get(kind, 0.0)
        return rate * (input_tokens + output_tokens) / 1000

    @classmethod
    def from_settings(cls, s: Settings) -> "CreditPolicy":
        return cls({AgentKind.MANAGED: s.managed_credits_per_1k_tokens})
