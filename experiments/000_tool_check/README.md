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
