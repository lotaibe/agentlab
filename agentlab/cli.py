import argparse
from collections import Counter
from pathlib import Path

from agentlab.adapters.sqlite_store import SqliteScenarioRepository
from agentlab.application.catalogue import build_catalogue


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="agentlab")
    commands = parser.add_subparsers(dest="command", required=True)
    gen = commands.add_parser("generate", help="write a scenario catalogue to SQLite")
    gen.add_argument("--count", type=int, default=50)
    gen.add_argument("--seed", type=int, default=7)
    gen.add_argument("--db", type=Path, default=Path("data/scenarios.db"))
    args = parser.parse_args(argv)

    if args.command == "generate":
        args.db.parent.mkdir(parents=True, exist_ok=True)
        repository = SqliteScenarioRepository(args.db)
        try:
            ids = build_catalogue(repository, args.count, args.seed)
            kinds = Counter(repository.get(i).fault.kind for i in ids)
        finally:
            repository.close()
        summary = ", ".join(f"{kind} {n}" for kind, n in sorted(kinds.items()))
        print(f"{len(ids)} scenarios in {args.db}: {summary}")
