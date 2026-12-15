import pytest

from agentlab.adapters.sqlite_store import SqliteScenarioRepository
from agentlab.domain.generation import generate
from agentlab.domain.incident import FaultKind


@pytest.fixture
def repository(tmp_path):
    repo = SqliteScenarioRepository(tmp_path / "scenarios.db")
    yield repo
    repo.close()


@pytest.mark.parametrize("kind", list(FaultKind))
def test_round_trip(repository, kind):
    scenario = generate(4, kind)
    repository.save(scenario)
    assert repository.get(scenario.id) == scenario


def test_saving_again_replaces(repository):
    scenario = generate(4, FaultKind.POOL_LEAK)
    repository.save(scenario)
    repository.save(scenario)
    assert repository.ids() == [scenario.id]
    assert repository.get(scenario.id) == scenario


def test_unknown_scenario(repository):
    with pytest.raises(KeyError):
        repository.get("nope")
