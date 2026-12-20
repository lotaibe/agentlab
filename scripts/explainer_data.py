"""Summarise fetched runs into the data the explainer page embeds."""

from __future__ import annotations

import json
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs/explainer/index.html"
sys.path.insert(0, str(ROOT))

from agentlab.adapters.sqlite_store import SqliteScenarioRepository  # noqa: E402
from agentlab.domain.grading import Verdict, grade  # noqa: E402
from agentlab.domain.incident import FaultKind  # noqa: E402

CHECKS = [
    ("1", "tool choice auto", "000_tool_check-20261219-203256-3b2e00c", "hf-template"),
    ("2", "tool call required", "000_tool_check-20261219-212432-c0d256b", "required"),
    ("3", "one call per turn", "000_tool_check-20261220-001835-a3a35ff", "one-call-per-turn"),
    ("4", "compact JSON", "000_tool_check-20261220-013500-60dde46", "mistral-compact-json"),
    ("5", "on-call procedure", "000_tool_check-20261220-025444-4afc9f3", "mistral-procedure"),
]
BASELINES = [
    ("six tools", "001_baseline-20261220-201523-a5a1659", "unloaded"),
    ("twelve tools", "001_baseline-20261220-213257-31dff2c", "unloaded"),
]


def records(run: str, variant: str) -> list[dict]:
    path = ROOT / "runs" / run / variant / "check.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()]


def regraded(repo: SqliteScenarioRepository, r: dict) -> bool:
    v = r["investigation"]["verdict"]
    if not v:
        return False
    verdict = Verdict(FaultKind(v["kind"]), v["service"], tuple(v["evidence"]))
    return grade(repo.get(r["scenario_id"]), verdict).correct


def prefix_hit(run: str, variant: str) -> float | None:
    log = (ROOT / "runs" / run / variant / "vllm.log").read_text()
    hits = [
        line.rsplit("Prefix cache hit rate: ", 1)[1].rstrip("%\n")
        for line in log.splitlines()
        if "hit rate" in line
    ]
    return float(hits[-1]) / 100 if hits else None


def summary(repo: SqliteScenarioRepository, run: str, variant: str) -> dict:
    rows = records(run, variant)
    calls = [c for r in rows for c in r["tool_calls"]]
    return {
        "tasks": len(rows),
        "correct": sum(regraded(repo, r) for r in rows),
        "verdicts": sum(bool(r["investigation"]["verdict"]) for r in rows),
        "tool_calls": len(calls),
        "failed_calls": sum(c["failed"] for c in calls),
        "llm_calls": round(statistics.mean(r["investigation"]["llm_calls"] for r in rows), 1),
        "tokens": round(
            statistics.mean(
                r["investigation"]["prompt_tokens"] + r["investigation"]["completion_tokens"] for r in rows
            )
        ),
        "seconds_p50": round(statistics.median(r["seconds"] for r in rows)),
        "prefix_hit": prefix_hit(run, variant),
    }


def misses(repo: SqliteScenarioRepository, run: str, variant: str) -> dict:
    by_kind: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    shapes: Counter[str] = Counter()
    read_culprit = 0
    for r in records(run, variant):
        scenario = repo.get(r["scenario_id"])
        kind = scenario.fault.kind.value
        ok = regraded(repo, r)
        by_kind[kind][0] += ok
        by_kind[kind][1] += 1
        v = r["investigation"]["verdict"]
        if ok or not v:
            continue
        right_kind = v["kind"] == kind
        shapes["right kind, wrong service" if right_kind else f"{kind} called {v['kind']}"] += 1
        culprit = {c.id for c in scenario.changes if c.id in scenario.evidence}
        if culprit & {c["args"].get("deploy_id") for c in r["tool_calls"] if c["name"] == "get_diff"}:
            read_culprit += 1
    return {
        "by_kind": {k: {"correct": c, "tasks": n} for k, (c, n) in by_kind.items()},
        "shapes": shapes.most_common(),
        "misses_that_read_the_culprit_diff": read_culprit,
    }


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    db = Path(args[0]) if args else ROOT / "data/scenarios.db"
    sqlite3.connect(db).close()
    repo = SqliteScenarioRepository(db)
    data = {
        "checks": [
            {"run": n, "label": label, "id": run, **summary(repo, run, v)} for n, label, run, v in CHECKS
        ],
        "baselines": [
            {"label": label, "id": run, **summary(repo, run, v), **misses(repo, run, v)}
            for label, run, v in BASELINES
        ],
    }
    if "--write" in sys.argv:
        page = PAGE.read_text()
        start = page.index('<script id="lab-data">')
        end = page.index("</script>", start)
        PAGE.write_text(page[:start] + f'<script id="lab-data">window.LAB = {json.dumps(data)};' + page[end:])
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
