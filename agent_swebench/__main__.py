"""`uv run python -m agent_swebench --task-file ... --output ...`

One SWE-bench task, end to end:

    container (task image) <- docker exec <- MCP tool server <- sandbox <- agent loop

The agent loop, the sandbox and the MCP bridge are the same ones MBPP uses.
What changes is the tool server, the prompt and the budget. The model's code
runs in the host sandbox (no network, no file access, no processes); it reaches
the repository only through the tools, which act inside the container.

Contract with the grader (same as MBPP): a `solution.json` is always written and
the exit code is 0 once the task file was read. The container is removed on
every exit path, including SIGTERM.
"""
import argparse
import shlex
import signal
import sys
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from patchsmith.agent import Agent, SolutionWriter
from patchsmith.agent.output import build_solution
from patchsmith.agent.prompts import build_swebench_system_prompt, build_swebench_task_message
from patchsmith.config import ConfigError, load_env_file, load_json_model
from patchsmith.llm import FallbackClient, KeyPool, OpenAICompatibleClient, choose_models, load_providers
from patchsmith.mcp_client.bridge import MCPBridge, MCPError
from patchsmith.models import AgentConfig, SandboxConfig, SolutionOutput, SWEBenchTaskInput
from patchsmith.sandbox.controller import Sandbox
from patchsmith.sandbox.manual import build_manual
from patchsmith.swebench.container import ContainerError, TaskContainer
from patchsmith.swebench.executor import DockerExecutor, ExecutorError, LocalExecutor
from patchsmith.swebench.tools import Toolbox

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TOOL_SERVER = PROJECT_ROOT / "mcp_tools_swebench.py"
#: run_tests may take up to 600 s inside the container; the bridge must outwait it.
MCP_CALL_TIMEOUT = 700
PATCH_MARKERS = ("diff --git", "@@")


class Terminated(SystemExit):
    """SIGTERM arrived. Raised in the main thread so `finally` blocks still run."""


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse(argv)
    load_env_file(args.env_file)
    writer = SolutionWriter(args.output)

    try:
        task = load_json_model(args.task_file, SWEBenchTaskInput)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    task_id = task.instance_id
    try:
        agent_config, client = _build(args)
    except ConfigError as exc:
        return _give_up(writer, task_id, f"configuration error: {exc}")

    signal.signal(signal.SIGTERM, _terminate)

    container: Optional[TaskContainer] = None
    bridge: Optional[MCPBridge] = None
    toolbox: Optional[Toolbox] = None
    try:
        if args.testbed:
            executor = LocalExecutor(args.testbed)
            where = ["--testbed", executor.root]
        else:
            container = TaskContainer(task.docker_image, task_id)
            container_id = container.start()
            executor = DockerExecutor(container_id)
            where = ["--container", container_id]
            _say(args.quiet, f"container {container_id[:12]} started from {task.docker_image}")
        toolbox = Toolbox(executor, eval_script=task.eval_script)

        server = [sys.executable, str(TOOL_SERVER), "--task-file", str(Path(args.task_file).resolve()), *where]
        bridge = MCPBridge(call_timeout=MCP_CALL_TIMEOUT).connect_stdio(shlex.join(server))
        with Sandbox(_sandbox_config(args), bridge, hide_tools=args.hide_tools) as sandbox:
            manual = build_manual(sandbox.config, sandbox.tool_specs, mcp_connected=True)
            system_prompt = build_swebench_system_prompt(
                manual, agent_config.max_iterations, repo_root=executor.root,
            )
            agent = Agent(
                client, sandbox, agent_config,
                writer=writer, on_step=_reporter(args.quiet, executor.root), check_answer=check_patch,
            )
            solution = agent.run(
                system_prompt,
                build_swebench_task_message(task, repo_root=executor.root),
                task_id=task_id,
                benchmark="swebench",
            )
        solution = _with_patch(solution, toolbox)
        writer.write(solution)
    except (ContainerError, ExecutorError) as exc:
        return _give_up(writer, task_id, f"the task container could not be prepared: {exc}")
    except MCPError as exc:
        return _give_up(writer, task_id, f"the tool server could not be started: {exc}")
    except Terminated:
        # The loop already wrote the file on its way out; add the patch so far.
        _salvage(args.output, writer, toolbox)
        print("terminated: solution.json was written", file=sys.stderr)
        return 0
    finally:
        # Container first: after SIGTERM the grader sends SIGKILL ten seconds later.
        if container is not None:
            container.remove()
        if bridge is not None:
            bridge.close()
        client.close()

    _report(solution, args.output)
    return 0


def check_patch(answer: str) -> Optional[str]:
    """Refuse a final answer that the grader would reject before running a test."""
    if all(marker in answer for marker in PATCH_MARKERS):
        return None
    if not answer.strip():
        return (
            "the patch is empty, so nothing in the repository has changed yet. "
            "Edit the code with edit_file, then call final_answer(get_patch())."
        )
    return "that is not a git diff. Call final_answer(get_patch()) after editing."


def _with_patch(solution: SolutionOutput, toolbox: Optional[Toolbox]) -> SolutionOutput:
    """Make sure the submitted solution is the repository's diff.

    * The model submitted exactly that diff, or never edited the repository:
      keep its answer.
    * It submitted something else, or ran out of budget: submit the diff and say
      so in `error`. The tests ran against the repository, not against text the
      model typed into final_answer(). `success` stays what the agent claimed;
      the grader judges the patch itself.
    """
    patch = _current_patch(toolbox)
    if not patch or (solution.success and solution.solution.strip() == patch.strip()):
        return solution
    note = (
        "the submitted text was not the repository's diff, so the repository diff was submitted instead"
        if solution.success
        else "the repository diff at that point was submitted as a best-effort patch"
    )
    error = f"{solution.error}; {note}" if solution.error else note
    return solution.model_copy(update={"solution": patch, "error": error})


