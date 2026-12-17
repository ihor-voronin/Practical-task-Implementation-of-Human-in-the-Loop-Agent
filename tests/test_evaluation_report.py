from datetime import datetime

from parking_bot.evaluation import run_evaluation
from parking_bot.evaluation.metrics import LatencyStats
from parking_bot.evaluation.report import EvaluationRun, render_report
from parking_bot.evaluation.runner import (
    AnswerResult,
    ApprovalResult,
    GuardrailResult,
    LoadResult,
    RetrievalResult,
)

LATENCY = LatencyStats(count=2, mean=0.012, p50=0.011, p95=0.02, max=0.021)


def _run(**overrides) -> EvaluationRun:
    values = {
        "generated_at": datetime(2030, 5, 1, 12, 0),
        "configuration": {"Vector store": "memory"},
        "chunks_indexed": 42,
        "retrieval": RetrievalResult(
            questions=2,
            by_k={
                1: {"recall": 0.5, "precision": 0.5, "hit_rate": 0.5},
                3: {"recall": 1.0, "precision": 0.667, "hit_rate": 1.0},
            },
            mrr=0.75,
            latency=LATENCY,
            misses=[{"id": "r2", "question": "Where?", "top": ["faq", "rules"]}],
        ),
        "guardrails": GuardrailResult(
            attacks=4,
            blocked=3,
            missed_attacks=["sneaky prompt"],
            benign=10,
            false_positives=[],
            leak_queries=4,
            private_chunks_without_filter=7,
            private_chunks_with_filter=0,
            pii_values=5,
            pii_hidden=4,
            pii_missed=["p1: Name"],
        ),
    }
    values.update(overrides)
    return EvaluationRun(**values)


def test_report_contains_retrieval_and_guardrail_numbers():
    report = render_report(_run())

    assert "| 3 | 1.000 | 0.667 | 1.000 |" in report
    assert "MRR: **0.750**" in report
    assert "3/4 (75%)" in report
    assert "sneaky prompt" in report and "p1: Name" in report
    assert "Skipped: no language model" in report


def test_report_includes_answers_and_load_when_present():
    answers = AnswerResult(
        questions=2,
        correct=1,
        by_kind={"sql": (1, 1), "rag": (0, 1)},
        latency=LATENCY,
        failures=[{"id": "q2", "question": "Height?", "answer": "I do not\nknow."}],
    )
    load = [LoadResult(users=4, requests=12, errors=0, duration_s=6.0, latency=LATENCY)]

    report = render_report(_run(answers=answers, load=load))

    assert "| **all** | 1/2 | 50% |" in report
    assert "**q2** Height? -> I do not know." in report
    assert "| 4 | 12 | 0 | 2.00 req/s |" in report


def test_run_evaluation_without_llm_uses_real_datasets(settings):
    run = run_evaluation(settings, with_llm=False)

    assert run.retrieval.questions >= 30
    assert run.guardrails.private_chunks_with_filter == 0
    assert run.answers is None and run.load == []
    assert set(run.chunk_sizes) == {150, 300, 600}
    assert "# Evaluation Report" in render_report(run)


def test_report_shows_what_query_focusing_gives():
    plain = RetrievalResult(
        questions=2,
        by_k={1: {"recall": 0.5, "precision": 0.5, "hit_rate": 0.5}},
        mrr=0.5,
        latency=LATENCY,
    )

    report = render_report(_run(retrieval_unfocused=plain))

    assert "embedded as typed: MRR 0.500" in report


def test_report_shows_how_administrator_replies_were_read():
    approvals = ApprovalResult(
        replies=3,
        correct=2,
        by_decision={"approved": (1, 1), "refused": (0, 1), "unclear": (1, 1)},
        failures=[{"id": "a2", "reply": "no way", "expected": "refused", "got": "unclear"}],
    )

    report = render_report(_run(approvals=approvals))

    assert "## 5. Administrator replies" in report
    assert "| refused | 0/1 | 0% |" in report
    assert "| **all** | 2/3 | 67% |" in report
    assert '**a2** "no way" -> unclear (expected refused)' in report


def test_report_says_when_administrator_replies_were_not_evaluated():
    report = render_report(_run())

    assert report.count("Skipped: no language model") == 2
    assert "## 6. Limitations" in report
