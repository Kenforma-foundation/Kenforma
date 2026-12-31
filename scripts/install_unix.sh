#!/usr/bin/env bash
# Idempotent 1-command Linux/macOS installer for Kenforma.
# Supports --occ (conda-forge Python 3.12 + pythonocc-core=8.0.1.2 + OpenBLAS)
# or --plain (Python 3.12 .venv without OpenCASCADE).

set -euo pipefail

MODE="plain"
ENV_NAME="kenforma"
VENV_DIR=".venv"
EXTRAS="dev,ui"

usage() {
    cat <<'EOF'
Usage: scripts/install_unix.sh [--occ | --plain] [--env NAME] [--venv DIR] [--extras EXTRAS]

Options:
  --occ             Install via conda/mamba with python=3.12, pythonocc-core=8.0.1.2, and OpenBLAS
  --plain           Install into a Python 3.12 virtual environment (default, no OpenCASCADE)
  --env NAME        Conda environment name for --occ mode (default: kenforma)
  --venv DIR        Virtualenv directory for --plain mode (default: .venv)
  --extras EXTRAS   Comma-separated pip extras (default: dev,ui)
  -h, --help        Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --occ) MODE="occ"; shift ;;
        --plain) MODE="plain"; shift ;;
        --env) ENV_NAME="$2"; shift 2 ;;
        --venv) VENV_DIR="$2"; shift 2 ;;
        --extras) EXTRAS="$2"; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
    esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

if [[ "${MODE}" == "occ" ]]; then
    CONDA_BIN=""
    if command -v mamba >/dev/null 2>&1; then
        CONDA_BIN="mamba"
    elif command -v conda >/dev/null 2>&1; then
        CONDA_BIN="conda"
    else
        echo "ERROR: Neither 'mamba' nor 'conda' found on PATH for --occ mode." >&2
        echo "Install Miniforge3 (https://github.com/conda-forge/miniforge) or re-run with --plain." >&2
        exit 1
    fi

    PKGS=(python=3.12 pythonocc-core=8.0.1.2 numpy scipy "libblas=*=*openblas")
    if "${CONDA_BIN}" env list | awk '{print $1}' | grep -Fxq "${ENV_NAME}"; then
        echo "[Kenforma] Updating conda env '${ENV_NAME}' via ${CONDA_BIN}..."
        "${CONDA_BIN}" install -y -n "${ENV_NAME}" -c conda-forge --override-channels "${PKGS[@]}"
    else
        echo "[Kenforma] Creating conda env '${ENV_NAME}' via ${CONDA_BIN}..."
        "${CONDA_BIN}" create -y -n "${ENV_NAME}" -c conda-forge --override-channels "${PKGS[@]}"
    fi

    echo "[Kenforma] Installing editable package '.[${EXTRAS}]'..."
    "${CONDA_BIN}" run -n "${ENV_NAME}" python -m pip install -e ".[${EXTRAS}]"

    echo "[Kenforma] Verifying OpenCASCADE and CLI..."
    "${CONDA_BIN}" run -n "${ENV_NAME}" python -c "import OCC; print('OCC.VERSION =', OCC.VERSION)"
    "${CONDA_BIN}" run -n "${ENV_NAME}" kenforma check examples/first_hour.kenforma
    echo "[Kenforma] Done! Run: conda activate ${ENV_NAME} && kenforma-ui"
else
    PY_BIN=""
    for cand in python3.12 python3; do
        if command -v "${cand}" >/dev/null 2>&1; then
            PY_BIN="${cand}"
            break
        fi
    done
    if [[ -z "${PY_BIN}" ]]; then
        echo "ERROR: python3.12 (or python3 >= 3.12) is required." >&2
        exit 1
    fi

    if [[ ! -d "${VENV_DIR}" ]]; then
        echo "[Kenforma] Creating virtualenv at ${VENV_DIR} using ${PY_BIN}..."
        "${PY_BIN}" -m venv "${VENV_DIR}"
    else
        echo "[Kenforma] Reusing existing virtualenv at ${VENV_DIR}..."
    fi

    echo "[Kenforma] Installing editable package '.[${EXTRAS}]'..."
    "${VENV_DIR}/bin/python" -m pip install -e ".[${EXTRAS}]"

    echo "[Kenforma] Verifying CLI..."
    "${VENV_DIR}/bin/kenforma" check examples/first_hour.kenforma
    echo "[Kenforma] Done! Run: source ${VENV_DIR}/bin/activate && kenforma-ui"
fi
