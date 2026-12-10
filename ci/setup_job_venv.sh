#!/usr/bin/env bash
# Job-local venv for the self-hosted runners.
#
# hardware.yml and ci.yml both call this. The chosen conda env only
# bootstraps the venv; pip never installs into that env or into ~/.local.
# Arguments are the pip requirements for this job, for example:
#
#   bash ci/setup_job_venv.sh -e '.[dev,ui]' 'ruff==0.15.8' -c ci/constraints-qt.txt
#   bash ci/setup_job_venv.sh -e '.[dev]'
#   bash ci/setup_job_venv.sh pytest
#
# A child bash does not inherit the runner's -e, so this file sets it.
set -euo pipefail
# ci.yml sets KF_BOOTSTRAP_PYTHON to ci/fetch_python.sh's interpreter,
# so its jobs need no conda and run on the cpu runners.
# hardware.yml quick/fem: ci/preflight_conda.sh writes KF_OCC_PREFIX
# to the micromamba cache (~/.cache/kf-occ-envs). Use that python.
# hardware.yml full (T4) and quick/fem: ci/preflight_conda.sh writes
# KF_OCC_PREFIX. laptop-display leaves
# it unset and bootstraps from kenforma-801 when `conda env list`
# has that env (rebuild from ci/occ-gate/occ-<pin>.lock so
# OCC.VERSION matches ci/tiers.conf OCC_VERSION), otherwise kenforma.
# The name is exported as KF_CONDA_ENV and written to $GITHUB_ENV so
# later hardware.yml steps activate the same env. Runners: laptop
# (aduggleby) or a cloud GPU (kf-runner-gpu-1, kf-runner-gpu2).
# `conda` must be on the step's PATH for laptop-display: steps
# run bash --noprofile --norc, so `conda init` (.bashrc) never
# reaches them. Put <miniconda>/condabin in the runner's .path file
# (docs/self-hosted-runner.md, cloud GPU setup).
if [[ -n "${KF_BOOTSTRAP_PYTHON:-}" ]]; then
  if [[ ! -x "$KF_BOOTSTRAP_PYTHON" ]]; then
    echo "::error::KF_BOOTSTRAP_PYTHON=$KF_BOOTSTRAP_PYTHON is not executable on runner ${RUNNER_NAME:-unknown}"
    exit 1
  fi
  PATH="$(dirname "$KF_BOOTSTRAP_PYTHON"):$PATH"
elif [[ -n "${KF_OCC_PREFIX:-}" ]]; then
  if [[ ! -x "$KF_OCC_PREFIX/bin/python" ]]; then
    echo "::error::KF_OCC_PREFIX=$KF_OCC_PREFIX/bin/python is not executable on runner ${RUNNER_NAME:-unknown}; ci/preflight_conda.sh writes KF_OCC_PREFIX"
    exit 1
  fi
  PATH="$KF_OCC_PREFIX/bin:$PATH"
  export CONDA_PREFIX="$KF_OCC_PREFIX"
  KF_CONDA_ENV="${KF_CONDA_ENV:-$KF_OCC_PREFIX}"
  export KF_CONDA_ENV
  if [[ -z "${GITHUB_ENV:-}" ]]; then
    echo "::error::GITHUB_ENV is not set on runner ${RUNNER_NAME:-unknown}; ci/setup_job_venv.sh writes KF_CONDA_ENV there"
    exit 1
  fi
  printf 'KF_CONDA_ENV=%s\n' "$KF_CONDA_ENV" >> "$GITHUB_ENV"
  echo "KF_CONDA_ENV=$KF_CONDA_ENV (kf-occ-envs) on runner ${RUNNER_NAME:-unknown}"
else
  if ! command -v conda >/dev/null 2>&1; then
    echo "::error::conda not on PATH on runner ${RUNNER_NAME:-unknown}; hardware.yml jobs bootstrap from kenforma-801 or kenforma (runners aduggleby, kf-runner-gpu-1, kf-runner-gpu2). Put <miniconda>/condabin in the runner's .path and restart the runner; conda init does not reach a --noprofile --norc step."
    exit 1
  fi
  eval "$(conda shell.bash hook)"
  # Read-only. Prefer kenforma-801 (pythonocc-core 8.0.1.2) when listed.
  names="$(conda env list | awk 'NF && $1 !~ /^#/ { print $1 }')"
  if printf '%s\n' "$names" | grep -qx kenforma-801; then
    KF_CONDA_ENV=kenforma-801
  else
    KF_CONDA_ENV=kenforma
  fi
  export KF_CONDA_ENV
  if [[ -z "${GITHUB_ENV:-}" ]]; then
    echo "::error::GITHUB_ENV is not set on runner ${RUNNER_NAME:-unknown}; ci/setup_job_venv.sh writes KF_CONDA_ENV there"
    exit 1
  fi
  echo "KF_CONDA_ENV=$KF_CONDA_ENV" >> "$GITHUB_ENV"
  echo "KF_CONDA_ENV=$KF_CONDA_ENV on runner ${RUNNER_NAME:-unknown}"
  conda activate "$KF_CONDA_ENV"
fi
# Bootstrap only. This interpreter creates the venv; pip does not target
# the conda env or the user site.
python -m venv "$RUNNER_TEMP/kf-venv"
# Later `conda activate` puts conda's bin ahead of this entry. Steps call the venv by path.
echo "$RUNNER_TEMP/kf-venv/bin" >> "$GITHUB_PATH"
# pip's download and wheel cache, one per runner user, kept between jobs
# (Andrew's CI cost cut, 2026-09-26). Both bootstraps (conda for
# hardware.yml, ci/fetch_python.sh for ci.yml) come through here. It is
# a cache only: pip still installs into the job venv above, which stays
# per-job and is removed at job end. Not RUNNER_TEMP (wiped per job),
# not the venv, and not ~/.cache/pip, which the maintainer shares on
# the laptop. PIP_CACHE_DIR moves the cache; it does not retarget pip.
if [[ -z "${HOME:-}" ]]; then
  echo "::error::HOME is not set on runner ${RUNNER_NAME:-unknown}; PIP_CACHE_DIR is \$HOME/.cache/kf-pip"
  exit 1
fi
export PIP_CACHE_DIR="$HOME/.cache/kf-pip"
mkdir -p "$PIP_CACHE_DIR"
"$RUNNER_TEMP/kf-venv/bin/python" -m pip install --no-user "$@" -q
pyver=$("$RUNNER_TEMP/kf-venv/bin/python" -c 'import sys; print("%d.%d" % sys.version_info[:2])')
conda_site="${CONDA_PREFIX:-}/lib/python${pyver}/site-packages"
venv_site=$("$RUNNER_TEMP/kf-venv/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
# After pip, so the resolver never sees the conda env and cannot
# uninstall the maintainer's packages. Imports of pythonocc and osqp
# still resolve there, behind the venv. jax does not: the laptop's CUDA
# jax is in ~/.local, so hardware full passes 'jax[cuda12]==...' here.
# No conda imports behind a fetched-Python venv.
if [[ -z "${KF_BOOTSTRAP_PYTHON:-}" && -d "$conda_site" ]]; then
  printf '%s\n' "$conda_site" > "${venv_site}/conda-env-imports.pth"
fi
