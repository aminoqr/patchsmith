"""The nine SWE-bench tools against a real (temporary) git repository."""
import shutil
import subprocess
from pathlib import Path

import pytest

from patchsmith.swebench.executor import LocalExecutor
from patchsmith.swebench.tools import Toolbox, summarize_tests

MINI_REPO = Path(__file__).parent / "fixtures" / "mini_repo"


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=root, check=True, capture_output=True,
    )


@pytest.fixture
def repo(tmp_path) -> Path:
    root = tmp_path / "repo"
    shutil.copytree(MINI_REPO, root)
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "base")
    return root


@pytest.fixture
def tools(repo) -> Toolbox:
    return Toolbox(LocalExecutor(str(repo)))


# ----- paths ------------------------------------------------------------

def test_paths_accept_relative_testbed_and_absolute_forms(tools, repo):
    assert tools.resolve("calc/core.py") == f"{repo}/calc/core.py"
    assert tools.resolve("/testbed/calc/core.py") == f"{repo}/calc/core.py"
    assert tools.resolve(f"{repo}/calc/core.py") == f"{repo}/calc/core.py"
    assert tools.resolve("/testbed") == str(repo)


@pytest.mark.parametrize("escape", ["../outside.txt", "/etc/passwd", "calc/../../x"])
def test_paths_outside_the_repo_are_refused(tools, escape):
    assert tools.read_file(escape).startswith("Error:")
    assert "outside the repository" in tools.read_file(escape)


# ----- read_file ----------------------------------------------------------

def test_read_file_numbers_lines_like_cat_n(tools):
    assert tools.read_file("calc/core.py", 4, 5) == "4: def add(a, b):\n5:     return a + b"


def test_read_file_reports_a_range_past_the_end(tools):
    assert "has only" in tools.read_file("calc/util.py", 50, 60)


def test_read_file_on_a_directory_points_to_list_files(tools):
    assert "list_files" in tools.read_file("calc")


def test_read_file_caps_long_files(tools, repo):
    (repo / "big.txt").write_text("\n".join(f"line {n}" for n in range(1, 1001)))
    out = tools.read_file("big.txt")
    assert out.splitlines()[0] == "1: line 1"
    assert "showing lines 1-250 of 1000" in out


# ----- edit_file ----------------------------------------------------------

def test_edit_file_replaces_exactly_one_occurrence(tools, repo):
    out = tools.edit_file("calc/core.py", "    return a + b", "    return b + a")
    assert out.startswith("Edited")
    assert "5:     return b + a" in out
    assert "return b + a" in (repo / "calc/core.py").read_text()


def test_edit_file_refuses_an_ambiguous_match(tools, repo):
    before = (repo / "calc/core.py").read_text()
    out = tools.edit_file("calc/core.py", "return", "yield")
    assert "occurs 3 times" in out and "lines 5, 9, 17" in out
    assert (repo / "calc/core.py").read_text() == before


def test_edit_file_points_at_a_near_miss(tools):
    out = tools.edit_file("calc/core.py", "def add(a, b):\n  return a + b", "def add(a, b):\n  return 0")
    assert "not found" in out
    assert "first line appears at line 4" in out


def test_edit_file_rejects_an_edit_that_breaks_python(tools, repo):
    before = (repo / "calc/core.py").read_text()
    out = tools.edit_file("calc/core.py", "def add(a, b):", "def add(a, b)")
    assert "edit NOT applied" in out and "SyntaxError" in out
    assert (repo / "calc/core.py").read_text() == before


def test_edit_file_creates_a_new_file_with_empty_old_str(tools, repo):
    assert tools.edit_file("calc/extra.py", "", "VALUE = 1\n").startswith("Created")
    assert (repo / "calc/extra.py").read_text() == "VALUE = 1\n"


# ----- list_files -----------------------------------------------------------

def test_list_files_is_recursive_and_skips_git(tools, repo):
    out = tools.list_files(".", "*.py").splitlines()
    assert f"{repo}/calc/core.py" in out
    assert f"{repo}/tests/test_core.py" in out
    assert not any("/.git/" in line for line in out)


def test_list_files_reports_no_match(tools):
    assert tools.list_files("calc", "*.rs").startswith("No files matching")


# ----- search_code ------------------------------------------------------------

def test_search_code_prints_path_line_and_content(tools, repo):
    out = tools.search_code("def add", "*.py")
    assert out == f"{repo}/calc/core.py:4 def add(a, b):"


