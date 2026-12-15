import random

from agentlab.domain.faults import EFFECTS
from agentlab.domain.incident import ChangeKind, Fault, FaultKind, Level, Metric, Scenario
from agentlab.domain.recorder import MINUTE, IncidentRecorder
from agentlab.domain.topology import SHOP, Topology

_ROUTINE = (
    "handled {n} requests in the last minute",
    "cache refreshed: {n} entries",
    "health check ok",
    "background sweep finished in {n}ms",
)
_UNRELATED_WARNINGS = (
    "GC pause {n}ms",
    "slow query {n}ms on table orders",
    "retry 1/3 to {dep} succeeded",
    "rate limiter dropped {n} requests from one client",
)
_HARMLESS_CHANGES = (
    (ChangeKind.CODE, '+        log.debug("resolved {n} items")'),
    (ChangeKind.CODE, '-    @Deprecated("use v2")\n     fun legacyLookup()'),
    (ChangeKind.CONFIG, "-  cache.ttl_s: 300\n+  cache.ttl_s: 600"),
    (ChangeKind.CONFIG, "-  features.new_banner: false\n+  features.new_banner: true"),
)


def generate(seed: int, kind: FaultKind, topology: Topology = SHOP, duration: int = 3600) -> Scenario:
    rng = random.Random(f"{seed}:{kind}")
    effect = EFFECTS[kind]
    service = rng.choice(effect.candidates(topology))
    at = rng.randint(duration // 2, duration * 3 // 4)
    rec = IncidentRecorder(topology, rng, duration)
    _baseline(rec)
    _unrelated_changes(rec, exclude=service)
    _unrelated_logs(rec)
    effect.inject(rec, service, at)
    return rec.build(f"{kind}-{seed}", seed, Fault(kind, service, at))


def _baseline(rec: IncidentRecorder) -> None:
    rng = rec.rng
    base = {
        Metric.LATENCY_P95_MS: lambda: rng.uniform(30, 180),
        Metric.ERROR_RATE: lambda: rng.uniform(0.001, 0.004),
        Metric.REQUESTS_PER_S: lambda: rng.uniform(20, 200),
        Metric.POOL_IN_USE: lambda: rng.uniform(8, 18),
    }
    for service in rec.topology.services:
        for metric in rec.metrics_of(service):
            level = base[metric]()
            values = [level * rng.uniform(0.9, 1.12) for _ in range(rec.minutes)]
            if metric is Metric.POOL_IN_USE:
                values = [float(round(v)) for v in values]
            rec.set_series(service.name, metric, values)


def _unrelated_changes(rec: IncidentRecorder, exclude: str) -> None:
    others = [s.name for s in rec.topology.owned() if s.name != exclude]
    for _ in range(rec.rng.randint(1, 3)):
        kind, diff = rec.rng.choice(_HARMLESS_CHANGES)
        at = rec.rng.randint(MINUTE, rec.duration - MINUTE)
        rec.change(rec.rng.choice(others), at, kind, diff.format(n=rec.rng.randint(2, 9)))


def _unrelated_logs(rec: IncidentRecorder) -> None:
    rng = rec.rng
    for service in rec.topology.owned():
        at = rng.randint(0, 3 * MINUTE)
        while at < rec.duration:
            rec.log(service.name, at, Level.INFO, rng.choice(_ROUTINE).format(n=rng.randint(10, 9000)))
            at += rng.randint(2 * MINUTE, 6 * MINUTE)
    owned = rec.topology.owned()
    for _ in range(rng.randint(3, 6)):
        service = rng.choice(owned)
        dep = rng.choice(service.calls) if service.calls else "the database"
        message = rng.choice(_UNRELATED_WARNINGS).format(n=rng.randint(150, 900), dep=dep)
        rec.log(service.name, rng.randint(0, rec.duration - 1), Level.WARN, message)
