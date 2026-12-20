import json
from typing import Annotated, Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field, ValidationError

from agentlab.application.investigation import Investigation
from agentlab.application.toolbox import Toolbox
from agentlab.domain.grading import InvalidVerdict, Verdict, parse_verdict
from agentlab.domain.incident import FaultKind, Level, Metric
from agentlab.domain.topology import SHOP, Topology


class SearchLogs(BaseModel):
    """Search log lines. Returns the total match count and the latest `limit` matches, oldest first."""

    service: str | None = Field(None, description="Only this service's logs")
    start: str | None = Field(None, description="ISO 8601 UTC start time")
    end: str | None = Field(None, description="ISO 8601 UTC end time")
    pattern: str | None = Field(
        None,
        description="Case-insensitive text the line must contain, matched against level, service and message",
    )
    level: str | None = Field(None, description=f"One of {', '.join(Level)}")
    limit: int = Field(20, description="Most lines to return, up to 100")


class QueryMetrics(BaseModel):
    """One metric of one service, one point per minute."""

    service: str
    metric: str = Field(description=f"One of {', '.join(Metric)}")
    start: str | None = Field(None, description="ISO 8601 UTC start time")
    end: str | None = Field(None, description="ISO 8601 UTC end time")


class ListDeploys(BaseModel):
    """Code and config deploys in a time window."""

    start: str | None = Field(None, description="ISO 8601 UTC start time")
    end: str | None = Field(None, description="ISO 8601 UTC end time")


class GetDiff(BaseModel):
    """The diff a deploy shipped."""

    deploy_id: str


class SearchRunbooks(BaseModel):
    """Search runbooks and past postmortems."""

    query: str


class SubmitVerdict(BaseModel):
    """Report the root cause. Ends the investigation."""

    root_cause: str = Field(description=f"One of {', '.join(FaultKind)}")
    service: str = Field(description="The service where the fault is, often not the one that paged")
    evidence: list[str] = Field(
        description="Ids you relied on: log ids, deploy ids, series like cart:error_rate"
    )


_TOOLS: dict[str, tuple[type[BaseModel], str | None]] = {
    "search_logs": (SearchLogs, "search_logs"),
    "query_metrics": (QueryMetrics, "query_metrics"),
    "list_deploys": (ListDeploys, "list_deploys"),
    "get_diff": (GetDiff, "get_diff"),
    "search_runbooks": (SearchRunbooks, "search_runbooks"),
    "submit_verdict": (SubmitVerdict, None),
}


def _spec(name: str, schema: type[BaseModel]) -> dict[str, Any]:
    spec = convert_to_openai_tool(schema)
    spec["function"]["name"] = name
    return spec


_TOOL_SPECS = [_spec(name, schema) for name, (schema, _) in _TOOLS.items()]


MAX_REPLY_CHARS = 2000
ONE_CALL_PER_TURN = "Not run: one tool call per turn. Call it again after reading the first result."


def system_prompt(topology: Topology) -> str:
    services = "\n".join(
        f"- {s.name}{' (external provider)' if s.external else ''}"
        + (f": calls {', '.join(s.calls)}" if s.calls else "")
        for s in topology.services
    )
    return (
        "You are the on-call engineer for an online shop. You have been paged. Investigate with the tools, "
        "then call submit_verdict once with the root cause, the service where it is, and the ids of the "
        "evidence you relied on. Exactly one fault was injected. Symptoms spread to callers, so the service "
        "that paged is often not the cause.\n\n"
        f"Services:\n{services}\n\n"
        f"Root cause kinds: {', '.join(FaultKind)}.\n\n"
        "On-call procedure:\n"
        "1. Search ERROR logs, then WARN logs, across all services for the 15 minutes before the page.\n"
        "2. List deploys from the hour before the page. Read the diff of each deploy on a service "
        "that is logging errors. A code bug that matches the errors is bad_deploy; a changed setting "
        "such as a lower timeout is config_change. Either way the cause is the service that deployed.\n"
        "3. If no diff explains the errors, follow errors that name another service to the deepest "
        "one and query its metrics: latency rising on its own is slow_dependency, pool_in_use at its "
        "limit is pool_leak, requests_per_s near zero while callers log TLS errors is "
        "expired_certificate.\n"
        "4. Call submit_verdict with that service, not the one that paged, citing the log, deploy "
        "and series ids you read. Never cite an id you have not seen in a tool result."
    )


