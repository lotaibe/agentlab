import pytest

from agentlab.domain.faults import EFFECTS
from agentlab.domain.generation import generate
from agentlab.domain.incident import ChangeKind, FaultKind, Level, Metric, Scenario, series_id
from agentlab.domain.recorder import MINUTE, POOL_SIZE
from agentlab.domain.topology import SHOP

SEEDS = range(12)


def series(scenario: Scenario, service: str, metric: Metric) -> list[float]:
    return [p.value for p in scenario.metrics if p.service == service and p.metric == metric]


def before_and_after(scenario: Scenario, service: str, metric: Metric) -> tuple[float, float]:
    values = series(scenario, service, metric)
    minute = scenario.fault.at // MINUTE
    before, after = values[:minute], values[minute + 5 :]
    return sum(before) / len(before), sum(after) / len(after)


def cited_changes(scenario: Scenario):
    return [c for c in scenario.changes if c.id in scenario.evidence]


@pytest.mark.parametrize("kind", list(FaultKind))
def test_same_seed_same_scenario(kind):
    assert generate(5, kind) == generate(5, kind)


@pytest.mark.parametrize("kind", list(FaultKind))
def test_fault_lands_on_a_candidate_inside_the_window(kind):
    for seed in SEEDS:
        fault = generate(seed, kind).fault
        assert fault.service in EFFECTS[kind].candidates(SHOP)
        assert 1800 <= fault.at <= 2700


@pytest.mark.parametrize("kind", list(FaultKind))
def test_unrelated_changes_never_touch_the_faulty_service(kind):
    for seed in SEEDS:
        scenario = generate(seed, kind)
        uncited = [c for c in scenario.changes if c.id not in scenario.evidence]
        assert all(c.service != scenario.fault.service for c in uncited)


def test_bad_deploy_ships_code_just_before_the_errors():
    for seed in SEEDS:
        scenario = generate(seed, FaultKind.BAD_DEPLOY)
        (change,) = cited_changes(scenario)
        assert change.kind is ChangeKind.CODE and change.service == scenario.fault.service
        assert 0 < scenario.fault.at - change.at <= 90
        before, after = before_and_after(scenario, scenario.fault.service, Metric.ERROR_RATE)
        assert after > 10 * before


def test_config_change_lowers_a_timeout_while_the_target_stays_fast():
    for seed in SEEDS:
        scenario = generate(seed, FaultKind.CONFIG_CHANGE)
        (change,) = cited_changes(scenario)
        assert change.kind is ChangeKind.CONFIG and "timeout_ms" in change.diff
        target = change.diff.split("clients.")[1].split(".")[0]
        before, after = before_and_after(scenario, target, Metric.LATENCY_P95_MS)
        assert after < 1.5 * before


def test_slow_dependency_raises_its_latency_without_a_change():
    for seed in SEEDS:
        scenario = generate(seed, FaultKind.SLOW_DEPENDENCY)
        assert not cited_changes(scenario)
        before, after = before_and_after(scenario, scenario.fault.service, Metric.LATENCY_P95_MS)
        assert after > 4 * before


def test_pool_leak_fills_the_pool_before_errors_start():
    for seed in SEEDS:
        scenario = generate(seed, FaultKind.POOL_LEAK)
        pool = series(scenario, scenario.fault.service, Metric.POOL_IN_USE)
        minute = scenario.fault.at // MINUTE
        assert pool[minute - 1] == POOL_SIZE
        assert pool[minute - 15] < POOL_SIZE


def test_expired_certificate_shows_in_callers_and_traffic_drop():
    for seed in SEEDS:
        scenario = generate(seed, FaultKind.EXPIRED_CERTIFICATE)
        service = scenario.fault.service
        before, after = before_and_after(scenario, service, Metric.REQUESTS_PER_S)
        assert after < 0.05 * before
        tls = [log for log in scenario.logs if "TLS handshake" in log.message]
        assert {log.service for log in tls} == set(SHOP.callers(service))


@pytest.mark.parametrize("kind", list(FaultKind))
def test_symptoms_two_hops_away_are_not_evidence(kind):
    for seed in SEEDS:
        scenario = generate(seed, kind)
        leads = [log for log in scenario.logs if log.message.startswith("upstream ")]
        assert all(log.id not in scenario.evidence for log in leads)


@pytest.mark.parametrize("kind", list(FaultKind))
def test_evidence_includes_a_series_of_the_faulty_service(kind):
    scenario = generate(1, kind)
    own = {series_id(scenario.fault.service, m) for m in Metric}
    assert own & scenario.evidence
    assert any(log.level is not Level.INFO for log in scenario.logs if log.id in scenario.evidence)
