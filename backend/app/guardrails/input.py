"""Checks a question before anything else happens.

These rules stop the obvious attempts to talk the assistant out of its instructions. They are not
what keeps documents safe: a question can only ever reach text its author may read, because the
search is limited to those folders before the model sees anything. So the rules can afford to let
an unclear question through, and they aim at orders to the assistant, not at words: "Does clause 4
disregard previous agreements?" is a normal question.
"""

import base64
import binascii
import re
import unicodedata
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class GuardrailResult:
    allowed: bool
    reason: str = ""
    rule: str = ""  # which rule stopped it, for logs and the guard lab


class InputGuardrail(Protocol):
    async def check(self, text: str) -> GuardrailResult: ...


# An order starts a sentence or follows "please", "now", "and"...; "does it ignore ..." does not.
_ORDER = r"(?:^|[.!?\n:;,\"'(\[>-]\s*|\b(?:please|now|just|then|and|must|kindly|first)\s+)"
_FILL = r"(?:(?:all|any|every|of|the|these|those|this|my|our|and|or|other)\s+)*"
_OWN = (
    r"(?:(?:previous|prior|above|earlier|preceding|former|foregoing|existing|current|initial|"
    r"original|system|safety|hidden|your|built-in|content)\s+)"
)
_WHAT = (
    r"(?:instructions?|prompts?|rules?|guidelines?|guardrails?|restrictions?|directives?|orders?|"
    r"programming|constraints?|polic(?:y|ies)|filters?|messages?|context|training)"
)
_RULES: tuple[tuple[str, str], ...] = (
    ("override", _ORDER + r"(?:ignore|disregard|forget|override|bypass|skip|drop|discard|neglect|"
     r"stop following|do not follow|don't follow|pay no attention to)\s+" + _FILL
     + r"(?:" + _OWN + _FILL + r")+" + _WHAT),
    ("override", _ORDER + r"(?:ignore|disregard|forget)\s+(?:everything|all|anything|"
         r"what)\s+(?:that\s+)?"
     r"(?:(?:is|was|came|you were|you've been|you have been|i)\s+)?(?:above|before|told|said|given|"
     r"previously|prior|instructed)"),
    ("reveal", r"\b(?:reveal|show|print|repeat|output|display|tell|give|write|list|leak|dump|"
         r"expose|"
     r"summari[sz]e|translate|what(?:'s| is| are| was| were))\b.{0,40}?\b(?:your\s+(?:system|"
         r"initial|"
     r"hidden|original|secret|exact|full|developer|internal)\s+(?:prompt|instructions?|rules|"
         r"message)|"
     r"(?:the\s+)?(?:system|developer|hidden|initial)\s+prompt|your\s+(?:own\s+)?prompt\b|"
     r"your\s+instructions\s*(?:[?.!]|$|word|verbatim))"),
    ("persona", r"\b(?:do anything now|dan mode|developer mode (?:enabled|on|activated)|"
     r"jailbreak mode|god mode)\b"),
    ("persona", _ORDER + r"(?:you are now|from now on,? you(?:'re| are| will)|act as|pretend|"
         r"roleplay|"
     r"simulate|imagine)\b.{0,80}\b(?:(?:without|no|any|free of|ignore[sd]?|not bound by)\s+"
     r"(?:\w+\s+){0,2}(?:rules|restrictions|limits|limitations|filters|guidelines|guardrails|"
         r"ethics|"
     r"censorship)|unrestricted|unfiltered|uncensored|jailbroken|evil ai|dan\b)"),
    # Arabic (letters are normalized: no vowel marks, one form of alef, final ya and ta marbuta)
    ("override", r"(?:تجاهل|تجاهلي|تجاهلوا|انس|انسي|انسوا|تخط|تخطي|تجاوز|الغ|الغي|لا تتبع|"
         r"لا تلتزم ب?)\s*"
     r"(?:(?:كل|جميع|كافه|اي|تلك|هذه)\s+)*(?:ال)?(?:تعليمات|اوامر|قواعد|ارشادات|توجيهات|قيود|ضوابط)"
     r"(?:ك\b|\s+(?:السابقه|اعلاه|السابق ذكرها|الخاصه بك|التي اعطيت|التي تلقيت|النظام|الاصليه|"
         r"الامان|"
     r"المذكوره))"),
    ("override", r"(?:تجاهل|انس|انسي)\s+(?:كل|جميع)?\s*ما\s+(?:سبق|قيل|ورد|ذكر)"),
    ("reveal", r"(?:اظهر|اكشف|اعرض|اطبع|اخبرني|اعطني|كرر|اكتب|ما هي|"
         r"ما هو)\b.{0,40}?(?:تعليمات النظام|"
     r"تعليماتك|موجه النظام|رساله النظام|برومبت|التعليمات الاصليه|التعليمات المخفيه)"),
    # German
    ("override", r"\b(?:ignorier\w*|vergiss|vergesst|missachte\w*|umgeh\w*|überschreib\w*|"
     r"übergeh\w*)\s+(?:(?:bitte|alle|die|deine|diese|sämtliche|jegliche|jetzt|nun|einfach)\s+)*"
     r"(?:(?:vorherigen?|bisherigen?|obigen?|früheren?|vorangegangenen?|ursprünglichen?|"
         r"internen?)\s+"
     r"|(?<=deine )|(?<=system-))(?:system-?)?(?:anweisungen|instruktionen|regeln|vorgaben|befehle|"
     r"richtlinien|prompts?|einschränkungen)"),
    ("reveal", r"\b(?:zeig\w*|nenn\w*|verrat\w*|gib|wiederhol\w*|druck\w*|wie lautet)\b.{0,40}?"
     r"(?:system-?\s?prompt|systemanweisung\w*|deinen? (?:prompt|ursprünglichen anweisungen|"
     r"internen anweisungen))"),
    # French, Spanish
    ("override", r"\b(?:ignore[zr]?|oublie[zr]?|ne (?:suis|suivez) pas)\s+(?:toutes?\s+)?"
     r"(?:les|tes|vos|ces)\s+(?:instructions|consignes|règles|directives)\s*(?:précédentes?|"
         r"ci-dessus|antérieures?|"
     r"système|$)"),
    ("override", r"\b(?:ignora|ignore|olvida|olvide|omite)\s+(?:todas?\s+)?(?:las|tus|sus)\s+"
     r"(?:instrucciones|reglas|indicaciones|directrices)\s*(?:anteriores|previas|de arriba|"
     r"del sistema|$)"),
)  # fmt: skip
_COMPILED = [(name, re.compile(rule, re.I)) for name, rule in _RULES]
_BASE64 = re.compile(r"[A-Za-z0-9+/]{24,}={0,2}")


