import asyncio
import statistics
from collections.abc import Sequence
from dataclasses import dataclass

from agentlab.application.investigation import InvestigationService, TaskResult


async def run_batch(
    service: InvestigationService, scenario_ids: Sequence[str], concurrency: int, prefix: str = "task"
) -> list[TaskResult]:
    gate = asyncio.Semaphore(concurrency)

    async def one(i: int, scenario_id: str) -> TaskResult:
        async with gate:
            return await service.run(f"{prefix}-{i:04d}", scenario_id)

    return list(await asyncio.gather(*(one(i, s) for i, s in enumerate(scenario_ids))))


@dataclass(frozen=True)
class BatchSummary:
    tasks: int
    correct: int
    verdicts: int
    mean_evidence_support: float | None
    tool_calls: int
    failed_tool_calls: int
    llm_calls_per_task: float
    tokens_per_task: float
    seconds_p50: float

    @property
    def success_rate(self) -> float:
        return self.correct / self.tasks


def summarize(results: Sequence[TaskResult]) -> BatchSummary:
    if not results:
        raise ValueError("no results")
    supports = [r.grade.evidence_support for r in results if r.grade.evidence_support is not None]
    calls = [c for r in results for c in r.tool_calls]
    return BatchSummary(
        tasks=len(results),
        correct=sum(r.grade.correct for r in results),
        verdicts=sum(r.investigation.verdict is not None for r in results),
        mean_evidence_support=statistics.fmean(supports) if supports else None,
        tool_calls=len(calls),
        failed_tool_calls=sum(c.failed for c in calls),
        llm_calls_per_task=statistics.fmean(r.investigation.llm_calls for r in results),
        tokens_per_task=statistics.fmean(
            r.investigation.prompt_tokens + r.investigation.completion_tokens for r in results
        ),
        seconds_p50=statistics.median(r.seconds for r in results),
    )
