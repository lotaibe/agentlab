import sqlite3
from pathlib import Path

from agentlab.domain.incident import Change, ChangeKind, Level, LogLine, Metric, MetricPoint


class SqliteIncidentSignals:
    def __init__(self, path: Path | str):
        self._db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)

    def close(self) -> None:
        self._db.close()

    def services(self, scenario_id: str) -> list[str]:
        rows = self._db.execute(
            "SELECT DISTINCT service FROM metrics WHERE scenario_id = ? ORDER BY service", (scenario_id,)
        )
        return [s for (s,) in rows]

    def logs(
        self,
        scenario_id: str,
        start: int,
        end: int,
        service: str | None = None,
        pattern: str | None = None,
        level: Level | None = None,
        limit: int = 50,
    ) -> tuple[list[LogLine], int]:
        where = ["scenario_id = ?", "at >= ?", "at < ?"]
        params: list = [scenario_id, start, end]
        if service:
            where.append("service = ?")
            params.append(service)
        if pattern:
            where.append("instr(lower(level || ' ' || service || ' ' || message), lower(?)) > 0")
            params.append(pattern)
        if level:
            where.append("level = ?")
            params.append(level)
        clause = " AND ".join(where)
        (total,) = self._db.execute(f"SELECT count(*) FROM logs WHERE {clause}", params).fetchone()
        rows = self._db.execute(
            f"SELECT id, service, at, level, message FROM logs WHERE {clause}"
            " ORDER BY at DESC, id DESC LIMIT ?",
            [*params, limit],
        )
        return [LogLine(i, s, a, Level(lv), m) for i, s, a, lv, m in reversed(rows.fetchall())], total

    def metric(
        self, scenario_id: str, service: str, metric: Metric, start: int, end: int
    ) -> list[MetricPoint]:
        rows = self._db.execute(
            "SELECT at, value FROM metrics WHERE scenario_id = ? AND service = ? AND metric = ?"
            " AND at >= ? AND at < ? ORDER BY at",
            (scenario_id, service, metric, start, end),
        )
        return [MetricPoint(service, metric, a, v) for a, v in rows]

    def changes(self, scenario_id: str, start: int, end: int) -> list[Change]:
        rows = self._db.execute(
            "SELECT id, service, at, kind, version, diff FROM changes"
            " WHERE scenario_id = ? AND at >= ? AND at < ? ORDER BY at",
            (scenario_id, start, end),
        )
        return [Change(i, s, a, ChangeKind(k), v, d) for i, s, a, k, v, d in rows]

    def change(self, scenario_id: str, change_id: str) -> Change | None:
        row = self._db.execute(
            "SELECT id, service, at, kind, version, diff FROM changes WHERE scenario_id = ? AND id = ?",
            (scenario_id, change_id),
        ).fetchone()
        return Change(row[0], row[1], row[2], ChangeKind(row[3]), row[4], row[5]) if row else None
