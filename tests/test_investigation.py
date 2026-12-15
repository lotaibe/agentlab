from agentlab.application.investigation import brief
from agentlab.application.toolbox import ScenarioClock
from agentlab.domain.alerting import Alert
from agentlab.domain.incident import Metric


def test_brief_reads_like_a_page():
    alert = Alert("checkout", Metric.ERROR_RATE, 2160, 0.0029, 0.0512)
    assert brief(alert, ScenarioClock(3600)) == (
        "Page at 2026-03-02T09:36:00Z: checkout error_rate is 5.1%, usually around 0.3%. Find the root cause."
    )


def test_latency_brief_has_no_percent():
    alert = Alert("cart", Metric.LATENCY_P95_MS, 60, 80.4, 912.7)
    assert "latency_p95_ms is 913, usually around 80" in brief(alert, ScenarioClock(3600))
