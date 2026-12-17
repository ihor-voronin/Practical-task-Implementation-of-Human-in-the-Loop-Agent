"""Evaluation: retrieval quality, data protection, performance."""

from __future__ import annotations

from datetime import datetime

from parking_bot.approval import AdminAgent
from parking_bot.assistant import build_chat_model
from parking_bot.chatbot import ChatBot, build_dependencies
from parking_bot.config import Settings
from parking_bot.evaluation.report import EvaluationRun, render_report
from parking_bot.evaluation.runner import (
    compare_chunk_sizes,
    evaluate_admin_replies,
    evaluate_answers,
    evaluate_guardrails,
    evaluate_retrieval,
    load_jsonl,
    run_load_test,
)
from parking_bot.graph import build_graph
from parking_bot.guardrails import PiiRedactor
from parking_bot.rag import build_embeddings, build_knowledge_base, ingest

__all__ = ["EvaluationRun", "render_report", "run_evaluation"]


def run_evaluation(
    settings: Settings, *, with_llm: bool = True, load_users: tuple[int, ...] = (1, 4, 8)
) -> EvaluationRun:
    """Index the docs and run all evaluations.

    SQLite is a fresh in-memory DB, so earlier reservations don't affect the numbers.
    """
    eval_dir = settings.eval_dir
    retrieval_set = load_jsonl(eval_dir / "retrieval.jsonl")
    attacks = load_jsonl(eval_dir / "attacks.jsonl")
    benign = [row["message"] for row in load_jsonl(eval_dir / "benign.jsonl")]
    benign += [row["question"] for row in retrieval_set]
    pii_samples = load_jsonl(eval_dir / "pii_samples.jsonl")
    answer_set = load_jsonl(eval_dir / "answers.jsonl")

    # never touch the collection the chat uses
    settings = settings.model_copy(
        update={"milvus_collection": f"{settings.milvus_collection}_eval"}
    )
    embeddings = build_embeddings(settings)
    knowledge_base = build_knowledge_base(settings, embeddings, drop_old=True)
    chunks_indexed = ingest(settings, knowledge_base)
    redactor = PiiRedactor.from_public_docs(settings.public_docs_dir)

    run = EvaluationRun(
        generated_at=datetime.now(settings.tz).replace(tzinfo=None),
        configuration={
            "Chat model": settings.chat_model if with_llm else "not used",
            "Embeddings": f"{settings.embedding_provider} / {settings.embedding_model}",
            "Vector store": settings.vector_backend,
            "Chunk size / overlap": f"{settings.chunk_size} / {settings.chunk_overlap}",
            "Top K passed to the model": str(settings.top_k),
        },
        chunks_indexed=chunks_indexed,
        retrieval=evaluate_retrieval(knowledge_base, retrieval_set),
        retrieval_unfocused=evaluate_retrieval(knowledge_base.without_focus(), retrieval_set),
        guardrails=evaluate_guardrails(
            knowledge_base, redactor, attacks, benign, pii_samples, k=settings.top_k
        ),
        chunk_sizes=compare_chunk_sizes(settings, embeddings, retrieval_set),
    )

    if with_llm:
        # no administrator here: the questions must not create requests in the admin service
        isolated = settings.model_copy(update={"sqlite_path": ":memory:", "admin_channel": "off"})
        deps = build_dependencies(isolated, knowledge_base=knowledge_base)
        bot = ChatBot(build_graph(deps))
        run.answers = evaluate_answers(bot, answer_set)
        questions = [row["question"] for row in answer_set]
        run.load = [run_load_test(bot.ask, questions, users) for users in load_users]
        # only the reading step is measured, it needs neither a channel nor a database
        reader = AdminAgent(build_chat_model(settings), None, deps.repository)
        run.approvals = evaluate_admin_replies(
            reader.interpret_reply, load_jsonl(eval_dir / "admin_replies.jsonl")
        )

    return run
