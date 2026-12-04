#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

VENV_DIR="${PROJECT_ROOT}/.venv"
if [[ ! -x "${VENV_DIR}/bin/python" ]]; then
  echo "[*] Creating virtual environment in ${VENV_DIR}..."
  python3 -m venv "${VENV_DIR}"
  "${VENV_DIR}/bin/pip" install -r requirements.txt
fi

MODE="${1:-demo}"
echo "[*] Running migration pipeline in '${MODE}' mode..."
"${VENV_DIR}/bin/python" -m migrator.run_pipeline --mode "${MODE}"
