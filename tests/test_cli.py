from agentlab.adapters.sqlite_store import SqliteScenarioRepository
from agentlab.cli import main


def test_generate_writes_the_catalogue(tmp_path, capsys):
    db = tmp_path / "out" / "scenarios.db"
    main(["generate", "--count", "5", "--seed", "1", "--db", str(db)])
    repository = SqliteScenarioRepository(db)
    assert len(repository.ids()) == 5
    repository.close()
    assert "5 scenarios" in capsys.readouterr().out
