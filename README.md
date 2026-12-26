<h1 align="center">Patchsmith</h1>

<p align="center"><b>Give it a GitHub issue. It writes Python to investigate the repo, tests its fix in a sandbox, and hands back a patch.</b></p>

<p align="center">
  <img src="https://img.shields.io/badge/SWE--bench-3%2F3%20·%203%20free%20models-2ea44f?style=for-the-badge" alt="SWE-bench 3/3 with 3 free models" />
  <img src="https://img.shields.io/badge/MBPP-43%2F50-2ea44f?style=for-the-badge" alt="MBPP 43/50" />
  <a href="https://github.com/aminoqr/patchsmith/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/aminoqr/patchsmith/tests.yml?branch=main&label=330%20tests&style=for-the-badge" alt="330 tests, CI status" /></a>
  <img src="https://img.shields.io/badge/agent%20frameworks-0-b60205?style=for-the-badge" alt="0 agent frameworks" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.10-3776AB?logo=python&logoColor=white" alt="Python 3.10" />
  <img src="https://img.shields.io/badge/deps-httpx%20·%20pydantic%20·%20mcp-555" alt="3 runtime deps" />
  <img src="https://img.shields.io/badge/source-4.9k%20LOC-informational" alt="4.9k source lines" />
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT" />
</p>

```mermaid
flowchart LR
    I["GitHub issue"] --> P["<b>Patchsmith</b><br/>think · write Python · run · observe"]
    P --> D["git diff"]
    D --> T{"Task's tests<br/>pass?"}
    T -->|"yes"| G["Patch ✅"]
    T -.->|"no: next step"| P
```

---

## Why Python instead of JSON tool calls?

Most agents make the model fill in one JSON form per step. Patchsmith asks for **code**. Tools are ordinary Python functions, so one step can loop, branch and combine results.

<table>
<tr><th>JSON tool calls</th><th>Patchsmith</th></tr>
<tr>
<td>

```json
{"tool": "read_file",
 "args": {"path": "a.py"}}
```
*…wait one round trip, then:*
```json
{"tool": "read_file",
 "args": {"path": "b.py"}}
```

</td>
<td>

```python
for f in ["a.py", "b.py"]:
    print(read_file(f, 1, 40))
print(search_code("def merge"))
```
*one step, three results*

</td>
</tr>
</table>

The model's code runs in a **sandbox written from scratch** (no RestrictedPython). No agent frameworks either: no LangChain, LangGraph, LlamaIndex, smolagents, CrewAI or AutoGen.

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

**SWE-bench Verified**, 3 real GitHub issues, free-tier models only. The grader applies each patch in a fresh container and runs the task's tests.

