"""The agent side of the framework: extraction, budget, prompts, the loop."""
from patchsmith.agent.budget import Budget
from patchsmith.agent.extraction import ExtractionResult, extract
from patchsmith.agent.loop import Agent
from patchsmith.agent.output import SolutionWriter, build_solution
from patchsmith.agent.prompts import (
    build_observation,
    build_prelude,
    build_system_prompt,
    build_task_message,
)

__all__ = [
    "Agent",
    "Budget",
    "ExtractionResult",
    "SolutionWriter",
    "build_observation",
    "build_prelude",
    "build_solution",
    "build_system_prompt",
    "build_task_message",
    "extract",
]
