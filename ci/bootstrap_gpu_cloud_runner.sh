#!/usr/bin/env bash
# Idempotent bootstrap for a cloud GPU runner (kf-runner-l4-1 and kin).
#
# Creates the laptop-spec kenforma-801 conda env from
# ci/occ-gate/occ-<OCC_VERSION>.lock (pythonocc-core 8.0.1.2, same lock
# as docs/self-hosted-runner.md §5.3) when the env is missing or
# OCC.VERSION != the pin. Checks nvidia-smi and EGL. Does not
# pip-install into the env. Does not set LD_LIBRARY_PATH.
#
#   bash ci/bootstrap_gpu_cloud_runner.sh
#
# Run on the VM as the runner user, from a kenforma checkout. Not a
# hardware.yml job step. Pinned by tests/test_bootstrap_gpu_cloud_runner.py.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
runner="${RUNNER_NAME:-unknown}"
# Loader vars must stay unset (ci/record_qt_pins.py fails the job).
for var in LD_LIBRARY_PATH LD_PRELOAD QT_PLUGIN_PATH QT_QPA_PLATFORM_PLUGIN_PATH; do
  if [[ -n "${!var:-}" ]]; then
    echo "::error::$var is set on runner $runner; unset it (ci/record_qt_pins.py fails the job)"
    exit 1
  fi
done

if ! command -v nvidia-smi >/dev/null 2>&1; then
  echo "::error::nvidia-smi is not on PATH on runner $runner"
  exit 1
fi
if ! nvidia-smi; then
  echo "::error::nvidia-smi failed on runner $runner"
  exit 1
fi

# EGL: glvnd libEGL plus a vendor ICD (NVIDIA on the L4; Mesa is ok).
egl_ok=0
if [[ -r /sbin/ldconfig ]] || command -v ldconfig >/dev/null 2>&1; then
  ldconfig_bin=/sbin/ldconfig
  command -v ldconfig >/dev/null 2>&1 && ldconfig_bin=$(command -v ldconfig)
  if grep -F -q -- 'libEGL.so.1' < <("$ldconfig_bin" -p); then
    egl_ok=1
  fi
fi
if [[ "$egl_ok" -eq 0 ]]; then
  if compgen -G '/usr/lib/*/libEGL.so.1' >/dev/null \
      || [[ -e /usr/lib/libEGL.so.1 ]]; then
    egl_ok=1
  fi
fi
if [[ "$egl_ok" -eq 0 ]]; then
  echo "::error::libEGL.so.1 is missing on runner $runner; install libegl1 and the NVIDIA EGL vendor (or libegl-mesa0)"
  exit 1
fi
if ! compgen -G '/usr/share/glvnd/egl_vendor.d/*.json' >/dev/null; then
  echo "::error::no EGL vendor ICD under /usr/share/glvnd/egl_vendor.d on runner $runner"
  exit 1
fi

if ! command -v conda >/dev/null 2>&1; then
  echo "::error::conda not on PATH on runner $runner; put <miniconda>/condabin on PATH"
  exit 1
fi

pin="$(awk -F= '$1=="OCC_VERSION"{print $2; exit}' "$here/tiers.conf")"
if [[ -z "$pin" ]]; then
  echo "::error::ci/tiers.conf has no OCC_VERSION"
  exit 2
fi
lock="$here/occ-gate/occ-${pin}.lock"
if [[ ! -f "$lock" ]]; then
  echo "::error::lock $lock is missing on runner $runner"
  exit 1
fi

eval "$(conda shell.bash hook)"
names="$(conda env list | awk 'NF && $1 !~ /^#/ { print $1 }')"
need_create=1
if printf '%s\n' "$names" | grep -qx kenforma-801; then
  conda activate kenforma-801
  have="$(python -c 'import OCC; print(getattr(OCC, "VERSION", ""))' || true)"
  if [[ "$have" == "$pin" ]]; then
    echo "kenforma-801 already at pythonocc-core $pin; skipping create"
    need_create=0
  else
    echo "kenforma-801 has OCC.VERSION='$have'; pin is $pin; recreating"
    conda deactivate || true
    conda env remove -y -n kenforma-801
  fi
fi
if [[ "$need_create" -eq 1 ]]; then
  conda create -y -n kenforma-801 --file "$lock"
  conda activate kenforma-801
fi

have="$(python -c 'import OCC; print(OCC.VERSION)')"
if [[ "$have" != "$pin" ]]; then
  echo "::error::kenforma-801 has pythonocc-core $have; pin is $pin (ci/tiers.conf OCC_VERSION) on runner $runner"
  exit 1
fi
# The laptop-spec env is jax-free; hardware.yml full pip-installs jax into
# the job venv, not into kenforma-801.
if conda list -n kenforma-801 --json 2>/dev/null | grep -q '"name": "jax"'; then
  echo "::error::kenforma-801 contains jax on runner $runner; the laptop-spec env is jax-free"
  exit 1
fi
python -c "import OCC, osqp; print('OCC.VERSION', OCC.VERSION)"

# Optional MOOSE+gmsh check (kf-fem). Off by default: this script is
# for cloud GPU quick runners (l4-1) that do not have MOOSE. Set
# KF_BOOTSTRAP_CHECK_FEM=1 to fail if either tool is missing. Without
# the flag, missing tools print a note and do not fail. Add the
# kf-fem label only after both are installed.
moose_dir="${MOOSE_DIR:-$HOME/projects/moose}"
moose_exe="${KENFORMA_MOOSE_EXE:-$moose_dir/modules/solid_mechanics/solid_mechanics-opt}"
moose_ok=0
gmsh_ok=0
if [[ -x "$moose_exe" ]] || command -v "$moose_exe" >/dev/null 2>&1; then
  moose_ok=1
  echo "MOOSE $moose_exe"
fi
if command -v gmsh >/dev/null 2>&1; then
  gmsh_ok=1
  echo "gmsh $(command -v gmsh)"
elif python -c 'import gmsh' >/dev/null 2>&1; then
  gmsh_ok=1
  echo "gmsh importable from kenforma-801"
fi
if [[ "$moose_ok" -eq 0 || "$gmsh_ok" -eq 0 ]]; then
  missing=()
  [[ "$moose_ok" -eq 0 ]] && missing+=("MOOSE ($moose_exe)")
  [[ "$gmsh_ok" -eq 0 ]] && missing+=("gmsh")
  msg="MOOSE/gmsh not ready on runner $runner: ${missing[*]}. Add the kf-fem label only after MOOSE and gmsh are installed."
  if [[ "${KF_BOOTSTRAP_CHECK_FEM:-}" == "1" ]]; then
    echo "::error::$msg"
    exit 1
  fi
  echo "note: $msg (set KF_BOOTSTRAP_CHECK_FEM=1 to fail)"
fi

echo "bootstrap ok: kenforma-801 pythonocc-core $pin on runner $runner"
