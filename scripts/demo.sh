#!/usr/bin/env bash
# Fix a real bug in a small repository. Needs one free API key, no Docker.
#
#   scripts/demo.sh
#   scripts/demo.sh --model-name gemini-3.1-flash-lite \
#       --provider-url https://generativelanguage.googleapis.com/v1beta/openai
#
# Works on a throwaway copy of examples/durations_repo. Arguments go to the agent.
set -euo pipefail
cd "$(dirname "$0")/.."

work="$(mktemp -d "${TMPDIR:-/tmp}/patchsmith-demo.XXXXXX")"
repo="$work/repo"
cp -r examples/durations_repo "$repo"
git -C "$repo" init -q
git -C "$repo" add .
git -C "$repo" -c user.name=demo -c user.email=demo@example.com commit -qm "base"

# Colour only when a person is watching.
if [[ -t 1 ]]; then bold=$'\e[1;36m' reset=$'\e[0m' color=yes; else bold="" reset="" color=no; fi
say() { printf '\n%s== %s%s\n' "$bold" "$1" "$reset"; }
run_tests() {
    (cd "$repo" && "$OLDPWD/.venv/bin/python" -m pytest -q --color="$color" -p no:cacheprovider tests | tail -n 1) || true
}

uv sync -q
say "The issue"
uv run python -c 'import json; print(json.load(open("examples/durations_task.json"))["problem_statement"])'
say "Tests before"
run_tests
say "Agent"
uv run python -m agent_swebench --task-file examples/durations_task.json --testbed "$repo" \
    --output "$work/solution.json" "$@"
say "The patch"
git -C "$repo" --no-pager diff
say "Tests after"
run_tests
printf '\nEvery step is in %s\n' "$work/solution.json"
