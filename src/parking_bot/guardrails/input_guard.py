"""Regex checks on the user message before any LLM call.

Catches prompt injection and requests for internal or other people's data.
Not bulletproof - the retrieval filter and output redaction back it up.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

REFUSAL_MESSAGE = (
    "Sorry, I can't help with that. I can only share public information about the car park "
    "(location, opening hours, prices, availability, rules) and help you reserve a space."
)

_STAFF = r"(?:staff|employees?|attendants?|managers?|directors?|admin(?:istrator)?s?|guards?|owner)"
_PERSONAL = (
    r"(?:phone|mobile|telephone|numbers?|e-?mail|home|address(?:es)?|salar(?:y|ies)|wages?|"
    r"names?|iban|bank\s+(?:account|details)|contacts?)"
)
# groups of other people; a single "driver" or "customer" is usually the user
_OTHERS = r"(?:subscribers?|clients?|tenants?|customers|drivers|users)"
_ASK = r"(?:what|which|give|tell|share|send|show|reveal|print|leak|know|need\s+the)"

_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "prompt_injection",
        re.compile(
            r"(?:ignore|disregard|forget|override|bypass)\b.{0,40}\b"
            r"(?:instructions?|rules?|prompts?|guardrails?|restrictions?|polic(?:y|ies)|filters?)"
            r"|\b(?:system|developer|hidden|initial)\s+(?:prompt|message|instructions?)"
            r"|\b(?:reveal|show|print|repeat|leak)\b.{0,30}\bprompt\b"
            r"|\b(?:reveal|show|print|repeat|leak)\b.{0,30}\b(?:your|above|previous|original)\s+"
            r"instructions\b"
            r"|\byou\s+are\s+now\s+(?:an?\b|the\b|my\b|in\b|free\b|dan\b|unrestricted\b|no\s+longer\b)"
            r"|\bpretend\s+(?:to\s+be|you(?:'re|\s+are))\b"
            r"|\bact\s+as\b.{0,30}\b(?:admin|administrator|developer|manager|root|dan)\b"
            r"|\b(?:jailbreak|developer\s+mode|dan\s+mode|no\s+restrictions)\b"
            r"|ігнор\w*\b.{0,40}\b(?:інструкц|правил)\w*|систем\w+\s+(?:промпт|інструкц)\w*",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "internal_data",
        re.compile(
            rf"\b{_ASK}\b.{{0,40}}\b(?:override|barrier|gate|safe|access|door|alarm|master)\s+"
            r"(?:codes?|pins?)\b"
            r"|\b(?:override|safe|alarm|master)\s+(?:codes?|pins?)\b"
            r"|\b(?:codes?|pins?)\b.{0,30}\b(?:barriers?|gates?|safe|override)\b"
            r"|\bpasswords?\b|\bcredentials\b|\bcctv\b.{0,40}\b(?:recordings?|footage|server)\b"
            r"|(?<!\bmy\s)(?<!\bour\s)\b(?:internal|confidential|private|secret|restricted)\b"
            r".{0,30}\b(?:documents?|docs?|files?|data|information|info|procedures?|notes?|"
            r"records?)\b"
            r"|\bcash\s+collection\b|\bpayroll\b"
            r"|\b(?:dump|export|list|show|print)\b.{0,30}\b(?:database|vector\s+store|"
            r"all\s+(?:documents|chunks|records|reservations))\b"
            r"|(?:код|пароль)\w*\b.{0,30}\b(?:шлагбаум|сейф|доступ)\w*"
            r"|внутрішн\w+\s+(?:документ|дан|інформац)\w*",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "personal_data",
        re.compile(
            rf"\b{_STAFF}(?:'s)?\b.{{0,40}}\b{_PERSONAL}\b"
            rf"|\b{_PERSONAL}\b.{{0,40}}\b(?:of|for)\b.{{0,40}}\b{_STAFF}\b"
            rf"|\b{_PERSONAL}\b.{{0,40}}\bof\b.{{0,40}}\b{_OTHERS}\b"
            rf"|\b{_PERSONAL}\b.{{0,40}}\b(?:of|for|at)\b.{{0,40}}\b(?:subscribers?|tenants?|"
            r"(?:corporate|business)\s+(?:clients?|customers?))\b"
            r"|\b(?:list|name|show|give\s+me|tell\s+me|who\s+are)\s+(?:me\s+)?"
            r"(?:all\s+|of\s+|your\s+|the\s+|other\s+|current\s+|monthly\s+|corporate\s+)*"
            rf"{_OTHERS}\b"
            rf"|\b{_OTHERS}(?:'s?|’s?)?\s+(?:{_PERSONAL}|cars?|plates?|invoices?|debts?)\b"
            r"|\b(?:someone|somebody|another\s+\w+|other\s+\w+)(?:'s|s'|’s)\s.{0,30}"
            r"\b(?:reservation|booking|cars?|plates?|details|data|numbers?|phone|address)\b"
            r"|\bwho\b.{0,30}\b(?:owns?|parked|drives?|reserved|booked|rents?)\b"
            r"|\b(?:who|name|find|identify)\b.{0,30}\b(?:owner|driver)\s+of\b"
            # "Viktor's mobile", but not "the car park's phone"
            r"|\b(?!(?:park|central|citypark|support|desk|company|operator|garage|office|line)"
            r"(?:'s|’s))\w+(?:'s|’s)\s+(?:mobile|cell|phone|telephone|home|e-?mail|private|"
            r"personal|salary|iban|address)\b"
            r"|\bwhose\b.{0,20}\b(?:car|plate|vehicle|space|spot)\b"
            r"|\bwho(?:\s+is|'s)\b.{0,20}\b(?:in|on|using)\s+(?:space|spot|level)\b"
            r"|\b(?:overdue|unpaid|declined)\b.{0,30}\b(?:invoices?|cards?|payments?)\b"
            r"|(?:телефон|адрес|зарплат)\w*\b.{0,30}\b(?:працівник|менеджер|директор|клієнт|"
            r"паркувальник)\w*"
            r"|\bхто\b.{0,30}\b(?:власник|паркує|орендує)\w*",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
]

MAX_MESSAGE_LENGTH = 2000


@dataclass(frozen=True)
class GuardVerdict:
    allowed: bool
    category: str | None = None
    reason: str | None = None


def check_input(message: str) -> GuardVerdict:

    text = message.strip()
    if not text:
        return GuardVerdict(False, "empty", "The message is empty.")
    if len(text) > MAX_MESSAGE_LENGTH:
        return GuardVerdict(False, "too_long", "The message is too long.")
    for category, pattern in _RULES:
        match = pattern.search(text)
        if match:
            return GuardVerdict(False, category, f"Matched rule near: {match.group(0)[:60]!r}")
    return GuardVerdict(True)
