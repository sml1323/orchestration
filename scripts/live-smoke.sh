#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MANIFEST_PATH="${1:-$ROOT_DIR/examples/demo-manifest.yaml}"

mapfile -t REQUIRED_BINS < <(
  python3 - "$MANIFEST_PATH" <<'PY'
import sys
from orch.manifest import load_manifest

manifest = load_manifest(sys.argv[1])
required = {"git", "python3", "tmux"}
for step in manifest.workflow:
    if step.provider:
        required.add(manifest.providers[step.provider].binary)
for name in sorted(required):
    print(name)
PY
)

for bin in "${REQUIRED_BINS[@]}"; do
  if ! command -v "$bin" >/dev/null 2>&1; then
    echo "Missing required binary: $bin" >&2
    exit 1
  fi
done

if ! git -C "$ROOT_DIR" rev-parse --verify HEAD >/dev/null 2>&1; then
  echo "The workspace must have at least one git commit before worktrees can be created." >&2
  exit 1
fi

echo "Running orch smoke manifest: $MANIFEST_PATH"
python3 -m orch run "$MANIFEST_PATH" || true

echo
echo "Current workflow state:"
python3 -m orch status --workspace "$ROOT_DIR"

echo
echo "If the run is waiting for input, use:"
echo "  python3 -m orch input demo-run <task-id> <step-id> --text '...' --workspace $ROOT_DIR"
echo "  python3 -m orch resume demo-run --workspace $ROOT_DIR"
