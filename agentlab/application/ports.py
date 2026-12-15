from typing import Protocol

from agentlab.domain.incident import Scenario


class ScenarioRepository(Protocol):
    def save(self, scenario: Scenario) -> None: ...

    def get(self, scenario_id: str) -> Scenario: ...

    def ids(self) -> list[str]: ...
