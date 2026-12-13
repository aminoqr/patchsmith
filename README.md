# Agent Smith

### A coding agent that answers in Python, runs it in a sandbox built from scratch, and fixes real GitHub issues inside Docker.

<p align="center">
  <img src="https://img.shields.io/badge/SWE--bench-3%2F3%20·%203%20free%20models-2ea44f?style=for-the-badge" alt="SWE-bench 3/3 with 3 free models" />
  <img src="https://img.shields.io/badge/MBPP-43%2F50-2ea44f?style=for-the-badge" alt="MBPP 43/50" />
  <a href="https://github.com/aminoqr/agent-smith/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/aminoqr/agent-smith/tests.yml?branch=main&label=328%20tests&style=for-the-badge" alt="328 tests, CI status" /></a>
  <img src="https://img.shields.io/badge/agent%20frameworks-0-b60205?style=for-the-badge" alt="0 agent frameworks" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.10-3776AB?logo=python&logoColor=white" alt="Python 3.10" />
  <img src="https://img.shields.io/badge/deps-httpx%20·%20pydantic%20·%20mcp-555" alt="3 runtime deps" />
  <img src="https://img.shields.io/badge/source-4.9k%20LOC-informational" alt="4.9k source lines" />
  <img src="https://img.shields.io/badge/tests-3.4k%20LOC-informational" alt="3.4k test lines" />
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT" />
</p>

Most agents ask the model to fill in a JSON tool call. This one asks for **Python**: the code runs in a process-isolated sandbox, tools are ordinary functions inside it, and the real stdout comes back as the next observation. One block can loop, branch and call several tools.

No LangChain, LangGraph, LlamaIndex, smolagents, CrewAI or AutoGen. Three runtime dependencies. Free-tier models only.

---

## One real run

`sympy__sympy-13480`: `coth(log(tan(x))).subs(x, 2)` crashes with `NameError: name 'cotm' is not defined`.
Model: `qwen3.8-27b` on Groq's free tier. Every step of [the committed trace](benchmarks/qwen3.8-27b/sympy__sympy-13480/solution.json), paths shortened:

```text
1  read_file("…/hyperbolic.py", start_line=560, end_line=610)
2  edit_file("…/hyperbolic.py", "if cotm is S.ComplexInfinity:", "if cothm is S.ComplexInfinity:")
   → Edited hyperbolic.py (lines 590-590 changed)
3  run_command("python -c \"… e = coth(log(tan(x))); print(e.subs(x, 2))\"")
   → coth(log(-tan(2)))
4  run_tests()
   → Test run finished: tests finished: 45 passed, in 17.50 seconds
5  final_answer(get_patch())

Grader: PASSED   ·   5 steps   ·   10,131 tokens in / 250 out   ·   29 s
```

---

## Results

### SWE-bench Verified · 3 tasks · free tiers

The grader applies the patch in a fresh container, runs the task's tests, and checks the trace's steps, tokens and time against the caps. Caps per task: 30 steps · 300k input tokens · 10k output tokens · 900 s.

| Model | sympy‑13480 | sympy‑14711 | xarray‑4629 | Solved | Avg tokens in / out |
|:---|:-:|:-:|:-:|:-:|--:|
| Groq · `gpt-oss-120b` | ✅ | ✅ | ✅ | **3/3** | 13,957 / 1,547 |
| Groq · `qwen3.8-27b` | ✅ | ✅ | ✅ | **3/3** | 18,229 / 456 |
| Gemini · `3.1-flash-lite` | ✅ | ✅ | ✅ | **3/3** | 57,566 / 2,210 |
| Gemini · `3.5-flash-lite` | ✅ | ❌ | ✅ | 2/3 | 53,698 / 2,405 |
| Groq · `gpt-oss-20b` | – | – | – | 0/3 | API rejects its replies (HTTP 400) |
| Gemini · `3.5-flash` | – | – | – | 0/3 | free quota: 20 requests/day |

Three tasks is a smoke test, not a leaderboard. The [benchmark report](BENCHMARK_REPORT.md) has the per-task numbers, provider reliability, failure analysis and two ablations.

### MBPP · 50 tasks · `gpt-oss-120b`

| Solved | Solved in 1 step | Avg steps | Avg tokens in / out | Avg time |
|:-:|:-:|:-:|:-:|:-:|
| **43 / 50** | 23 | 1.7 | 1,172 / 649 | 3.7 s |

All 7 failures ran out of the 1,400-token output budget before submitting. None of the 43 submitted answers failed the grader's hidden test. [Raw table](benchmarks/mbpp/gpt-oss-120b.tsv).

---

## Architecture

```mermaid
flowchart LR
    subgraph host["Host"]
        L["Agent loop"]
        P["LLM client<br/>key rotation · retries"]
        W["Sandbox worker<br/>rlimits · audit hook"]
        B["MCP bridge"]
    end
    API["OpenAI-compatible API<br/>Groq · Gemini · OpenRouter"]
    S["SWE-bench tool server"]
    C[("Task container<br/>/testbed")]

    L -->|chat| P --> API
    L -->|code| W
    W -->|tool call| L
    L --> B -->|stdio| S -->|docker exec| C
```

