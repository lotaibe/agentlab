from agentlab.domain.incident import (
    Change,
    ChangeKind,
    Fault,
    FaultKind,
    Level,
    LogLine,
    Metric,
    MetricPoint,
    Scenario,
)


def scenario(evidence=("chg-1", "log-1", "cart:error_rate")) -> Scenario:
    return Scenario(
        id="inc-1",
        seed=1,
        duration=3600,
        fault=Fault(FaultKind.BAD_DEPLOY, "cart", 1800),
        logs=(
            LogLine("log-1", "cart", 1810, Level.ERROR, "NullPointerException"),
            LogLine("log-2", "auth", 100, Level.INFO, "ok"),
        ),
        metrics=(MetricPoint("cart", Metric.ERROR_RATE, 1800, 0.2),),
        changes=(Change("chg-1", "cart", 1790, ChangeKind.CODE, "v2", "- guard"),),
        evidence=frozenset(evidence),
    )