def test_search_code_accepts_regex_and_falls_back_on_invalid_regex(tools):
    assert "core.py:12 class Calculator:" in tools.search_code(r"class \w+:", "*.py")
    assert "plain text" in tools.search_code("add(", "*.py")


def test_search_code_reports_no_match(tools):
    assert tools.search_code("does_not_exist_anywhere").startswith("No matches")


# ----- definitions and references ----------------------------------------------

def test_definition_search_finds_functions_and_classes(tools, repo):
    assert tools.search_function_or_class_definition_in_code("add") == f"{repo}/calc/core.py:4 def add(a, b):"
    assert tools.search_function_or_class_definition_in_code("Calculator").endswith("class Calculator:")


def test_find_references_matches_whole_words_only(tools, repo):
    out = tools.find_references("add", "calc/core.py", 4)
    assert f"{repo}/calc/util.py:5 return add(x, x)" in out
    assert f"{repo}/calc/core.py:16 result = add(result, value)" in out
    assert "def add" not in out          # the definition is not a reference
    assert "rename" not in out           # whole words only


def test_find_references_flags_a_wrong_definition_site(tools):
    assert "does not appear on line 1" in tools.find_references("add", "calc/core.py", 1)


# ----- execution tools -----------------------------------------------------------

def test_get_patch_is_a_git_diff_of_the_edits(tools):
    assert tools.get_patch() == ""
    tools.edit_file("calc/core.py", "    return a + b", "    return a + b + 0")
    patch = tools.get_patch()
    assert patch.startswith("diff --git a/calc/core.py b/calc/core.py")
    assert "+    return a + b + 0" in patch


def test_run_command_reports_exit_code_stdout_and_stderr(tools):
    out = tools.run_command("echo hi; echo oops >&2; exit 3")
    assert out.splitlines()[0] == "exit_code: 3"
    assert "stdout:\nhi" in out and "stderr:\noops" in out


def test_run_command_times_out(tools):
    assert "timed out after 1 s" in tools.run_command("sleep 5", timeout=1)


def test_run_command_refuses_a_workdir_outside_the_repo(tools):
    assert "outside the repository" in tools.run_command("pwd", workdir="/etc")


def test_run_tests_without_an_eval_script_runs_pytest(tools):
    out = tools.run_tests()
    assert out.startswith("Test run finished: 2 passed")


def test_run_tests_runs_the_eval_script_and_keeps_the_test_section(repo):
    script = "echo noisy setup\necho '>>>>> Start Test Output'\necho 'FAILED tests/x.py::t'\necho '>>>>> End Test Output'\nexit 1\n"
    tools = Toolbox(LocalExecutor(str(repo)), eval_script=script)
    out = tools.run_tests()
    assert "FAILED tests/x.py::t" in out
    assert "noisy setup" not in out


def test_summarize_tests_reports_a_timeout():
    assert summarize_tests("", 124, timed_out=True).startswith("Test run finished: timed out")


def test_summarize_tests_reads_the_runner_summary_and_drops_warnings():
    output = "\n".join([
        "setup noise", ">>>>> Start Test Output",
        "/x/basic.py:3: DeprecationWarning: old import", "  from collections import Mapping",
        "test_sinh ok", "test_coth E",
        "NameError: name 'cotm' is not defined",
        "= tests finished: 44 passed, 1 exceptions, in 1.2 seconds =",
        ">>>>> End Test Output",
    ])
    out = summarize_tests(output, 0)
    assert out.startswith("Test run finished: tests finished: 44 passed, 1 exceptions")
    assert "test_coth E" in out and "NameError: name 'cotm'" in out
    assert "DeprecationWarning" not in out and "Mapping" not in out


# ----- the repository path as the caller may write it -----------------------

@pytest.mark.parametrize("spelling", ["dots", "symlink"])
def test_paths_may_be_written_the_way_testbed_path_was(repo, tmp_path, spelling):
    if spelling == "dots":
        given = f"{tmp_path}/other/../repo"
    else:
        given = f"{tmp_path}/link"
        Path(given).symlink_to(repo)
    tools = Toolbox(LocalExecutor(given))
    assert tools.resolve(f"{given}/calc/core.py") == f"{repo}/calc/core.py"
    assert tools.resolve(given) == str(repo)
    assert "def add" in tools.read_file(f"{given}/calc/core.py")
    assert "outside the repository" in tools.read_file(f"{given}/../secret.txt")
