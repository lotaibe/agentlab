import asyncio

from agentlab.application.batch import run_batch, summarize
from agentlab.application.investigation import Investigation, TaskResult
from agentlab.application.toolbox import ToolCall
from agentlab.domain.grading import Grade, Verdict
from agentlab.domain.incident import FaultKind


def result(correct: bool, support: float | None, failed_calls: int = 0) -> TaskResult:
    verdict = Verdict(FaultKind.BAD_DEPLOY, "cart", ()) if support is not None else None
    calls = tuple(ToolCall("search_logs", 0.0, failed=i < failed_calls) for i in range(3))
    return TaskResult("t", "s", Grade(correct, support), Investigation(verdict, 4, 900, 100), calls, 10.0)


def test_summary_counts():
    summary = summarize([result(True, 1.0), result(False, 0.5, failed_calls=1), result(False, None)])
    assert (summary.tasks, summary.correct, summary.verdicts) == (3, 1, 2)
    assert summary.mean_evidence_support == 0.75
    assert (summary.tool_calls, summary.failed_tool_calls) == (9, 1)
    assert summary.tokens_per_task == 1000 and summary.success_rate == 1 / 3


class SlowService:
    def __init__(self):
        self.running = self.peak = 0

    async def run(self, task_id, scenario_id):
        self.running += 1
        self.peak = max(self.peak, self.running)
        await asyncio.sleep(0.01)
        self.running -= 1
        return task_id


async def test_batch_keeps_to_its_concurrency_and_order():
    service = SlowService()
    out = await run_batch(service, ["a", "b", "c", "d", "e"], concurrency=2)
    assert service.peak == 2
    assert out == [f"task-{i:04d}" for i in range(5)]
