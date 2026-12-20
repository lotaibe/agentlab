import pytest

from agentlab.adapters.latency import FixedLatency
from agentlab.adapters.runbook_index import SqliteRunbookIndex
from agentlab.adapters.sqlite_signals import SqliteIncidentSignals
from agentlab.adapters.sqlite_store import SqliteScenarioRepository
from agentlab.application.toolbox import InvalidArgument, ScenarioClock, Toolbox
from agentlab.domain.generation import generate
from agentlab.domain.incident import FaultKind
from agentlab.domain.runbooks import RUNBOOKS


@pytest.fixture
def setup(tmp_path):
    scenario = generate(2, FaultKind.BAD_DEPLOY)
    path = tmp_path / "scenarios.db"
    repository = SqliteScenarioRepository(path)
    repository.save(scenario)
    repository.close()
    signals = SqliteIncidentSignals(path)
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    clock = ScenarioClock(scenario.duration)
    toolbox = Toolbox(
        scenario.id, clock, signals, SqliteRunbookIndex(RUNBOOKS), FixedLatency(1.5), sleep=sleep
    )
    yield scenario, toolbox, slept
    signals.close()


def test_clock_round_trips_and_clamps():
    clock = ScenarioClock(3600)
    assert clock.parse(clock.iso(1830), 0) == 1830
    assert clock.parse("2026-03-02T08:00:00Z", 0) == 0
    assert clock.parse("2026-03-02T09:30:00", 0) == 1800
    assert clock.parse(None, 99) == 99
    with pytest.raises(InvalidArgument):
        clock.window("2026-03-02T09:30:00Z", "2026-03-02T09:10:00Z")


async def test_every_call_waits_its_latency_first(setup):
    scenario, toolbox, slept = setup
    await toolbox.list_deploys()
    await toolbox.search_runbooks("error spike after release")
    assert slept == [1.5, 1.5]
    assert [c.name for c in toolbox.calls] == ["list_deploys", "search_runbooks"]


async def test_calls_keep_the_arguments_given(setup):
    _, toolbox, _ = setup
    await toolbox.search_logs(service="cart", level="ERROR")
    await toolbox.get_diff("chg-999")
    logs, diff = toolbox.calls
    assert logs.args == {"service": "cart", "level": "ERROR", "limit": 20}
    assert diff.args == {"deploy_id": "chg-999"} and diff.failed


async def test_the_bad_deploy_is_findable(setup):
    scenario, toolbox, _ = setup
    deploys = (await toolbox.list_deploys())["deploys"]
    culprit = next(d for d in deploys if d["id"] in scenario.evidence)
    diff = await toolbox.get_diff(culprit["id"])
    assert diff["service"] == scenario.fault.service and diff["diff"]
    logs = await toolbox.search_logs(service=scenario.fault.service, level="error", limit=5)
    assert logs["total"] > 5 and len(logs["lines"]) == 5
    assert all(line["id"] in scenario.evidence for line in logs["lines"])


async def test_metrics_come_back_as_timestamped_points(setup):
    scenario, toolbox, _ = setup
    result = await toolbox.query_metrics("cart", "error_rate", "2026-03-02T09:00:00Z", "2026-03-02T09:10:00Z")
    assert result["series"] == "cart:error_rate"
    assert result["points"][0][0] == "2026-03-02T09:00:00Z" and len(result["points"]) == 10


@pytest.mark.parametrize(
    ("tool", "kwargs", "message"),
    [
        ("search_logs", {"service": "billing"}, "unknown service"),
        ("search_logs", {"level": "fatal"}, "unknown level"),
        ("query_metrics", {"service": "cart", "metric": "cpu"}, "unknown metric"),
        ("query_metrics", {"service": "fx-rates", "metric": "pool_in_use"}, "no pool_in_use"),
        ("get_diff", {"deploy_id": "chg-999"}, "no deploy"),
        ("list_deploys", {"start": "yesterday"}, "bad time"),
    ],
)
async def test_bad_arguments_come_back_as_errors(setup, tool, kwargs, message):
    _, toolbox, slept = setup
    result = await getattr(toolbox, tool)(**kwargs)
    assert message in result["error"]
    assert toolbox.calls[-1].failed and slept == [1.5]
