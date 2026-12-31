from app.agents.registry import platform_agents
from app.core.config import Settings
from app.domain.models import AgentKind


def test_extra_local_models_are_offered_but_not_default() -> None:
    s = Settings(
        _env_file=None,  # no managed model from the developer's .env: local stays the default
        platform_local_model="qwen3.8:27b-q8_0",
        platform_local_extra_models=" llama3.1:8b, qwen3.8:27b-q8_0,,llama3.1:8b ",
    )
    local = [c for c, _ in platform_agents(s) if c.kind == AgentKind.LOCAL]
    assert [c.model for c in local] == ["qwen3.8:27b-q8_0", "llama3.1:8b"]
    assert [c.is_default for c in local] == [True, False]
    assert len({c.id for c in local}) == 2
    # ids are stable across restarts, so a chat's chosen model survives one
    again = [c for c, _ in platform_agents(s) if c.kind == AgentKind.LOCAL]
    assert [c.id for c in again] == [c.id for c in local]
