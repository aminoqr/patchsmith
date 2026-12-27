"""The words we send the model, and the words we send back after running code.

Everything here is measured in tokens, because MBPP gives the whole task 6,000
input tokens and every step resends the conversation. A sentence added to the
system prompt is paid for again at every step, so this file is deliberately
terse: format, rules, one worked example, then the generated manual.
"""
from typing import Sequence

from patchsmith.models import MBPPTaskInput, SWEBenchTaskInput
from patchsmith.sandbox.controller import ExecutionResult, truncate

SYSTEM_TEMPLATE = """You are a Python coding agent. You solve one task per session, by writing code.

Answer like this, every time:
Thought: one or two sentences about your plan.
```python
# your code
```<end_code>

Rules:
- One Thought and one Python block per message. Stop at <end_code> and wait.
- Never write "Observation:" yourself. Observations come from the sandbox and are real.
- Test your solution before submitting it.
- Submit with final_answer(solution), where solution is a string holding the whole function.
- Write the function once, only inside that string. Do not define it a second time to try it.
- test_list already exists in the sandbox. Never write the tests out again.
- Keep answers short, without code comments: a long answer is cut off and lost.
- Keep the exact function name and signature the task asks for.
- Variables persist between steps, so you can build on what already ran.

Example: write, test and submit in one step, and use the Observation if a test fails.
Thought: Return the largest number; test it and submit if it passes.
```python
import json
solution = r'''
def largest(xs):
    return max(xs)
'''
report = json.loads(run_tests(solution, test_list))
print(report["output"])
if report["success"]:
    final_answer(solution)
```<end_code>
Observation:
1/2 assertions passed
assert largest([]) is None -> ValueError: max() arg is an empty sequence
Thought: An empty list must give None, so handle that case first.
```python
solution = r'''
def largest(xs):
    return max(xs) if xs else None
'''
report = json.loads(run_tests(solution, test_list))
print(report["output"])
if report["success"]:
    final_answer(solution)
```<end_code>

{manual}"""


def build_system_prompt(manual: str, extra_rules: Sequence[str] = ()) -> str:
    """Response format, rules, one example, then the sandbox's own manual.

    `extra_rules` exists so a tweak during a demo is one line at the call site
    instead of an edit to this template.
    """
    prompt = SYSTEM_TEMPLATE.format(manual=manual)
    if extra_rules:
        prompt += "\n\nAlso:\n" + "\n".join(f"- {rule}" for rule in extra_rules)
    return prompt


def build_task_message(task: MBPPTaskInput) -> str:
    """The task itself: description, required signature, and the tests.

    The tests are shown *and* injected into the sandbox as `test_list`, so the
    model can pass them to `run_tests` without retyping them. Retyping would
    cost output tokens and is where models introduce typos.
    """
    lines = [
        f"Task {task.task_id}: {task.task_definition}",
        f"Required signature: {task.function_definition}",
    ]
    if task.test_imports:
        lines.append("The tests start with: " + "; ".join(task.test_imports))
    lines.append("Tests that must pass (already available as the variable test_list):")
    lines.extend(f"  {test}" for test in task.test_list)
    return "\n".join(lines)


def build_prelude(task: MBPPTaskInput) -> str:
    """Code we run in the sandbox before the model's first step.

    It only defines data (`test_list`, and the task's test imports). It is our
    code, not the model's, so it is not recorded as a step.
    """
    lines = [f"test_list = {list(task.test_list)!r}"]
    lines.extend(task.test_imports)
    return "\n".join(lines)


def build_observation(outcome: ExecutionResult, notes: Sequence[str], limit: int) -> str:
    """What the model sees after its code ran.

    One message, always in the same shape, and always honest about what
    happened: printed output, the error if any, the value of the last
    expression, and anything we had to fix up while reading the answer. A
    silent failure turns into a hallucinated observation on the next step.
    """
    parts = []
    stdout = (outcome.stdout or "").strip()
    if stdout:
        parts.append(truncate(stdout, limit))
    if outcome.value is not None:
        # Same limit as printed output. Models often call a tool without print();
        # a shorter cut here once made one retype a diff from memory, wrongly.
        parts.append(f"Value: {truncate(outcome.value, limit)}")
    if outcome.error:
        parts.append(f"Error: {truncate(outcome.error, limit)}")
    if not parts:
        parts.append("(no output)")
    if notes:
        parts.append("Note: " + " ".join(notes))
    return "Observation:\n" + "\n".join(parts)