| Model | sympy‑13480 | sympy‑14711 | xarray‑4629 | Solved |
|:---|:-:|:-:|:-:|:-:|
| Groq · `gpt-oss-120b` | ✅ | ✅ | ✅ | **3/3** |
| Groq · `qwen3.8-27b` | ✅ | ✅ | ✅ | **3/3** |
| Gemini · `3.1-flash-lite` | ✅ | ✅ | ✅ | **3/3** |
| Gemini · `3.5-flash-lite` | ✅ | ❌ | ✅ | 2/3 |
| Groq · `gpt-oss-20b` | – | – | – | 0/3 *(API rejects its replies)* |
| Gemini · `3-flash-preview` | ✅† | ❌ | ❌ | 1/3 *(daily quota, `429`)* |
| Gemini · `3.5-flash` | ✅† | ❌ | ❌ | 1/3 *(daily quota, `429`)* |
| OpenRouter · `nemotron-3-ultra` | ❌ | ❌ | ✅† | 1/3 *(slow; one fix lost to an [agent bug](BENCHMARK_REPORT.md#failure-analysis), since fixed)* |

**MBPP**, 50 tasks with `gpt-oss-120b`: **43 solved**, 23 of them in a single step. All 7 failures ran out of output budget before submitting.

† The run ended on an API error or the deadline, and the agent submitted its current diff as a fallback; the grader accepted it. The model did not call `final_answer` itself.

Three issues is a smoke test, not a leaderboard. The agent can also run the task's own tests while it works, which official SWE-bench runs keep hidden, so do not compare these with leaderboard scores. [**BENCHMARK_REPORT.md**](BENCHMARK_REPORT.md) has the per-task numbers, provider reliability, failure analysis and two ablations.

---

## Under the hood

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

| | |
|---|---|
| 🔒 **Sandbox** | AST denylist · import allowlist · path guard · [PEP 578](https://peps.python.org/pep-0578/) audit hook · memory/CPU limits · hard kill and respawn · empty environment. 23 escape tests. |
| 🛠 **9 repo tools** | `read_file` · `edit_file` · `search_code` · `run_tests` · `get_patch` · and four more, over `docker exec`. `edit_file` needs exactly one match and rejects edits that break Python syntax. |
| 🔁 **Agent loop** | Token budget checked before every call · old observations trimmed to fit free-tier limits · an empty patch is refused · a patch retyped by the model is replaced with the repo's real diff · `solution.json` written after every step. |
| 🌐 **Providers** | Any OpenAI-compatible API · multi-key rotation · `Retry-After` · deadline-bounded backoff. |
| 🧹 **Containers** | One per task, removed on exit, on `SIGTERM`, or by the next run if the owner died. |

What the sandbox says when the model misbehaves:

```text
import socket                           →  import of 'socket' is not allowed
open('/etc/passwd').read()              →  access denied
import random; random._os.system('id')  →  os.system is not allowed in the sandbox
[0] * (10 ** 9)                         →  MemoryError: memory limit exceeded
while True: pass                        →  Timeout (output + variables kept)
```

---

## Try it

```bash
git clone https://github.com/aminoqr/patchsmith && cd patchsmith
uv sync
uv run pytest -q          # 330 tests, offline, no API key needed
uv run sandbox            # REPL: try to escape the sandbox
```

**Watch it fix a bug** (about 20 seconds, no Docker). Put a free [Groq key](https://console.groq.com/keys) in `.env` (`cp .env.example .env`, then `GROQ_API_KEY=…`):

```bash
scripts/demo.sh
```

It gives the agent a small package where `format_duration(3600)` returns `'60m'`, then prints the patch and the tests before and after:

```diff
     for name, size in UNITS:
-        if seconds > size:
+        if seconds >= size:
```
```text
Tests before:  7 failed, 3 passed
Tests after:   10 passed
```

**Run a real SWE-bench issue** (needs Docker, downloads the task's image):

```bash
uv run --script scripts/fetch_swebench_task.py sympy__sympy-13480 --output task.json
uv run python -m agent_swebench --task-file task.json --output solution.json
```

Patchsmith starts the container and removes it when done. Other SWE-bench Verified IDs use the same format; the three in the table are the ones tested.

**Write and test one function** (MBPP):

```bash
uv run python -m agent_mbpp --task-file tests/fixtures/mbpp_sample.json --output solution.json
```

Other providers: add `--model-name` and `--provider-url` to any of these. [`configs/providers.json`](configs/providers.json) lists the ones already set up.

---

## Layout

```
patchsmith/
  sandbox/       policy · audit hook · worker · controller · REPL
  llm/           OpenAI-compatible client · key pool · retries
  agent/         loop · budget · answer parsing · prompts · trace writer
  mcp_client/    sync bridge over the async MCP SDK
  swebench/      executors (local, docker exec) · 9 tools · container lifecycle
agent_swebench/  SWE-bench CLI          agent_mbpp/   MBPP CLI
mcp_tools_*.py   MCP tool servers       benchmarks/   every graded run, as traces
examples/        the demo repo and its issue
tests/           330 tests, including a scripted local model so CI needs no API key or Docker
```

MIT licensed.
