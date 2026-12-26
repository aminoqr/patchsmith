#!/usr/bin/env bash
# Re-grade every benchmarks/<label>/<task>/solution.json, strictly one at a time.
#
#   GRADER_DIR=... GRADER_CMD=... scripts/revalidate_benchmarks.sh
#
# Why this exists: the grader's SWE-bench validation writes to fixed paths
# (/tmp/patch.diff, /tmp/eval.sh, /tmp/eval.tar). Two validations running at
# once overwrite each other's files, so parallel benchmark runs can produce
# wrong verdicts. The agents' runs are unaffected; only grading must be serial.
set -uo pipefail

GRADER_DIR="${GRADER_DIR:?set GRADER_DIR to the grader project (not part of this repository)}"
GRADER_CMD="${GRADER_CMD:?set GRADER_CMD to the grader command inside GRADER_DIR}"
GRADER_DIR="$(cd "$GRADER_DIR" && pwd)"
ROOT="$(pwd)"
CACHE="${TASK_CACHE:-$ROOT/../cache/swebench}"

for summary in benchmarks/*/summary.tsv; do
    label_dir="$(dirname "$summary")"
    label="$(basename "$label_dir")"
    rewritten="$(mktemp)"
    head -n 1 "$summary" > "$rewritten"
    while IFS=$'\t' read -r task old rest; do
        solution="$ROOT/$label_dir/$task/solution.json"
        new="NO_SOLUTION"
        if [[ -f "$solution" ]]; then
            log="$ROOT/$label_dir/$task/validate.log"
            (
                flock 9
                cd "$GRADER_DIR" && uv run "$GRADER_CMD" validate swebench "$CACHE/$task.json" "$solution"
            ) 9>"${TMPDIR:-/tmp}/patchsmith-validate.lock" >"$log" 2>&1
            if grep -qE "Overall:? *(PASS|PASSED)" "$log"; then
                new="PASS"
            else
                new="FAIL"
            fi
            grep -q "Error validating solution" "$log" && echo "  infrastructure error while grading $label/$task" >&2
        fi
        printf '%s\t%s\t%s\n' "$task" "$new" "$rest" >> "$rewritten"
        echo "$label $task: $old -> $new"
    done < <(tail -n +2 "$summary")
    mv "$rewritten" "$summary"
done
