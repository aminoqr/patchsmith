"""MCP server exposing the nine SWE-bench tools.

Where the tools act:
* `--container ID`: inside that running container, on /testbed (the agent's case).
* otherwise `TESTBED_PATH` (or `--testbed`): a repository on this machine. The
  grader sets `TESTBED_PATH` when it tests each tool in isolation.

The model's code never touches the repository directly. It runs in the host
sandbox (no file access to the repo, no network, no processes) and reaches the
repository only through these tools, which this separate process executes.

In stdio mode stdout belongs to the protocol, so nothing here may print.
"""
import argparse
import json
import os
from pathlib import Path
from typing import Optional

from mcp.server.fastmcp import FastMCP

from patchsmith.swebench.executor import DockerExecutor, LocalExecutor
from patchsmith.swebench.tools import Toolbox

mcp = FastMCP(
    "patchsmith-swebench",
    instructions="Tools for fixing a GitHub issue in the repository at /testbed.",
    log_level="WARNING",  # one INFO line per tool call would bury the agent's own progress
)

_toolbox: Optional[Toolbox] = None
_task: dict = {}


def toolbox() -> Toolbox:
    """The tools, built on first use from the environment if main() did not."""
    global _toolbox
    if _toolbox is None:
        _toolbox = Toolbox(LocalExecutor(os.environ.get("TESTBED_PATH") or os.getcwd()))
    return _toolbox


@mcp.tool()
def read_file(filepath: str, start_line: Optional[int] = None, end_line: Optional[int] = None) -> str:
    """Read a file with line numbers ("N: line"); optional 1-based line range."""
    return toolbox().read_file(filepath, start_line, end_line)


@mcp.tool()
def edit_file(filepath: str, old_str: str, new_str: str) -> str:
    """Replace the one exact occurrence of old_str with new_str (old_str='' creates a file)."""
    return toolbox().edit_file(filepath, old_str, new_str)


@mcp.tool()
def list_files(directory: str = ".", pattern: str = "*") -> str:
    """List files under a directory, recursively, whose name matches a glob pattern."""
    return toolbox().list_files(directory, pattern)


@mcp.tool()
def search_code(pattern: str, file_pattern: str = "*") -> str:
    """grep -E the repository; results as "/abs/path:line content"."""
    return toolbox().search_code(pattern, file_pattern)


@mcp.tool()
def search_function_or_class_definition_in_code(name: str) -> str:
    """Find where a function or class is defined, in the search_code format."""
    return toolbox().search_function_or_class_definition_in_code(name)


@mcp.tool()
def find_references(name: str, filepath: Optional[str] = None, line: Optional[int] = None) -> str:
    """Find whole-word uses of a symbol in Python files, in the search_code format."""
    return toolbox().find_references(name, filepath, line)


@mcp.tool()
def run_tests() -> str:
    """Run the task's evaluation script and summarize which tests fail."""
    return toolbox().run_tests()


@mcp.tool()
def get_patch() -> str:
    """The unified diff of all changes so far (git -c core.fileMode=false diff)."""
    return toolbox().get_patch()


@mcp.tool()
def run_command(command: str, workdir: str = "/testbed", timeout: int = 120) -> str:
    """Run a shell command; returns exit code, stdout and stderr."""
    return toolbox().run_command(command, workdir, timeout)


@mcp.resource("swebench://task")
def task_statement() -> str:
    """The issue being solved, as given in the task file."""
    if not _task:
        return "No task file was given to this server."
    return f"{_task.get('repo', '')} {_task.get('instance_id', '')}\n\n{_task.get('problem_statement', '')}"


@mcp.prompt()
def solve_issue(problem_statement: str) -> str:
    """A ready-made instruction for one SWE-bench issue."""
    return (
        "Fix this issue in the repository at /testbed:\n"
        f"{problem_statement}\n"
        "Locate the code, read it, make the smallest correct edit, run the tests, "
        "then submit with final_answer(get_patch())."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="SWE-bench tools over MCP.")
    parser.add_argument("--container", default=None, help="run the tools inside this container")
    parser.add_argument("--testbed", default=None, help="local repository (default: $TESTBED_PATH)")
    parser.add_argument("--task-file", default=None, help="SWEBenchTaskInput JSON (eval script, issue)")
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()

    global _toolbox, _task
    if args.task_file:
        _task = json.loads(Path(args.task_file).read_text())
    if args.container:
        executor = DockerExecutor(args.container)
    else:
        executor = LocalExecutor(args.testbed or os.environ.get("TESTBED_PATH") or os.getcwd())
    _toolbox = Toolbox(executor, eval_script=_task.get("eval_script", ""))

    if args.transport == "http":
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        mcp.run(transport="streamable-http")
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
