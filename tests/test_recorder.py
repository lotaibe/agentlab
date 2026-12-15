import random

from agentlab.domain.incident import ChangeKind, Fault, FaultKind, Level, Metric
from agentlab.domain.recorder import IncidentRecorder
from agentlab.domain.topology import Service, Topology

TOPOLOGY = Topology((Service("api", calls=("db",)), Service("db", pooled=True)))


def recorder() -> IncidentRecorder:
    rec = IncidentRecorder(TOPOLOGY, random.Random(1), duration=300)
    for service in TOPOLOGY.services:
        for metric in rec.metrics_of(service):
            rec.set_series(service.name, metric, [1.0] * rec.minutes)
    return rec


def test_ids_follow_time_not_insertion_order():
    rec = recorder()
    rec.log("api", 200, Level.INFO, "late", cited=True)
    rec.log("api", 10, Level.INFO, "early")
    scenario = rec.build("s", 1, Fault(FaultKind.BAD_DEPLOY, "api", 100))
    assert [(log.id, log.message) for log in scenario.logs] == [("log-00001", "early"), ("log-00002", "late")]
    assert scenario.evidence == {"log-00002"}


def test_versions_rise_per_service():
    rec = recorder()
    rec.change("api", 50, ChangeKind.CODE, "a")
    rec.change("api", 90, ChangeKind.CONFIG, "b")
    first, second = rec.build("s", 1, Fault(FaultKind.BAD_DEPLOY, "api", 100)).changes
    assert int(second.version[1:]) == int(first.version[1:]) + 1


def test_reshape_starts_at_the_given_minute():
    rec = recorder()
    rec.reshape("db", Metric.POOL_IN_USE, 3, lambda m, v: v + m + 10)
    assert [rec.value("db", Metric.POOL_IN_USE, m) for m in range(5)] == [1, 1, 1, 11, 12]


def test_external_services_have_no_pool_or_traffic_series():
    rec = recorder()
    assert rec.metrics_of(Service("x", external=True)) == [Metric.LATENCY_P95_MS, Metric.ERROR_RATE]
