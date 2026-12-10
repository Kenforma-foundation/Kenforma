#!/usr/bin/env bash
# Pinned gitleaks for ci.yml's secret scan.
#
#   bash ci/install_gitleaks.sh
#
# Reads GITLEAKS_VERSION and GITLEAKS_SHA256 from the environment (ci.yml
# pins both). Fetches the linux_x64 tarball, checks sha256, and extracts
# ./gitleaks into the current directory. A verified copy is kept in
# KF_TOOL_CACHE (default $RUNNER_TOOL_CACHE/kenforma, else
# ~/.cache/kenforma-tools). Unverified bytes are never stored there.
# On a checksum mismatch the partial file is deleted and the download
# is retried once before failing.
set -euo pipefail

GITLEAKS_VERSION="${GITLEAKS_VERSION:-8.28.0}"
GITLEAKS_SHA256="${GITLEAKS_SHA256:-a65b5253807a68ac0cafa4414031fd740aeb55f54fb7e55f386acb52e6a840eb}"
# Curl budget. Worst case (attempts = retry+1):
#   (1+1)*45 + 1*3 = 93s per download
# Checksum-mismatch retry is one extra download: 186s, under 270s.
GITLEAKS_RETRY=1
GITLEAKS_RETRY_DELAY=3
GITLEAKS_MAX_TIME=45
CURL_CONNECT_TIMEOUT=20
CURL_SPEED_LIMIT=10240
CURL_SPEED_TIME=30
url="https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz"
runner="${RUNNER_NAME:-unknown}"
archive="$RUNNER_TEMP/gitleaks.tar.gz"
dest="${1:-.}"

if [[ "$(uname -m)" != "x86_64" ]]; then
  echo "::error::runner $runner is $(uname -m); ci/install_gitleaks.sh pins an x86_64 build"
  exit 1
fi
for tool in curl sha256sum tar; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "::error::$tool is not on PATH on runner $runner; ci/install_gitleaks.sh needs curl, sha256sum and tar"
    exit 1
  fi
done

tool_cache="${KF_TOOL_CACHE:-}"
[[ -n "$tool_cache" ]] || {
  [[ -n "${RUNNER_TOOL_CACHE:-}" ]] && tool_cache="$RUNNER_TOOL_CACHE/kenforma"
}
[[ -n "$tool_cache" ]] || tool_cache="${HOME}/.cache/kenforma-tools"
mkdir -p "$tool_cache" "$dest"
cached="$tool_cache/gitleaks-${GITLEAKS_SHA256}.tar.gz"

from_cache=0
[[ -f "$cached" ]] && [[ "$(sha256sum "$cached" | cut -d' ' -f1)" == "$GITLEAKS_SHA256" ]] && {
  cp -f "$cached" "$archive"
  from_cache=1
}

gitleaks_curl=(
  --retry "$GITLEAKS_RETRY" --retry-delay "$GITLEAKS_RETRY_DELAY"
  --retry-all-errors --connect-timeout "$CURL_CONNECT_TIMEOUT"
  --max-time "$GITLEAKS_MAX_TIME"
  --speed-limit "$CURL_SPEED_LIMIT" --speed-time "$CURL_SPEED_TIME"
)

[[ "$from_cache" -eq 1 ]] || {
  curl -fsSLo "$archive" "$url" "${gitleaks_curl[@]}" \
    || {
      echo "::error::failed to fetch gitleaks from $url on runner $runner"
      exit 1
    }
}

if ! echo "${GITLEAKS_SHA256}  ${archive}" | sha256sum -c -; then
  rm -f "$archive"
  from_cache=0
  echo "gitleaks checksum failed; deleted partial file, retrying once"
  curl -fsSLo "$archive" "$url" "${gitleaks_curl[@]}" \
    || {
      echo "::error::failed to fetch gitleaks from $url on runner $runner"
      exit 1
    }
  echo "${GITLEAKS_SHA256}  ${archive}" | sha256sum -c -
fi

[[ "$from_cache" -eq 1 ]] || {
  tmp="$cached.tmp.$$"
  cp -f "$archive" "$tmp"
  mv -f "$tmp" "$cached"
}

tar xzf "$archive" -C "$dest" gitleaks
chmod +x "$dest/gitleaks"
"$dest/gitleaks" version
rm -f "$archive"
