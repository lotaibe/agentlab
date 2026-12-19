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

