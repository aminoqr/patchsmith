<h1 align="center">Patchsmith</h1>

<p align="center"><b>Give it a GitHub issue. It writes Python to investigate the repo, runs the tests, and hands back a patch.</b></p>

<p align="center">
  <img src="https://img.shields.io/badge/SWE--bench-3%2F3%20·%203%20free%20models-2ea44f?style=for-the-badge" alt="SWE-bench 3/3 with 3 free models" />
  <img src="https://img.shields.io/badge/MBPP-110%2F119-2ea44f?style=for-the-badge" alt="MBPP 110/119" />
  <a href="https://github.com/aminoqr/patchsmith/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/aminoqr/patchsmith/tests.yml?branch=main&label=376%20tests&style=for-the-badge" alt="376 tests, CI status" /></a>
  <img src="https://img.shields.io/badge/agent%20frameworks-0-b60205?style=for-the-badge" alt="0 agent frameworks" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.10-3776AB?logo=python&logoColor=white" alt="Python 3.10" />
  <img src="https://img.shields.io/badge/deps-httpx%20·%20pydantic%20·%20mcp-555" alt="3 runtime deps" />
  <img src="https://img.shields.io/badge/source-5.5k%20LOC-informational" alt="5.5k source lines" />
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT" />
</p>

<p align="center">
  <img src="docs/demo.gif" width="820" alt="Terminal recording: the agent finds a bug in format_duration, edits one line, and the tests go from 7 failed to 10 passed" />
</p>
<p align="center"><sub>A real run with <code>qwen3.8-27b</code> on Groq's free tier. Only the timing is edited.</sub></p>

## Try it

Needs [uv](https://docs.astral.sh/uv/) and a free [Groq key](https://console.groq.com/keys). No Docker.

```bash
git clone https://github.com/aminoqr/patchsmith && cd patchsmith
cp .env.example .env      # then set GROQ_API_KEY
scripts/demo.sh           # watch it fix the bug above
```

```bash
uv run sandbox            # try to escape the sandbox, no key needed
uv run pytest -q          # 376 tests, offline
```

<details>
<summary><b>Run it on a real SWE-bench issue</b> (needs Docker)</summary>

```bash
uv run --script scripts/fetch_swebench_task.py sympy__sympy-13480 --output task.json
uv run python -m agent_swebench --task-file task.json --output solution.json
```

It pulls the task's image (about 4 GB for this one), starts a container and removes it when done. Other SWE-bench Verified IDs use the same format; the three in the results table are the ones tested.

</details>

<details>
<summary><b>Other commands and providers</b></summary>

Write and test one function (MBPP):

```bash
uv run python -m agent_mbpp --task-file tests/fixtures/mbpp_sample.json --output solution.json
```

Without flags, the agent starts with `gemini-3.1-flash-lite` if you have a Gemini key and moves to the next model when a quota runs out. To pin one model, add `--model-name` and `--provider-url` to any command, including the demo. [`configs/providers.json`](configs/providers.json) lists the providers already set up.

</details>

---

## How it works

```mermaid
flowchart LR
    I["GitHub issue"] --> P["<b>Patchsmith</b><br/>think · write Python · run · observe"]
    P --> D["git diff"]
    D --> T{"Task's tests<br/>pass?"}
    T -->|"yes"| G["Patch ✅"]
    T -.->|"no: next step"| P
```

### Why Python instead of JSON tool calls?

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

## A real bug in SymPy, fixed in 5 steps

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

**SWE-bench Verified**, 3 real GitHub issues, free-tier models only. Each patch is graded in a fresh container.

| Model | sympy‑13480 | sympy‑14711 | xarray‑4629 | Solved |
|:---|:-:|:-:|:-:|:-:|
| Groq · `gpt-oss-120b` | ✅ | ✅ | ✅ | **3/3** |
| Groq · `qwen3.8-27b` | ✅ | ✅ | ✅ | **3/3** |
| Gemini · `3.1-flash-lite` | ✅ | ✅ | ✅ | **3/3** |
| Gemini · `3.5-flash-lite` | ✅ | ❌ | ✅ | 2/3 |

The default model, `gemini-3.1-flash-lite`, then solved **7 of 7** more issues from django, scikit-learn and sympy, four of them picked at random.

Four more models solved 0 or 1 of 3, held back by daily quotas, an API that rejected the replies, or slow responses plus an agent bug that is now fixed. [**The full report**](BENCHMARK_REPORT.md) covers all 8, with failure analysis and two ablations.

**MBPP**, 119 short tasks with `gemini-3.1-flash-lite`: **110 solved** (92%). A later prompt fix raised 40 new tasks from 34 to **38 solved**.

> A handful of easy issues is a smoke test. The agent can also run the task's own tests while it works, which official SWE-bench runs keep hidden, so these are not leaderboard scores.

---

## Under the hood

```mermaid
flowchart LR
    subgraph host["Host"]
        L["Agent loop"]
        P["LLM client<br/>key rotation · retries"]
        W["Sandbox worker<br/>audit hook · kernel rules"]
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
| 🔒 **Sandbox** | Import allowlist · filtered module copies · AST denylist · path guard · [PEP 578](https://peps.python.org/pep-0578/) audit hook · memory and time limits · empty environment. Below all of that, **seccomp and Landlock** rules in the Linux kernel, in case a trick gets past Python. 49 escape tests. |
| 🛠 **9 repo tools** | `read_file` · `edit_file` · `search_code` · `run_tests` · `get_patch` · and four more, over `docker exec` into a container with no network. `edit_file` needs exactly one match and rejects edits that break Python syntax. |
| 🔁 **Agent loop** | Token budget checked before every call · old observations trimmed to fit free-tier limits · an empty patch is refused · a patch retyped by the model is replaced with the repo's real diff · `solution.json` written after every step. |
| 🌐 **Providers** | Any OpenAI-compatible API · one key from any provider is enough · switches model mid-task when a quota runs out · multi-key rotation · `Retry-After` · deadline-bounded backoff. |
| 🧹 **Containers** | One per task, removed on exit, on `SIGTERM`, or by the next run if the owner died. |

What the sandbox says when the model misbehaves:

```text
import socket                           →  import of 'socket' is not allowed
open('/etc/passwd').read()              →  access denied
import random; random._os.system('id')  →  module 'random' has no attribute '_os'
[0] * (10 ** 9)                         →  MemoryError: memory limit exceeded
while True: pass                        →  Timeout (output + variables kept)
```

---

<details>
<summary><b>Project layout</b></summary>

```
patchsmith/
  sandbox/       policy · module copies · audit hook · kernel rules · worker · controller · REPL
  llm/           OpenAI-compatible client · key pool · retries · model fallback
  agent/         loop · budget · answer parsing · prompts · trace writer
  mcp_client/    sync bridge over the async MCP SDK
  swebench/      executors (local, docker exec) · 9 tools · container lifecycle
agent_swebench/  SWE-bench CLI          agent_mbpp/   MBPP CLI
mcp_tools_*.py   MCP tool servers       benchmarks/   every graded run, as traces
examples/        the demo repo and its issue
tests/           376 tests, including a scripted local model so CI needs no API key or Docker
```

</details>

MIT licensed.