def _current_patch(toolbox: Optional[Toolbox]) -> str:
    if toolbox is None:
        return ""
    try:
        patch = toolbox.get_patch()
    except Exception:  # noqa: BLE001 - a missing patch must not lose the trace
        return ""
    return patch if all(marker in patch for marker in PATCH_MARKERS) else ""


def _salvage(output: str, writer: SolutionWriter, toolbox: Optional[Toolbox]) -> None:
    """After SIGTERM: re-read the trace the loop wrote and attach the patch so far."""
    try:
        saved = SolutionOutput.model_validate_json(Path(output).read_text())
    except Exception:  # noqa: BLE001
        return
    writer.write(_with_patch(saved, toolbox))


def _parse(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m agent_swebench", description="Solve one SWE-bench task.")
    parser.add_argument("--task-file", required=True, help="task JSON (see scripts/fetch_swebench_task.py)")
    parser.add_argument("--output", required=True, help="where to write solution.json")
    parser.add_argument("--model-name", default=None, help="default: the config's preferred model, else the provider's first")
    parser.add_argument("--provider-url", default=None, help="default: the first provider with a key")
    parser.add_argument("--config", default=str(PROJECT_ROOT / "configs/agent_swebench.json"))
    parser.add_argument("--sandbox-config", default=str(PROJECT_ROOT / "configs/sandbox_swebench.json"))
    parser.add_argument("--providers", default=str(PROJECT_ROOT / "configs/providers.json"))
    parser.add_argument("--env-file", default=".env")
    parser.add_argument("--max-iterations", type=int, default=None, help="override the config")
    parser.add_argument("--reasoning-effort", default=None, help="e.g. low; overrides the config")
    parser.add_argument(
        "--hide-tools", default="", type=lambda text: [name for name in text.split(",") if name],
        help="comma-separated tool names the model will not see (for ablations)",
    )
    parser.add_argument(
        "--testbed", default=None,
        help="work on this local git checkout instead of a container (commands then run on this machine)",
    )
    parser.add_argument("--quiet", action="store_true", help="no per-step lines on stderr")
    return parser.parse_args(argv)


def _build(args: argparse.Namespace):
    agent_config = load_json_model(args.config, AgentConfig)
    updates = {}
    if args.max_iterations is not None:
        updates["max_iterations"] = args.max_iterations
    if args.reasoning_effort is not None:
        updates["reasoning_effort"] = args.reasoning_effort
    if updates:
        agent_config = agent_config.model_copy(update=updates)

    models = choose_models(
        load_providers(args.providers), args.provider_url, args.model_name,
        preferred=agent_config.preferred_models,
    )
    client = FallbackClient(
        [
            OpenAICompatibleClient(
                provider.base_url,
                model,
                KeyPool.from_env(provider),
                temperature=agent_config.temperature,
                read_timeout=120.0,
                reasoning_effort=agent_config.reasoning_effort,
            )
            for provider, model in models
        ],
        on_switch=lambda line: print(f"  {line}", file=sys.stderr),
    )
    return agent_config, client


def _sandbox_config(args: argparse.Namespace) -> SandboxConfig:
    if Path(args.sandbox_config).exists():
        return load_json_model(args.sandbox_config, SandboxConfig)
    return SandboxConfig()


def _terminate(signum, _frame):
    raise Terminated(0)


def _give_up(writer: SolutionWriter, task_id: str, message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    writer.write(
        build_solution(
            task_id=task_id,
            benchmark="swebench",
            success=False,
            solution="",
            steps=[],
            total_time_seconds=0.0,
            system_prompt="",
            error=message,
        )
    )
    return 0


def _say(quiet: bool, line: str) -> None:
    if not quiet:
        print(line, file=sys.stderr)


def _reporter(quiet: bool, repo_root: str):
    if quiet:
        return None

    def report(step, budget):
        print(f"  {budget.summary()}", file=sys.stderr)
        for line in preview_code(step.sandbox_input.replace(f"{repo_root}/", "")):
            print(f"      {line}", file=sys.stderr)

    return report


def preview_code(code: str, max_lines: int = 4, max_chars: int = 92) -> List[str]:
    """The first lines of a step's code, short enough to follow a run live."""
    lines = [line for line in code.splitlines() if line.strip()]
    if not lines:
        return ["(no code in this reply)"]
    shown = [line if len(line) <= max_chars else line[: max_chars - 1] + "…" for line in lines[:max_lines]]
    if len(lines) > max_lines:
        shown.append(f"… {len(lines) - max_lines} more lines")
    return shown


def _report(solution: SolutionOutput, output: str) -> None:
    print(f"task {solution.task_id}: {'solved' if solution.success else 'not solved'}")
    print(
        f"iterations {solution.iterations}, "
        f"tokens {solution.total_input_tokens} in / {solution.total_output_tokens} out, "
        f"requests {solution.total_requests}, {solution.total_time_seconds:.1f}s"
    )
    if solution.error:
        print(f"note: {solution.error}")
    print(f"written {output} at {datetime.now().isoformat(timespec='seconds')}")


if __name__ == "__main__":
    raise SystemExit(main())
