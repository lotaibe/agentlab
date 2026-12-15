from typing import Protocol

from agentlab.domain.incident import ChangeKind, FaultKind, Level, Metric
from agentlab.domain.recorder import MINUTE, POOL_SIZE, IncidentRecorder
from agentlab.domain.topology import Topology


class FaultEffect(Protocol):
    kind: FaultKind

    def candidates(self, topology: Topology) -> list[str]: ...

    def inject(self, rec: IncidentRecorder, service: str, at: int) -> None: ...


def _class_name(service: str) -> str:
    return "".join(part.title() for part in service.split("-"))


def _raise_errors(rec: IncidentRecorder, service: str, minute: int, rate: float) -> None:
    rec.reshape(service, Metric.ERROR_RATE, minute, lambda _, v: v + rate * rec.rng.uniform(0.8, 1.2))


def _degrade_callers(rec: IncidentRecorder, service: str, at: int, status: str, error_rate: float) -> None:
    """Direct callers name the failing service. Their own callers only see the caller fail, a false lead."""
    start = at // MINUTE
    for caller in rec.topology.callers(service):
        rate = error_rate * rec.rng.uniform(0.6, 1.0)
        _raise_errors(rec, caller, start, rate)
        rec.reshape(caller, Metric.LATENCY_P95_MS, start, lambda _, v: v * rec.rng.uniform(1.3, 1.8))
        rec.repeat(caller, at, Level.ERROR, lambda: f"call to {service} failed: {status}", cited=True)
        for upstream in rec.topology.callers(caller):
            rec.reshape(upstream, Metric.ERROR_RATE, start, lambda _, v, r=rate: v + r * 0.3)
            rec.repeat(
                upstream, at + 30, Level.WARN, lambda c=caller: f"upstream {c} returned 503", False, (60, 180)
            )


