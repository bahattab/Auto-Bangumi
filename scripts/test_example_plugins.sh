#!/usr/bin/env bash
# For each example plugin: validate the manifest, then run its own tests (same as the
# author running `uv run pytest` in the example directory).
# Run from the repository root; shared by CI and local use.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root/backend"
for dir in "$root"/examples/plugins/*/; do
  name="$(basename "$dir")"
  echo "== $name"
  uv run ab-plugin validate "$dir"
  if [ -d "$dir/tests" ]; then
    uv run pytest -q -c "$dir/pyproject.toml" --rootdir "$dir" -p no:cacheprovider "$dir/tests"
  fi
done