class _State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    verdict: Verdict | None
    llm_calls: int
    prompt_tokens: int
    completion_tokens: int


def _reply(call: dict[str, Any], content: Any) -> ToolMessage:
    return ToolMessage(json.dumps(content, default=str), tool_call_id=call["id"], name=call["name"])


class LangGraphInvestigator:
    def __init__(
        self,
        model: BaseChatModel,
        max_llm_calls: int = 20,
        topology: Topology = SHOP,
        tool_choice: str = "required",
    ):
        self._model = model
        self._tool_choice = tool_choice
        self._max_llm_calls = max_llm_calls
        self._system = system_prompt(topology)

    async def investigate(self, task_id: str, brief: str, toolbox: Toolbox) -> Investigation:
        graph = self._graph(toolbox)
        state = await graph.ainvoke(
            {
                "messages": [SystemMessage(self._system), HumanMessage(brief)],
                "verdict": None,
                "llm_calls": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
            },
            {"configurable": {"thread_id": task_id}, "recursion_limit": 4 * self._max_llm_calls + 4},
        )
        failure, last_reply = None, None
        if state["verdict"] is None:
            failure = "call_limit" if state["llm_calls"] >= self._max_llm_calls else "no_verdict"
            last_reply = str(state["messages"][-1].content)[:MAX_REPLY_CHARS]
        return Investigation(
            state["verdict"],
            state["llm_calls"],
            state["prompt_tokens"],
            state["completion_tokens"],
            failure,
            last_reply,
        )

    def _graph(self, toolbox: Toolbox):
        model = self._model.bind_tools(_TOOL_SPECS, tool_choice=self._tool_choice, parallel_tool_calls=False)

        async def think(state: _State) -> dict[str, Any]:
            reply: AIMessage = await model.ainvoke(state["messages"])
            usage = reply.usage_metadata or {}
            return {
                "messages": [reply],
                "llm_calls": state["llm_calls"] + 1,
                "prompt_tokens": state["prompt_tokens"] + usage.get("input_tokens", 0),
                "completion_tokens": state["completion_tokens"] + usage.get("output_tokens", 0),
            }

        async def act(state: _State) -> dict[str, Any]:
            first, *rest = state["messages"][-1].tool_calls
            content, verdict = await self._run_tool(toolbox, first["name"], first["args"])
            replies = [_reply(first, content)]
            replies += [_reply(call, {"error": ONE_CALL_PER_TURN}) for call in rest]
            return {"messages": replies, "verdict": verdict}

        def after_think(state: _State) -> str:
            if not state["messages"][-1].tool_calls or state["llm_calls"] >= self._max_llm_calls:
                return END
            return "act"

        def after_act(state: _State) -> str:
            return END if state["verdict"] else "think"

        graph = StateGraph(_State)
        graph.add_node("think", think)
        graph.add_node("act", act)
        graph.add_edge(START, "think")
        graph.add_conditional_edges("think", after_think, ["act", END])
        graph.add_conditional_edges("act", after_act, ["think", END])
        return graph.compile(checkpointer=InMemorySaver())

    @staticmethod
    async def _run_tool(toolbox: Toolbox, name: str, args: dict[str, Any]) -> tuple[Any, Verdict | None]:
        if name not in _TOOLS:
            return {"error": f"unknown tool {name!r}"}, None
        schema, method = _TOOLS[name]
        try:
            parsed = schema.model_validate(args)
        except ValidationError as e:
            return {"error": f"bad arguments: {e.errors(include_url=False, include_context=False)}"}, None
        if method is None:
            try:
                return {"ok": True}, parse_verdict(parsed.model_dump())
            except InvalidVerdict as e:
                return {"error": str(e)}, None
        return await getattr(toolbox, method)(**parsed.model_dump()), None
