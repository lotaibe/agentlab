import argparse
import asyncio
import dataclasses
import json
import random
from collections import Counter
from pathlib import Path

from agentlab.adapters.chat_model import openai_compatible
from agentlab.adapters.langgraph_agent import LangGraphInvestigator
from agentlab.adapters.latency import FixedLatency, LognormalLatency
from agentlab.adapters.runbook_index import SqliteRunbookIndex
from agentlab.adapters.sqlite_signals import SqliteIncidentSignals
from agentlab.adapters.sqlite_store import SqliteScenarioRepository
from agentlab.application.batch import run_batch, summarize
from agentlab.application.catalogue import build_catalogue
from agentlab.application.investigation import InvestigationService, TaskResult
from agentlab.domain.runbooks import RUNBOOKS


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="agentlab")
    commands = parser.add_subparsers(dest="command", required=True)

    gen = commands.add_parser("generate", help="write a scenario catalogue to SQLite")
    gen.add_argument("--count", type=int, default=50)
    gen.add_argument("--seed", type=int, default=7)
    gen.add_argument("--db", type=Path, default=Path("data/scenarios.db"))

    check = commands.add_parser("check", help="run the agent over scenarios and grade it")
    check.add_argument("--db", type=Path, default=Path("data/scenarios.db"))
    check.add_argument(
        "--base-url", required=True, help="OpenAI-compatible endpoint, e.g. http://localhost:8000/v1"
    )
    check.add_argument("--model", required=True)
    check.add_argument("--count", type=int, default=10, help="first N scenarios")
    check.add_argument("--concurrency", type=int, default=1)
    check.add_argument("--tool-latency", type=float, default=0.0, help="mean seconds per tool call")
    check.add_argument("--tool-sigma", type=float, default=0.0, help="lognormal sigma, 0 for fixed")
    check.add_argument("--max-llm-calls", type=int, default=20)
    check.add_argument("--tool-choice", choices=["required", "auto"], default="required")
    check.add_argument("--seed", type=int, default=1)
    check.add_argument("--out", type=Path, default=Path("runs/check.jsonl"))

    args = parser.parse_args(argv)
    if args.command == "generate":
        _generate(args)
    else:
        asyncio.run(_check(args))


def _generate(args: argparse.Namespace) -> None:
    args.db.parent.mkdir(parents=True, exist_ok=True)
    repository = SqliteScenarioRepository(args.db)
    try:
        ids = build_catalogue(repository, args.count, args.seed)
        kinds = Counter(repository.get(i).fault.kind for i in ids)
    finally:
        repository.close()
    summary = ", ".join(f"{kind} {n}" for kind, n in sorted(kinds.items()))
    print(f"{len(ids)} scenarios in {args.db}: {summary}")


async def _check(args: argparse.Namespace) -> None:
    repository = SqliteScenarioRepository(args.db)
    signals = SqliteIncidentSignals(args.db)
    latency = (
        LognormalLatency(args.tool_latency, args.tool_sigma, random.Random(args.seed))
        if args.tool_sigma > 0
        else FixedLatency(args.tool_latency)
    )
    investigator = LangGraphInvestigator(
        openai_compatible(args.base_url, args.model), args.max_llm_calls, tool_choice=args.tool_choice
    )
    service = InvestigationService(repository, signals, SqliteRunbookIndex(RUNBOOKS), latency, investigator)
    try:
        ids = repository.ids()[: args.count]
        results = await run_batch(service, ids, args.concurrency)
    finally:
        signals.close()
        repository.close()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w") as f:
        for r in results:
            f.write(json.dumps(_record(r)) + "\n")
    summary = summarize(results)
    print(json.dumps(dataclasses.asdict(summary) | {"success_rate": summary.success_rate}, indent=2))


def _record(result: TaskResult) -> dict:
    record = dataclasses.asdict(result)
    verdict = result.investigation.verdict
    record["investigation"]["verdict"] = dataclasses.asdict(verdict) if verdict else None
    return json.loads(json.dumps(record, default=str))
