"""Data models for Patchsmith: task files in, `solution.json` out, and the configs.

`SolutionOutput` is the trace of one run. It holds every step with its tokens,
timing and sandbox output, so a result can be checked without re-running it.
"""
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


def _now() -> str:
    return datetime.now().isoformat()


# ----- tasks -----------------------------------------------------------------

class MBPPTaskInput(BaseModel):
    """One MBPP problem: write a function that passes the listed assertions."""

    task_id: int
    task_definition: str = Field(..., description="What the function should do, in prose")
    function_definition: str = Field(..., description="The signature to keep, e.g. 'def solve(nums):'")
    test_imports: List[str] = Field(default_factory=list, description="Imports the assertions need")
    test_list: List[str] = Field(default_factory=list, description="Assertions the agent may see and run")


class SWEBenchTaskInput(BaseModel):
    """One SWE-bench instance: a GitHub issue plus the image and script to check a fix.

    scripts/fetch_swebench_task.py builds these files from the public dataset.
    """

    instance_id: str = Field(..., description="e.g. 'sympy__sympy-13480'")
    problem_statement: str = Field(..., description="The text of the GitHub issue")
    docker_image: str = Field(..., description="Image with the repository checked out at /testbed")
    eval_script: str = Field(..., description="Bash script that runs the task's tests in the container")
    hints_text: str = Field("", description="Comments from the issue thread, often empty")
    repo: str = Field("", description="e.g. 'sympy/sympy'")


# ----- results ---------------------------------------------------------------

class StepMetrics(BaseModel):
    """One turn of the loop: one model reply and what running its code printed.

    Text fields are empty when they do not apply, e.g. no `sandbox_input` when
    the reply contained no code.
    """

    step: int = Field(..., description="Starts at 1")
    input_tokens: int
    output_tokens: int
    request_time_ms: float = Field(..., description="Wall-clock time of the model call")
    timestamp: str = Field(default_factory=_now)
    api_url: str = ""
    model_name: str = ""
    llm_output: str = Field("", description="The reply exactly as received")
    sandbox_input: str = Field("", description="The code extracted from it")
    sandbox_output: str = Field("", description="The observation sent back to the model")
    retries: int = Field(0, description="Failed requests before the one that answered")


class SolutionOutput(BaseModel):
    """What a run writes to `solution.json`. Totals are sums over `steps`."""

    task_id: str
    benchmark: str = Field(..., description="'mbpp' or 'swebench'")
    success: bool = Field(..., description="The agent submitted an answer; a grader decides if it is right")
    solution: str = Field(..., description="Function source (MBPP) or git diff (SWE-bench)")
    iterations: int
    total_requests: int = Field(..., description="HTTP requests, retries included")
    total_input_tokens: int
    total_output_tokens: int
    total_time_seconds: float
    steps: List[StepMetrics] = Field(default_factory=list)
    system_prompt: str = ""
    error: Optional[str] = Field(None, description="Why the run stopped early, or a note on what was submitted")
    timestamp: str = Field(default_factory=_now)


# ----- configuration ---------------------------------------------------------

class SandboxConfig(BaseModel):
    """What sandboxed code may import, open and use. Anything not listed is refused."""

    authorized_imports: List[str] = Field(default_factory=lambda: [
        "math", "math.*",
        "collections", "collections.*",
        "itertools", "re", "json",
        "typing", "typing.*",
        "functools", "operator",
        "heapq", "bisect", "copy",
        "string", "random",
        "datetime", "datetime.*",
        "array", "cmath",
    ], description="Module names; 'pkg.*' allows submodules")
    allowed_directories: List[str] = Field(default_factory=lambda: [
        "/testbed", "/tmp/agent",
    ])
    max_execution_time_seconds: int = 30
    max_memory_mb: int = 512


class AgentConfig(BaseModel):
    """Limits for one agent run.

    Unknown fields are an error, so a typo is not a silent default.
    The defaults sit under the MBPP limits (10 iterations, 6,000 input tokens,
    1,500 output tokens, 120 s) with a margin, because a benchmark run kills the
    process at its limit and a killed run has no `solution.json` worth reading.
    """

    model_config = ConfigDict(extra="forbid")

    max_iterations: int = Field(10, gt=0, description="Hard stop on Thought-Code-Observation cycles")
    max_input_tokens: int = Field(5_500, gt=0, description="Cumulative prompt tokens for the task")
    max_output_tokens: int = Field(1_400, gt=0, description="Cumulative generated tokens for the task")
    max_tokens_per_call: int = Field(700, gt=0, description="Cap on one answer, so one step cannot eat the budget")
    deadline_seconds: float = Field(100.0, gt=0, description="Wall-clock budget, below the hard kill")
    observation_max_chars: int = Field(1_500, gt=0, description="Truncation size for what we feed back")
    max_repeated_code: int = Field(3, gt=0, description="Consecutive identical code blocks before giving up")
    keep_recent_observations: Optional[int] = Field(
        None, ge=0,
        description="Keep this many latest steps in full; older code and observations are shortened. None keeps all",
    )
    elided_observation_chars: int = Field(300, gt=0, description="How much of a shortened observation is kept")
    temperature: float = Field(0.0, ge=0.0, le=2.0)
    reasoning_effort: Optional[str] = Field(
        None, description="Sent as `reasoning_effort` when set (e.g. 'low'); None sends nothing"
    )
    preferred_models: List[str] = Field(
        default_factory=list,
        description="Tried first when no model is named; the other models with a key are fallbacks",
    )
    stop: List[str] = Field(
        default_factory=lambda: ["<end_code>", "Observation:"],
        description="Stop sequences, so the model waits for real output instead of inventing it",
    )


__all__ = [
    "AgentConfig",
    "MBPPTaskInput",
    "SandboxConfig",
    "SolutionOutput",
    "StepMetrics",
    "SWEBenchTaskInput",
]
