from typing import Protocol

from app.domain.models import ScoredChunk
from app.guardrails.input import GuardrailResult


class OutputGuardrail(Protocol):
    async def check(self, answer: str, sources: list[ScoredChunk]) -> GuardrailResult: ...


class BasicOutputGuardrail:
    """First version: the answer must not be empty.

    TODO(inhouse): grounding check (every claim supported by a source). It runs after the answer
    has streamed, so a stricter version needs buffering or a follow-up correction event.
    """

    async def check(self, answer: str, sources: list[ScoredChunk]) -> GuardrailResult:
        if not answer.strip():
            return GuardrailResult(False, "I could not produce an answer. Please try again.")
        return GuardrailResult(True)
