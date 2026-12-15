import random
from collections.abc import Callable
from dataclasses import dataclass, field

from agentlab.domain.incident import (
    Change,
    ChangeKind,
    Fault,
    Level,
    LogLine,
    Metric,
    MetricPoint,
    Scenario,
    series_id,
)
from agentlab.domain.topology import Service, Topology

MINUTE = 60
POOL_SIZE = 50


@dataclass(order=True)
class _Entry:
    at: int
    seq: int
    service: str = field(compare=False)
    cited: bool = field(compare=False)


@dataclass(order=True)
class _Log(_Entry):
    level: Level = field(default=Level.INFO, compare=False)
    message: str = field(default="", compare=False)


@dataclass(order=True)
class _Change(_Entry):
    kind: ChangeKind = field(default=ChangeKind.CODE, compare=False)
    diff: str = field(default="", compare=False)


class IncidentRecorder:
    """Collects what an incident leaves behind. Ids are assigned in time order when the scenario is built."""

    def __init__(self, topology: Topology, rng: random.Random, duration: int):
        self.topology = topology
        self.rng = rng
        self.duration = duration
        self.minutes = duration // MINUTE
        self._series: dict[tuple[str, Metric], list[float]] = {}
        self._logs: list[_Log] = []
        self._changes: list[_Change] = []
        self._cited_series: set[str] = set()
        self._seq = 0

    def metrics_of(self, service: Service) -> list[Metric]:
        if service.external:
            return [Metric.LATENCY_P95_MS, Metric.ERROR_RATE]
        own = [Metric.LATENCY_P95_MS, Metric.ERROR_RATE, Metric.REQUESTS_PER_S]
        return [*own, Metric.POOL_IN_USE] if service.pooled else own

    def set_series(self, service: str, metric: Metric, values: list[float]) -> None:
        if len(values) != self.minutes:
            raise ValueError(f"{service}:{metric} needs {self.minutes} values")
        self._series[(service, metric)] = values

    def reshape(self, service: str, metric: Metric, start: int, value: Callable[[int, float], float]) -> None:
        """Replaces each value from minute `start` with value(minutes since start, old value)."""
        series = self._series[(service, metric)]
        for minute in range(max(start, 0), self.minutes):
            series[minute] = value(minute - start, series[minute])

    def value(self, service: str, metric: Metric, minute: int) -> float:
        return self._series[(service, metric)][minute]

    def cite(self, service: str, metric: Metric) -> None:
        self._cited_series.add(series_id(service, metric))

    def log(self, service: str, at: int, level: Level, message: str, cited: bool = False) -> None:
        self._logs.append(_Log(at, self._next(), service, cited, level, message))

    def repeat(
        self, service: str, start: int, level: Level, message: Callable[[], str], cited: bool, gap=(20, 90)
    ) -> None:
        at = start + self.rng.randint(0, gap[0])
        while at < self.duration:
            self.log(service, at, level, message(), cited)
            at += self.rng.randint(*gap)

    def change(self, service: str, at: int, kind: ChangeKind, diff: str, cited: bool = False) -> None:
        self._changes.append(_Change(at, self._next(), service, cited, kind, diff))

    def build(self, scenario_id: str, seed: int, fault: Fault) -> Scenario:
        logs = [
            LogLine(f"log-{i:05d}", e.service, e.at, e.level, e.message)
            for i, e in enumerate(sorted(self._logs), 1)
        ]
        changes, versions = [], {}
        for i, e in enumerate(sorted(self._changes), 1):
            versions[e.service] = versions.get(e.service, self.rng.randint(40, 90)) + 1
            changes.append(Change(f"chg-{i:03d}", e.service, e.at, e.kind, f"v{versions[e.service]}", e.diff))
        evidence = (
            {log.id for log, e in zip(logs, sorted(self._logs), strict=True) if e.cited}
            | {c.id for c, e in zip(changes, sorted(self._changes), strict=True) if e.cited}
            | self._cited_series
        )
        metrics = tuple(
            MetricPoint(service, metric, minute * MINUTE, round(value, 4))
            for (service, metric), values in sorted(self._series.items())
            for minute, value in enumerate(values)
        )
        return Scenario(
            scenario_id, seed, self.duration, fault, tuple(logs), metrics, tuple(changes), frozenset(evidence)
        )

    def _next(self) -> int:
        self._seq += 1
        return self._seq
