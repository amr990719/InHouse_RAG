"""Chat quota: hold credits before the model runs, settle to the real cost after."""

from typing import Any

from app.services.credits import CreditService


def quota_node(credits: CreditService | None) -> Any:
    async def reserve(state: Any) -> dict[str, Any]:
        if credits is None:
            return {"reserved": 0.0}
        return {"reserved": await credits.reserve(state["org_id"], state["agent"].kind)}

    return reserve


async def settle(credits: CreditService | None, state: Any, actual: float) -> None:
    if credits is not None and state.get("reserved"):
        await credits.settle(state["org_id"], state["reserved"], actual)
