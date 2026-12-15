from typing import Protocol

from agentlab.domain.incident import Change, Level, LogLine, Metric, MetricPoint, Scenario
from agentlab.domain.runbooks import Runbook


class ScenarioRepository(Protocol):
    def save(self, scenario: Scenario) -> None: ...

    def get(self, scenario_id: str) -> Scenario: ...

    def ids(self) -> list[str]: ...


class IncidentSignals(Protocol):
    """What an investigator can see of a scenario. Never the fault or the evidence."""

    def services(self, scenario_id: str) -> list[str]: ...

    def logs(
        self,
        scenario_id: str,
        start: int,
        end: int,
        service: str | None = None,
        pattern: str | None = None,
        level: Level | None = None,
        limit: int = 50,
    ) -> tuple[list[LogLine], int]: ...

    def metric(
        self, scenario_id: str, service: str, metric: Metric, start: int, end: int
    ) -> list[MetricPoint]: ...

    def changes(self, scenario_id: str, start: int, end: int) -> list[Change]: ...

    def change(self, scenario_id: str, change_id: str) -> Change | None: ...


class RunbookSearch(Protocol):
    def search(self, query: str, limit: int = 3) -> list[Runbook]: ...
