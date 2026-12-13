#!/usr/bin/env bash
# Re-grade every benchmarks/<label>/<task>/solution.json, strictly one at a time.
#
#   scripts/revalidate_benchmarks.sh [../moulinette]
#
# Why this exists: the grader's SWE-bench validation writes to fixed paths
# (/tmp/patch.diff, /tmp/eval.sh, /tmp/eval.tar). Two validations running at
# once overwrite each other's files, so parallel benchmark runs can produce
# wrong verdicts. The agents' runs are unaffected; only grading must be serial.
set -uo pipefail

MOULINETTE="$(cd "${1:-../moulinette}" && pwd)"
STUDENT="$(pwd)"
CACHE="$STUDENT/../cache/swebench"

for summary in benchmarks/*/summary.tsv; do
    label_dir="$(dirname "$summary")"
    label="$(basename "$label_dir")"
    rewritten="$(mktemp)"
    head -n 1 "$summary" > "$rewritten"
    while IFS=$'\t' read -r task old rest; do
        solution="$STUDENT/$label_dir/$task/solution.json"
        new="NO_SOLUTION"
        if [[ -f "$solution" ]]; then
            log="$STUDENT/$label_dir/$task/validate.log"
            (
                flock 9
                cd "$MOULINETTE" && uv run moulinette_eval validate swebench "$CACHE/$task.json" "$solution"
            ) 9>"${TMPDIR:-/tmp}/agent-smith-validate.lock" >"$log" 2>&1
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
