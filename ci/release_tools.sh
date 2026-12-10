#!/usr/bin/env bash
# The release tier's command-line test tools (docs/self-hosted-runner.md
# section 0.1). Lead's ruling 2026-09-29 06:13 CT: gitleaks and the
# LibreDWG CLI are installed with pinned versions, never allowlisted, so
# tests/test_gitleaks_allowlist.py and tests/test_dwg_external_converter.py
# run instead of skipping.
#
#   bash ci/release_tools.sh <tree> <dest> <micromamba>
#
# gitleaks: the release tarball ci.yml's secret scan uses (same version,
# same sha256), checked before extraction. LibreDWG: a separate env from
# ci/release-libredwg.lock (explicit URLs with md5s). Both bin dirs go on
# $GITHUB_PATH for the later steps. Any failure exits 3 (infra).
# Pinned by tests/test_release_tier.py.
set -euo pipefail
GITLEAKS_VERSION=8.28.0
GITLEAKS_SHA256=a65b5253807a68ac0cafa4414031fd740aeb55f54fb7e55f386acb52e6a840eb
LIBREDWG_VERSION=0.11.3876
[[ $# -eq 3 ]] || { echo "::error::usage: release_tools.sh <tree> <dest> <micromamba>"; exit 2; }
tree=$(cd "$1" && pwd); dest=$2; mm=$3
: "${GITHUB_PATH:?set by the runner}"
infra() { echo "::error::INFRA: release tools: $1"; exit 3; }
mkdir -p "$dest/bin"

url="https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz"
curl -sSL --retry 3 -o "$dest/gitleaks.tar.gz" "$url" || infra "gitleaks download failed"
echo "${GITLEAKS_SHA256}  $dest/gitleaks.tar.gz" | sha256sum -c - || infra "gitleaks sha256 mismatch"
tar -xzf "$dest/gitleaks.tar.gz" -C "$dest/bin" gitleaks || infra "gitleaks extract failed"
rm -f "$dest/gitleaks.tar.gz"
got=$("$dest/bin/gitleaks" version) || infra "gitleaks does not run"
[[ "$got" == "$GITLEAKS_VERSION" ]] || infra "gitleaks reports $got, want $GITLEAKS_VERSION"

[[ -x "$mm" ]] || infra "micromamba not at $mm"
MAMBA_ROOT_PREFIX="$dest/mamba-root" CONDA_PKGS_DIRS="$dest/mamba-pkgs" \
  "$mm" create -y -q -p "$dest/libredwg" -f "$tree/ci/release-libredwg.lock" || infra "libredwg env create failed"
for tool in dxf2dwg dwg2dxf dwgread; do
  got=$("$dest/libredwg/bin/$tool" --version 2>&1 | head -n 1) || infra "$tool does not run"
  [[ "$got" == "$tool $LIBREDWG_VERSION" ]] || infra "$tool reports '$got', want '$tool $LIBREDWG_VERSION'"
done

echo "$dest/bin" >> "$GITHUB_PATH"
echo "$dest/libredwg/bin" >> "$GITHUB_PATH"
echo "release tools: gitleaks $GITLEAKS_VERSION, libredwg $LIBREDWG_VERSION"
