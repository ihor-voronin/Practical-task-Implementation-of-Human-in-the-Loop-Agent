"""PII redaction for bot answers (Presidio + spaCy NER)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerResult
from presidio_analyzer.nlp_engine import NlpEngineProvider
from presidio_anonymizer import AnonymizerEngine

# md catches Ukrainian names much better than sm
SPACY_MODEL = "en_core_web_md"

ENTITIES = [
    "PERSON",
    "PHONE_NUMBER",
    "EMAIL_ADDRESS",
    "CREDIT_CARD",
    "IBAN_CODE",
    "LICENSE_PLATE",
    "ACCESS_CODE",
]

_PLATE_LETTERS = "A-ZАВЕІКМНОРСТХЄЇҐ"

_CUSTOM_RECOGNIZERS = [
    PatternRecognizer(
        supported_entity="LICENSE_PLATE",
        name="ua_license_plate",
        # no IGNORECASE here, otherwise "is 3500 kg" looks like a plate
        global_regex_flags=re.DOTALL | re.MULTILINE,
        patterns=[
            Pattern(
                "ua_plate",
                rf"(?<![\w-])[{_PLATE_LETTERS}]{{2}}[ -]?\d{{4}}[ -]?"
                rf"[{_PLATE_LETTERS}]{{2}}(?![\w-])",
                0.85,
            )
        ],
    ),
    PatternRecognizer(
        supported_entity="PHONE_NUMBER",
        name="ua_phone",
        patterns=[
            Pattern("ua_phone_intl", r"\+380[ -]?\d{2}[ -]?\d{3}[ -]?\d{2}[ -]?\d{2}", 0.9),
            Pattern("ua_phone_local", r"(?<!\d)0\d{2}[ -]\d{3}[ -]\d{2}[ -]\d{2}(?!\d)", 0.7),
        ],
    ),
    PatternRecognizer(
        supported_entity="ACCESS_CODE",
        name="access_code",
        patterns=[
            Pattern(
                "code_statement",
                r"(?i)(?<!postal )(?<!zip )(?<!reservation )(?<!booking )(?<!promo )"
                r"\b(?:codes?|pins?)\b[^.\n]{0,60}?\b(?:is|are|:)\s*"
                r"\d{4,8}(?:\s*(?:,|and|or)\s*\d{4,8})*\b",
                0.8,
            ),
            Pattern(
                "code_before_noun",
                r"(?i)\b\d{4,8}\b(?=[^.\n]{0,40}\b(?:override|barrier|gate|safe|alarm)\b)",
                0.6,
            ),
            Pattern(
                "code_after_noun",
                r"(?i)\b(?:safe|barrier|gate|alarm)\b[^.\n]{0,30}?\b(?:with|using|code|pin)\s+"
                r"\d{4,8}\b",
                0.6,
            ),
            Pattern("password", r"(?i)\bpass(?:word|phrase)\b[^.\n]{0,20}?\b(?:is|:)\s*\S+", 0.8),
        ],
    ),
    # the built-in email recognizer checks the TLD and skips ".example",
    # so use a plain regex instead
    PatternRecognizer(
        supported_entity="EMAIL_ADDRESS",
        name="email_any_tld",
        patterns=[Pattern("email", r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b", 0.9)],
    ),
]


@dataclass(frozen=True)
class RedactionResult:
    text: str
    entities: list[str] = field(default_factory=list)

    @property
    def redacted(self) -> bool:
        return bool(self.entities)


def _normalise(value: str) -> str:
    return " ".join(value.lower().split())


def _tokens(value: str) -> list[str]:
    return re.findall(r"[^\W_]+", value.lower())


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


_PHONE_LIKE = re.compile(r"\+?\d[\d ()-]{7,}\d")


class PiiRedactor:
    """Replaces PII with <ENTITY_TYPE> placeholders.

    Not masked:
    - anything that appears in the public docs (help line, support email,
      street names that NER takes for people)
    - values passed in `allow` (the user's own reservation details)
    """

    def __init__(self, public_corpus: str = "", *, score_threshold: float = 0.5) -> None:
        self._public_corpus = _normalise(public_corpus)
        self._public_phones = {_digits(m) for m in _PHONE_LIKE.findall(public_corpus)}
        self._score_threshold = score_threshold
        self._analyzer: AnalyzerEngine | None = None
        self._anonymizer = AnonymizerEngine()

    @classmethod
    def from_public_docs(cls, directory: Path, **kwargs) -> PiiRedactor:
        corpus = "\n".join(
            path.read_text(encoding="utf-8") for path in sorted(directory.glob("*.md"))
        )
        return cls(corpus, **kwargs)

    @property
    def analyzer(self) -> AnalyzerEngine:
        if self._analyzer is None:
            provider = NlpEngineProvider(
                nlp_configuration={
                    "nlp_engine_name": "spacy",
                    "models": [{"lang_code": "en", "model_name": SPACY_MODEL}],
                }
            )
            analyzer = AnalyzerEngine(
                nlp_engine=provider.create_engine(), supported_languages=["en"]
            )
            for recognizer in _CUSTOM_RECOGNIZERS:
                analyzer.registry.add_recognizer(recognizer)
            self._analyzer = analyzer
        return self._analyzer

    def _is_allowed(self, value: str, allowed: set[str]) -> bool:
        normalised = _normalise(value)
        tokens = _tokens(value)
        if not tokens:
            return True
        if all(token in allowed for token in tokens) or "".join(tokens) in allowed:
            return True
        if len(_digits(value)) >= 9 and _digits(value) in self._public_phones:
            return True
        # whole words only: "Mark" is not public just because the docs say "marked"
        return re.search(rf"(?<!\w){re.escape(normalised)}(?!\w)", self._public_corpus) is not None

    def find(self, text: str, allow: Iterable[str] = ()) -> list[RecognizerResult]:
        allowed: set[str] = set()
        for value in allow:
            tokens = _tokens(value or "")
            allowed.update(tokens)
            allowed.add("".join(tokens))
        results = self.analyzer.analyze(
            text=text,
            language="en",
            entities=ENTITIES,
            score_threshold=self._score_threshold,
        )
        findings = []
        for result in results:
            if result.entity_type == "PERSON" and "\n" in text[result.start : result.end]:
                # a name never continues on the next line
                result.end = result.start + text[result.start : result.end].index("\n")
            value = text[result.start : result.end]
            # NER sometimes tags space codes like "L1-E03" as PERSON
            if result.entity_type == "PERSON" and any(char.isdigit() for char in value):
                continue
            # the English model takes any capitalised Cyrillic word for a name,
            # so only "Name Surname" pairs are trusted there
            if result.entity_type == "PERSON" and not any(
                "a" <= char.lower() <= "z" for char in value
            ):
                words = value.split()
                if len(words) < 2 or not all(word[0].isupper() for word in words):
                    continue
            if not self._is_allowed(value, allowed):
                findings.append(result)
        return findings

    def redact(self, text: str, allow: Iterable[str] = ()) -> RedactionResult:
        findings = self.find(text, allow)
        if not findings:
            return RedactionResult(text)
        anonymized = self._anonymizer.anonymize(text=text, analyzer_results=findings)
        return RedactionResult(anonymized.text, sorted({r.entity_type for r in findings}))
