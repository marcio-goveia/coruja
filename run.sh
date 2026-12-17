#!/usr/bin/env bash
# Run Tapo C200 Control from source. With uv the environment is created/updated
# automatically; otherwise a plain venv + pip is used.
set -e
cd "$(dirname "$(readlink -f "$0")")"
if command -v uv >/dev/null; then
  exec uv run --quiet tapo-c200 "$@"
fi
if [ ! -x .venv/bin/tapo-c200 ]; then
  python3 -m venv .venv && .venv/bin/pip install -q -e .
fi
exec .venv/bin/tapo-c200 "$@"
