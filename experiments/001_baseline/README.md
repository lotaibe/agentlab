# 001 Unloaded baseline

The success rate every load experiment is measured against. All 50 scenarios, ten of each
fault kind, one task at a time, no tool latency, Mistral-7B-Instruct-v0.3 on vLLM 0.34.0 with
the settings from 000: `tool_choice` required, one call per turn, compact JSON, the on-call
procedure.

## Run 1, 2026-12-20 (job 6b28375e, commit a5a1659)

| Correct | 95% interval | Verdicts | Evidence support | Tool calls | Failed calls | LLM calls per task | Tokens per task | Prefix hit |
|---|---|---|---|---|---|---|---|---|
| 30/50 | 46% to 72% | 50 | 0.72 | 288 | 11 | 6.8 | 23,006 | 86% |

Task time: p50 27 s, p90 45 s, max 73 s. The largest task used 73,565 tokens.

| Kind | Correct | p50 seconds | LLM calls per task |
|---|---|---|---|
| bad_deploy | 8/10 | 21 | 6.4 |
| config_change | 3/10 | 22 | 6.2 |
| slow_dependency | 3/10 | 29 | 7.7 |
| pool_leak | 6/10 | 29 | 5.6 |
| expired_certificate | 10/10 | 34 | 7.9 |

Every task reached a verdict and the parser logged no errors, so all 20 misses are judgement.
The largest group is five config changes called slow_dependency on the right service: the
error reads "timeout after 200ms calling pricing", and the model takes the callee's slowness
at its word instead of reading the diff that lowered the timeout. The slow dependency misses
mostly name a caller instead of the slow service, and three pool leaks were blamed on an
unrelated deploy.

60% leaves room to see load push success down and task scheduling bring it back, which is
what the study needs. Load experiments use this run as the baseline, and repeat it with three
seeds where a headline number depends on it.
