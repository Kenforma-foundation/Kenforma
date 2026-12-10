#!/usr/bin/env bash
# Pinned CPython for the ci.yml jobs, on either self-hosted runner.
#
#   bash ci/fetch_python.sh    # step id "python"; writes python-path to GITHUB_OUTPUT
#
# A python-build-standalone install_only build, fetched into
# $RUNNER_TEMP/kf-python and checked against its sha256. It is
# relocatable: bin/python3.12 links libpython statically and has RPATH
# $ORIGIN/../lib, so it runs with no LD_LIBRARY_PATH. actions/setup-python
# is not used: its CPython build has RUNPATH
# /opt/hostedtoolcache/Python/<version>/x64/lib, so under a self-hosted
# runner's _work/_tool it needs the LD_LIBRARY_PATH that setup-python
# exports, and ci/record_qt_pins.py rightly fails on any loader variable.
# No sudo, no apt, no job environment change. A verified tarball is kept
# in KF_TOOL_CACHE (default $RUNNER_TOOL_CACHE/kenforma, else
# ~/.cache/kenforma-tools) so a later job does not need a live GitHub
# release download. Unverified bytes are never stored there.
set -euo pipefail

PY_VERSION='3.12.14'
PBS_RELEASE='20260924'
PBS_SHA256='269b2c99e4db15b242bf01832f4fea1e8f1a664f273cff519393f296e9820b41'
# Must be updated together with PBS_RELEASE and PY_VERSION.
PBS_ASSET_ID='586643551'
# Curl budget. Worst case (attempts = retry+1):
#   primary  (1+1)*45 + 1*3 = 93s  — fallback starts within ~1.5 min
#   fallback (2+1)*60 + 2*3 = 186s
#   sum 279s (~4.7 min), inside the shortest Fetch Python job (5 min).
# A SHA256 cache hit does not use the network.
PRIMARY_RETRY=1
PRIMARY_RETRY_DELAY=3
PRIMARY_MAX_TIME=45
FALLBACK_RETRY=2
FALLBACK_RETRY_DELAY=3
FALLBACK_MAX_TIME=60
CURL_CONNECT_TIMEOUT=20
CURL_SPEED_LIMIT=10240
CURL_SPEED_TIME=30
asset="cpython-${PY_VERSION}+${PBS_RELEASE}-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
url="https://github.com/astral-sh/python-build-standalone/releases/download/${PBS_RELEASE}/${asset}"
fallback_url="https://api.github.com/repos/astral-sh/python-build-standalone/releases/assets/${PBS_ASSET_ID}"
runner="${RUNNER_NAME:-unknown}"
dest="$RUNNER_TEMP/kf-python"
archive="$RUNNER_TEMP/kf-python.tar.gz"

if [[ "$(uname -m)" != "x86_64" ]]; then
  echo "::error::runner $runner is $(uname -m); ci/fetch_python.sh pins an x86_64 build"
  exit 1
fi
for tool in curl sha256sum tar; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "::error::$tool is not on PATH on runner $runner; ci/fetch_python.sh needs curl, sha256sum and tar"
    exit 1
  fi
done

tool_cache="${KF_TOOL_CACHE:-}"
[[ -n "$tool_cache" ]] || {
  [[ -n "${RUNNER_TOOL_CACHE:-}" ]] && tool_cache="$RUNNER_TOOL_CACHE/kenforma"
}
[[ -n "$tool_cache" ]] || tool_cache="${HOME}/.cache/kenforma-tools"
mkdir -p "$tool_cache"
cached="$tool_cache/python-${PBS_SHA256}.tar.gz"

from_cache=0
[[ -f "$cached" ]] && [[ "$(sha256sum "$cached" | cut -d' ' -f1)" == "$PBS_SHA256" ]] && {
  cp -f "$cached" "$archive"
  from_cache=1
}

primary_curl=(
  --retry "$PRIMARY_RETRY" --retry-delay "$PRIMARY_RETRY_DELAY"
  --retry-all-errors --connect-timeout "$CURL_CONNECT_TIMEOUT"
  --max-time "$PRIMARY_MAX_TIME"
  --speed-limit "$CURL_SPEED_LIMIT" --speed-time "$CURL_SPEED_TIME"
)
fallback_curl=(
  --retry "$FALLBACK_RETRY" --retry-delay "$FALLBACK_RETRY_DELAY"
  --retry-all-errors --connect-timeout "$CURL_CONNECT_TIMEOUT"
  --max-time "$FALLBACK_MAX_TIME"
  --speed-limit "$CURL_SPEED_LIMIT" --speed-time "$CURL_SPEED_TIME"
)
auth=()
[[ -n "${GITHUB_TOKEN:-}" ]] && auth=(-H "Authorization: Bearer ${GITHUB_TOKEN}")

[[ "$from_cache" -eq 1 ]] || {
  used_fallback=0
  curl -fsSLo "$archive" "$url" "${primary_curl[@]}" \
    || used_fallback=1
  [[ "$used_fallback" -eq 0 ]] \
    || curl -fsSLo "$archive" "$fallback_url" \
      -H 'Accept: application/octet-stream' \
      "${auth[@]}" \
      "${fallback_curl[@]}" \
    || {
      echo "::error::failed to fetch CPython from $url and $fallback_url on runner $runner"
      exit 1
    }
  [[ "$used_fallback" -eq 1 ]] && printf '::%s::browser download of %s failed; fetched via %s\n' warning "$url" "$fallback_url"
}

echo "${PBS_SHA256}  ${archive}" | sha256sum -c -
[[ "$from_cache" -eq 1 ]] || {
  tmp="$cached.tmp.$$"
  cp -f "$archive" "$tmp"
  mv -f "$tmp" "$cached"
}
rm -rf "$dest"
mkdir -p "$dest"
tar xzf "$archive" -C "$dest" --strip-components=1
rm -f "$archive"

python_path="$dest/bin/python3.12"
# With no loader variable at all, as every later step runs it.
if ! env -u LD_LIBRARY_PATH "$python_path" -c 'import ssl, sqlite3, ctypes, venv, ensurepip'; then
  echo "::error::fetched CPython $PY_VERSION does not start without LD_LIBRARY_PATH on runner $runner"
  exit 1
fi
got="$(env -u LD_LIBRARY_PATH "$python_path" -c 'import platform; print(platform.python_version())')"
if [[ "$got" != "$PY_VERSION" ]]; then
  echo "::error::fetched CPython reports $got, pinned $PY_VERSION, on runner $runner"
  exit 1
fi
echo "python-path=$python_path" >> "$GITHUB_OUTPUT"
echo "CPython $got at $python_path"
