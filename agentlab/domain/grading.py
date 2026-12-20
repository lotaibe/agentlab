from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from agentlab.domain.incident import FaultKind, Scenario
from agentlab.domain.topology import SHOP, Topology


class InvalidVerdict(ValueError):
    pass


@dataclass(frozen=True)
class Verdict:
    kind: FaultKind
    service: str
    evidence: tuple[str, ...]


@dataclass(frozen=True)
class Grade:
    correct: bool
    evidence_support: float | None


def parse_verdict(data: Mapping[str, Any]) -> Verdict:
    try:
        kind = FaultKind(data["root_cause"])
    except (KeyError, ValueError) as e:
        raise InvalidVerdict(f"root_cause must be one of {[k.value for k in FaultKind]}") from e
    service = data.get("service")
    if not isinstance(service, str) or not service:
        raise InvalidVerdict("service must be a non-empty string")
    evidence = data.get("evidence", [])
    if not isinstance(evidence, list) or not all(isinstance(e, str) for e in evidence):
        raise InvalidVerdict("evidence must be a list of ids")
    return Verdict(kind, service, tuple(dict.fromkeys(evidence)))


def accountable(scenario: Scenario, topology: Topology = SHOP) -> set[str]:
    """Services a verdict may name. A slow external provider can be named by the owned service that
    calls it, since that is where an on-call engineer would act."""
    fault = scenario.fault
    if fault.kind is FaultKind.SLOW_DEPENDENCY and topology[fault.service].external:
        return {fault.service, *topology.callers(fault.service)}
    return {fault.service}


def grade(scenario: Scenario, verdict: Verdict | None, topology: Topology = SHOP) -> Grade:
    if verdict is None:
        return Grade(correct=False, evidence_support=None)
    correct = verdict.kind == scenario.fault.kind and verdict.service in accountable(scenario, topology)
    if not verdict.evidence:
        return Grade(correct, evidence_support=None)
    supported = sum(1 for e in verdict.evidence if e in scenario.evidence)
    return Grade(correct, evidence_support=supported / len(verdict.evidence))
