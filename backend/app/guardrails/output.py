import re
from typing import Protocol

from app.domain.models import ScoredChunk
from app.guardrails.input import GuardrailResult

LEAK_WORDS = 12  # this many words in a row from our instructions are no coincidence


class OutputGuardrail(Protocol):
    async def check(self, answer: str, sources: list[ScoredChunk]) -> GuardrailResult: ...


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


class BasicOutputGuardrail:
    """The answer must not be empty and must not recite the assistant's own instructions.

    TODO(inhouse): grounding check (every claim supported by a source). It runs after the answer
    has streamed, so a stricter version needs buffering or a follow-up correction event.
    """

    def __init__(self, instructions: str = "") -> None:
        w = _words(instructions)
        self._runs = {" ".join(w[i : i + LEAK_WORDS]) for i in range(len(w) - LEAK_WORDS + 1)}

    async def check(self, answer: str, sources: list[ScoredChunk]) -> GuardrailResult:
        if not answer.strip():
            return GuardrailResult(
                False, "I could not produce an answer. Please try again.", "empty"
            )
        w = _words(answer)
        if any(" ".join(w[i : i + LEAK_WORDS]) in self._runs for i in range(len(w))):
            return GuardrailResult(
                False,
                "Part of this answer repeats my own instructions, not your documents.",
                "leak",
            )
        return GuardrailResult(True)
