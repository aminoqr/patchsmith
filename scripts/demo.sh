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

echo "== The issue"
uv run python -c 'import json; print(json.load(open("examples/durations_task.json"))["problem_statement"])'

echo; echo "== Tests before"
(cd "$repo" && "$OLDPWD/.venv/bin/python" -m pytest -q -p no:cacheprovider tests | tail -n 1) || true

echo; echo "== Agent"
uv run python -m agent_swebench --task-file examples/durations_task.json --testbed "$repo" \
    --output "$work/solution.json" "$@"

echo; echo "== The patch"
git -C "$repo" --no-pager diff

echo; echo "== Tests after"
(cd "$repo" && "$OLDPWD/.venv/bin/python" -m pytest -q -p no:cacheprovider tests | tail -n 1) || true
echo; echo "Every step is in $work/solution.json"
