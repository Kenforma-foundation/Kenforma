#!/usr/bin/env bash
# The locked pythonocc-core 8.0.1.2 env and a job venv from the tree under test.
#
#   bash ci/occ-gate/prep.sh <tree>
#
# pr-tier.yml, checkpoint.yml and release.yml call this on a gate runner
# ([self-hosted, linux, kf-occ-gate]) after `ci/runner_kind.sh occ-gate`.
# It writes OCC_GATE_ROOT and OCC_VENV to $GITHUB_ENV, and $OUT/8.0.1.2/build.txt.
#
# Env cache: one env per lock at ~/.cache/kf-occ-envs/<env key> of the
# runner user (ci/occ_gate.py cache-root reads the home from the password
# database and refuses a root inside $RUNNER_WORKSPACE or _work: exit 3,
# infra). env-prep keeps the 2 newest lock envs and refuses to create one
# with under 20 GB free (exit 3, infra, not red). A finished env gets a
# .complete marker and is sealed read-only. The env key is sha256 of
# ci/occ_gate.py ENV_LAYOUT plus the lock, unchanged from the occ gate,
# so a runner that already holds the 8.0.1.2 env reuses it.
# Every failure here writes $OUT/infra.txt and exits 3: infra, one rerun.
set -euo pipefail
: "${OUT:?set by the workflow}" "${RUNNER_TEMP:?set by the runner}" "${GITHUB_ENV:?set by the runner}"
[[ $# -eq 1 ]] || { echo "::error::usage: prep.sh <tree>"; exit 2; }
tree=$(cd "$1" && pwd)
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
H="python3 $here/occ_gate.py"
v=8.0.1.2
lock="$here/occ-gate/occ-$v.lock"
mkdir -p "$OUT/$v"
infra() { echo "$1" > "$OUT/infra.txt"; echo "::error::INFRA: $1"; exit 3; }

rc=0; root=$($H cache-root --workspace "${RUNNER_WORKSPACE:-}") || rc=$?
[[ $rc -eq 0 ]] || infra "$(echo "$root" | sed -n 's/^::error::INFRA: //p')"
mkdir -p "$root" || infra "cannot create $root"
if [[ ! -w "$root" ]]; then
  infra "$root is not writable by the runner user"
fi
echo "OCC_GATE_ROOT=$root" >> "$GITHUB_ENV"
export OCC_GATE_ROOT="$root"
df -h "$OCC_GATE_ROOT"

# The file must be named micromamba: 2.x refuses any other MAMBA_EXE
# and skips post-link scripts. Layout 1 used the file
# bin/micromamba-2.0.5, which is now this directory's name.
MM="$OCC_GATE_ROOT/bin/micromamba-2.0.5/micromamba"
if [[ -f "$OCC_GATE_ROOT/bin/micromamba-2.0.5" ]]; then
  rm -f "$OCC_GATE_ROOT/bin/micromamba-2.0.5"
fi
if [[ ! -x "$MM" ]]; then
  mkdir -p "$(dirname "$MM")" "$RUNNER_TEMP/mm"
  curl -sSL --retry 3 -o "$RUNNER_TEMP/mm/mm.tar.bz2" https://conda.anaconda.org/conda-forge/linux-64/micromamba-2.0.5-0.tar.bz2 \
    || infra "micromamba download failed"
  echo "bfc2e3a414d651af7508c49998a12b5cf3c7029d56c5ef37c9a3248cd7faef78  $RUNNER_TEMP/mm/mm.tar.bz2" | sha256sum -c - \
    || infra "micromamba sha256 mismatch"
  tar -xjf "$RUNNER_TEMP/mm/mm.tar.bz2" -C "$RUNNER_TEMP/mm" bin/micromamba
  install -m 0755 "$RUNNER_TEMP/mm/bin/micromamba" "$MM"
fi
export MAMBA_ROOT_PREFIX="$RUNNER_TEMP/mamba-root" CONDA_PKGS_DIRS="$RUNNER_TEMP/mamba-pkgs"

t0=$(date +%s)
rc=0; out=$($H env-prep --root "$OCC_GATE_ROOT" --lock "$lock") || rc=$?
echo "$out"
[[ $rc -eq 0 ]] || infra "$(echo "$out" | sed -n 's/^::error::INFRA: //p')"
prefix=$(echo "$out" | sed -n 's/^prefix=//p'); action=$(echo "$out" | sed -n 's/^action=//p')
if [[ $action == create ]]; then
  "$MM" create -y -q -p "$prefix" -f "$lock" || { rm -rf "$prefix"; infra "micromamba create failed for $v"; }
  touch "$prefix/.complete"
  $H seal --path "$prefix"
fi
$H builds --prefix "$prefix" > "$OUT/$v/build.txt"
echo "$v: $action in $(( $(date +%s) - t0 )) s: $(cat "$OUT/$v/build.txt")"

# Job venv: pip install -e '<tree>[dev]' -c "$here/constraints-ezdxf.txt"
# (not constraints-qt.txt: those Qt pins must not enter this venv).
# The conda env's site-packages go on a .pth so OCC, ezdxf and
# reportlab import.
export PIP_CACHE_DIR="$HOME/.cache/kf-pip"
venv="$RUNNER_TEMP/venv-$v"
t0=$(date +%s)
"$prefix/bin/python" -m venv "$venv"
"$venv/bin/python" -m pip install --no-user -q -c "$here/constraints-ezdxf.txt" -e "${tree}[dev]" \
  || infra "pip install failed for $v"
pyver=$("$venv/bin/python" -c 'import sys; print("%d.%d" % sys.version_info[:2])')
site=$("$venv/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
printf '%s\n' "$prefix/lib/python$pyver/site-packages" > "$site/conda-env-imports.pth"
"$venv/bin/python" -c "import OCC, ezdxf, reportlab; print('$v', OCC.VERSION)"
echo "OCC_VENV=$venv" >> "$GITHUB_ENV"
echo "$v venv in $(( $(date +%s) - t0 )) s"
