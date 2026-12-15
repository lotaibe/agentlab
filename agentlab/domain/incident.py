from dataclasses import dataclass
from enum import StrEnum


class FaultKind(StrEnum):
    BAD_DEPLOY = "bad_deploy"
    CONFIG_CHANGE = "config_change"
    SLOW_DEPENDENCY = "slow_dependency"
    POOL_LEAK = "pool_leak"
    EXPIRED_CERTIFICATE = "expired_certificate"


class Level(StrEnum):
    INFO = "INFO"
    WARN = "WARN"
    ERROR = "ERROR"


class Metric(StrEnum):
    LATENCY_P95_MS = "latency_p95_ms"
    ERROR_RATE = "error_rate"
    REQUESTS_PER_S = "requests_per_s"
    POOL_IN_USE = "pool_in_use"


class ChangeKind(StrEnum):
    CODE = "code"
    CONFIG = "config"


@dataclass(frozen=True)
class LogLine:
    id: str
    service: str
    at: int
    level: Level
    message: str


@dataclass(frozen=True)
class MetricPoint:
    service: str
    metric: Metric
    at: int
    value: float


def series_id(service: str, metric: Metric) -> str:
    return f"{service}:{metric}"


@dataclass(frozen=True)
class Change:
    id: str
    service: str
    at: int
    kind: ChangeKind
    version: str
    diff: str


@dataclass(frozen=True)
class Fault:
    kind: FaultKind
    service: str
    at: int


@dataclass(frozen=True)
class Scenario:
    id: str
    seed: int
    duration: int
    fault: Fault
    logs: tuple[LogLine, ...]
    metrics: tuple[MetricPoint, ...]
    changes: tuple[Change, ...]
    evidence: frozenset[str]

    def __post_init__(self) -> None:
        known = (
            {log.id for log in self.logs}
            | {change.id for change in self.changes}
            | {series_id(p.service, p.metric) for p in self.metrics}
        )
        missing = self.evidence - known
        if missing:
            raise ValueError(f"evidence points at nothing: {sorted(missing)}")
