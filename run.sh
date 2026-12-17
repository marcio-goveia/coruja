#!/usr/bin/env bash
# Inicia o Tapo C200 Control (cria o ambiente na primeira execução)
set -e
cd "$(dirname "$(readlink -f "$0")")"
if [ ! -x .venv/bin/python ]; then
  if command -v uv >/dev/null; then uv venv -q .venv && uv pip install -q --python .venv/bin/python -r requirements.txt
  else python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; fi
fi
exec .venv/bin/python -m tapo_c200 "$@"