class BadDeploy:
    kind = FaultKind.BAD_DEPLOY

    _bugs = (
        (
            "-        if (lines.isEmpty()) return Totals.ZERO\n+        val first = lines.first()",
            "NoSuchElementException: List is empty at {cls}Totals.sum({cls}Totals.kt:{line})",
        ),
        (
            "-    val region = request.region ?: defaults.region\n+    val region = request.region!!",
            "NullPointerException at {cls}Handler.resolveRegion({cls}Handler.kt:{line})",
        ),
        (
            "-    return cache.get(key) ?: load(key)\n+    return cache.getValue(key)",
            "NoSuchElementException: Key missing in the map at {cls}Cache.get({cls}Cache.kt:{line})",
        ),
    )

    def candidates(self, topology: Topology) -> list[str]:
        return [s.name for s in topology.owned() if topology.callers(s.name)]

    def inject(self, rec: IncidentRecorder, service: str, at: int) -> None:
        diff, error = rec.rng.choice(self._bugs)
        rec.change(service, at - rec.rng.randint(20, 90), ChangeKind.CODE, diff, cited=True)
        message = error.format(cls=_class_name(service), line=rec.rng.randint(30, 220))
        rate = rec.rng.uniform(0.08, 0.25)
        _raise_errors(rec, service, at // MINUTE, rate)
        rec.repeat(service, at, Level.ERROR, lambda: message, cited=True)
        rec.cite(service, Metric.ERROR_RATE)
        _degrade_callers(rec, service, at + 5, "HTTP 500", rate * 0.5)


class ConfigChange:
    kind = FaultKind.CONFIG_CHANGE

    def candidates(self, topology: Topology) -> list[str]:
        return [s.name for s in topology.owned() if s.calls and topology.callers(s.name)]

    def inject(self, rec: IncidentRecorder, service: str, at: int) -> None:
        target = rec.rng.choice(rec.topology[service].calls)
        before, after = rec.rng.choice([2000, 3000, 5000]), rec.rng.choice([150, 200, 250])
        diff = f"-  clients.{target}.timeout_ms: {before}\n+  clients.{target}.timeout_ms: {after}"
        rec.change(service, at, ChangeKind.CONFIG, diff, cited=True)
        rate = rec.rng.uniform(0.1, 0.3)
        _raise_errors(rec, service, at // MINUTE, rate)
        rec.repeat(service, at, Level.ERROR, lambda: f"timeout after {after}ms calling {target}", cited=True)
        rec.cite(service, Metric.ERROR_RATE)
        _degrade_callers(rec, service, at + 5, "HTTP 504", rate * 0.5)


class SlowDependency:
    kind = FaultKind.SLOW_DEPENDENCY

    def candidates(self, topology: Topology) -> list[str]:
        return [s.name for s in topology.depended_on()]

    def inject(self, rec: IncidentRecorder, service: str, at: int) -> None:
        factor = rec.rng.uniform(6, 15)
        ramp = rec.rng.randint(2, 5)
        rec.reshape(
            service,
            Metric.LATENCY_P95_MS,
            at // MINUTE,
            lambda m, v: v * (1 + (factor - 1) * min(1.0, (m + 1) / ramp)) * rec.rng.uniform(0.9, 1.1),
        )
        rec.cite(service, Metric.LATENCY_P95_MS)
        for caller in rec.topology.callers(service):
            rec.reshape(caller, Metric.LATENCY_P95_MS, at // MINUTE, lambda _, v: v * rec.rng.uniform(3, 6))
            rec.reshape(caller, Metric.ERROR_RATE, at // MINUTE, lambda _, v: v + rec.rng.uniform(0.01, 0.03))
            rec.repeat(
                caller,
                at,
                Level.WARN,
                lambda: f"slow response from {service}: {rec.rng.randint(1800, 4800)}ms",
                cited=True,
            )


class PoolLeak:
    kind = FaultKind.POOL_LEAK

    def candidates(self, topology: Topology) -> list[str]:
        return [s.name for s in topology.owned() if s.pooled and topology.callers(s.name)]

    def inject(self, rec: IncidentRecorder, service: str, at: int) -> None:
        exhausted = at // MINUTE
        leak = rec.rng.randint(15, 30)
        start = exhausted - leak
        rec.reshape(
            service,
            Metric.POOL_IN_USE,
            start,
            lambda m, v: min(POOL_SIZE, round(v + (POOL_SIZE - v) * (m + 1) / leak)),
        )
        for minute in range(exhausted - leak // 3, exhausted):
            in_use = round(rec.value(service, Metric.POOL_IN_USE, minute))
            rec.log(
                service, minute * MINUTE + 15, Level.WARN, f"db pool usage high: {in_use}/{POOL_SIZE}", True
            )
        rate = rec.rng.uniform(0.05, 0.2)
        _raise_errors(rec, service, exhausted, rate)
        rec.reshape(service, Metric.LATENCY_P95_MS, exhausted, lambda _, v: v * rec.rng.uniform(4, 8))
        rec.repeat(
            service,
            at,
            Level.ERROR,
            lambda: f"connection pool exhausted ({POOL_SIZE}/{POOL_SIZE} in use), waited 5000ms",
            cited=True,
        )
        rec.cite(service, Metric.POOL_IN_USE)
        _degrade_callers(rec, service, at + 5, "HTTP 503", rate * 0.5)


class ExpiredCertificate:
    kind = FaultKind.EXPIRED_CERTIFICATE

    def candidates(self, topology: Topology) -> list[str]:
        return [s.name for s in topology.owned() if topology.callers(s.name)]

    def inject(self, rec: IncidentRecorder, service: str, at: int) -> None:
        rec.reshape(service, Metric.REQUESTS_PER_S, at // MINUTE, lambda _, v: v * rec.rng.uniform(0.0, 0.03))
        rec.cite(service, Metric.REQUESTS_PER_S)
        message = f"TLS handshake with {service} failed: certificate has expired"
        for caller in rec.topology.callers(service):
            rec.reshape(caller, Metric.ERROR_RATE, at // MINUTE, lambda _, v: v + rec.rng.uniform(0.1, 0.3))
            rec.repeat(caller, at, Level.ERROR, lambda: message, cited=True)


EFFECTS: dict[FaultKind, FaultEffect] = {
    e.kind: e for e in (BadDeploy(), ConfigChange(), SlowDependency(), PoolLeak(), ExpiredCertificate())
}
