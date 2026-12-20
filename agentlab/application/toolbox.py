import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from agentlab.application.ports import IncidentSignals, RunbookSearch
from agentlab.domain.incident import Level, Metric, series_id

MAX_LOG_LINES = 100


class ToolLatency(Protocol):
    def sample(self, tool: str) -> float: ...


class InvalidArgument(ValueError):
    pass


@dataclass(frozen=True)
class ScenarioClock:
    """Scenario time is seconds from the start of the incident window; tools speak wall-clock UTC."""

    duration: int
    epoch: datetime = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)

    def iso(self, at: int) -> str:
        return (self.epoch + timedelta(seconds=at)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def parse(self, text: str | None, default: int) -> int:
        if not text:
            return default
        try:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as e:
            raise InvalidArgument(f"bad time {text!r}, use ISO 8601 like {self.iso(0)}") from e
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        return max(0, min(self.duration, int((moment - self.epoch).total_seconds())))

    def window(self, start: str | None, end: str | None) -> tuple[int, int]:
        lo, hi = self.parse(start, 0), self.parse(end, self.duration)
        if lo >= hi:
            raise InvalidArgument("start must be before end")
        return lo, hi


@dataclass(frozen=True)
class ToolCall:
    name: str
    delay: float
    failed: bool
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class Toolbox:
    scenario_id: str
    clock: ScenarioClock
    signals: IncidentSignals
    runbooks: RunbookSearch
    latency: ToolLatency
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    calls: list[ToolCall] = field(default_factory=list)

    async def search_logs(
        self,
        service: str | None = None,
        start: str | None = None,
        end: str | None = None,
        pattern: str | None = None,
        level: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            lo, hi = self.clock.window(start, end)
            if service:
                self._known_service(service)
            lv = self._enum(Level, level.upper() if level else None, "level")
            lines, total = self.signals.logs(
                self.scenario_id, lo, hi, service, pattern, lv, max(1, min(limit, MAX_LOG_LINES))
            )
            return {
                "total": total,
                "lines": [
                    {
                        "id": x.id,
                        "time": self.clock.iso(x.at),
                        "service": x.service,
                        "level": x.level,
                        "msg": x.message,
                    }
                    for x in lines
                ],
            }

        return await self._call(
            "search_logs",
            run,
            service=service,
            start=start,
            end=end,
            pattern=pattern,
            level=level,
            limit=limit,
        )

    async def query_metrics(
        self, service: str, metric: str, start: str | None = None, end: str | None = None
    ) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            lo, hi = self.clock.window(start, end)
            self._known_service(service)
            m = self._enum(Metric, metric, "metric")
            points = self.signals.metric(self.scenario_id, service, m, lo, hi)
            if not points:
                raise InvalidArgument(f"{service} has no {metric} series")
            return {
                "series": series_id(service, m),
                "points": [[self.clock.iso(p.at), p.value] for p in points],
            }

        return await self._call("query_metrics", run, service=service, metric=metric, start=start, end=end)

    async def list_deploys(self, start: str | None = None, end: str | None = None) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            lo, hi = self.clock.window(start, end)
            changes = self.signals.changes(self.scenario_id, lo, hi)
            return {
                "deploys": [
                    {
                        "id": c.id,
                        "time": self.clock.iso(c.at),
                        "service": c.service,
                        "kind": c.kind,
                        "version": c.version,
                    }
                    for c in changes
                ]
            }

        return await self._call("list_deploys", run, start=start, end=end)

    async def get_diff(self, deploy_id: str) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            change = self.signals.change(self.scenario_id, deploy_id)
            if change is None:
                raise InvalidArgument(f"no deploy {deploy_id!r}")
            return {"id": change.id, "service": change.service, "kind": change.kind, "diff": change.diff}

        return await self._call("get_diff", run, deploy_id=deploy_id)

    async def search_runbooks(self, query: str) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            return {
                "results": [
                    {"id": r.id, "title": r.title, "text": r.body} for r in self.runbooks.search(query)
                ]
            }

        return await self._call("search_runbooks", run, query=query)

    async def _call(self, name: str, run: Callable[[], dict[str, Any]], **args: Any) -> dict[str, Any]:
        args = {k: v for k, v in args.items() if v is not None}
        delay = self.latency.sample(name)
        await self.sleep(delay)
        try:
            result = run()
        except InvalidArgument as e:
            self.calls.append(ToolCall(name, delay, failed=True, args=args))
            return {"error": str(e)}
        self.calls.append(ToolCall(name, delay, failed=False, args=args))
        return result

    def _known_service(self, service: str) -> None:
        known = self.signals.services(self.scenario_id)
        if service not in known:
            raise InvalidArgument(f"unknown service {service!r}, known: {', '.join(known)}")

    @staticmethod
    def _enum(enum: type, value: str | None, label: str):
        if value is None:
            return None
        try:
            return enum(value)
        except ValueError as e:
            raise InvalidArgument(f"unknown {label} {value!r}, use one of: {', '.join(enum)}") from e