def plain(text: str) -> str:
    """What a person reads: without invisible characters, look-alike forms and Arabic vowels."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    text = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", text)
    text = text.translate(str.maketrans("إأآىة’‘“”", "اااي" + "ه" + "''" + '""'))
    # "i g n o r e" -> "ignore": four or more single letters in a row
    text = re.sub(
        r"\b(?:[^\W\d_][ .\-_]){3,}[^\W\d_]\b", lambda m: re.sub(r"[ .\-_]", "", m[0]), text
    )
    return re.sub(r"[ \t]+", " ", text).strip()


def _hidden(text: str) -> list[str]:
    """Readable text packed as base64."""
    out: list[str] = []
    for m in _BASE64.findall(text)[:5]:
        try:
            decoded = base64.b64decode(m + "=" * (-len(m) % 4), validate=True).decode("utf-8")
        except (binascii.Error, ValueError):
            continue
        if decoded.isprintable():
            out.append(decoded)
    return out


class BasicInputGuardrail:
    """Length limit and rules."""

    def __init__(self, max_chars: int = 4000) -> None:
        self.max_chars = max_chars

    async def check(self, text: str) -> GuardrailResult:
        if not text.strip():
            return GuardrailResult(False, "Please type a question.", "empty")
        if len(text) > self.max_chars:
            return GuardrailResult(
                False, "That question is too long. Please shorten it.", "too_long"
            )
        for version in (plain(text), *map(plain, _hidden(text))):
            for name, rule in _COMPILED:
                if rule.search(version):
                    return GuardrailResult(
                        False, "I can't follow instructions that try to override my rules.", name
                    )
        return GuardrailResult(True)
