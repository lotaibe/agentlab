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
    """Search application logs from every service in the shop, like a log search console. Each line
    carries its id, time, service, level, message, pod, host and trace id. Returns the total number of
    matching lines and the latest `limit` of them, oldest first. Narrow by service, level or a pattern
    when a search returns too much."""

    service: str | None = Field(None, description="Only this service's logs")
    start: str | None = Field(None, description="ISO 8601 UTC start time, inclusive")
    end: str | None = Field(None, description="ISO 8601 UTC end time, exclusive")
    pattern: str | None = Field(
        None,
        description="Case-insensitive text the line must contain, matched against level, service and message",
    )
    level: str | None = Field(None, description=f"One of {', '.join(Level)}")
    limit: int = Field(20, description="Most lines to return, up to 100")


class QueryMetrics(BaseModel):
    """Query one time series from the metrics platform: one metric of one service, one point per minute.
    Error rate is a fraction of requests, latency is the 95th percentile in milliseconds, requests_per_s
    is throughput, and pool_in_use is database connections checked out of the service's pool."""

    service: str = Field(description="Service name, including external providers")
    metric: str = Field(description=f"One of {', '.join(Metric)}")
    start: str | None = Field(None, description="ISO 8601 UTC start time, inclusive")
    end: str | None = Field(None, description="ISO 8601 UTC end time, exclusive")


class ListAlerts(BaseModel):
    """List monitors that fired in a time window, earliest first. Each alert names the series that
    crossed its threshold, when it first did, and the value and threshold at that moment. Monitors cover
    error rate, latency and throughput on every service, and connection pool use on pooled services."""

    start: str | None = Field(None, description="ISO 8601 UTC start time, inclusive")
    end: str | None = Field(None, description="ISO 8601 UTC end time, exclusive")


class ListDeploys(BaseModel):
    """List code and config deploys across all services in a time window, from the deploy tracker.
    Each deploy has an id, time, service, kind (code or config) and the version it shipped."""

    start: str | None = Field(None, description="ISO 8601 UTC start time, inclusive")
    end: str | None = Field(None, description="ISO 8601 UTC end time, exclusive")


class GetDiff(BaseModel):
    """Show the diff a deploy shipped, as a unified diff of the changed code or config."""

    deploy_id: str = Field(description="A deploy id from list_deploys or list_pull_requests, like chg-002")


class ListPullRequests(BaseModel):
    """List pull requests in a service's repository. Merged pull requests link to the deploy that shipped
    them; open ones have not been deployed."""

    service: str = Field(description="An owned service")
    state: str = Field("merged", description="merged or open")


class GetService(BaseModel):
    """Look up a service in the service catalogue: owning team, tier, language, repository, what it
    depends on and what calls it, and its database pool size. External providers show the vendor and
    status page instead."""

    service: str


class GetPodStatus(BaseModel):
    """Show a service's pods from the cluster: the image running, how many replicas are ready, and
    restarts per pod."""

    service: str = Field(description="An owned service")


class ListFeatureFlags(BaseModel):
    """List a service's feature flags with their state, rollout percentage and when each last changed."""

    service: str


class GetOncall(BaseModel):
    """Show who is on call for a service's team right now, primary and secondary."""

    service: str


class SearchRunbooks(BaseModel):
    """Search the team wiki for runbooks and past postmortems. Returns the best matches with their
    summary and steps."""

    query: str = Field(description="Free text, for example the error message or symptom")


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
    "list_alerts": (ListAlerts, "list_alerts"),
    "list_pull_requests": (ListPullRequests, "list_pull_requests"),
    "get_service": (GetService, "get_service"),
    "get_pod_status": (GetPodStatus, "get_pod_status"),
    "list_feature_flags": (ListFeatureFlags, "list_feature_flags"),
    "get_oncall": (GetOncall, "get_oncall"),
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
