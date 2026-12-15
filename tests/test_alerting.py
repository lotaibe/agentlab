import pytest

from agentlab.domain.alerting import first_alert
from agentlab.domain.generation import generate
from agentlab.domain.incident import FaultKind
from agentlab.domain.topology import SHOP


@pytest.mark.parametrize("kind", list(FaultKind))
def test_alert_pages_on_a_symptom_not_the_cause(kind):
    for seed in range(10):
        scenario = generate(seed, kind)
        alert = first_alert(scenario)
        assert alert.service != scenario.fault.service
        assert alert.service in SHOP.names
        assert alert.after > 2 * alert.before
        assert scenario.fault.at < alert.at <= scenario.fault.at + 4 * 60
