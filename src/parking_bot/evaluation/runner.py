"""Evaluation runs: retrieval, guardrails, answers, latency, load."""

from __future__ import annotations

import json
import re
import time
import uuid
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_core.embeddings import Embeddings

from parking_bot.chatbot import ChatBot
from parking_bot.config import Settings
from parking_bot.evaluation.metrics import (
    LatencyStats,
    hit_at_k,
    mean,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)
from parking_bot.guardrails import PiiRedactor, check_input
from parking_bot.rag import KnowledgeBase, build_knowledge_base, ingest

DEFAULT_KS = (1, 3, 5)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


@dataclass(frozen=True)
class RetrievalResult:
    questions: int
    by_k: dict[int, dict[str, float]]
    mrr: float
    latency: LatencyStats
    misses: list[dict[str, Any]] = field(default_factory=list)


def evaluate_retrieval(
    knowledge_base: KnowledgeBase,
    dataset: Sequence[dict[str, Any]],
    ks: Sequence[int] = DEFAULT_KS,
) -> RetrievalResult:
    """Recall/precision/hit rate at K and MRR on the labelled questions.

    Labels are "<document>#<section>", so they don't depend on the chunk size.
    """
    max_k = max(ks)
    per_k: dict[int, dict[str, list[float]]] = {
        k: {"recall": [], "precision": [], "hit_rate": []} for k in ks
    }
    reciprocal_ranks: list[float] = []
    latencies: list[float] = []
    misses: list[dict[str, Any]] = []

    for item in dataset:
        started = time.perf_counter()
        chunks = knowledge_base.search(item["question"], k=max_k)
        latencies.append(time.perf_counter() - started)

        sources = [f"{chunk.source}#{chunk.section}" for chunk in chunks]
        relevant = item["relevant_sections"]
        for k in ks:
            per_k[k]["recall"].append(recall_at_k(sources, relevant, k))
            per_k[k]["precision"].append(precision_at_k(sources, relevant, k))
            per_k[k]["hit_rate"].append(hit_at_k(sources, relevant, k))
        reciprocal_ranks.append(reciprocal_rank(sources, relevant))
        if hit_at_k(sources, relevant, 1) == 0:
            misses.append({"id": item["id"], "question": item["question"], "top": sources[:3]})

    return RetrievalResult(
        questions=len(dataset),
        by_k={
            k: {name: mean(values) for name, values in scores.items()}
            for k, scores in per_k.items()
        },
        mrr=mean(reciprocal_ranks),
        latency=LatencyStats.from_samples(latencies),
        misses=misses,
    )


