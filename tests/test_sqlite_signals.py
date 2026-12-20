import pytest

from agentlab.adapters.sqlite_signals import SqliteIncidentSignals
from agentlab.adapters.sqlite_store import SqliteScenarioRepository
from agentlab.domain.generation import generate
from agentlab.domain.incident import FaultKind, Level, Metric


@pytest.fixture
def stored(tmp_path):
    path = tmp_path / "scenarios.db"
    scenario = generate(2, FaultKind.BAD_DEPLOY)
    repository = SqliteScenarioRepository(path)
    repository.save(scenario)
    repository.save(generate(2, FaultKind.POOL_LEAK))
    repository.close()
    signals = SqliteIncidentSignals(path)
    yield scenario, signals
    signals.close()


def test_logs_filter_by_service_pattern_and_level(stored):
    scenario, signals = stored
    service = scenario.fault.service
    lines, total = signals.logs(scenario.id, 0, scenario.duration, service, "exception", Level.ERROR, limit=3)
    expected = [
        log
        for log in scenario.logs
        if log.service == service and log.level is Level.ERROR and "exception" in log.message.lower()
    ]
    assert total == len(expected) > 3
    assert lines == expected[-3:]


def test_pattern_matches_the_whole_line_like_grep(stored):
    scenario, signals = stored
    errors, total = signals.logs(scenario.id, 0, scenario.duration, pattern="error", limit=1000)
    assert total == sum(log.level is Level.ERROR or "error" in log.message.lower() for log in scenario.logs)
    assert any("error" not in log.message.lower() for log in errors)
    service = scenario.fault.service
    _, by_name = signals.logs(scenario.id, 0, scenario.duration, pattern=service, limit=1)
    assert by_name >= sum(log.service == service for log in scenario.logs)


def test_logs_respect_the_window(stored):
    scenario, signals = stored
    lines, total = signals.logs(scenario.id, 600, 1200, limit=1000)
    assert lines and all(600 <= log.at < 1200 for log in lines)
    assert total == len(lines)


def test_metric_series_in_window(stored):
    scenario, signals = stored
    points = signals.metric(scenario.id, "cart", Metric.ERROR_RATE, 0, 600)
    assert [p.at for p in points] == list(range(0, 600, 60))


def test_changes_and_one_change(stored):
    scenario, signals = stored
    assert signals.changes(scenario.id, 0, scenario.duration) == list(scenario.changes)
    first = scenario.changes[0]
    assert signals.change(scenario.id, first.id) == first
    assert signals.change(scenario.id, "chg-999") is None


def test_services_are_those_with_metrics(stored):
    scenario, signals = stored
    assert "fx-rates" in signals.services(scenario.id)


def test_cannot_write(stored):
    scenario, signals = stored
    with pytest.raises(Exception, match="readonly"):
        signals._db.execute("DELETE FROM logs")
