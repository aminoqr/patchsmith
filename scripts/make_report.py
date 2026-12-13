"""Build the benchmark tables from benchmarks/<label>/<task>/solution.json.

    uv run python scripts/make_report.py            # all labels
    uv run python scripts/make_report.py --ablation gemini-3.5-flash-lite:gemini-3.5-flash-lite-no-search

Every number in BENCHMARK_REPORT.md comes from this script, which reads only
the committed solution files and the grader verdicts in each summary.tsv.
"""
import argparse
import csv
import json
import re
from pathlib import Path
from statistics import mean
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent / "benchmarks"
PATCH_FILE = re.compile(r"^diff --git a/(\S+) b/", re.MULTILINE)
TOOL_ON_FILE = re.compile(r"(read_file|edit_file)\(\s*(?:filepath\s*=\s*)?['\"]([^'\"]+)['\"]")
TEST_VERDICT = re.compile(r"Test run finished: (.*)")


def load(label: str) -> Dict[str, dict]:
    """task -> {"verdict": ..., "solution": dict} for one benchmark label."""
    folder = ROOT / label
    verdicts = {}
    with open(folder / "summary.tsv") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            verdicts[row["task"]] = row["verdict"]
    runs = {}
    for task, verdict in verdicts.items():
        path = folder / task / "solution.json"
        if path.exists():
            runs[task] = {"verdict": verdict, "solution": json.loads(path.read_text())}
    return runs


def first_touch(solution: dict) -> Optional[int]:
    """Step at which the agent first reads or edits a file that ends up in the patch."""
    targets = set(PATCH_FILE.findall(solution["solution"] or ""))
    if not targets:
        return None
    for step in solution["steps"]:
        for _tool, path in TOOL_ON_FILE.findall(step["sandbox_input"]):
            clean = path.replace("/testbed/", "").lstrip("./")
            if clean in targets:
                return step["step"]
    return None


def _passes(verdict: str) -> bool:
    lowered = verdict.lower()
    if "timed out" in lowered or "no test summary" in lowered:
        return False
    bad = re.search(r"\b[1-9]\d* (failed|errors?|exceptions?)\b|failed \(", lowered)
    return not bad and ("passed" in lowered or lowered.startswith("ok"))


def submission_lag(solution: dict) -> Optional[int]:
    """Iterations between the first all-green run_tests and the last step (0 is ideal)."""
    if not solution["success"]:
        return None
    for step in solution["steps"]:
        found = TEST_VERDICT.search(step["sandbox_output"])
        if found and _passes(found.group(1)):
            return solution["steps"][-1]["step"] - step["step"]
    return None


def fmt(value, suffix: str = "") -> str:
    return "-" if value is None else f"{value}{suffix}"


def results_table(labels: List[str], data: Dict[str, Dict[str, dict]]) -> str:
    lines = [
        "| Model | Task | Result | Iterations | Input tokens | Output tokens | Wall clock |",
        "|---|---|:---:|---:|---:|---:|---:|",
    ]
    for label in labels:
        for task, run in data[label].items():
            s = run["solution"]
            mark = "**PASS**" if run["verdict"] == "PASS" else "FAIL"
            lines.append(
                f"| {label} | {task} | {mark} | {s['iterations']} | {s['total_input_tokens']:,} | "
                f"{s['total_output_tokens']:,} | {s['total_time_seconds']:.0f} s |"
            )
    return "\n".join(lines)


def summary_table(labels: List[str], data: Dict[str, Dict[str, dict]]) -> str:
    lines = [
        "| Model | Solved | Avg iterations | Avg input tokens | Avg output tokens | Avg time |",
        "|---|:---:|---:|---:|---:|---:|",
    ]
    for label in labels:
        runs = list(data[label].values())
        solved = sum(run["verdict"] == "PASS" for run in runs)
        sol = [run["solution"] for run in runs]
        lines.append(
            f"| {label} | {solved}/{len(runs)} | {mean(s['iterations'] for s in sol):.1f} | "
            f"{mean(s['total_input_tokens'] for s in sol):,.0f} | {mean(s['total_output_tokens'] for s in sol):,.0f} | "
            f"{mean(s['total_time_seconds'] for s in sol):.0f} s |"
        )
    return "\n".join(lines)


def reliability_table(labels: List[str], data: Dict[str, Dict[str, dict]]) -> str:
    lines = [
        "| Model | Provider | Avg response time | Requests | Retries | Runs ended by an API error | Availability |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for label in labels:
        sols = [run["solution"] for run in data[label].values()]
        steps = [step for s in sols for step in s["steps"]]
        times = [step["request_time_ms"] for step in steps]
        requests = sum(s["total_requests"] for s in sols)
        retries = sum(step["retries"] for step in steps)
        api_errors = sum("could not be reached" in (s.get("error") or "") for s in sols)
        answered = len(steps)
        attempted = answered + api_errors + retries
        provider = next((step["api_url"] for step in steps), "")
        provider = provider.replace("https://", "").split("/")[0] or "-"
        availability = f"{100 * answered / attempted:.0f}%" if attempted else "0%"
        lines.append(
            f"| {label} | {provider} | {fmt(round(mean(times) / 1000, 1) if times else None, ' s')} | "
            f"{requests} | {retries} | {api_errors}/{len(sols)} | {availability} |"
        )
    return "\n".join(lines)


def intermediary_table(labels: List[str], data: Dict[str, Dict[str, dict]]) -> str:
    lines = [
        "| Model | Task | Result | First touch of the patched file | Steps from green tests to submit |",
        "|---|---|:---:|---:|---:|",
    ]
    for label in labels:
        for task, run in data[label].items():
            s = run["solution"]
            lines.append(
                f"| {label} | {task} | {run['verdict']} | {fmt(first_touch(s), '')} | {fmt(submission_lag(s))} |"
            )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--labels", default="", help="comma-separated labels (default: all except ablations)")
    parser.add_argument("--ablation", default="", help="BASE:VARIANT labels to compare")
    args = parser.parse_args()

    available = sorted(path.name for path in ROOT.iterdir() if (path / "summary.tsv").exists())
    ablation = args.ablation.split(":") if args.ablation else []
    labels = [name for name in args.labels.split(",") if name] or [n for n in available if n not in ablation[1:]]
    data = {label: load(label) for label in set(labels) | set(ablation)}

    print("## Summary\n\n" + summary_table(labels, data))
    print("\n## Results (model x task)\n\n" + results_table(labels, data))
    print("\n## Provider reliability\n\n" + reliability_table(labels, data))
    print("\n## Intermediary metrics\n\n" + intermediary_table(labels, data))
    if ablation:
        print("\n## Ablation\n\n" + summary_table(ablation, data))
        print("\n" + results_table(ablation, data))


if __name__ == "__main__":
    main()