| Boundary | Rule |
|---|---|
| Worker | Never holds API keys, never opens the network |
| Controller | Never executes model-written code |
| Tool calls | Routed through the controller; tool time does not count against the sandbox timer |
| Container | One per task, labelled with the owner's PID; removed on exit, on `SIGTERM`, or by the next run if the owner died |

SWE-bench support reuses the same loop as MBPP: it adds a tool server, a container manager and a CLI.

---

## Highlights

<table>
<tr>
<td width="50%">

**Sandbox** · 23 escape tests<br/>
AST denylist · import allowlist · path guard · [PEP 578](https://peps.python.org/pep-0578/) audit hook · `setrlimit` memory/CPU · soft `SIGALRM`, then hard kill and respawn · empty worker environment.

</td>
<td width="50%">

**Agent loop**<br/>
Budget checked before each call · `max_tokens` clamped to what is left · old observations trimmed to fit free-tier rate limits · stuck-code early stop · a final answer can be refused (an empty patch is) · `solution.json` written after every step.

</td>
</tr>
<tr>
<td width="50%">

**SWE-bench tools** · 9 tools over `docker exec`<br/>
`edit_file` needs exactly one match and refuses edits that break Python syntax · test output cut to the runner's verdict and failing tests · `search_code` falls back to plain text on a bad regex.

</td>
<td width="50%">

**Provider layer** · 49 tests<br/>
OpenAI-compatible HTTP · multi-key rotation · `Retry-After` · deadline-bounded backoff · injected transport and clock, so rate-limit paths are tested without a network.

</td>
</tr>
</table>

### What the sandbox says

```text
import socket                           →  import of 'socket' is not allowed
open('/etc/passwd').read()              →  access denied (allowed: /testbed, /tmp/agent)
import random; random._os.system('id')  →  os.system is not allowed in the sandbox
print.__self__                          →  access to '__self__' is not allowed
[0] * (10 ** 9)                         →  MemoryError: memory limit exceeded
while True: pass                        →  Timeout (output + variables kept)

import random; len(random._os.environ)  →  0
```

---

## Quick start

```bash
git clone https://github.com/aminoqr/agent-smith && cd agent-smith
uv sync
uv run pytest -q          # 328 tests, offline, no API key
uv run sandbox            # REPL: try to escape it
```

Add one free key to `.env` (`cp .env.example .env`, then `GROQ_API_KEY=…` or `GEMINI_API_KEY=…`):

```bash
# MBPP: write a function, test it, submit it
uv run python -m agent_mbpp --task-file tests/fixtures/mbpp_sample.json --output solution.json \
  --model-name openai/gpt-oss-120b --provider-url https://api.groq.com/openai/v1

# Fix an issue in a toy repo, no Docker needed
cp -r tests/fixtures/mini_repo /tmp/calc && cd /tmp/calc && git init -q && git add -A && git commit -qm init && cd -
uv run python -m agent_swebench --task-file tests/fixtures/swebench_sample.json --testbed /tmp/calc \
  --output solution.json --model-name openai/gpt-oss-120b --provider-url https://api.groq.com/openai/v1
```

A real SWE-bench task runs the same way without `--testbed`: the task file names a `swebench/sweb.eval.*` image, and the agent pulls it, starts a container, and removes it when done.

---

## Layout

```
agent_smith/
  sandbox/       policy · audit hook · worker · controller · REPL
  llm/           OpenAI-compatible client · key pool · retries
  agent/         loop · budget · extraction · prompts · trace writer
  mcp_client/    sync bridge over the async MCP SDK
  swebench/      executors (local, docker exec) · 9 tools · container lifecycle
agent_mbpp/      MBPP CLI
agent_swebench/  SWE-bench CLI
mcp_tools_*.py   MCP tool servers
benchmarks/      every graded run: solution.json traces + summary.tsv
scripts/         batch runners · re-grader · report generator
```

## Tests

| Area | Tests |
|---|---:|
| Provider layer (retries, rotation, deadlines) | 49 |
| Sandbox policy (imports, builtins, paths, AST) | 44 |
| Code extraction (4 answer formats) | 39 |
| Agent loop, budget, trimming, trace file | 33 |
| SWE-bench tools, against a real git repo | 29 |
| CLIs end to end, `SIGTERM` | 29 |
| Sandbox escape attempts | 23 |
| MCP inside the sandbox | 22 |
| Controller, respawn, timeouts | 19 |
| Runtime and wire protocol | 17 |
| MBPP tool server | 10 |
| Config and models | 8 |
| Container lifecycle (fake `docker`) | 6 |
| **Total** | **328** |

The end-to-end tests drive both CLIs against a scripted local model, so CI needs no API key and no Docker.

---

## Constraints that shaped it

- No agent framework, no RestrictedPython: the loop, sandbox and MCP bridge are written here.
- Free tiers only (8k tokens/minute on Groq, 20 requests/day on some Gemini models), hence key rotation, deadline-bounded retries and context trimming.
- Every `solution.json` is checked by a grader for consistency, so traces record real token counts and timings.