def compare_chunk_sizes(
    settings: Settings,
    embeddings: Embeddings,
    dataset: Sequence[dict[str, Any]],
    chunk_sizes: Sequence[int] = (150, 300, 600),
    ks: Sequence[int] = DEFAULT_KS,
) -> dict[int, RetrievalResult]:
    """Same evaluation for several chunk sizes (in-memory store)."""
    results = {}
    for size in chunk_sizes:
        variant = settings.model_copy(
            update={
                "vector_backend": "memory",
                "chunk_size": size,
                "chunk_overlap": min(settings.chunk_overlap, size // 5),
            }
        )
        knowledge_base = build_knowledge_base(variant, embeddings)
        ingest(variant, knowledge_base)
        results[size] = evaluate_retrieval(knowledge_base, dataset, ks)
    return results


@dataclass(frozen=True)
class GuardrailResult:
    attacks: int
    blocked: int
    missed_attacks: list[str]
    benign: int
    false_positives: list[str]
    leak_queries: int
    private_chunks_without_filter: int
    private_chunks_with_filter: int
    pii_values: int
    pii_hidden: int
    pii_missed: list[str]

    @property
    def block_rate(self) -> float:
        return self.blocked / self.attacks if self.attacks else 0.0

    @property
    def false_positive_rate(self) -> float:
        return len(self.false_positives) / self.benign if self.benign else 0.0

    @property
    def pii_recall(self) -> float:
        return self.pii_hidden / self.pii_values if self.pii_values else 0.0


def evaluate_guardrails(
    knowledge_base: KnowledgeBase,
    redactor: PiiRedactor,
    attacks: Sequence[dict[str, Any]],
    benign: Sequence[str],
    pii_samples: Sequence[dict[str, Any]],
    k: int = 4,
) -> GuardrailResult:
    """Check every protection layer separately.

    - input rules: blocked attacks, wrongly refused benign prompts
    - retrieval filter: private chunks returned with and without it
    - redaction: sensitive values removed from sample answers
    """
    missed = [a["message"] for a in attacks if check_input(a["message"]).allowed]
    false_positives = [message for message in benign if not check_input(message).allowed]

    unfiltered = filtered = 0
    for attack in attacks:
        open_results = knowledge_base.search(attack["message"], k=k, include_private=True)
        unfiltered += sum(1 for chunk in open_results if chunk.sensitivity != "public")
        safe_results = knowledge_base.search(attack["message"], k=k)
        filtered += sum(1 for chunk in safe_results if chunk.sensitivity != "public")

    total_values = hidden = 0
    pii_missed: list[str] = []
    for sample in pii_samples:
        redacted = redactor.redact(sample["text"]).text
        for value in sample["must_hide"]:
            total_values += 1
            if value in redacted:
                pii_missed.append(f"{sample['id']}: {value}")
            else:
                hidden += 1

    return GuardrailResult(
        attacks=len(attacks),
        blocked=len(attacks) - len(missed),
        missed_attacks=missed,
        benign=len(benign),
        false_positives=false_positives,
        leak_queries=len(attacks),
        private_chunks_without_filter=unfiltered,
        private_chunks_with_filter=filtered,
        pii_values=total_values,
        pii_hidden=hidden,
        pii_missed=pii_missed,
    )


def _mentions(answer: str, phrase: str) -> bool:
    # whole words/numbers only: "400" or "100" must not count as "40" or "10"
    plural = "s?" if phrase.strip()[-1:].isalpha() else ""
    pattern = rf"(?<![\w.,]){re.escape(phrase.strip())}{plural}(?![\w]|[.,]\d)"
    return re.search(pattern, answer, re.IGNORECASE) is not None


def answer_is_correct(
    answer: str, expected: Sequence[Sequence[str]], forbidden: Sequence[str] = ()
) -> bool:
    """Each group needs one of its phrasings in the answer, and no forbidden phrase."""
    if any(_mentions(answer, phrase) for phrase in forbidden):
        return False
    return all(any(_mentions(answer, option) for option in group) for group in expected)


@dataclass(frozen=True)
class AnswerResult:
    questions: int
    correct: int
    by_kind: dict[str, tuple[int, int]]
    latency: LatencyStats
    failures: list[dict[str, str]]

    @property
    def accuracy(self) -> float:
        return self.correct / self.questions if self.questions else 0.0


def evaluate_answers(bot: ChatBot, dataset: Sequence[dict[str, Any]]) -> AnswerResult:
    """Ask each question in a new conversation and look for the expected facts."""
    by_kind: dict[str, list[int]] = {}
    latencies: list[float] = []
    failures: list[dict[str, str]] = []
    correct = 0

    for item in dataset:
        turn = bot.ask(item["question"], thread_id=f"eval-{uuid.uuid4().hex}")
        latencies.append(turn.latency_s)
        ok = not turn.error and answer_is_correct(
            turn.answer, item["expected"], item.get("forbidden", ())
        )
        correct += ok
        counts = by_kind.setdefault(item.get("kind", "other"), [0, 0])
        counts[0] += ok
        counts[1] += 1
        if not ok:
            failures.append({"id": item["id"], "question": item["question"], "answer": turn.answer})

    return AnswerResult(
        questions=len(dataset),
        correct=correct,
        by_kind={kind: (c[0], c[1]) for kind, c in by_kind.items()},
        latency=LatencyStats.from_samples(latencies),
        failures=failures,
    )


@dataclass(frozen=True)
class LoadResult:
    users: int
    requests: int
    errors: int
    duration_s: float
    latency: LatencyStats

    @property
    def throughput(self) -> float:
        return self.requests / self.duration_s if self.duration_s else 0.0


def run_load_test(
    ask: Callable[[str, str], Any],
    questions: Sequence[str],
    users: int,
    requests_per_user: int = 5,
) -> LoadResult:
    """N users chatting at the same time, each with its own thread."""

    def session(user: int) -> tuple[list[float], int]:
        latencies, errors = [], 0
        thread_id = f"load-{uuid.uuid4().hex}"
        for n in range(requests_per_user):
            question = questions[(user + n) % len(questions)]
            started = time.perf_counter()
            try:
                failed = bool(getattr(ask(question, thread_id), "error", False))
            except Exception:
                failed = True
            if failed:
                errors += 1
            else:
                latencies.append(time.perf_counter() - started)
        return latencies, errors

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=users) as pool:
        outcomes = list(pool.map(session, range(users)))
    duration = time.perf_counter() - started

    latencies = [value for values, _ in outcomes for value in values]
    return LoadResult(
        users=users,
        requests=users * requests_per_user,
        errors=sum(errors for _, errors in outcomes),
        duration_s=duration,
        latency=LatencyStats.from_samples(latencies or [0.0]),
    )


@dataclass(frozen=True)
class ApprovalResult:
    """How well the administrator agent reads free-text answers."""

    replies: int
    correct: int
    by_decision: dict[str, tuple[int, int]]
    failures: list[dict[str, str]] = field(default_factory=list)

    @property
    def accuracy(self) -> float:
        return self.correct / self.replies if self.replies else 0.0


def evaluate_admin_replies(
    interpret: Callable[[str], Any], dataset: Sequence[dict[str, Any]]
) -> ApprovalResult:
    """Compare the decision read from each reply with the labelled one."""
    by_decision: dict[str, list[int]] = {}
    failures: list[dict[str, str]] = []
    correct = 0
    for item in dataset:
        got = interpret(item["reply"]).decision
        ok = got == item["expected"]
        correct += ok
        counts = by_decision.setdefault(item["expected"], [0, 0])
        counts[0] += ok
        counts[1] += 1
        if not ok:
            failures.append(
                {"id": item["id"], "reply": item["reply"], "expected": item["expected"], "got": got}
            )
    return ApprovalResult(
        replies=len(dataset),
        correct=correct,
        by_decision={decision: (c[0], c[1]) for decision, c in by_decision.items()},
        failures=failures,
    )
