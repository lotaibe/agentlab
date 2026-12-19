import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from agentlab.application.ports import IncidentSignals, RunbookSearch, ScenarioRepository
from agentlab.application.toolbox import ScenarioClock, Toolbox, ToolCall, ToolLatency
from agentlab.domain.alerting import Alert, first_alert
from agentlab.domain.grading import Grade, Verdict, grade
from agentlab.domain.incident import Metric


@dataclass(frozen=True)
class Investigation:
    verdict: Verdict | None
    llm_calls: int
    prompt_tokens: int
    completion_tokens: int
    failure: str | None = None
    last_reply: str | None = None


class Investigator(Protocol):
    async def investigate(self, task_id: str, brief: str, toolbox: Toolbox) -> Investigation: ...


@dataclass(frozen=True)
class TaskResult:
    task_id: str
    scenario_id: str
    grade: Grade
    investigation: Investigation
    tool_calls: tuple[ToolCall, ...]
    seconds: float


def brief(alert: Alert, clock: ScenarioClock) -> str:
    if alert.metric is Metric.ERROR_RATE:
        now, usual = f"{alert.after:.1%}", f"{alert.before:.1%}"
    else:
        now, usual = f"{alert.after:.0f}", f"{alert.before:.0f}"
    return (
        f"Page at {clock.iso(alert.at)}: {alert.service} {alert.metric} is {now}, usually around {usual}. "
        "Find the root cause."
    )


@dataclass
class InvestigationService:
    repository: ScenarioRepository
    signals: IncidentSignals
    runbooks: RunbookSearch
    latency: ToolLatency
    investigator: Investigator
    timer: Callable[[], float] = time.monotonic

    async def run(self, task_id: str, scenario_id: str) -> TaskResult:
        scenario = self.repository.get(scenario_id)
        clock = ScenarioClock(scenario.duration)
        toolbox = Toolbox(scenario_id, clock, self.signals, self.runbooks, self.latency)
        started = self.timer()
        outcome = await self.investigator.investigate(task_id, brief(first_alert(scenario), clock), toolbox)
        return TaskResult(
            task_id,
            scenario_id,
            grade(scenario, outcome.verdict),
            outcome,
            tuple(toolbox.calls),
            self.timer() - started,
        )
