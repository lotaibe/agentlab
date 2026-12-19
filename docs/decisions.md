# Decisions

| Date | Decision | Reason |
|---|---|---|
| 2026-12-15 | Separate repository from InferenceLab | InferenceLab stays a finished study with its own results. The agent workload, environment and experiments are a new project. |
| 2026-12-15 | Gateway changes land in InferenceLab, AgentLab pins a tag | Copying the gateway would let the two drift, and "same admission loop, different ordering" could no longer be checked. Task headers are optional, so InferenceLab's results still reproduce. |
| 2026-12-15 | Depend on InferenceLab only from week 3 | Weeks 1 and 2 need no gateway or harness. Its history may still be rewritten, so the `v1.0` tag stays local until the load driver needs it. |
| 2026-12-15 | Python package named `agentlab` | InferenceLab ships top-level `benchmark` and `mockengine` packages, so those names are taken. |
| 2026-12-15 | Domain, application, adapters layers | Generation and grading are pure and tested without SQLite, an LLM or a network. Storage, tools and the agent are adapters behind ports. |
| 2026-12-15 | Load set by open-loop task arrivals at fractions of measured task capacity | Same method as InferenceLab, so policies see equal offered load. Concurrency is reported, not set. |
| 2026-12-15 | Headline metric counts a task only if correct and finished within a deadline | Throughput without a deadline rewards slow answers. The deadline is frozen after E1, as InferenceLab froze its SLO after 001. |
| 2026-12-15 | Prefix caching on by default, off only in E4 | Agent traffic without it is not realistic. InferenceLab turned it off for per-request work; here it is part of the subject. |
| 2026-12-15 | Model choice waits for the week 1 tool-calling check | The model must call tools reliably and keep the system prompt and tool schemas at the front of the prompt. InferenceLab 009 found Mistral's template moves the system message into the last user turn, so on Mistral-7B-Instruct-v0.3 they are never a cached prefix. |
| 2026-12-15 | Runbook search on SQLite full-text search first | The corpus is a few dozen invented documents. A vector store is added only if retrieval quality limits the agent. |
| 2026-12-15 | Temperature 0, three seeds, 50 scenarios | 150 tasks per cell puts the success rate within about 8 points. Batching still varies output at temperature 0, so smaller differences are reported as noise. |
| 2026-12-15 | Five fault kinds: bad deploy, config change, slow dependency, pool leak, expired certificate | Each leaves a different trail across logs, metrics and deploys, and two of them (config change and bad deploy) share a deploy event, so the agent has to read the diff. |
| 2026-12-15 | The agent ends by calling a `submit_verdict` tool | A tool call is parsed by the server's tool parser into structured arguments. Free text JSON at the end of a reply fails more often on a 7B model. An invalid verdict goes back to the agent as a tool error it can fix. |
| 2026-12-15 | 20 log lines per search by default, 100 at most | System prompt and tool schemas are about 1,000 tokens. A 50-line search is about 1,900, so a 20-call task could pass 25k tokens of context. A typical 10-call task re-reads about 50k prompt tokens in total, almost all of it its own history, not the shared preamble. |
| 2026-12-15 | Tool calls in one reply run one after another | Keeps the tool wait the gateway will see in week 3 a single interval per step. |
| 2026-12-19 | The agent sends `tool_choice: required` | With `auto`, Mistral-7B answered the page in prose on all 10 tasks of the first check and never called a tool, under both the HF chat template and the Mistral tokenizer. Every turn of this agent is a tool call, since `submit_verdict` ends it, so requiring one costs nothing and vLLM enforces it with structured output. |
| 2026-12-19 | One tool call per turn, enforced by the agent | Given several calls at once, Mistral-7B plans the whole investigation in one reply with guessed arguments and cites the guesses as evidence. Running only the first call makes each step depend on what the last one returned, and it is what the sequential-calls decision already assumed for the gateway. |
