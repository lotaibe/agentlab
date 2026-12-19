import sqlite3
from pathlib import Path

from agentlab.domain.incident import (
    Change,
    ChangeKind,
    Fault,
    FaultKind,
    Level,
    LogLine,
    Metric,
    MetricPoint,
    Scenario,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS scenarios (id TEXT PRIMARY KEY, seed INTEGER NOT NULL, duration INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS logs (
    scenario_id TEXT NOT NULL, id TEXT NOT NULL, service TEXT NOT NULL, at INTEGER NOT NULL,
    level TEXT NOT NULL, message TEXT NOT NULL, PRIMARY KEY (scenario_id, id));
CREATE INDEX IF NOT EXISTS logs_by_service ON logs (scenario_id, service, at);
CREATE TABLE IF NOT EXISTS metrics (
    scenario_id TEXT NOT NULL, service TEXT NOT NULL, metric TEXT NOT NULL, at INTEGER NOT NULL,
    value REAL NOT NULL, PRIMARY KEY (scenario_id, service, metric, at));
CREATE TABLE IF NOT EXISTS changes (
    scenario_id TEXT NOT NULL, id TEXT NOT NULL, service TEXT NOT NULL, at INTEGER NOT NULL,
    kind TEXT NOT NULL, version TEXT NOT NULL, diff TEXT NOT NULL, PRIMARY KEY (scenario_id, id));
CREATE TABLE IF NOT EXISTS faults (
    scenario_id TEXT PRIMARY KEY, kind TEXT NOT NULL, service TEXT NOT NULL, at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS evidence (
    scenario_id TEXT NOT NULL, ref TEXT NOT NULL, PRIMARY KEY (scenario_id, ref));
"""


class SqliteScenarioRepository:
    """Signals and ground truth live in separate tables, so the agent's tools never read the answer."""

    def __init__(self, path: Path | str):
        self._db = sqlite3.connect(path)
        self._db.executescript(_SCHEMA)

    def close(self) -> None:
        self._db.close()

    def save(self, scenario: Scenario) -> None:
        sid = scenario.id
        with self._db:
            for table in ("logs", "metrics", "changes", "faults", "evidence"):
                self._db.execute(f"DELETE FROM {table} WHERE scenario_id = ?", (sid,))
            self._db.execute(
                "INSERT OR REPLACE INTO scenarios VALUES (?, ?, ?)", (sid, scenario.seed, scenario.duration)
            )
            self._db.executemany(
                "INSERT INTO logs VALUES (?, ?, ?, ?, ?, ?)",
                [(sid, x.id, x.service, x.at, x.level, x.message) for x in scenario.logs],
            )
            self._db.executemany(
                "INSERT INTO metrics VALUES (?, ?, ?, ?, ?)",
                [(sid, x.service, x.metric, x.at, x.value) for x in scenario.metrics],
            )
            self._db.executemany(
                "INSERT INTO changes VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(sid, x.id, x.service, x.at, x.kind, x.version, x.diff) for x in scenario.changes],
            )
            fault = scenario.fault
            self._db.execute(
                "INSERT INTO faults VALUES (?, ?, ?, ?)", (sid, fault.kind, fault.service, fault.at)
            )
            self._db.executemany(
                "INSERT INTO evidence VALUES (?, ?)", [(sid, ref) for ref in sorted(scenario.evidence)]
            )

    def get(self, scenario_id: str) -> Scenario:
        row = self._db.execute("SELECT seed, duration FROM scenarios WHERE id = ?", (scenario_id,)).fetchone()
        if row is None:
            raise KeyError(scenario_id)
        seed, duration = row
        kind, service, at = self._db.execute(
            "SELECT kind, service, at FROM faults WHERE scenario_id = ?", (scenario_id,)
        ).fetchone()
        logs = tuple(
            LogLine(i, s, a, Level(lv), m)
            for i, s, a, lv, m in self._rows(
                "SELECT id, service, at, level, message FROM logs", scenario_id, "id"
            )
        )
        metrics = tuple(
            MetricPoint(s, Metric(m), a, v)
            for s, m, a, v in self._rows(
                "SELECT service, metric, at, value FROM metrics", scenario_id, "service, metric, at"
            )
        )
        changes = tuple(
            Change(i, s, a, ChangeKind(k), ver, d)
            for i, s, a, k, ver, d in self._rows(
                "SELECT id, service, at, kind, version, diff FROM changes", scenario_id, "id"
            )
        )
        evidence = frozenset(r for (r,) in self._rows("SELECT ref FROM evidence", scenario_id, "ref"))
        fault = Fault(FaultKind(kind), service, at)
        return Scenario(scenario_id, seed, duration, fault, logs, metrics, changes, evidence)

    def ids(self) -> list[str]:
        return [r for (r,) in self._db.execute("SELECT id FROM scenarios ORDER BY rowid")]

    def _rows(self, select: str, scenario_id: str, order: str) -> list[tuple]:
        return self._db.execute(f"{select} WHERE scenario_id = ? ORDER BY {order}", (scenario_id,)).fetchall()
