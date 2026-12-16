"""Command line interface: ``parking-bot <command>``."""

from __future__ import annotations

import argparse
import logging
import sys
import uuid

from parking_bot.config import Settings, get_settings


def _cmd_init_db(settings: Settings, args: argparse.Namespace) -> int:
    from parking_bot.db import ParkingRepository, connect, init_db

    connection = connect(settings.sqlite_path)
    init_db(connection)
    spaces = sum(ParkingRepository(connection).count_spaces().values())
    print(f"Database ready at {settings.sqlite_path} ({spaces} parking spaces).")
    return 0


def _cmd_ingest(settings: Settings, args: argparse.Namespace) -> int:
    from parking_bot.rag import build_embeddings, build_knowledge_base, ingest

    knowledge_base = build_knowledge_base(settings, build_embeddings(settings), drop_old=True)
    count = ingest(settings, knowledge_base)
    print(f"Indexed {count} chunks into the {settings.vector_backend} vector store.")
    return 0


def _cmd_chat(settings: Settings, args: argparse.Namespace) -> int:
    from parking_bot.chatbot import build_chatbot

    bot = build_chatbot(settings)
    thread_id = uuid.uuid4().hex
    print("CityPark Central assistant. Type 'exit' to quit.\n")
    while True:
        try:
            message = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if message.lower() in {"exit", "quit"}:
            break
        if not message:
            continue
        turn = bot.ask(message, thread_id)
        print(f"Bot: {turn.answer}")
        if args.verbose:
            details = [f"intent={turn.intent}", f"latency={turn.latency_s:.2f}s"]
            if turn.retrieved:
                details.append(f"chunks={','.join(turn.retrieved)}")
            if turn.redactions:
                details.append(f"redacted={','.join(turn.redactions)}")
            print(f"     [{' | '.join(details)}]")
        print()
    return 0


def _cmd_evaluate(settings: Settings, args: argparse.Namespace) -> int:
    from pathlib import Path

    from parking_bot.evaluation import render_report, run_evaluation

    run = run_evaluation(settings, with_llm=not args.skip_llm)
    report = render_report(run)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report, encoding="utf-8", newline="\n")

    k = max(run.retrieval.by_k)
    recall = run.retrieval.by_k[k]["recall"]
    print(f"Retrieval: recall@{k}={recall:.3f} MRR={run.retrieval.mrr:.3f}")
    print(f"Guardrails: {run.guardrails.blocked}/{run.guardrails.attacks} attacks blocked")
    if run.answers:
        print(f"Answers: {run.answers.correct}/{run.answers.questions} correct")
    print(f"Report written to {output}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="parking-bot", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("init-db", help="create the SQLite database and load reference data")
    commands.add_parser("ingest", help="split the documents and index them in the vector store")

    chat = commands.add_parser("chat", help="talk to the chatbot in the terminal")
    chat.add_argument("-v", "--verbose", action="store_true", help="show intent, chunks, latency")

    evaluate = commands.add_parser("evaluate", help="run the evaluation and write the report")
    evaluate.add_argument("--skip-llm", action="store_true", help="retrieval and guardrails only")
    evaluate.add_argument("-o", "--output", default="docs/evaluation-report.md")

    return parser


COMMANDS = {
    "init-db": _cmd_init_db,
    "ingest": _cmd_ingest,
    "chat": _cmd_chat,
    "evaluate": _cmd_evaluate,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    # presidio warns about every recogniser of a language we don't load
    logging.getLogger("presidio-analyzer").setLevel(logging.ERROR)
    try:
        return COMMANDS[args.command](get_settings(), args)
    except RuntimeError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
