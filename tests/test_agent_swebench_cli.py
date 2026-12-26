"""`python -m agent_swebench` end to end, without Docker or API keys.

`--testbed` points the tools at a local git checkout of examples/durations_repo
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

from patchsmith.mcp_client.bridge import MCPBridge
from patchsmith.models import SolutionOutput
from test_agent_mbpp_cli import KEY_VARIABLE, ScriptedProvider

ROOT = Path(__file__).resolve().parent.parent
TASK = ROOT / "examples" / "durations_task.json"
EXAMPLE_REPO = ROOT / "examples" / "durations_repo"
NINE_TOOLS = {
    "read_file", "edit_file", "list_files", "search_code",
    "search_function_or_class_definition_in_code", "find_references",
    "run_tests", "get_patch", "run_command",
}


@pytest.fixture
def repo(tmp_path) -> Path:
    root = tmp_path / "repo"
    shutil.copytree(EXAMPLE_REPO, root, ignore=shutil.ignore_patterns("__pycache__"))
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
    assert solution.benchmark == "swebench" and solution.task_id == "example__durations-1"
    assert solution.solution.startswith("diff --git a/durations/core.py b/durations/core.py")
    assert "+        if seconds >= size:" in solution.solution
    assert solution.iterations == 3
    assert "core.py:7 def format_duration(seconds):" in solution.steps[0].sandbox_output
    assert "Test run finished: 10 passed" in solution.steps[2].sandbox_output
    assert "search_function_or_class_definition_in_code" in solution.system_prompt
    # The tools print real paths, so the prompt must name the same root they do.
    assert f"real repository at {repo.resolve()}." in solution.system_prompt
    assert "open() cannot see /testbed" not in solution.system_prompt
    assert f"{repo.resolve()}/durations/core.py:7" in solution.steps[0].sandbox_output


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
    assert "+        if seconds >= size:" in solution.solution
    assert "best-effort patch" in solution.error


@pytest.mark.parametrize("provider", ["retyped-patch"], indirect=True)
def test_a_patch_typed_from_memory_is_replaced_by_the_repository_diff(provider, tmp_path, repo):
    done, solution = run_cli(provider, tmp_path, repo)

    assert done.returncode == 0, done.stderr
    # The un-printed get_patch() is shown whole, not cut in the middle...
    assert "output truncated" not in solution.steps[1].sandbox_output
    assert "+        if seconds >= size:" in solution.steps[1].sandbox_output
    # ...and the wrong diff the model typed anyway is not what gets submitted.
    assert solution.success is True
    assert "+        if seconds >= size:" in solution.solution
    assert "not the repository's diff" in solution.error


def test_hidden_tools_are_not_offered_to_the_model(provider, tmp_path, repo):
    _done, solution = run_cli(provider, tmp_path, repo, "--hide-tools", "find_references,list_files")
    assert "find_references(" not in solution.system_prompt
    assert "list_files(" not in solution.system_prompt
    assert "read_file(" in solution.system_prompt


def test_the_tool_server_reads_testbed_path_like_the_grader_sets_it(repo):
    env = {**os.environ, "TESTBED_PATH": str(repo)}
    with MCPBridge().connect_stdio(f"{sys.executable} {ROOT / 'mcp_tools_swebench.py'}", env=env) as bridge:
        assert {spec.name for spec in bridge.list_tools()} == NINE_TOOLS
        found = bridge.invoke("call_tool", {"name": "search_code", "arguments": {"pattern": "def parse_duration"}})
        assert found == f"{repo}/durations/core.py:19 def parse_duration(text):"
        lines = bridge.invoke("call_tool", {"name": "read_file", "arguments": {"filepath": "durations/core.py", "start_line": 19, "end_line": 20}})
        assert lines == "19: def parse_duration(text):\n20:     \"\"\"'1h30m' -> 5400.\"\"\""
        assert json.loads(bridge.invoke("list_resources", {})) == ["swebench://task"]


def test_testbed_path_reaches_the_server_without_leaking_other_variables(repo, monkeypatch):
    monkeypatch.setenv("TESTBED_PATH", str(repo))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_must_not_leak")
    with MCPBridge().connect_stdio(f"{sys.executable} {ROOT / 'mcp_tools_swebench.py'}") as bridge:
        found = bridge.invoke("call_tool", {"name": "search_code", "arguments": {"pattern": "def parse_duration"}})
        assert found.startswith(f"{repo}/durations/core.py:19")
        echoed = bridge.invoke("call_tool", {"name": "run_command", "arguments": {"command": "echo ${GROQ_API_KEY:-unset}"}})
        assert "gsk_must_not_leak" not in echoed and "unset" in echoed


def test_the_container_prompt_still_names_testbed():
    from patchsmith.agent.prompts import build_swebench_system_prompt

    prompt = build_swebench_system_prompt("MANUAL", 30)
    assert "real repository at /testbed." in prompt
    assert "open() cannot see /testbed" in prompt and "{repo}" not in prompt


def test_progress_shows_the_code_of_each_step(provider, tmp_path, repo):
    done, _solution = run_cli(provider, tmp_path, repo)
    assert "step 2/30" in done.stderr
    assert '      print(edit_file("durations/core.py"' in done.stderr
    assert "Processing request" not in done.stderr


def test_the_code_preview_is_short_and_says_what_it_left_out():
    from agent_swebench.__main__ import preview_code

    assert preview_code("") == ["(no code in this reply)"]
    assert preview_code("a\n\nb") == ["a", "b"]
    assert preview_code("\n".join("abcdef"))[-1] == "… 2 more lines"
    assert len(preview_code("x" * 500)[0]) == 92
