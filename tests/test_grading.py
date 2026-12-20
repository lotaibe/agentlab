import pytest

from agentlab.domain.generation import generate
from agentlab.domain.grading import Grade, InvalidVerdict, Verdict, grade, parse_verdict
from agentlab.domain.incident import FaultKind
from agentlab.domain.topology import SHOP
from tests.fixtures import scenario


def test_parse_verdict_drops_repeated_evidence():
    verdict = parse_verdict({"root_cause": "bad_deploy", "service": "cart", "evidence": ["a", "b", "a"]})
    assert verdict == Verdict(FaultKind.BAD_DEPLOY, "cart", ("a", "b"))


@pytest.mark.parametrize(
    "data",
    [
        {"service": "cart"},
        {"root_cause": "gremlins", "service": "cart"},
        {"root_cause": "bad_deploy", "service": ""},
        {"root_cause": "bad_deploy", "service": "cart", "evidence": "log-1"},
    ],
)
def test_parse_verdict_rejects_malformed_input(data):
    with pytest.raises(InvalidVerdict):
        parse_verdict(data)


def test_correct_verdict_with_some_unsupported_evidence():
    verdict = Verdict(FaultKind.BAD_DEPLOY, "cart", ("chg-1", "log-1", "log-2", "cart:error_rate"))
    assert grade(scenario(), verdict) == Grade(correct=True, evidence_support=0.75)


def test_right_kind_on_the_wrong_service_is_wrong():
    assert not grade(scenario(), Verdict(FaultKind.BAD_DEPLOY, "auth", ())).correct


def test_no_verdict_is_wrong_with_no_support():
    assert grade(scenario(), None) == Grade(correct=False, evidence_support=None)


def slow_dependency(external: bool):
    scenarios = (generate(seed, FaultKind.SLOW_DEPENDENCY) for seed in range(200))
    return next(s for s in scenarios if SHOP[s.fault.service].external is external)


def test_a_slow_external_may_be_named_by_its_owned_caller():
    slow = slow_dependency(external=True)
    caller = SHOP.callers(slow.fault.service)[0]
    assert grade(slow, Verdict(FaultKind.SLOW_DEPENDENCY, caller, ())).correct
    assert grade(slow, Verdict(FaultKind.SLOW_DEPENDENCY, slow.fault.service, ())).correct
    assert not grade(slow, Verdict(FaultKind.CONFIG_CHANGE, caller, ())).correct


def test_an_owned_fault_must_be_named_exactly():
    slow = slow_dependency(external=False)
    caller = SHOP.callers(slow.fault.service)[0]
    assert not grade(slow, Verdict(FaultKind.SLOW_DEPENDENCY, caller, ())).correct
