import json

import httpx

from agentlab.adapters.chat_model import openai_compatible
from agentlab.adapters.langgraph_agent import LangGraphInvestigator
from agentlab.adapters.latency import FixedLatency
from agentlab.adapters.runbook_index import SqliteRunbookIndex
from agentlab.adapters.sqlite_signals import SqliteIncidentSignals
from agentlab.adapters.sqlite_store import SqliteScenarioRepository
from agentlab.application.investigation import InvestigationService
from agentlab.domain.generation import generate
from agentlab.domain.incident import FaultKind
from agentlab.domain.runbooks import RUNBOOKS


def completion(name: str, args: dict, n: int) -> dict:
    return {
        "id": f"cmpl-{n}",
        "object": "chat.completion",
        "created": 0,
        "model": "test",
        "choices": [
            {
                "index": 0,
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": f"call-{n}",
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)},
                        }
                    ],
                },
            }
        ],
        "usage": {"prompt_tokens": 1200, "completion_tokens": 40, "total_tokens": 1240},
    }


async def test_agent_speaks_the_openai_tool_protocol(tmp_path):
    scenario = generate(3, FaultKind.CONFIG_CHANGE)
    change = next(c for c in scenario.changes if c.id in scenario.evidence)
    path = tmp_path / "scenarios.db"
    repository = SqliteScenarioRepository(path)
    repository.save(scenario)
    signals = SqliteIncidentSignals(path)
    script = [
        ("list_deploys", {}),
        (
            "submit_verdict",
            {"root_cause": "config_change", "service": change.service, "evidence": [change.id]},
        ),
    ]
    requests = []

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)
        name, args = script[len(requests) - 1]
        return httpx.Response(200, json=completion(name, args, len(requests)))

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    model = openai_compatible("http://vllm.test/v1", "test", http_client=client)
    service = InvestigationService(
        repository, signals, SqliteRunbookIndex(RUNBOOKS), FixedLatency(0), LangGraphInvestigator(model)
    )
    result = await service.run("t1", scenario.id)
    signals.close()
    repository.close()

    assert result.grade.correct
    assert result.investigation.prompt_tokens == 2400
    first, second = requests
    assert first["temperature"] == 0
    assert first["tool_choice"] == "required"
    assert first["parallel_tool_calls"] is False
    assert {t["function"]["name"] for t in first["tools"]} == {
        "search_logs",
        "query_metrics",
        "list_deploys",
        "get_diff",
        "search_runbooks",
        "submit_verdict",
    }
    assert [m["role"] for m in second["messages"]] == ["system", "user", "assistant", "tool"]
    assert json.loads(second["messages"][-1]["content"])["deploys"]
