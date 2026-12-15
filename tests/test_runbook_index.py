from agentlab.adapters.runbook_index import SqliteRunbookIndex
from agentlab.domain.runbooks import RUNBOOKS

INDEX = SqliteRunbookIndex(RUNBOOKS)


def test_finds_the_runbook_for_a_symptom():
    assert INDEX.search("connection pool exhausted")[0].id == "rb-004"
    assert INDEX.search("TLS handshake failed")[0].id in {"rb-005", "rb-013"}


def test_punctuation_in_queries_is_harmless():
    assert INDEX.search('timeout "after" 200ms: (payments) OR*')


def test_limit_and_empty_query():
    assert len(INDEX.search("service", limit=2)) == 2
    assert INDEX.search("!!!") == []


def test_ids_are_unique():
    assert len({r.id for r in RUNBOOKS}) == len(RUNBOOKS)
