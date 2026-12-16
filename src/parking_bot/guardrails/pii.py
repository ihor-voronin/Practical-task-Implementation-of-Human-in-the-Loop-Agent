"""PII redaction for bot answers (Presidio + spaCy NER)."""

from __future__ import annotations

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
                r"(?i)\b(?:code|pin|password)\b[^.\n]{0,60}?\b(?:is|:)\s*\d{4,8}\b",
                0.8,
            )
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


class PiiRedactor:
    """Replaces PII with <ENTITY_TYPE> placeholders.

    Not masked:
    - anything that appears in the public docs (help line, support email,
      street names that NER takes for people)
    - values passed in `allow` (the user's own reservation details)
    """

    def __init__(self, public_corpus: str = "", *, score_threshold: float = 0.5) -> None:
        self._public_corpus = _normalise(public_corpus)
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
        if not normalised:
            return True
        if normalised in allowed or all(token in allowed for token in normalised.split()):
            return True
        return normalised in self._public_corpus

    def find(self, text: str, allow: Iterable[str] = ()) -> list[RecognizerResult]:
        allowed = {_normalise(value) for value in allow if value}
        results = self.analyzer.analyze(
            text=text,
            language="en",
            entities=ENTITIES,
            score_threshold=self._score_threshold,
        )
        findings = []
        for result in results:
            value = text[result.start : result.end]
            # NER sometimes tags space codes like "L1-E03" as PERSON
            if result.entity_type == "PERSON" and any(char.isdigit() for char in value):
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
