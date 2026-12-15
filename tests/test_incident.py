import pytest

from agentlab.domain.topology import SHOP, Service, Topology
from tests.fixtures import scenario


def test_topology_rejects_calls_to_unknown_services():
    with pytest.raises(ValueError, match="unknown"):
        Topology((Service("a", calls=("b",)),))


def test_topology_finds_callers():
    assert sorted(SHOP.callers("inventory")) == ["cart", "checkout"]
    assert "fx-rates" not in [s.name for s in SHOP.owned()]


def test_scenario_rejects_evidence_that_points_at_nothing():
    with pytest.raises(ValueError, match="log-9"):
        scenario(evidence=("log-9",))
