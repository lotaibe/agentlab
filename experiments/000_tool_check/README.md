# 000 Tool-calling check

Can Mistral-7B-Instruct-v0.3 on vLLM 0.34.0 drive the investigation agent through the
OpenAI tool protocol? Ten scenarios, two of each fault kind, one at a time, no tool latency.

## Run 1, 2026-12-19 (job 6b26ea20, commit 3b2e00c)

`tool_choice` was left to the model (`auto`). Two engine variants: the HF chat template, and
`--tokenizer-mode mistral`.

| Variant | Success | Tool calls | LLM calls per task | Tokens per task | p50 seconds |
|---|---|---|---|---|---|
| hf-template | 0/10 | 0 | 1.0 | 1,893 | 38 |
| mistral-tokenizer | 0/10 | 0 | 1.0 | 1,893 | 38 |

Every task ended on the first reply: 620 to 1,020 completion tokens of prose, no tool call, so
no verdict. The results did not keep the reply text, so whether the model wrote a tool call as
plain text or just answered cannot be told from this run. The two variants gave identical
token counts, so the tokenizer mode is not the cause.

Changes before run 2: the agent sends `tool_choice: required`, and a task that ends without a
verdict keeps the model's last reply. Run 2 compares `required` against `auto` on the HF
template, the setup InferenceLab measured.

## Run 2, 2026-12-19 (job 6b26f623, commit c0d256b)

HF template, `tool_choice` required against auto.

| Variant | Correct | Verdicts | Tool calls | Failed calls | LLM calls per task | Tokens per task | p50 seconds |
|---|---|---|---|---|---|---|---|
| required | 1/10 | 6 | 108 | 16 | 2.9 | 11,127 | 53 |
| auto | 0/10 | 0 | 0 | 0 | 1.0 | 1,882 | 38 |

With `auto` the model writes its plan as prose with the calls inside code fences, so the
parser has nothing to extract. That settles `required`.

With `required` the protocol works, but the model plans the whole investigation in its first
reply: search_logs, query_metrics, list_deploys, get_diff and search_runbooks at once, often
submit_verdict too, with arguments it has not seen yet (`"<deploy_id_from_list_deploys>"`).
The verdicts cite those placeholders as evidence, which is why evidence support is 0.17. Four
tasks ended on a reply whose JSON array was cut off at the 1,024-token cap, which vLLM then
returned as text.

The ten scenarios were all bad deploys. `check` took the first ten ids in alphabetical order,
and every id starts with its fault kind. Scenarios now come back in the order they were saved,
which cycles the kinds.

Changes before run 3: the agent asks for `parallel_tool_calls: false` and runs only the first
call of a reply, answering the others with an error that says to call them again next turn.

## Run 3, 2026-12-20 (job 6b271ee6, commit a3a35ff)

One tool call per turn, `tool_choice` required, ten scenarios covering all five kinds.

| Correct | Verdicts | Evidence support | Tool calls | LLM calls per task | Tokens per task | p50 seconds |
|---|---|---|---|---|---|---|
| 1/10 | 4 | 0.38 | 44 | 5.4 | 10,230 | 80 |

The model now reads one result before the next call, and the four verdicts cite real ids. The
correct one (config_change-7001) went logs, metrics, deploys, diff, then a verdict on the
right change. Two others found a deploy and blamed it without reading the diff closely enough.

Six tasks ended without a verdict, and the cause is the engine, not the agent. vLLM's mistral
parser logged "Error in extracting tool call" on each: under the structured-output grammar the
model emitted `[` and then whitespace until the 1,024-token cap, and the parser handed back
the fragment as text. Five of the six had first repeated the same search_logs call three times
or more.

The engine logged a prefix cache hit rate of 88% with one task at a time, almost all of it
each task re-reading its own history.

Run 4 tries two fixes in one job: Mistral with compact JSON (`disable_any_whitespace`, so the
grammar leaves no room for runaway whitespace), and Qwen2.5-7B-Instruct with the hermes parser
and the same setting, as a model trained harder on tool use.

## Run 4, 2026-12-20 (job 6b2730c8, commit 60dde46)

One call per turn, `tool_choice` required, compact JSON (`disable_any_whitespace` on xgrammar).

| Variant | Correct | Verdicts | Evidence support | Tool calls | Failed calls | LLM calls per task | Tokens per task | p50 seconds | Prefix hit |
|---|---|---|---|---|---|---|---|---|---|
| Mistral-7B v0.3 | 1/10 | 10 | 0.40 | 127 | 4 | 13.7 | 30,406 | 71 | 91% |
| Qwen2.5-7B | 0/10 | 8 | 0.25 | 92 | 26 | 10.2 | 24,387 | 30 | 92% |

Compact JSON fixed the engine side: no parser errors on either model, and every Mistral task
reached a verdict. What is left is the model's judgement.

Mistral opens almost every task with ten or more log searches in a row before it looks at
deploys. Four of its verdicts cite exactly the right change (evidence support 1.0), but three
of those name the paging service, or the wrong kind, instead of the service the change was on.
So it finds the culprit in 4/10 and reports it correctly in 1/10.

Qwen moves to deploys and diffs sooner and is twice as fast, but it guesses the kind badly and
cites series and runbooks as evidence. Both expired-certificate tasks hit the 20-call limit
calling get_diff on ids that do not exist: there is no deploy behind a certificate expiry, and
it never let go of that idea.

Expired certificate and pool leak were never solved by either model. Those leave no deploy,
so the agent has to read the log lines themselves.

The tool calls did not keep their arguments, so why Mistral repeats log searches cannot be
told from this run. They are kept from now on.

## Run 5, 2026-12-20 (job 6b274377, commit 4afc9f3)

Mistral-7B as in run 4, plus an on-call procedure in the system prompt, and `search_logs`
matching the pattern against the whole line and returning the latest matches.

| Correct | Verdicts | Evidence support | Tool calls | Failed calls | LLM calls per task | Tokens per task | p50 seconds | Prefix hit |
|---|---|---|---|---|---|---|---|---|
| 4/10 | 9 | 0.78 | 87 | 6 | 9.7 | 33,118 | 35 | 88% |

Solved: bad_deploy-7000, config_change-7001, slow_dependency-7002, expired_certificate-7009.
The agent now follows the procedure: errors across all services first, then deploys and diffs,
then metrics. The ten-search loops are gone, and it cites ids it has read.

Of the six misses, four name the right service and the wrong kind or the right kind and the
wrong service. The model finds the trail but misreads it, for example reading a code diff on
inventory and still calling it a pool leak. Two tasks called get_diff on a placeholder id
before listing deploys, and one hit the call limit searching for TLS errors under WARN when
they are logged under ERROR.

Ten tasks is too few to pin the rate: 4/10 is consistent with anything from about 15% to 70%.
The week 2 baseline on all 50 scenarios will give the real number.

