#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["swebench==4.1.0"]
# ///
"""Build a task file for one SWE-bench Verified issue from the public dataset.

    uv run --script scripts/fetch_swebench_task.py sympy__sympy-13480 --output task.json
    uv run python -m agent_swebench --task-file task.json --output solution.json

The official `swebench` package supplies the image name and the test script. It
is heavy, so it is a dependency of this script only (uv installs it into its own
environment). The test script applies the upstream fix's tests, not the fix.
"""
import argparse
import json
from pathlib import Path

from swebench.harness.test_spec.test_spec import make_test_spec
from swebench.harness.utils import load_swebench_dataset

DATASET = "princeton-nlp/SWE-bench_Verified"


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the task file for one SWE-bench issue.")
    parser.add_argument("instance_id", help="e.g. sympy__sympy-13480")
    parser.add_argument("--output", default="task.json")
    parser.add_argument("--dataset", default=DATASET)
    args = parser.parse_args()

    try:
        instance = load_swebench_dataset(args.dataset, "test", [args.instance_id])[0]
    except (ValueError, IndexError):
        raise SystemExit(f"error: {args.instance_id} is not in {args.dataset}") from None
    # x86_64 on every host: that is what the prebuilt images are.
    spec = make_test_spec(instance, namespace="swebench", arch="x86_64")
    task = {
        "instance_id": instance["instance_id"],
        "problem_statement": instance["problem_statement"],
        "docker_image": spec.instance_image_key,
        "eval_script": spec.eval_script,
        "hints_text": instance.get("hints_text", ""),
        "repo": instance["repo"],
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(task, indent=2), encoding="utf-8")
    print(f"written {output}: {task['repo']}, image {task['docker_image']}")


if __name__ == "__main__":
    main()
