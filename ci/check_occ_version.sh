#!/usr/bin/env bash
# Print the hardware job's conda env and OCC.VERSION from the job venv.
# hardware.yml calls this immediately after Install.
#
#   bash ci/check_occ_version.sh warn   # quick: ::warning:: if OCC.VERSION != pin
#   bash ci/check_occ_version.sh fail   # full:  ::error:: and exit 1 on mismatch
#
# The pin is ci/tiers.conf OCC_VERSION. full requires an exact string
# match so a stale kenforma-801 still on 8.0.1 cannot go green. quick
# only warns so gpu2/cpu-1 stay green until Andrew rebuilds
# kenforma-801 from ci/occ-gate/occ-<pin>.lock (see
# docs/self-hosted-runner.md §5.3).
set -euo pipefail
mode="${1:-}"
if [[ "$mode" != warn && "$mode" != fail ]]; then
  echo "::error::ci/check_occ_version.sh wants warn or fail, got ${mode:-empty}"
  exit 2
fi
: "${RUNNER_TEMP:?set by the runner}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
pin="$(awk -F= '$1=="OCC_VERSION"{print $2; exit}' "$here/tiers.conf")"
if [[ -z "$pin" ]]; then
  echo "::error::ci/tiers.conf has no OCC_VERSION"
  exit 2
fi
export KF_OCC_PIN="$pin"
if [[ -n "${KF_OCC_PREFIX:-}" ]]; then
  export CONDA_PREFIX="$KF_OCC_PREFIX"
  export KF_CONDA_ENV="${KF_CONDA_ENV:-$KF_OCC_PREFIX}"
else
  : "${KF_CONDA_ENV:?set by ci/setup_job_venv.sh}"
  if ! command -v conda >/dev/null 2>&1; then
    echo "::error::conda not on PATH on runner ${RUNNER_NAME:-unknown}; cannot activate \$KF_CONDA_ENV"
    exit 1
  fi
  eval "$(conda shell.bash hook)"
  conda activate "$KF_CONDA_ENV"
fi
export KF_OCC_CHECK_MODE="$mode"
"$RUNNER_TEMP/kf-venv/bin/python" - <<'PY'
import os
import sys

runner = os.environ.get('RUNNER_NAME', 'unknown')
env_name = os.environ.get('KF_CONDA_ENV', '')
prefix = os.environ.get('CONDA_PREFIX', '')
mode = os.environ.get('KF_OCC_CHECK_MODE', '')
pin = os.environ.get('KF_OCC_PIN', '')
print(f'runner: {runner}')
print(f'conda env: {env_name}')
print(f'conda prefix: {prefix}')
print(f'OCC pin: {pin}')
try:
    import OCC
except ImportError as exc:
    print(
        f'::error::runner {runner} env {env_name} (prefix {prefix}): '
        f'job venv cannot import OCC ({exc})'
    )
    sys.exit(1)

version = getattr(OCC, 'VERSION', '')
print(f'OCC.VERSION: {version}')
if not pin:
    print('::error::KF_OCC_PIN is empty (ci/tiers.conf OCC_VERSION)')
    sys.exit(2)
if str(version) == pin:
    sys.exit(0)
message = (
    f'runner {runner} env {env_name} (prefix {prefix}) has '
    f'pythonocc-core {version}; pin is {pin} (ci/tiers.conf OCC_VERSION). '
    f'Rebuild kenforma-801 from ci/occ-gate/occ-{pin}.lock: '
    f'conda env remove -y -n kenforma-801 && '
    f'conda create -y -n kenforma-801 --file ci/occ-gate/occ-{pin}.lock'
)
if mode == 'fail':
    print(f'::error::{message}')
    sys.exit(1)
print(f'::warning::{message}')
PY
