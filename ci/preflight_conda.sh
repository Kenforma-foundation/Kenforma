#!/usr/bin/env bash
# Provision or reuse the hardware.yml OCC env: the same micromamba
# cache the tier jobs use (~/.cache/kf-occ-envs, keyed by ENV_LAYOUT
# plus the lock). No named kenforma / kenforma-801 conda env.
#
#   bash ci/preflight_conda.sh
#
# hardware.yml quick (and fem) run this after Runner kind and before
# Install. A finished env is a hit; a missing one is created from
# ci/occ-gate/occ-8.0.1.2.lock (ci/occ_gate.py env-prep). Fails only
# if provisioning fails or OCC.VERSION < 8. Andrew: no runner needs a
# hand-made kenforma conda env (gate-4 job 124732174590).
# Pinned by tests/test_hardware_preflight.py.
set -euo pipefail

runner="${RUNNER_NAME:-unknown}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
H="python3 $here/occ_gate.py"
v=8.0.1.2
lock="$here/occ-gate/occ-$v.lock"
if [[ ! -f "$lock" ]]; then
  echo "::error::missing $lock on runner ${runner}"
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo "::error::python3 is not on PATH on runner ${runner}; ci/preflight_conda.sh calls ci/occ_gate.py"
  exit 1
fi
: "${GITHUB_ENV:?set by the runner}"
: "${RUNNER_TEMP:?set by the runner}"

if [[ -n "${KF_OCC_CACHE_ROOT:-}" ]]; then
  root="$KF_OCC_CACHE_ROOT"
else
  : "${RUNNER_WORKSPACE:?set by the runner}"
  rc=0
  root=$($H cache-root --workspace "$RUNNER_WORKSPACE") || rc=$?
  if [[ $rc -ne 0 ]]; then
    echo "::error::cannot resolve ~/.cache/kf-occ-envs on runner ${runner}: ${root}"
    exit 1
  fi
fi
mkdir -p "$root" || { echo "::error::cannot create ${root} on runner ${runner}"; exit 1; }
if [[ ! -w "$root" ]]; then
  echo "::error::${root} is not writable on runner ${runner}"
  exit 1
fi

prep_args=(env-prep --root "$root" --lock "$lock")
if [[ -n "${KF_OCC_MIN_FREE_GB:-}" ]]; then
  prep_args+=(--min-free-gb "$KF_OCC_MIN_FREE_GB")
fi
rc=0
out=$($H "${prep_args[@]}") || rc=$?
echo "$out"
if [[ $rc -ne 0 ]]; then
  echo "::error::OCC env-prep failed on runner ${runner}. hardware.yml quick/fem reuse or create ~/.cache/kf-occ-envs from ci/occ-gate/occ-${v}.lock (same cache as the occ-gate tier jobs). ${out}"
  exit 1
fi
prefix=$(echo "$out" | sed -n 's/^prefix=//p')
action=$(echo "$out" | sed -n 's/^action=//p')
if [[ -z "$prefix" || -z "$action" ]]; then
  echo "::error::OCC env-prep printed no prefix/action on runner ${runner}"
  exit 1
fi

if [[ "$action" == create ]]; then
  MM="$root/bin/micromamba-2.0.5/micromamba"
  if [[ -f "$root/bin/micromamba-2.0.5" ]]; then
    rm -f "$root/bin/micromamba-2.0.5"
  fi
  if [[ ! -x "$MM" ]]; then
    mkdir -p "$(dirname "$MM")" "$RUNNER_TEMP/mm"
    curl -sSL --retry 3 -o "$RUNNER_TEMP/mm/mm.tar.bz2" https://conda.anaconda.org/conda-forge/linux-64/micromamba-2.0.5-0.tar.bz2 \
      || { echo "::error::micromamba download failed on runner ${runner}"; exit 1; }
    echo "bfc2e3a414d651af7508c49998a12b5cf3c7029d56c5ef37c9a3248cd7faef78  $RUNNER_TEMP/mm/mm.tar.bz2" | sha256sum -c - \
      || { echo "::error::micromamba sha256 mismatch on runner ${runner}"; exit 1; }
    tar -xjf "$RUNNER_TEMP/mm/mm.tar.bz2" -C "$RUNNER_TEMP/mm" bin/micromamba \
      || { echo "::error::micromamba extract failed on runner ${runner}"; exit 1; }
    install -m 0755 "$RUNNER_TEMP/mm/bin/micromamba" "$MM"
  fi
  export MAMBA_ROOT_PREFIX="${MAMBA_ROOT_PREFIX:-$RUNNER_TEMP/mamba-root}"
  export CONDA_PKGS_DIRS="${CONDA_PKGS_DIRS:-$RUNNER_TEMP/mamba-pkgs}"
  "$MM" create -y -q -p "$prefix" -f "$lock" || {
    rm -rf "$prefix"
    echo "::error::micromamba create failed for ${v} on runner ${runner}"
    exit 1
  }
  touch "$prefix/.complete"
  $H seal --path "$prefix"
fi

py="$prefix/bin/python"
if [[ ! -x "$py" ]]; then
  echo "::error::OCC env ${prefix} has no python on runner ${runner}"
  exit 1
fi
ver=$("$py" -c 'import OCC; print(OCC.VERSION)') || {
  echo "::error::OCC env ${prefix} cannot import OCC on runner ${runner}"
  exit 1
}
major=${ver%%.*}
if ! [[ "$major" =~ ^[0-9]+$ ]] || [[ "$major" -lt 8 ]]; then
  echo "::error::pythonocc-core ${ver} on runner ${runner} (prefix ${prefix}) is < 8. hardware.yml quick/fem need pythonocc-core >= 8 from the micromamba cache (~/.cache/kf-occ-envs). Rebuild from ci/occ-gate/occ-${v}.lock."
  exit 1
fi

echo "OCC_GATE_ROOT=${root}" >> "$GITHUB_ENV"
echo "KF_OCC_PREFIX=${prefix}" >> "$GITHUB_ENV"
echo "KF_CONDA_ENV=${prefix}" >> "$GITHUB_ENV"
echo "kf-occ-envs ${action} prefix=${prefix} OCC.VERSION=${ver} on runner ${runner}"
