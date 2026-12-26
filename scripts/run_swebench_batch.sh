#!/usr/bin/env bash
# Run SWE-bench tasks through the full grader pipeline for one model.
#
#   scripts/run_swebench_batch.sh \
#       --tasks sympy__sympy-13480,sympy__sympy-14711,pydata__xarray-4629 \
#       --model-name openai/gpt-oss-120b --provider-url https://api.groq.com/openai/v1 \
#       -- --reasoning-effort low
#
# For each task: fetch (cached) -> run the agent (900 s hard kill) -> grade.
# The grader is a separate project: GRADER_DIR is its folder, GRADER_CMD its command.
# Results, with a summary.tsv next to the task folders:
#   evaluations/swebench/<timestamp>/<task>/{task.json,solution.json,stdout.log,stderr.log}
# or, for a run worth publishing, benchmarks/<label>/<task>/ with --label <label>.
# Anything after `--` is passed to the agent unchanged (e.g. --hide-tools ...).
set -uo pipefail

LABEL=""
TASKS=""
MODEL_ARGS=()
GRADER_DIR="${GRADER_DIR:?set GRADER_DIR to the grader project (not part of this repository)}"
GRADER_CMD="${GRADER_CMD:?set GRADER_CMD to the grader command inside GRADER_DIR}"
OUT_ROOT="benchmarks"
AGENT_EXTRA=()
VALIDATE_LOCK="${TMPDIR:-/tmp}/patchsmith-validate.lock"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --label) LABEL="$2"; shift 2 ;;
        --tasks) TASKS="$2"; shift 2 ;;
        --model-name|--provider-url) MODEL_ARGS+=("$1" "$2"); shift 2 ;;
        --out) OUT_ROOT="$2"; shift 2 ;;
        --) shift; AGENT_EXTRA=("$@"); break ;;
        *) echo "unknown argument: $1" >&2; exit 2 ;;
    esac
done
[[ -n "$TASKS" ]] || { echo "need --tasks" >&2; exit 2; }
if [[ -z "$LABEL" ]]; then
    OUT_ROOT="evaluations/swebench"
    LABEL="$(date +%Y-%m-%d_%H-%M-%S)"
fi

ROOT="$(pwd)"
GRADER_DIR="$(cd "$GRADER_DIR" && pwd)"
CACHE="${TASK_CACHE:-$ROOT/../cache/swebench}"
OUT="$ROOT/$OUT_ROOT/$LABEL"
mkdir -p "$CACHE" "$OUT"
SUMMARY="$OUT/summary.tsv"
printf 'task\tverdict\titerations\tinput_tokens\toutput_tokens\tseconds\trequests\tretries\n' > "$SUMMARY"

IFS=',' read -r -a TASK_LIST <<< "$TASKS"
for task in "${TASK_LIST[@]}"; do
    task_file="$CACHE/$task.json"
    if [[ ! -f "$task_file" ]]; then
        uv run --script scripts/fetch_swebench_task.py "$task" --output "$task_file" \
            >/dev/null 2>&1 || { echo "could not fetch $task" >&2; continue; }
    fi
    dir="$OUT/$task"
    mkdir -p "$dir"
    [[ "$OUT_ROOT" == evaluations/* ]] && cp "$task_file" "$dir/task.json"

    agent_cmd="uv run python -m agent_swebench --task-file $task_file --output $dir/solution.json ${MODEL_ARGS[*]-} ${AGENT_EXTRA[*]-}"
    (cd "$ROOT" && uv run --project "$GRADER_DIR" "$GRADER_CMD" run-agent 900 "$agent_cmd") \
        >"$dir/stdout.log" 2>"$dir/stderr.log"

    verdict="NO_SOLUTION"
    if [[ -f "$dir/solution.json" ]]; then
        # The grader validates through fixed /tmp paths (patch.diff, eval.tar), so
        # two validations at once overwrite each other's files. Agents may run in
        # parallel; grading takes a lock and runs one at a time.
        (
            flock 9
            cd "$GRADER_DIR" && uv run "$GRADER_CMD" validate swebench "$task_file" "$dir/solution.json"
        ) 9>"$VALIDATE_LOCK" >"$dir/validate.log" 2>&1 || true
        if grep -qE "Overall:? *(PASS|PASSED)" "$dir/validate.log"; then
            verdict="PASS"
        else
            verdict="FAIL"
        fi
    fi
    stats="$(python3 - "$dir/solution.json" <<'PY'
import json, sys
try:
    d = json.load(open(sys.argv[1]))
    retries = sum(s.get("retries", 0) for s in d["steps"])
    print(d["iterations"], d["total_input_tokens"], d["total_output_tokens"],
          round(d["total_time_seconds"], 1), d["total_requests"], retries, sep="\t")
except Exception:
    print("-\t-\t-\t-\t-\t-")
PY
    )"
    printf '%s\t%s\t%s\n' "$task" "$verdict" "$stats" >> "$SUMMARY"
    echo "$LABEL $task: $verdict"
done

column -t -s $'\t' "$SUMMARY" 2>/dev/null || cat "$SUMMARY"
