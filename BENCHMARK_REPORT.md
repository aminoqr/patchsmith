# Benchmark report

Runs from 9–10 December 2026. Every table below is printed by `scripts/make_report.py` from the committed traces in [`benchmarks/`](benchmarks/), and every verdict was re-graded one task at a time with `scripts/revalidate_benchmarks.sh`.

**Read this as a smoke test across models, not a leaderboard.** Three tasks, one run each. Temperature 0, but the providers are not deterministic.

---

## Setup

| | |
|---|---|
| Tasks | `sympy__sympy-13480`, `sympy__sympy-14711`, `pydata__xarray-4629` from SWE-bench Verified: the recommended starter set, two repos, two test runners (sympy's `bin/test`, pytest) |
| Pipeline | dump task → `run-agent 900` (hard kill at 900 s) → validate: the patch is applied in a fresh container, the task's tests run, and the trace's metrics are checked against the limits |
| Limits | 30 steps · 300,000 input tokens · 10,000 output tokens · 900 s per task |
| Agent margins | 285k / 9.5k tokens, 780 s deadline; the last 4 steps are kept verbatim, older observations are cut to 250 characters |
| Models | 6 free-tier models on Groq and Google AI Studio, called through their OpenAI-compatible endpoints |

---

## Results

| Model | Solved | Avg iterations | Avg input tokens | Avg output tokens | Avg time |
|---|:---:|---:|---:|---:|---:|
| gpt-oss-120b | 3/3 | 7.3 | 13,957 | 1,547 | 39 s |
| qwen3.8-27b | 3/3 | 7.0 | 18,229 | 456 | 106 s |
| gemini-3.1-flash-lite | 3/3 | 14.7 | 57,566 | 2,210 | 72 s |
| gemini-3.5-flash-lite | 2/3 | 13.3 | 53,698 | 2,405 | 46 s |
| gpt-oss-20b | 0/3 | 0.0 | 0 | 0 | 0 s |
| gemini-3.5-flash | 0/3 | 0.0 | 0 | 0 | 61 s |

| Model | Task | Result | Iterations | Input tokens | Output tokens | Wall clock |
|---|---|:---:|---:|---:|---:|---:|
| gpt-oss-120b | sympy__sympy-13480 | **PASS** | 11 | 15,803 | 1,738 | 34 s |
| gpt-oss-120b | sympy__sympy-14711 | **PASS** | 5 | 11,043 | 1,624 | 36 s |
| gpt-oss-120b | pydata__xarray-4629 | **PASS** | 6 | 15,024 | 1,280 | 48 s |
| qwen3.8-27b | sympy__sympy-13480 | **PASS** | 5 | 10,131 | 250 | 29 s |
| qwen3.8-27b | sympy__sympy-14711 | **PASS** | 10 | 27,521 | 736 | 195 s |
| qwen3.8-27b | pydata__xarray-4629 | **PASS** | 6 | 17,035 | 383 | 93 s |
| gemini-3.1-flash-lite | sympy__sympy-13480 | **PASS** | 5 | 10,540 | 576 | 20 s |
| gemini-3.1-flash-lite | sympy__sympy-14711 | **PASS** | 11 | 29,601 | 2,181 | 66 s |
| gemini-3.1-flash-lite | pydata__xarray-4629 | **PASS** | 28 | 132,558 | 3,872 | 131 s |
| gemini-3.5-flash-lite | sympy__sympy-13480 | **PASS** | 6 | 13,102 | 348 | 33 s |
| gemini-3.5-flash-lite | sympy__sympy-14711 | FAIL | 30 | 136,963 | 6,129 | 97 s |
| gemini-3.5-flash-lite | pydata__xarray-4629 | **PASS** | 4 | 11,028 | 739 | 7 s |
| gpt-oss-20b | sympy__sympy-13480 | FAIL | 0 | 0 | 0 | 0 s |
| gpt-oss-20b | sympy__sympy-14711 | FAIL | 0 | 0 | 0 | 1 s |
| gpt-oss-20b | pydata__xarray-4629 | FAIL | 0 | 0 | 0 | 0 s |
| gemini-3.5-flash | sympy__sympy-13480 | FAIL | 0 | 0 | 0 | 61 s |
| gemini-3.5-flash | sympy__sympy-14711 | FAIL | 0 | 0 | 0 | 61 s |
| gemini-3.5-flash | pydata__xarray-4629 | FAIL | 0 | 0 | 0 | 61 s |

Every PASS stayed inside all four limits. The largest run (gemini-3.1-flash-lite on xarray) used 44% of the input budget.

---

## Provider reliability

| Model | Provider | Avg response time | Requests | Retries | Runs ended by an API error | Availability |
|---|---|---:|---:|---:|---:|---:|
| gpt-oss-120b | api.groq.com | 3.3 s | 31 | 9 | 0/3 | 71% |
| qwen3.8-27b | api.groq.com | 12.7 s | 34 | 13 | 0/3 | 62% |
| gemini-3.1-flash-lite | generativelanguage.googleapis.com | 3.9 s | 45 | 1 | 0/3 | 98% |
| gemini-3.5-flash-lite | generativelanguage.googleapis.com | 2.4 s | 42 | 2 | 0/3 | 95% |
| gpt-oss-20b | - | - | 0 | 0 | 3/3 | 0% |
| gemini-3.5-flash | - | - | 0 | 0 | 3/3 | 0% |

*Availability* = answered calls ÷ (answered calls + retries + runs ended by an API error).

- **Groq rate limits.** The free tier allows 8,000 tokens per minute per model. A SWE-bench step sends 1–5k tokens, so two quick steps can hit the limit. The client waits for `Retry-After` within the task deadline: 22 retries across 6 runs, and no run failed because of them. Context trimming exists for this limit.
- **gpt-oss-20b: rejected at step 1, every time.** Groq returns `HTTP 400 tool_use_failed: Tool choice is none, but model called a tool`. The model sees Python functions described in the prompt and emits a native function call instead of text, and the API refuses a tool call when no tools are declared. The 120b model never did this.
- **gemini-3.5-flash: quota.** Its free tier allows 20 requests per day, and they were spent by a first run that was aborted. All three tasks ended with `429` after 4 attempts. This says nothing about the model, only about what a free tier can sustain.

---

## Intermediary metrics

Two numbers that a pass/fail verdict hides:

- **First touch:** the step at which the agent first reads or edits the file its final patch changes. Measures how fast it localises the bug.
- **Submission lag:** steps between the first all-green `run_tests()` and the submit. 1 means it submitted right after seeing green tests; `-` means it submitted without a green run.

gpt-oss-20b and gemini-3.5-flash took no steps, so they are left out.

| Model | Task | Result | First touch of the patched file | Steps from green tests to submit |
|---|---|:---:|---:|---:|
| gpt-oss-120b | sympy__sympy-13480 | PASS | 9 | 1 |
| gpt-oss-120b | sympy__sympy-14711 | PASS | 2 | 1 |
| gpt-oss-120b | pydata__xarray-4629 | PASS | 3 | 1 |
| qwen3.8-27b | sympy__sympy-13480 | PASS | 1 | 1 |
| qwen3.8-27b | sympy__sympy-14711 | PASS | 2 | 1 |
| qwen3.8-27b | pydata__xarray-4629 | PASS | 2 | 1 |
| gemini-3.1-flash-lite | sympy__sympy-13480 | PASS | 1 | - |
| gemini-3.1-flash-lite | sympy__sympy-14711 | PASS | 1 | 5 |
| gemini-3.1-flash-lite | pydata__xarray-4629 | PASS | 8 | 14 |
| gemini-3.5-flash-lite | sympy__sympy-13480 | PASS | 1 | 3 |
| gemini-3.5-flash-lite | sympy__sympy-14711 | FAIL | - | - |
| gemini-3.5-flash-lite | pydata__xarray-4629 | PASS | 1 | - |

- qwen3.8-27b and gpt-oss-120b submit on the step after green tests, every time.
- gemini-3.1-flash-lite saw green tests on xarray at step 14, then spent 14 more steps hunting for a test named in the issue and writing its own in `/tmp`. 63% of its 132k input tokens came after the tests were already green.
- gpt-oss-120b's late first touch on 13480 (step 9) is not slow search. Its first 7 steps came back empty: see below.

---

## Ablation 1: one stop sequence

Free models sometimes write several Thought/code steps in one reply and invent the observations. A stop sequence at `\nThought:` was meant to cut that. It assumed every reply starts with `Thought:`: a model that wrote a sentence first was cut exactly where its real step began, and the step came back empty. The parser already runs only the first step of a multi-step reply, so the stop sequence was removed.

Same model, same system prompt; only the stop list changed:

| Run | Solved | Avg iterations | Empty steps | Avg input tokens |
|---|:---:|---:|---:|---:|
| `\nThought:` in the stop list | 2/3 | 15.3 | 5 / 46 | 51,960 |
| removed | 2/3 | 13.3 | 2 / 40 | 53,698 |

Fewer empty steps and two fewer steps per task, with the same tasks solved. With three tasks that is a direction, not a result.

Not fixed by this: **gpt-oss-120b returns 8 empty steps out of 22**. Each spent 77–661 output tokens and came back with no visible text, which points at the model's hidden reasoning, but the cause is not confirmed. All three of its tasks still passed.

## Ablation 2: removing three tools

Across the 153 tool calls of the four working models, `list_files`, `search_function_or_class_definition_in_code` and `find_references` were called **2 times in total**: `run_command` (40), `read_file` (32) and `search_code` (23) did the navigation. So: does hiding the three change anything?

| Model | Solved | Avg iterations | Avg input tokens | Avg output tokens | Avg time |
|---|:---:|---:|---:|---:|---:|
| gemini-3.5-flash-lite, 9 tools | 2/3 | 13.3 | 53,698 | 2,405 | 46 s |
| gemini-3.5-flash-lite, 6 tools | 2/3 | 15.3 | 54,064 | 1,356 | 47 s |

| Tools | Task | Result | Iterations | Input tokens | Output tokens | Wall clock |
|---|---|:---:|---:|---:|---:|---:|
| 9 | sympy__sympy-13480 | **PASS** | 6 | 13,102 | 348 | 33 s |
| 9 | sympy__sympy-14711 | FAIL | 30 | 136,963 | 6,129 | 97 s |
| 9 | pydata__xarray-4629 | **PASS** | 4 | 11,028 | 739 | 7 s |
| 6 | sympy__sympy-13480 | **PASS** | 8 | 15,244 | 437 | 23 s |
| 6 | sympy__sympy-14711 | FAIL | 30 | 112,138 | 1,377 | 62 s |
| 6 | pydata__xarray-4629 | **PASS** | 8 | 34,810 | 2,255 | 56 s |

Same tasks solved, input tokens about equal, two more steps per task. The prompt gets 424 characters (about 100 tokens) shorter, which the extra steps cancel out. The three tools stay: unused on these small single-file fixes, they are what a model needs on a bug spread across files, and this sample does not test that.

---

## Failure analysis

**gemini-3.5-flash-lite on sympy-14711 (3 runs, 3 failures).** It finds the right function (`Vector.__add__`) by step 3–6 in every run and never calls `edit_file` once. In one run it reads the region from line 55 six times. In another it pastes the function's code as plain Python into the sandbox (steps 19–30), which runs it there and changes nothing in the repository. The other three models fixed this task in 5–11 steps. A future guard could notice code that redefines a function from the repo and point the model at `edit_file`.

**Host and container file systems are separate.** The sandbox runs on the host; `run_command` runs in the task container. In its xarray run, gemini-3.1-flash-lite wrote a test file with `run_command`, then switched to `open()` in the sandbox (step 25), which failed: the sandbox's `/tmp/agent` is on the host, and the container's `pytest` could not have seen the file anyway. It went back to `run_command` at step 26. The prompt says `open()` cannot see the repository; it should also say files must be written through the tools.

**MBPP, for comparison.** On 50 MBPP tasks, gpt-oss-120b solved 43. All 7 failures used the full 1,400-token output budget before calling `final_answer`. Reasoning tokens count toward that budget, and none of the 43 submitted answers failed the hidden test. [Table](benchmarks/mbpp/gpt-oss-120b.tsv).

---

## Conclusions

1. Three free models solve all three tasks, using 10k–133k input tokens per task (under 45% of the budget). Free tiers are enough to run this agent end to end.
2. Efficiency is mostly behaviour: gpt-oss-120b and qwen3.8-27b submit as soon as tests pass and average 14–18k input tokens per task. The two Gemini flash-lite models average 54–58k, spent on re-reading and extra verification.
3. Two of six models never got to work, for reasons outside the agent (API format, quota). On free tiers, reliability is part of choosing a model.
4. On this sample, removing a third of the toolset changed neither the solved tasks nor the input tokens.

---

## Reproduce

```bash
# one model, three tasks: dump, run under the 900 s kill, grade
scripts/run_swebench_batch.sh --label gpt-oss-120b \
  --tasks sympy__sympy-13480,sympy__sympy-14711,pydata__xarray-4629 \
  --model-name openai/gpt-oss-120b --provider-url https://api.groq.com/openai/v1

scripts/revalidate_benchmarks.sh      # re-grade every committed solution, one at a time
uv run python scripts/make_report.py  # print these tables
```

The grader is a separate tool and is not part of this repository. Grading runs under a lock because it writes to fixed paths in `/tmp`. Two gradings in parallel once overwrote each other's files and turned a correct patch into a FAIL.
