# AgentLab

[InferenceLab](https://github.com/lotaibe/inferencelab) scheduled each LLM request on its own. An
agent task is a chain of calls with tool calls in between, a long shared prefix, and a user who
only cares when the whole task finishes. This project asks whether a server should schedule that
traffic per request or per task, and measures the difference in correct tasks finished per minute.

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
investigates with four local tools whose latency is set per run, and returns a root cause and the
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

`make scenarios` writes 50 seeded scenarios, ten per fault kind, to `data/scenarios.db`.

## Status

Week 1: building the incident environment.
