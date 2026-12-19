import itertools
import json

import pytest
from langchain_core.messages import AIMessage

from agentlab.adapters.langgraph_agent import LangGraphInvestigator, system_prompt
from agentlab.adapters.latency import FixedLatency
from agentlab.adapters.runbook_index import SqliteRunbookIndex
from agentlab.adapters.sqlite_signals import SqliteIncidentSignals
from agentlab.adapters.sqlite_store import SqliteScenarioRepository
from agentlab.application.investigation import InvestigationService
from agentlab.domain.generation import generate
from agentlab.domain.incident import FaultKind
from agentlab.domain.runbooks import RUNBOOKS
from agentlab.domain.topology import SHOP

ids = itertools.count()


def call(name, **args) -> AIMessage:
    return AIMessage(
        "",
        tool_calls=[{"name": name, "args": args, "id": f"c{next(ids)}"}],
        usage_metadata={"input_tokens": 100, "output_tokens": 10, "total_tokens": 110},
    )


class ScriptedModel:
    """Replays fixed replies and records what it was shown."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []

    def bind_tools(self, tools, tool_choice=None, parallel_tool_calls=None):
        self.parallel_tool_calls = parallel_tool_calls
        self.tools = tools
        self.tool_choice = tool_choice
        return self

    async def ainvoke(self, messages):
        self.seen.append(list(messages))
        return self.replies.pop(0) if self.replies else AIMessage("I give up.")


@pytest.fixture
def service(tmp_path):
    scenario = generate(2, FaultKind.BAD_DEPLOY)
    path = tmp_path / "scenarios.db"
    repository = SqliteScenarioRepository(path)
    repository.save(scenario)
    signals = SqliteIncidentSignals(path)

    def build(model, max_llm_calls=20):
        investigator = LangGraphInvestigator(model, max_llm_calls)
        return InvestigationService(
            repository, signals, SqliteRunbookIndex(RUNBOOKS), FixedLatency(0), investigator
        )

    yield scenario, build
    signals.close()
    repository.close()


def culprit(scenario):
    return next(c for c in scenario.changes if c.id in scenario.evidence)


async def test_solves_with_deploys_then_diff(service):
    scenario, build = service
    change = culprit(scenario)
    model = ScriptedModel(
        [
            call("list_deploys"),
            call("get_diff", deploy_id=change.id),
            call("submit_verdict", root_cause="bad_deploy", service=change.service, evidence=[change.id]),
        ]
    )
    result = await build(model).run("t1", scenario.id)
    assert result.grade.correct and result.grade.evidence_support == 1.0
    assert result.investigation.llm_calls == 3 and result.investigation.prompt_tokens == 300
    assert [c.name for c in result.tool_calls] == ["list_deploys", "get_diff"]
    assert json.loads(model.seen[2][-1].content)["diff"] == change.diff


async def test_brief_names_the_paging_service_and_system_prompt_comes_first(service):
    scenario, build = service
    model = ScriptedModel([])
    await build(model).run("t1", scenario.id)
    system, page = model.seen[0]
    assert system.content == system_prompt(SHOP)
    assert page.content.startswith("Page at 2026-03-02T")


async def test_invalid_verdict_is_returned_as_an_error_and_can_be_fixed(service):
    scenario, build = service
    change = culprit(scenario)
    model = ScriptedModel(
        [
            call("submit_verdict", root_cause="gremlins", service="cart", evidence=[]),
            call("submit_verdict", root_cause="bad_deploy", service=change.service, evidence=[]),
        ]
    )
    result = await build(model).run("t1", scenario.id)
    assert "root_cause must be one of" in model.seen[1][-1].content
    assert result.grade.correct and result.investigation.llm_calls == 2


async def test_bad_arguments_and_unknown_tools_do_not_crash(service):
    scenario, build = service
    model = ScriptedModel([call("get_diff"), call("restart_everything")])
    result = await build(model).run("t1", scenario.id)
    assert "bad arguments" in model.seen[1][-1].content
    assert "unknown tool" in model.seen[2][-1].content
    assert result.investigation.failure == "no_verdict" and not result.grade.correct


async def test_stops_at_the_call_limit(service):
    scenario, build = service
    model = ScriptedModel([call("list_deploys") for _ in range(10)])
    result = await build(model, max_llm_calls=4).run("t1", scenario.id)
    assert result.investigation.llm_calls == 4
    assert result.investigation.failure == "call_limit"


async def test_a_prose_reply_ends_the_task_and_is_kept(service):
    scenario, build = service
    model = ScriptedModel([])
    result = await build(model).run("t1", scenario.id)
    assert model.tool_choice == "required"
    assert result.investigation.failure == "no_verdict"
    assert result.investigation.last_reply == "I give up."


async def test_runs_only_the_first_of_several_calls_in_one_reply(service):
    scenario, build = service
    both = AIMessage(
        "",
        tool_calls=[
            {"name": "list_deploys", "args": {}, "id": "p1"},
            {"name": "get_diff", "args": {"deploy_id": "<from list_deploys>"}, "id": "p2"},
        ],
    )
    model = ScriptedModel([both])
    result = await build(model).run("t1", scenario.id)
    assert model.parallel_tool_calls is False
    assert [c.name for c in result.tool_calls] == ["list_deploys"]
    deploys, skipped = model.seen[1][-2:]
    assert json.loads(deploys.content)["deploys"]
    assert json.loads(skipped.content)["error"].startswith("Not run")