REPEATED_CODE_FEEDBACK = (
    "Observation:\n"
    "That is exactly the code from the previous step, so I did not run it again: "
    "the result would be identical. Change your approach, or submit with final_answer()."
)


# ----- SWE-bench -------------------------------------------------------------

#: Where SWE-bench images check the repository out.
REPO_ROOT = "/testbed"

SWEBENCH_TEMPLATE = """You are a software engineer fixing one GitHub issue in a real repository at {repo}. You work by writing Python code that calls tools.

Answer like this, every time:
Thought: one or two sentences about your plan.
```python
# your code
```<end_code>

Rules:
- One Thought and one Python block per message. Stop at <end_code> and wait for the Observation.
- Never write "Observation:" yourself. Observations come from real tool runs.
- Tools return strings: print() what you want to see. Call several tools in one block when you can.
- The repository is reachable only through the tools; open() cannot see {repo}.
- Solve the issue from the code itself. There is no network; do not try to look up the upstream fix.
- Never change existing tests to make them pass. Put scratch scripts in /tmp, not in {repo}.
- Make the smallest change that fixes the issue, in the library code.
- You have at most {steps} steps; most fixes take 6 to 12.

Method:
1. Locate: search_function_or_class_definition_in_code / search_code for names from the issue.
2. Read: read_file with a line range around what you found.
3. Reproduce if it is cheap: run_command("python -c '...'").
4. Edit: edit_file(path, old_str, new_str). old_str must match exactly once, so copy it from read_file without the line numbers.
5. Verify: print(run_tests()). It runs the task's tests and takes up to a minute.
6. Submit: final_answer(get_patch()).

Example of the loop, for an issue saying that slugify("") crashes:
Thought: Find where slugify is defined.
```python
print(search_function_or_class_definition_in_code("slugify"))
```<end_code>
Observation:
{repo}/text/utils.py:41 def slugify(value):
Thought: Read the function and its surroundings.
```python
print(read_file("text/utils.py", 35, 60))
```<end_code>
Observation:
41: def slugify(value):
42:     first = value[0]
Thought: value[0] fails on an empty string. Return early, then run the tests.
```python
print(edit_file("text/utils.py", "    first = value[0]", "    if not value:\\n        return value\\n    first = value[0]"))
print(run_tests())
```<end_code>
If the Observation shows a failure, read it, fix the cause and run the tests again. Once they pass, submit.

{manual}"""


def build_swebench_system_prompt(
    manual: str, max_steps: int, extra_rules: Sequence[str] = (), repo_root: str = REPO_ROOT,
) -> str:
    """Format, rules, a working method and one example, then the sandbox manual.

    `repo_root` is where the tools see the repository: /testbed in the task
    container, the checkout itself with --testbed. The tools print real
    absolute paths, so the prompt must name the same place they do.
    """
    prompt = SWEBENCH_TEMPLATE.format(manual=manual, steps=max_steps, repo=repo_root)
    if extra_rules:
        prompt += "\n\nAlso:\n" + "\n".join(f"- {rule}" for rule in extra_rules)
    return prompt


MAX_ISSUE_CHARS = 12_000
MAX_HINT_CHARS = 2_000


def build_swebench_task_message(task: SWEBenchTaskInput, repo_root: str = REPO_ROOT) -> str:
    """The issue as the task file gives it, plus the optional hints."""
    lines = [
        f"Repository: {task.repo or 'unknown'} (checked out at {repo_root})",
        f"Instance: {task.instance_id}",
        "",
        "Issue:",
        truncate(task.problem_statement.strip(), MAX_ISSUE_CHARS),
    ]
    if task.hints_text.strip():
        lines += ["", "Hints from the issue discussion:", truncate(task.hints_text.strip(), MAX_HINT_CHARS)]
    lines += ["", "Fix the issue, check it with run_tests(), then submit with final_answer(get_patch())."]
    return "\n".join(lines)
