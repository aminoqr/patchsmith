"""`python -m agent_swebench` end to end, without Docker or API keys.

`--testbed` points the tools at a local git checkout of tests/fixtures/mini_repo
instead of a container, and a scripted local provider plays the model. The
path is otherwise the real one: the MCP tool server, the sandbox worker, the
loop, the patch check and the output file.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from agent_smith.mcp_client.bridge import MCPBridge
from agent_smith.models import SolutionOutput
from test_agent_mbpp_cli import KEY_VARIABLE, ScriptedProvider

ROOT = Path(__file__).resolve().parent.parent
TASK = ROOT / "tests" / "fixtures" / "swebench_sample.json"
MINI_REPO = ROOT / "tests" / "fixtures" / "mini_repo"
NINE_TOOLS = {
    "read_file", "edit_file", "list_files", "search_code",
    "search_function_or_class_definition_in_code", "find_references",
    "run_tests", "get_patch", "run_command",
}


@pytest.fixture
def repo(tmp_path) -> Path:
    root = tmp_path / "repo"
    shutil.copytree(MINI_REPO, root)
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "base"]):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=root, check=True)
    return root


@pytest.fixture
def provider(request, tmp_path):
    running = ScriptedProvider(tmp_path, getattr(request, "param", "swebench"))
    try:
        yield running
    finally:
        running.stop()


def run_cli(provider, tmp_path, repo, *extra):
    output = tmp_path / "solution.json"
    done = subprocess.run(
        [
            sys.executable, "-m", "agent_swebench",
            "--task-file", str(TASK),
            "--output", str(output),
            "--providers", str(provider.catalogue),
            "--env-file", str(tmp_path / "no-such.env"),
            "--testbed", str(repo),
            *extra,
        ],
        cwd=ROOT, capture_output=True, text=True, timeout=180,
        env={**os.environ, KEY_VARIABLE: "scripted-key-0001"},
    )
    return done, SolutionOutput.model_validate_json(output.read_text())


def test_the_cli_fixes_the_repo_and_submits_a_git_diff(provider, tmp_path, repo):
    done, solution = run_cli(provider, tmp_path, repo)

    assert done.returncode == 0, done.stderr
    assert solution.success is True and solution.error is None
    assert solution.benchmark == "swebench" and solution.task_id == "mini__calc-1"
    assert solution.solution.startswith("diff --git a/calc/core.py b/calc/core.py")
    assert "+    return b + a" in solution.solution
    assert solution.iterations == 3
    assert "core.py:4 def add(a, b):" in solution.steps[0].sandbox_output
    assert "Test run finished: 2 passed" in solution.steps[2].sandbox_output
    assert "search_function_or_class_definition_in_code" in solution.system_prompt
    # The tools print real paths, so the prompt must name the same root they do.
    assert f"real repository at {repo.resolve()}." in solution.system_prompt
    assert "open() cannot see /testbed" not in solution.system_prompt
    assert f"{repo.resolve()}/calc/core.py:4" in solution.steps[0].sandbox_output


@pytest.mark.parametrize("provider", ["submit-empty"], indirect=True)
def test_an_empty_patch_is_refused_not_counted_as_success(provider, tmp_path, repo):
    done, solution = run_cli(provider, tmp_path, repo)

    assert done.returncode == 0, done.stderr
    assert solution.success is False
    assert "final_answer() was refused: the patch is empty" in solution.steps[0].sandbox_output
    assert solution.solution == ""


def test_running_out_of_steps_submits_the_diff_as_a_best_effort_patch(provider, tmp_path, repo):
    done, solution = run_cli(provider, tmp_path, repo, "--max-iterations", "2")

    assert done.returncode == 0, done.stderr
    assert solution.success is False
    assert "+    return b + a" in solution.solution
    assert "best-effort patch" in solution.error


def test_hidden_tools_are_not_offered_to_the_model(provider, tmp_path, repo):
    _done, solution = run_cli(provider, tmp_path, repo, "--hide-tools", "find_references,list_files")
    assert "find_references(" not in solution.system_prompt
    assert "list_files(" not in solution.system_prompt
    assert "read_file(" in solution.system_prompt


def test_the_tool_server_reads_testbed_path_like_the_grader_sets_it(repo):
    env = {**os.environ, "TESTBED_PATH": str(repo)}
    with MCPBridge().connect_stdio(f"{sys.executable} {ROOT / 'mcp_tools_swebench.py'}", env=env) as bridge:
        assert {spec.name for spec in bridge.list_tools()} == NINE_TOOLS
        found = bridge.invoke("call_tool", {"name": "search_code", "arguments": {"pattern": "def double"}})
        assert found == f"{repo}/calc/util.py:4 def double(x):"
        lines = bridge.invoke("call_tool", {"name": "read_file", "arguments": {"filepath": "calc/util.py", "start_line": 4, "end_line": 5}})
        assert lines == "4: def double(x):\n5:     return add(x, x)"
        assert json.loads(bridge.invoke("list_resources", {})) == ["swebench://task"]


def test_testbed_path_reaches_the_server_without_leaking_other_variables(repo, monkeypatch):
    monkeypatch.setenv("TESTBED_PATH", str(repo))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_must_not_leak")
    with MCPBridge().connect_stdio(f"{sys.executable} {ROOT / 'mcp_tools_swebench.py'}") as bridge:
        found = bridge.invoke("call_tool", {"name": "search_code", "arguments": {"pattern": "def double"}})
        assert found.startswith(f"{repo}/calc/util.py:4")
        echoed = bridge.invoke("call_tool", {"name": "run_command", "arguments": {"command": "echo ${GROQ_API_KEY:-unset}"}})
        assert "gsk_must_not_leak" not in echoed and "unset" in echoed


def test_the_container_prompt_still_names_testbed():
    from agent_smith.agent.prompts import build_swebench_system_prompt

    prompt = build_swebench_system_prompt("MANUAL", 30)
    assert "real repository at /testbed." in prompt
    assert "open() cannot see /testbed" in prompt and "{repo}" not in prompt
