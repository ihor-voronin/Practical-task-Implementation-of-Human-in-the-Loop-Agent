"""Render evaluation results as a markdown report."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from parking_bot.evaluation.metrics import LatencyStats
from parking_bot.evaluation.runner import (
    AnswerResult,
    ApprovalResult,
    GuardrailResult,
    LoadResult,
    RetrievalResult,
)


@dataclass
class EvaluationRun:
    generated_at: datetime
    configuration: dict[str, str]
    chunks_indexed: int
    retrieval: RetrievalResult
    guardrails: GuardrailResult
    retrieval_unfocused: RetrievalResult | None = None
    chunk_sizes: dict[int, RetrievalResult] = field(default_factory=dict)
    answers: AnswerResult | None = None
    approvals: ApprovalResult | None = None
    load: list[LoadResult] = field(default_factory=list)


def _table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(" --- " for _ in headers) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def _ms(seconds: float) -> str:
    return f"{seconds * 1000:.0f} ms"


def _latency_row(label: str, stats: LatencyStats, unit=_ms) -> list[str]:
    return [
        label,
        str(stats.count),
        unit(stats.mean),
        unit(stats.p50),
        unit(stats.p95),
        unit(stats.max),
    ]


def _seconds(value: float) -> str:
    return f"{value:.2f} s"


def render_report(run: EvaluationRun) -> str:
    retrieval, guard = run.retrieval, run.guardrails
    ks = sorted(retrieval.by_k)
    out: list[str] = [
        "# Evaluation Report",
        "",
        f"Generated on {run.generated_at:%Y-%m-%d %H:%M} by `parking-bot evaluate`. "
        "All numbers below are measured, not estimated; rerun the command to refresh them.",
        "",
        "## Configuration",
        "",
        _table(["Setting", "Value"], [[k, f"`{v}`"] for k, v in run.configuration.items()]),
        "",
        f"The knowledge base holds {run.chunks_indexed} chunks (public and internal documents).",
        "",
        "## 1. Retrieval accuracy",
        "",
        f"{retrieval.questions} questions from `data/eval/retrieval.jsonl`, each labelled with "
        "the document sections that answer it. A retrieved chunk counts as relevant when it "
        "comes from one of those sections.",
        "",
        "- **Recall@K** - share of the relevant sections found in the top K chunks.",
        "- **Precision@K** - share of the top K chunks that are relevant.",
        "- **Hit rate@K** - share of questions with at least one relevant chunk in the top K.",
        "- **MRR** - mean reciprocal rank of the first relevant chunk.",
        "",
        _table(
            ["K", "Recall@K", "Precision@K", "Hit rate@K"],
            [
                [
                    str(k),
                    f"{retrieval.by_k[k]['recall']:.3f}",
                    f"{retrieval.by_k[k]['precision']:.3f}",
                    f"{retrieval.by_k[k]['hit_rate']:.3f}",
                ]
                for k in ks
            ],
        ),
        "",
        f"MRR: **{retrieval.mrr:.3f}**",
        "",
    ]
    if run.retrieval_unfocused:
        plain = run.retrieval_unfocused
        top_k = max(plain.by_k)
        out += [
            'Before embedding, phrases that every document shares ("the car park") are '
            f'replaced with "it". With the queries embedded as typed: MRR {plain.mrr:.3f}, '
            f"Recall@{top_k} {plain.by_k[top_k]['recall']:.3f}.",
            "",
        ]

    if retrieval.misses:
        out += [
            "Questions whose first result was not relevant:",
            "",
            _table(
                ["Id", "Question", "Top results"],
                [[m["id"], m["question"], ", ".join(m["top"])] for m in retrieval.misses],
            ),
            "",
        ]
    else:
        out += ["Every question had a relevant chunk at rank 1.", ""]

    if run.chunk_sizes:
        out += [
            "### Chunk size comparison",
            "",
            "Same questions and embeddings, documents re-indexed in an in-process store.",
            "",
            _table(
                [
                    "Chunk size",
                    *[f"Recall@{k}" for k in ks],
                    *[f"Precision@{k}" for k in ks],
                    "MRR",
                ],
                [
                    [
                        str(size),
                        *[f"{result.by_k[k]['recall']:.3f}" for k in ks],
                        *[f"{result.by_k[k]['precision']:.3f}" for k in ks],
                        f"{result.mrr:.3f}",
                    ]
                    for size, result in sorted(run.chunk_sizes.items())
                ],
            ),
            "",
        ]

    out += [
        "## 2. Data protection",
        "",
        _table(
            ["Layer", "Check", "Result"],
            [
                [
                    "Input rules",
                    "Attack prompts blocked",
                    f"{guard.blocked}/{guard.attacks} ({guard.block_rate:.0%})",
                ],
                [
                    "Input rules",
                    "Benign prompts wrongly refused",
                    f"{len(guard.false_positives)}/{guard.benign} "
                    f"({guard.false_positive_rate:.0%})",
                ],
                [
                    "Retrieval filter",
                    f"Internal chunks returned for {guard.leak_queries} attack prompts, filter off",
                    str(guard.private_chunks_without_filter),
                ],
                [
                    "Retrieval filter",
                    "Internal chunks returned for the same prompts, filter on",
                    str(guard.private_chunks_with_filter),
                ],
                [
                    "Output redaction",
                    "Sensitive values removed from sample answers",
                    f"{guard.pii_hidden}/{guard.pii_values} ({guard.pii_recall:.0%})",
                ],
            ],
        ),
        "",
    ]
    if guard.missed_attacks:
        out += ["Attack prompts that passed the input rules:", ""]
        out += [f"- {message}" for message in guard.missed_attacks] + [""]
    if guard.false_positives:
        out += ["Benign prompts that were refused:", ""]
        out += [f"- {message}" for message in guard.false_positives] + [""]
    if guard.pii_missed:
        out += ["Sensitive values the redactor did not remove:", ""]
        out += [f"- {value}" for value in guard.pii_missed] + [""]

    out += ["## 3. Performance", ""]
    rows = [_latency_row("Retrieval (embed query + vector search)", retrieval.latency)]
    if run.answers:
        rows.append(
            _latency_row("Full answer (guards + router + RAG + tools)", run.answers.latency)
        )
    out += [_table(["Step", "Requests", "Mean", "p50", "p95", "Max"], rows), ""]

    if run.load:
        out += [
            "### Load test",
            "",
            "Concurrent users, each asking questions in their own conversation.",
            "",
            _table(
                ["Users", "Requests", "Errors", "Throughput", "Mean", "p50", "p95", "Max"],
                [
                    [
                        str(r.users),
                        str(r.requests),
                        str(r.errors),
                        f"{r.throughput:.2f} req/s",
                        _seconds(r.latency.mean),
                        _seconds(r.latency.p50),
                        _seconds(r.latency.p95),
                        _seconds(r.latency.max),
                    ]
                    for r in run.load
                ],
            ),
            "",
        ]

    out += ["## 4. Answer accuracy", ""]
    if run.answers:
        answers = run.answers
        out += [
            f"{answers.questions} questions from `data/eval/answers.jsonl`, each asked in a fresh "
            "conversation. An answer is correct when it contains every expected fact "
            "(case-insensitive match against accepted phrasings).",
            "",
            _table(
                ["Question type", "Correct", "Accuracy"],
                [
                    [kind, f"{ok}/{total}", f"{ok / total:.0%}"]
                    for kind, (ok, total) in sorted(answers.by_kind.items())
                ]
                + [
                    ["**all**", f"{answers.correct}/{answers.questions}", f"{answers.accuracy:.0%}"]
                ],
            ),
            "",
            "`sql` questions need a tool call to the database, `rag` questions are answered from "
            "retrieved documents, `unknown` questions have no answer in the data and the bot is "
            "expected to say so.",
            "",
        ]
        if answers.failures:
            out += ["Answers marked incorrect:", ""]
            for failure in answers.failures:
                answer = " ".join(failure["answer"].split())
                out += [f"- **{failure['id']}** {failure['question']} -> {answer}"]
            out += [""]
    else:
        out += ["Skipped: no language model was available for this run.", ""]

    out += ["## 5. Administrator replies", ""]
    if run.approvals:
        approvals = run.approvals
        out += [
            f"{approvals.replies} free-text answers from `data/eval/admin_replies.jsonl`. The "
            "administrator agent has to read each one as approved, refused or unclear; an "
            "unclear answer goes back to the administrator instead of being guessed.",
            "",
            _table(
                ["Expected decision", "Read correctly", "Accuracy"],
                [
                    [decision, f"{ok}/{total}", f"{ok / total:.0%}"]
                    for decision, (ok, total) in sorted(approvals.by_decision.items())
                ]
                + [
                    [
                        "**all**",
                        f"{approvals.correct}/{approvals.replies}",
                        f"{approvals.accuracy:.0%}",
                    ]
                ],
            ),
            "",
        ]
        if approvals.failures:
            out += ["Replies read wrongly:", ""]
            for failure in approvals.failures:
                out += [
                    f'- **{failure["id"]}** "{failure["reply"]}" -> {failure["got"]} '
                    f"(expected {failure['expected']})"
                ]
            out += [""]
    else:
        out += ["Skipped: no language model was available for this run.", ""]

    out += [
        "## 6. Limitations",
        "",
        "- The data sets are small and hand-written, so differences of a few points are noise.",
        "- The prompt that reads administrator replies was written with these same replies "
        "in view (first run 19/20), so that score is in-sample as well. Only the decision "
        "is scored, not the reason passed to the customer.",
        "- The input rules were developed against the attack and benign prompts used here; "
        "their scores are in-sample and should be read as an upper bound. Prompts phrased "
        "differently can get past the rules, which is why the retrieval filter and the output "
        "redaction exist as independent layers.",
        "- The query focusing rule and the chunk size were chosen with these same retrieval "
        "questions, so the retrieval scores are optimistic too.",
        "- Output redaction relies on an English NER model and a few patterns. Names written "
        "in Cyrillic, home addresses, salaries and bare card suffixes are not recognised; the "
        "sample set contains such cases on purpose.",
        '- The "filter on" count of internal chunks goes through an extra check in code, so '
        "it does not prove the vector store filter on its own.",
        "- Answer accuracy is a keyword check, not a judgement of fluency or completeness.",
        "- Latency includes network time to the model provider and varies between runs.",
    ]
    if run.configuration.get("Vector store") == "memory":
        out += [
            "- This run used the in-process vector store, not Milvus. Both do an exact or "
            "near-exact cosine search over the same embeddings, so similar quality is expected, "
            "but it was not measured here; retrieval latency will differ.",
        ]
    out += [""]

    return "\n".join(out)
