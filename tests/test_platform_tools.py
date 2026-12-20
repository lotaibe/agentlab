import pytest

from agentlab.adapters.latency import FixedLatency
from agentlab.adapters.runbook_index import SqliteRunbookIndex
from agentlab.adapters.sqlite_signals import SqliteIncidentSignals
from agentlab.adapters.sqlite_store import SqliteScenarioRepository
from agentlab.application.toolbox import ScenarioClock, Toolbox
from agentlab.domain.generation import generate
from agentlab.domain.incident import FaultKind, Metric, series_id


@pytest.fixture
def toolbox_for(tmp_path):
    opened = []

    def build(kind: FaultKind, seed: int = 3):
        scenario = generate(seed, kind)
        path = tmp_path / f"{scenario.id}.db"
        repository = SqliteScenarioRepository(path)
        repository.save(scenario)
        repository.close()
        signals = SqliteIncidentSignals(path)
        opened.append(signals)
        clock = ScenarioClock(scenario.duration)
        return scenario, Toolbox(scenario.id, clock, signals, SqliteRunbookIndex([]), FixedLatency(0))

    yield build
    for signals in opened:
        signals.close()


async def test_a_pool_leak_fires_the_pool_monitor_on_the_leaking_service(toolbox_for):
    scenario, toolbox = toolbox_for(FaultKind.POOL_LEAK)
    alerts = (await toolbox.list_alerts())["alerts"]
    fired = {a["series"] for a in alerts}
    assert series_id(scenario.fault.service, Metric.POOL_IN_USE) in fired
    assert [a["fired_at"] for a in alerts] == sorted(a["fired_at"] for a in alerts)


async def test_no_monitor_fires_before_the_fault(toolbox_for):
    scenario, toolbox = toolbox_for(FaultKind.BAD_DEPLOY)
    before = await toolbox.list_alerts(end=toolbox.clock.iso(scenario.fault.at - 600))
    assert before["alerts"] == []


async def test_merged_pull_requests_point_at_the_service_deploys(toolbox_for):
    scenario, toolbox = toolbox_for(FaultKind.CONFIG_CHANGE)
    service = scenario.fault.service
    prs = (await toolbox.list_pull_requests(service))["pull_requests"]
    assert {p["deploy_id"] for p in prs} == {c.id for c in scenario.changes if c.service == service}
    assert (await toolbox.list_pull_requests(service, "open"))["pull_requests"]
    assert "error" in await toolbox.list_pull_requests(service, "closed")


async def test_catalogue_pods_flags_and_oncall_describe_the_service(toolbox_for):
    scenario, toolbox = toolbox_for(FaultKind.SLOW_DEPENDENCY)
    card = await toolbox.get_service("checkout")
    assert card["depends_on"] == ["cart", "payments", "inventory", "auth"] and card["tier"] == 1
    assert (await toolbox.get_service("card-gateway"))["external"]
    pods = await toolbox.get_pod_status("cart")
    assert pods["ready"] == pods["desired"] == len(pods["pods"])
    assert "error" in await toolbox.get_pod_status("card-gateway")
    assert (await toolbox.list_feature_flags("cart"))["flags"]
    assert (await toolbox.get_oncall("cart"))["primary"]
    assert (await toolbox.get_oncall("cart")) == (await toolbox.get_oncall("cart"))


async def test_log_lines_carry_pod_host_and_trace(toolbox_for):
    _, toolbox = toolbox_for(FaultKind.BAD_DEPLOY)
    line = (await toolbox.search_logs(limit=1))["lines"][0]
    assert line["pod"].startswith(line["service"])
    assert len(line["trace_id"]) == 16 and line["host"].startswith("10.4.")
