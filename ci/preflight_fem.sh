#!/usr/bin/env bash
# Fail fast if this kf-fem runner is missing MOOSE or gmsh.
#
#   bash ci/preflight_fem.sh
#
# hardware.yml fem runs this after Runner kind and before Install.
# Add the kf-fem label only after both tools exist. The job fails; it
# does not skip. Pinned by tests/test_hardware_preflight.py.
set -euo pipefail

runner="${RUNNER_NAME:-unknown}"
: "${MOOSE_DIR:=$HOME/projects/moose}"
export MOOSE_DIR
if [[ -z "${KENFORMA_MOOSE_EXE:-}" ]]; then
  export KENFORMA_MOOSE_EXE="$MOOSE_DIR/modules/solid_mechanics/solid_mechanics-opt"
fi
if [[ ! -x "$KENFORMA_MOOSE_EXE" ]] && ! command -v "$KENFORMA_MOOSE_EXE" >/dev/null 2>&1; then
  echo "::error::kf-fem runner ${runner} is missing MOOSE. Expected ${KENFORMA_MOOSE_EXE} (MOOSE_DIR defaults to \$HOME/projects/moose). Add the kf-fem label only after MOOSE is installed. The fem job fails, it does not skip."
  exit 1
fi
echo "MOOSE ${KENFORMA_MOOSE_EXE}"
if [[ -n "${GITHUB_ENV:-}" ]]; then
  echo "MOOSE_DIR=${MOOSE_DIR}" >> "$GITHUB_ENV"
  echo "KENFORMA_MOOSE_EXE=${KENFORMA_MOOSE_EXE}" >> "$GITHUB_ENV"
fi

gmsh_ok=0
if command -v gmsh >/dev/null 2>&1; then
  echo "gmsh $(command -v gmsh)"
  gmsh_ok=1
fi
# KF_CONDA_ENV is set by setup_job_venv, after this step. Try the
# named env if a later retry set it, then kenforma-801 and kenforma
# (the runners' usual OCC envs).
if [[ "$gmsh_ok" -eq 0 ]] && command -v conda >/dev/null 2>&1; then
  eval "$(conda shell.bash hook)"
  for env_name in "${KF_CONDA_ENV:-}" kenforma-801 kenforma; do
    if [[ -z "$env_name" ]]; then
      continue
    fi
    if conda activate "$env_name" 2>/dev/null; then
      if command -v gmsh >/dev/null 2>&1; then
        echo "gmsh $(command -v gmsh) (from ${env_name})"
        gmsh_ok=1
        conda deactivate || true
        break
      fi
      conda deactivate || true
    fi
  done
fi
if [[ "$gmsh_ok" -eq 0 ]]; then
  echo "::error::kf-fem runner ${runner} is missing gmsh (not on PATH and not importable). Add the kf-fem label only after gmsh is installed (system gmsh or extras_require.fem). The fem job fails, it does not skip."
  exit 1
fi
