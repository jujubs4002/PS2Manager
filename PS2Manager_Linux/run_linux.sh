#!/usr/bin/env bash
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "[ERRO] python3 nao encontrado. Instale python3 e python3-tk."
  exit 1
fi
exec "$PY" "$DIR/ps2manager.py" "$@"
