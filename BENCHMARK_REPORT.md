# Benchmark report

Runs from 9 to 23 December 2026. The results, reliability and intermediary metrics are printed by `scripts/make_report.py` from the committed traces in [`benchmarks/`](benchmarks/), the smaller tables are assembled from the same traces, and every verdict was re-graded one task at a time with `scripts/revalidate_benchmarks.sh` (the re-grade changed none of them). Runs added on 27 December are marked as such and were graded once.

**Read this as a smoke test across models, not a leaderboard.** Three tasks, one run each. Temperature 0, but the providers are not deterministic.

**Not comparable to official SWE-bench scores.** `run_tests()` runs the task's evaluation script, which includes the tests added with the upstream fix. The agent can therefore see those tests fail and pass while it works. Official runs keep them hidden.

---

## Setup

| | |
|---|---|
| Tasks | `sympy__sympy-13480`, `sympy__sympy-14711`, `pydata__xarray-4629` from SWE-bench Verified. Two repositories and two test runners (sympy's `bin/test`, pytest), so a model cannot pass by matching one repository's habits. All three are small, single-file fixes: the cheapest way to compare many models on a free-tier budget. |
| Models | 8 models on 3 providers: **Groq** (`gpt-oss-120b`, `qwen3.8-27b`, `gpt-oss-20b`), **Google AI Studio** (`gemini-3.1-flash-lite`, `gemini-3.5-flash-lite`, `gemini-3-flash-preview`, `gemini-3.5-flash`), **OpenRouter** (`nemotron-3-ultra`). All on free tiers, through OpenAI-compatible endpoints. |
| Pipeline | fetch the task, run the agent (hard kill at 900 s), then grade: the patch is applied in a fresh container, the task's tests run, and the trace's metrics are checked against the limits. |
| Limits | 30 steps, 300,000 input tokens, 10,000 output tokens, 900 s per task. |
| Agent margins | 285k and 9.5k tokens, a 780 s deadline; the last 4 steps are kept verbatim and older observations are cut to 250 characters. |

---

## Results

| Model | Solved | Avg iterations | Avg input tokens | Avg output tokens | Avg time |
|---|:---:|---:|---:|---:|---:|
| gpt-oss-120b | 3/3 | 7.3 | 13,957 | 1,547 | 39 s |
| qwen3.8-27b | 3/3 | 7.0 | 18,229 | 456 | 106 s |
| gemini-3.1-flash-lite | 3/3 | 14.7 | 57,566 | 2,210 | 72 s |
| gemini-3.5-flash-lite | 2/3 | 13.3 | 53,698 | 2,405 | 46 s |
| nemotron-3-ultra | 1/3 | 14.7 | 36,895 | 1,416 | 744 s |
| gemini-3-flash-preview | 1/3 | 7.0 | 24,724 | 1,925 | 139 s |
| gemini-3.5-flash | 1/3 | 5.3 | 15,063 | 1,100 | 350 s |
| gpt-oss-20b | 0/3 | 0.0 | 0 | 0 | 0 s |

### Seven more issues with the default model

On 27 December, `gemini-3.1-flash-lite` ran on seven issues no model had been run on before, with the current code (new prompt example, no network in the container). Each ran once and was graded once. Traces: [`benchmarks/gemini-3.1-flash-lite-more/`](benchmarks/gemini-3.1-flash-lite-more/).

| Task | Result | Iterations | Input tokens | Output tokens | Wall clock |
|---|:---:|---:|---:|---:|---:|
| django__django-11066 | **PASS** | 8 | 24,600 | 652 | 27 s |
| sympy__sympy-18189 | **PASS** | 10 | 33,949 | 1,432 | 120 s |
| scikit-learn__scikit-learn-13439 | **PASS** | 11 | 39,038 | 2,840 | 35 s |
| django__django-13023 | **PASS** | 16 | 54,573 | 2,803 | 42 s |
| django__django-11133 | **PASS** | 14 | 44,264 | 2,457 | 37 s |
| django__django-15572 | **PASS** | 10 | 32,530 | 2,101 | 47 s |
| django__django-15127 | **PASS** | 13 | 54,612 | 4,049 | 59 s |

The last four were drawn at random (seed 42) from the 135 issues marked "<15 min fix" in django, sympy, scikit-learn, requests and pydata. All seven are easy, single-file fixes, so 7/7 says nothing about harder ones. gpt-oss-120b was meant to run on the same seven, but its daily quota (100 requests) was already spent and it made no calls.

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
| nemotron-3-ultra | sympy__sympy-13480 | FAIL | 16 | 38,351 | 1,684 | 716 s |
| nemotron-3-ultra | sympy__sympy-14711 | FAIL | 15 | 34,113 | 1,046 | 807 s |
| nemotron-3-ultra | pydata__xarray-4629 | **PASS** | 13 | 38,220 | 1,517 | 710 s |
| gemini-3-flash-preview | sympy__sympy-13480 | **PASS** | 21 | 74,171 | 5,776 | 296 s |
| gemini-3-flash-preview | sympy__sympy-14711 | FAIL | 0 | 0 | 0 | 61 s |
| gemini-3-flash-preview | pydata__xarray-4629 | FAIL | 0 | 0 | 0 | 61 s |
| gemini-3.5-flash | sympy__sympy-13480 | **PASS** | 13 | 40,112 | 1,775 | 791 s |
| gemini-3.5-flash | sympy__sympy-14711 | FAIL | 3 | 5,077 | 1,525 | 198 s |
| gemini-3.5-flash | pydata__xarray-4629 | FAIL | 0 | 0 | 0 | 61 s |
| gpt-oss-20b | sympy__sympy-13480 | FAIL | 0 | 0 | 0 | 0 s |
| gpt-oss-20b | sympy__sympy-14711 | FAIL | 0 | 0 | 0 | 1 s |
| gpt-oss-20b | pydata__xarray-4629 | FAIL | 0 | 0 | 0 | 0 s |

Every run stayed inside all four limits. The longest took 807 s of the 900 s allowed, and the largest used 46% of the input budget.

**Read the PASS rows carefully.** In three runs the model never called `final_answer`: the agent ended on an API error or the deadline, and submitted the repository's current diff as a best-effort patch. The grader accepted all three patches, so they count as PASS, but the model did not finish the job itself.

| Model | Task | How the run ended |
|---|---|---|
| gemini-3.5-flash | sympy__sympy-13480 | deadline (791 s of a 780 s budget); fallback patch passed |
| gemini-3-flash-preview | sympy__sympy-13480 | `429` after 21 steps; fallback patch passed |
| nemotron-3-ultra | pydata__xarray-4629 | HTTP 5xx after 13 steps; fallback patch passed |

Without those three, the solved counts for those models would be 0/3, 0/3 and 0/3.

---

## Provider reliability

| Model | Provider | Avg response time | Requests | Retries | Runs ended by an API error | Availability |
|---|---|---:|---:|---:|---:|---:|
| gpt-oss-120b | api.groq.com | 3.3 s | 31 | 9 | 0/3 | 71% |
| qwen3.8-27b | api.groq.com | 12.7 s | 34 | 13 | 0/3 | 62% |
| gemini-3.1-flash-lite | generativelanguage.googleapis.com | 3.9 s | 45 | 1 | 0/3 | 98% |
| gemini-3.5-flash-lite | generativelanguage.googleapis.com | 2.4 s | 42 | 2 | 0/3 | 95% |
| nemotron-3-ultra | openrouter.ai | 50.0 s | 48 | 4 | 1/3 | 90% |
| gemini-3-flash-preview | generativelanguage.googleapis.com | 11.1 s | 26 | 5 | 3/3 | 72% |
| gemini-3.5-flash | generativelanguage.googleapis.com | 57.5 s | 23 | 7 | 2/3 | 64% |
| gpt-oss-20b | - | - | 0 | 0 | 3/3 | 0% |

*Availability* = answered calls divided by (answered calls + retries + runs ended by an API error).

- **Groq rate limits.** The free tier allows 8,000 tokens per minute per model. A SWE-bench step sends 1 to 5k tokens, so two quick steps can hit the limit. The client waits for `Retry-After` within the task deadline: 22 retries across 6 runs, and no run failed because of them. Context trimming exists for this limit.
- **gpt-oss-20b: rejected at step 1, every time.** Groq returns `HTTP 400 tool_use_failed: Tool choice is none, but model called a tool`. The model sees Python functions described in the prompt and emits a native function call instead of text, and the API refuses a tool call when no tools are declared. The 120b model never did this.
- **Gemini daily quotas.** `gemini-3.5-flash` and `gemini-3-flash-preview` allow few requests per day on the free tier. Both ended runs with `429` after four attempts, `gemini-3.5-flash` on 2 of 3 tasks and `gemini-3-flash-preview` on all 3 (one after 21 working steps). A first attempt on `gemini-3.5-flash` on 9 December failed on all three tasks the same way ([`benchmarks/gemini-3.5-flash-first-attempt`](benchmarks/gemini-3.5-flash-first-attempt)). `gemini-3.1-flash-lite` and `gemini-3.5-flash-lite` were not limited in the same way.
- **OpenRouter is slow, not limited.** `nemotron-3-ultra` took 50 s per response on average, so one task needs 10 to 13 minutes: close to the 900 s kill, and one task passed the agent's 780 s deadline.

---

## Intermediary metrics

Two numbers that a pass/fail verdict hides:

- **First touch:** the step at which the agent first reads or edits the file its final patch changes. Measures how fast it localises the bug.
- **Submission lag:** steps between the first all-green `run_tests()` and the submit. 1 means it submitted right after seeing green tests; `-` means it submitted without a green run.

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
| nemotron-3-ultra | sympy__sympy-13480 | FAIL | 2 | 7 |
| nemotron-3-ultra | sympy__sympy-14711 | FAIL | - | - |
| nemotron-3-ultra | pydata__xarray-4629 | PASS | 2 | - |
| gemini-3-flash-preview | sympy__sympy-13480 | PASS | 1 | - |
| gemini-3-flash-preview | sympy__sympy-14711 | FAIL | - | - |
| gemini-3-flash-preview | pydata__xarray-4629 | FAIL | - | - |
| gemini-3.5-flash | sympy__sympy-13480 | PASS | 2 | - |
| gemini-3.5-flash | sympy__sympy-14711 | FAIL | - | - |
| gemini-3.5-flash | pydata__xarray-4629 | FAIL | - | - |
| gpt-oss-20b | sympy__sympy-13480 | FAIL | - | - |
| gpt-oss-20b | sympy__sympy-14711 | FAIL | - | - |
| gpt-oss-20b | pydata__xarray-4629 | FAIL | - | - |

- qwen3.8-27b and gpt-oss-120b submit on the step after green tests, every time.
- gemini-3.1-flash-lite saw green tests on xarray at step 14, then spent 14 more steps hunting for a test named in the issue and writing its own in `/tmp`. 63% of its 132k input tokens came after the tests were already green.
- gpt-oss-120b's late first touch on 13480 (step 9) is not slow search. Its first 7 steps came back empty: see below.
- nemotron-3-ultra on 13480 fixed the bug at step 5, saw 45 tests pass at step 9, and still failed the grader at step 16. The cause was partly a bug in this agent: see [Failure analysis](#failure-analysis).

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

Across the 280 tool calls of the seven models that took steps, `list_files`, `search_function_or_class_definition_in_code` and `find_references` were called **6 times in total**: `read_file` (94), `run_command` (55) and `search_code` (36) did the navigation. So: does hiding the three change anything?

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

**nemotron-3-ultra on sympy-13480: a correct fix, lost by the agent.** The repository held the right fix from step 5 (`cotm` → `cothm`), and `run_tests()` passed. At step 15 the model called `get_patch()` without `print()`. The agent echoes such a value, but cut it to 200 characters, so the model saw 200 of the diff's 605. At step 16 it typed the whole diff into `final_answer()` from memory, with the changed line wrong. That text was submitted and graded instead of the fix in the repository. Two changes since:

- An un-printed value now gets the same limit as printed output (4,000 characters here, not 200).
- If the submitted text differs from the repository's diff, the repository's diff is submitted and the trace says so.

**This makes nemotron-3-ultra's 1/3 unreliable.** The short cut hit 34 of its 44 steps, because it rarely prints; every other model lost at most 6 steps to it. All runs in this report predate the fix and none were repeated, so the tables show the original verdicts.

**gemini-3.5-flash-lite on sympy-14711 (3 runs, 3 failures).** It finds the right function (`Vector.__add__`) by step 3–6 in every run and never calls `edit_file` once. In one run it reads the region from line 55 six times. In another it pastes the function's code as plain Python into the sandbox (steps 19–30), which runs it there and changes nothing in the repository. The other three models fixed this task in 5–11 steps. A future guard could notice code that redefines a function from the repo and point the model at `edit_file`.

**Host and container file systems are separate.** The sandbox runs on the host; `run_command` runs in the task container. In its xarray run, gemini-3.1-flash-lite wrote a test file with `run_command`, then switched to `open()` in the sandbox (step 25), which failed: the sandbox's `/tmp/agent` is on the host, and the container's `pytest` could not have seen the file anyway. It went back to `run_command` at step 26. The prompt says `open()` cannot see the repository; it should also say files must be written through the tools.

**MBPP, for comparison.** On 50 MBPP tasks, gpt-oss-120b solved 43. All 7 failures used the full 1,400-token output budget before calling `final_answer`. Reasoning tokens count toward that budget, and none of the 43 submitted answers failed the hidden test. [Table](benchmarks/mbpp/gpt-oss-120b.tsv).

On 27 December the prompt gained a full Thought, Code, Observation example, and three models ran on the same 50 tasks again. Both Groq models hit their daily quota partway, so the fair comparison is the 27 tasks all three answered: [gemini-3.1-flash-lite](benchmarks/mbpp/gemini-3.1-flash-lite.tsv) 26, [qwen3.8-27b](benchmarks/mbpp/qwen3.8-27b-partial.tsv) 25, [gpt-oss-120b](benchmarks/mbpp/gpt-oss-120b-new-prompt-partial.tsv) 24. That gap is too small to rank them, but only Gemini finished all 50 (48 solved), at 3.9 s per task.

To check that choice, Gemini then ran on 69 tasks no model had been tried on: 62 solved (90%), so 48/50 was a little lucky. Over all 119 tasks it solved **110 (92%)**. Of the 7 new failures, 4 ran out of output tokens and 3 passed the visible tests but failed the hidden one.

**A prompt that wasted tokens (MBPP, 27 December).** Most failures ran out of output tokens, and the traces showed why: in 113 of 124 first replies the model typed the test list out again, although it is already loaded in the sandbox, and it often wrote the function twice. Long answers were cut off before `final_answer()`. The prompt now forbids both. Same model, same 40 tasks, none tried before:

| Prompt | Solved | Avg output tokens | Avg input tokens | Ran out of output tokens |
|---|:---:|---:|---:|---:|
| [before](benchmarks/mbpp/gemini-3.1-flash-lite-prompt-before.tsv) | 34/40 | 423 | 949 | 3 |
| [after](benchmarks/mbpp/gemini-3.1-flash-lite-prompt-after.tsv) | 38/40 | 175 | 930 | 0 |

The new prompt solved four tasks the old one missed and lost none. It also solved [7 of 11 tasks](benchmarks/mbpp/gemini-3.1-flash-lite-prompt-after-old-failures.tsv) that had failed earlier; those were chosen because they had failed, so they say nothing about the overall rate. Both remaining failures among the 40 passed the visible tests and failed the hidden one. The 110 of 119 above was measured with the old prompt.

**Changes since the SWE-bench runs above.** The prompt example was added and task containers lost their network access after those runs, which were not repeated. With the new code, gemini-3.5-flash-lite passed sympy-13480 (5 steps) and xarray-4629 (14 steps), and gemini-3.1-flash-lite passed the [seven other issues](#seven-more-issues-with-the-default-model).

**Running out of quota mid-task.** The agent now moves to the next model that has a key. In a test on sympy-14711 that started on Groq, both Groq models hit their daily limit within two steps, two Gemini models finished the job, and the patch passed.

---

## Conclusions

**Model for the final pipeline: `gemini-3.1-flash-lite` on Google AI Studio.** It solved all 10 SWE-bench issues it was given and 110 of 119 MBPP tasks (38 of 40 new ones with the current prompt), and no run ended by an API error. It is the default for both agents (`preferred_models` in `configs/`).

**Fallbacks, used automatically when a quota runs out:** `gpt-oss-120b` on Groq (3/3, with the fewest tokens: 14k input per task on average), then `qwen3.8-27b` on Groq (3/3, but 12.7 s per response). gpt-oss-120b was the first choice until I ran into Groq's limit of 100 requests a day per model, which one benchmark session uses up. A model named with `--model-name` is never swapped, so benchmark rows do not mix models.

**Models to disregard, and why**
- `gpt-oss-20b`: Groq's API rejects its replies at step 1 (HTTP 400), so it cannot run in this agent.
- `gemini-3.5-flash` and `gemini-3-flash-preview`: their free quotas run out within one task, so they cannot finish a three-task run. This says nothing about the models themselves.
- `nemotron-3-ultra`: about 50 s per response, so one task takes 10 to 13 minutes, too close to the 900 s kill to be dependable. Its 1/3 says little about the model (see [Failure analysis](#failure-analysis)).
- `gemini-3.5-flash-lite`: 2/3 (it never edits the file on 14711). It stays as the baseline for the ablations.

**What the data supports**
1. Three free models solve all three tasks, using 10k to 133k input tokens per task. Free tiers are enough to run this agent end to end.
2. Efficiency is mostly behaviour: gpt-oss-120b and qwen3.8-27b submit as soon as tests pass and average 14k to 18k input tokens per task. The two Gemini flash-lite models average 54k to 58k, spent on re-reading and extra verification.
3. Free-tier availability decided more outcomes than model quality: of the five models that did not solve 3/3, three were stopped by a quota or an API rejection.
4. On this sample, removing a third of the toolset changed neither the solved tasks nor the input tokens.

**What it does not support:** a ranking among models that differ by one task out of three, or any claim about harder tasks.

---

## Reproduce

```bash
export GRADER_DIR=... GRADER_CMD=...   # the grader is a separate project, see below

# one model, three tasks: fetch, run under the 900 s kill, grade
scripts/run_swebench_batch.sh --label gpt-oss-120b \
  --tasks sympy__sympy-13480,sympy__sympy-14711,pydata__xarray-4629 \
  --model-name openai/gpt-oss-120b --provider-url https://api.groq.com/openai/v1

scripts/revalidate_benchmarks.sh      # re-grade every committed solution, one at a time
uv run python scripts/make_report.py  # print these tables
```

The grader is a separate tool and is not part of this repository. Without it you can still run any task: `scripts/fetch_swebench_task.py` builds the task file from the public dataset, and `run_tests()` uses the same evaluation script. Grading runs under a lock because it writes to fixed paths in `/tmp`. Two gradings in parallel once overwrote each other's files and turned a correct patch into a FAIL.
