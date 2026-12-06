#!/usr/bin/env bash
# Check that no API key was ever committed, on any branch, in any version of any file.
# Prints counts only, never a key. Exit code 1 if anything is found.
# Usage: bash scripts/check_no_keys.sh   (run before submission; see docs/report.md part 5)
set -euo pipefail
cd "$(dirname "$0")/.."
git fetch -q --all || true

hist="$(mktemp)"; trap 'rm -f "$hist"' EXIT
git log --all -p --no-color > "$hist"
found=0

n=$(git log --all --oneline -- .env .streamlit/secrets.toml | wc -l | tr -d ' ')
echo "commits touching .env or secrets.toml: $n"; [ "$n" -eq 0 ] || found=1

n=$(grep -E -c 'sk-or-v1-[A-Za-z0-9]{20,}|gsk_[A-Za-z0-9]{20,}|sk-ant-[A-Za-z0-9_-]{20,}|sk-proj-[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9]{32,}' "$hist" || true)
echo "key-shaped strings in history: $n"; [ "$n" -eq 0 ] || found=1

n=$(grep -E -c '^\+.*_API_KEY *= *["'"'"']?[A-Za-z0-9_-]{16,}' "$hist" || true)
echo "added lines assigning a value to *_API_KEY: $n"; [ "$n" -eq 0 ] || found=1

# The real local keys, matched literally (value never printed).
if [ -f .env ]; then
  while IFS='=' read -r name val; do
    val="${val%\"}"; val="${val#\"}"
    [ -n "$val" ] || continue
    n=$(grep -cF -- "$val" "$hist" || true)
    echo "$name from .env found in history: $n"; [ "$n" -eq 0 ] || found=1
  done < <(grep -E '^[A-Z_]+_API_KEY=' .env || true)
fi

echo "commits checked: $(git rev-list --all | wc -l | tr -d ' ')"
[ "$found" -eq 0 ] && echo "OK: no key in git history" || echo "FOUND: rotate the key and rewrite history"
exit "$found"
