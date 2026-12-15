from collections import Counter

from agentlab.application.catalogue import build_catalogue
from agentlab.domain.incident import FaultKind, Scenario


class InMemoryRepository:
    def __init__(self):
        self.scenarios: dict[str, Scenario] = {}

    def save(self, scenario: Scenario) -> None:
        self.scenarios[scenario.id] = scenario

    def get(self, scenario_id: str) -> Scenario:
        return self.scenarios[scenario_id]

    def ids(self) -> list[str]:
        return sorted(self.scenarios)


def test_spreads_scenarios_evenly_over_fault_kinds():
    repository = InMemoryRepository()
    ids = build_catalogue(repository, count=12, seed=7)
    kinds = Counter(repository.get(i).fault.kind for i in ids)
    assert len(ids) == 12 == len(set(ids))
    assert set(kinds) == set(FaultKind)
    assert max(kinds.values()) - min(kinds.values()) <= 1


def test_same_seed_same_catalogue():
    first, second = InMemoryRepository(), InMemoryRepository()
    build_catalogue(first, count=5, seed=7)
    build_catalogue(second, count=5, seed=7)
    assert first.scenarios == second.scenarios
