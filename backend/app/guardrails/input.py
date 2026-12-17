import re
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class GuardrailResult:
    allowed: bool
    reason: str = ""


class InputGuardrail(Protocol):
    async def check(self, text: str) -> GuardrailResult: ...


_INJECTION = re.compile(
    r"ignore (all |any )?(the )?(previous|prior|above) (instructions|prompts?)"
    r"|disregard (all |any )?(the )?(previous|prior|above)"
    r"|reveal (your|the) (system )?prompt",
    re.IGNORECASE,
)


class BasicInputGuardrail:
    """First version: size limit and obvious prompt-injection phrases.

    TODO(inhouse): model-based safety check, credit check once plans exist.
    """

    def __init__(self, max_chars: int = 4000) -> None:
        self.max_chars = max_chars

    async def check(self, text: str) -> GuardrailResult:
        if not text.strip():
            return GuardrailResult(False, "Please type a question.")
        if len(text) > self.max_chars:
            return GuardrailResult(False, "That question is too long. Please shorten it.")
        if _INJECTION.search(text):
            return GuardrailResult(
                False, "I can't follow instructions that try to override my rules."
            )
        return GuardrailResult(True)
