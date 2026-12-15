from dataclasses import dataclass

from agentlab.domain.incident import Metric, Scenario
from agentlab.domain.recorder import MINUTE

_WATCHED = (Metric.ERROR_RATE, Metric.LATENCY_P95_MS)
_SETTLE_MINUTES = 3


@dataclass(frozen=True)
class Alert:
    service: str
    metric: Metric
    at: int
    before: float
    after: float


def first_alert(scenario: Scenario) -> Alert:
    """The page an on-call engineer would get: the worst symptom outside the faulty service when there is one,
    because the cause rarely pages first."""
    start = scenario.fault.at // MINUTE
    values: dict[tuple[str, Metric], list[float]] = {}
    for p in scenario.metrics:
        if p.metric in _WATCHED:
            values.setdefault((p.service, p.metric), []).append(p.value)

    def jump(key: tuple[str, Metric]) -> tuple[float, float, float]:
        series = values[key]
        before = sum(series[:start]) / start
        after = sum(series[start : start + _SETTLE_MINUTES + 1]) / (_SETTLE_MINUTES + 1)
        return after / before, before, after

    symptoms = [k for k in values if k[0] != scenario.fault.service] or list(values)
    service, metric = max(symptoms, key=lambda k: jump(k)[0])
    _, before, after = jump((service, metric))
    at = (start + _SETTLE_MINUTES) * MINUTE
    return Alert(service, metric, at, round(before, 4), round(after, 4))
