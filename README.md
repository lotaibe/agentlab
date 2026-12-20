# AgentLab

My earlier research project, [InferenceLab](https://github.com/lotaibe/inferencelab), scheduled
each LLM request on its own.

In practice, an agent task is a chain of LLM calls with tool calls in between. Each call resends a
context that grows with every step, and the end user only cares when the whole task finishes. This
project extends the earlier research to find out whether a server handles agent traffic better when
it schedules per task rather than per request, measured in correct tasks finished per minute.

## Hypotheses

1. Keeping a task's KV cache through a short tool call beats evicting and recomputing it, up to a
   tool latency past which the held memory costs other tasks more than it saves.
2. Serving the tasks closest to done first lowers task completion time against per-request
   shortest first, at some cost to tasks that just started.
3. Shared prompt prefixes save most of the prefill on agent turns at low load, and the saving
   falls away once KV memory is contended.
4. Sending short tool-selection calls to a smaller model cuts cost per correct task without
   lowering the success rate.

Any of these can turn out wrong.

## How

The workload is an incident investigation. A seeded generator builds a small invented system of
services, injects one fault, and writes the logs, metrics and deploys it would produce. An agent
investigates with twelve local tools, the kind a real on-call agent reaches through tool servers
(logs, metrics, alerts, deploys, diffs, pull requests, pods and more), whose latency is set per run, and returns a root cause and the
evidence it used. The verdict is graded against the injected fault, so every run has a known right
answer.

The agent exists to produce realistic agent traffic. The subject is the scheduler, which lives in
the InferenceLab gateway. AgentLab pins a tagged gateway release, so every run records exactly
which gateway it measured.

## Layout

```
agentlab/domain/        incidents, faults, scenario generation, grading
agentlab/application/   use cases and the ports they need
agentlab/adapters/      SQLite, tools, LLM client, agent
docs/                   decisions
experiments/            one directory per experiment, and the GPU budget
```

## Running

```bash
make setup
make test
make scenarios
```

`make scenarios` writes 50 seeded scenarios, ten per fault kind, to `data/scenarios.db`. To run the
agent over the first ten against any OpenAI-compatible server:

```bash
uv run agentlab check --base-url http://localhost:8000/v1 --model <model> --count 10
```

It writes one JSON line per task to `runs/check.jsonl` and prints the success rate, evidence
support, failed tool calls and tokens per task.

GPU runs go to Hugging Face Jobs on an L4, one directory per experiment under `experiments/`:

```bash
uv run --group jobs python scripts/hfjobs.py submit experiments/001_baseline/spec.toml
```

## Status

Mistral-7B investigates through vLLM's tool calls once three things are set: a required tool
call on every turn, one call per turn, and compact JSON under the structured output grammar
([000](experiments/000_tool_check/README.md)). With a short on-call procedure it solved 33 of 50
scenarios unloaded with six tools, and 23 of 50 with twelve tools and realistic log lines, which
tripled the tokens per task ([001](experiments/001_baseline/README.md)). Next is the load driver
through the InferenceLab gateway.
