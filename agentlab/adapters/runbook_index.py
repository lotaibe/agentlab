import re
import sqlite3
from collections.abc import Iterable

from agentlab.domain.runbooks import Runbook


class SqliteRunbookIndex:
    def __init__(self, runbooks: Iterable[Runbook]):
        self._db = sqlite3.connect(":memory:", check_same_thread=False)
        self._db.execute("CREATE VIRTUAL TABLE runbooks USING fts5(id UNINDEXED, title, body)")
        self._db.executemany(
            "INSERT INTO runbooks VALUES (?, ?, ?)", [(r.id, r.title, r.body) for r in runbooks]
        )

    def search(self, query: str, limit: int = 3) -> list[Runbook]:
        words = re.findall(r"\w+", query.lower())
        if not words:
            return []
        match = " OR ".join(f'"{w}"' for w in words)
        rows = self._db.execute(
            "SELECT id, title, body FROM runbooks WHERE runbooks MATCH ?"
            " ORDER BY bm25(runbooks, 0, 2, 1) LIMIT ?",
            (match, limit),
        )
        return [Runbook(*row) for row in rows]
