from itertools import cycle

from agentlab.application.ports import ScenarioRepository
from agentlab.domain.generation import generate
from agentlab.domain.incident import FaultKind


def build_catalogue(repository: ScenarioRepository, count: int, seed: int) -> list[str]:
    """Spreads `count` scenarios evenly over the fault kinds."""
    ids = []
    for i, kind in zip(range(count), cycle(FaultKind), strict=False):
        scenario = generate(seed * 1000 + i, kind)
        repository.save(scenario)
        ids.append(scenario.id)
    return ids
