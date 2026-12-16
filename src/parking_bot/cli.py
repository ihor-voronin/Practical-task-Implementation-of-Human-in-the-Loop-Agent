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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="parking-bot", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("init-db", help="create the SQLite database and load reference data")
    commands.add_parser("ingest", help="split the documents and index them in the vector store")

    chat = commands.add_parser("chat", help="talk to the chatbot in the terminal")
    chat.add_argument("-v", "--verbose", action="store_true", help="show intent, chunks, latency")

    return parser


COMMANDS = {"init-db": _cmd_init_db, "ingest": _cmd_ingest, "chat": _cmd_chat}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    try:
        return COMMANDS[args.command](get_settings(), args)
    except RuntimeError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
