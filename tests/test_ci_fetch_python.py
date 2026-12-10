"""
tests/test_ci_fetch_python.py
=============================
``ci/fetch_python.sh`` retries the browser URL, then falls back to the
python-build-standalone REST asset when that download fails. A verified
tarball is stored in ``KF_TOOL_CACHE``; a SHA256 hit skips the network.

The pin is a curl shim: the primary GitHub releases URL fails (504 or
a stall), the REST asset is served from a local fixture tarball, the
sha256 check still runs, and a ``GITHUB_TOKEN`` value is never printed.
Both curl invocations must carry a transfer deadline whose parsed
worst-case budget fits in the shortest Fetch Python job. A valid
tarball whose digest does not match must fail the sha256 check on
either path, with no extraction and no cache write. A cache hit must
succeed even when curl is stubbed to fail. Skip the bash runs on
non-Linux.

Owned by the QA seat. No network.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
FETCH = REPO_ROOT / 'ci' / 'fetch_python.sh'
SECRET = 'ghp_test_token_ci_fetch_python_never_print_me'
ACCEPT = 'Accept: application/octet-stream'
_TIMEOUT_NAMES = (
    'PRIMARY_RETRY', 'PRIMARY_RETRY_DELAY', 'PRIMARY_MAX_TIME',
    'FALLBACK_RETRY', 'FALLBACK_RETRY_DELAY', 'FALLBACK_MAX_TIME',
    'CURL_CONNECT_TIMEOUT', 'CURL_SPEED_LIMIT', 'CURL_SPEED_TIME',
)
_LINUX = pytest.mark.skipif(sys.platform != 'linux', reason='bash runner script')

_SHIM = r'''#!/usr/bin/env python3
import json
import os
import shutil
import sys
import time
from pathlib import Path

log_path = Path(os.environ['CURL_SHIM_LOG'])
secret = os.environ.get('CURL_SHIM_SECRET', '')
argv = sys.argv[1:]
url = next((a for a in argv if a.startswith('http://') or a.startswith('https://')), '')
out = None
headers = []
saw_auth = False
i = 0
while i < len(argv):
    arg = argv[i]
    if arg in ('-H', '--header') and i + 1 < len(argv):
        value = argv[i + 1]
        if value.startswith('Authorization:'):
            saw_auth = True
        if secret and secret in value:
            headers.append(value.replace(secret, '<redacted>'))
        else:
            headers.append(value)
        i += 2
        continue
    if arg in ('-o', '--output') and i + 1 < len(argv):
        out = argv[i + 1]
        i += 2
        continue
    if arg.startswith('-') and not arg.startswith('--') and arg.endswith('o'):
        if i + 1 < len(argv) and not argv[i + 1].startswith('-'):
            out = argv[i + 1]
            i += 2
            continue
    i += 1

redacted = [a.replace(secret, '<redacted>') if secret and secret in a else a for a in argv]
entry = {
    'url': url,
    'out': out,
    'argv': redacted,
    'headers': headers,
    'saw_auth': saw_auth,
    'secret_in_argv': bool(secret) and any(secret in a for a in argv),
}
with log_path.open('a', encoding='utf-8') as fh:
    fh.write(json.dumps(entry) + '\n')

if 'releases/download/' in url:
    action = os.environ.get('CURL_SHIM_PRIMARY', '504')
elif '/releases/assets/' in url:
    action = os.environ.get('CURL_SHIM_FALLBACK', 'payload')
else:
    raise SystemExit(1)

if action == '504':
    print('curl: (22) The requested URL returned error: 504', file=sys.stderr)
    raise SystemExit(22)
if action == 'stall':
    time.sleep(float(os.environ.get('CURL_SHIM_STALL_SECONDS', '0.2')))
    print('curl: (28) Operation timed out', file=sys.stderr)
    raise SystemExit(28)
if not out:
    raise SystemExit(1)
if action == 'payload':
    shutil.copyfile(os.environ['CURL_SHIM_PAYLOAD'], out)
    raise SystemExit(0)
if action == 'partial':
    Path(out).write_bytes(b'partial')
    raise SystemExit(0)
raise SystemExit(1)
'''


def _timeouts() -> dict[str, int]:
    text = FETCH.read_text(encoding='utf-8')
    vals = {}
    for name in _TIMEOUT_NAMES:
        match = re.search(rf'^{name}=(\d+)\s*$', text, re.M)
        assert match, name
        vals[name] = int(match.group(1))
    return vals


def _worst_case(retries: int, delay: int, max_time: int) -> int:
    attempts = retries + 1
    delays = retries * delay
    return attempts * max_time + delays


def _write_shim(tmp_path: Path) -> Path:
    shim_dir = tmp_path / 'bin'
    shim_dir.mkdir(exist_ok=True)
    shim = shim_dir / 'curl'
    shim.write_text('#!' + sys.executable + '\n' + _SHIM.split('\n', 1)[1], encoding='utf-8')
    shim.chmod(shim.stat().st_mode | stat.S_IEXEC)
    return shim_dir


def _fixture_tarball(tmp_path: Path) -> tuple[Path, str]:
    root = tmp_path / 'fixture'
    bindir = root / 'python' / 'bin'
    bindir.mkdir(parents=True)
    py = bindir / 'python3.12'
    py.write_text(
        '#!/bin/bash\n'
        'for arg in "$@"; do\n'
        '  if [[ "$arg" == *platform.python_version* ]]; then\n'
        "    echo '3.12.14'\n"
        '    exit 0\n'
        '  fi\n'
        'done\n'
        'exit 0\n',
        encoding='utf-8',
    )
    py.chmod(0o755)
    tar_path = tmp_path / 'cpython.tar.gz'
    with tarfile.open(tar_path, 'w:gz') as tar:
        tar.add(root / 'python', arcname='python')
    digest = hashlib.sha256(tar_path.read_bytes()).hexdigest()
    return tar_path, digest


def _script_with_sha(tmp_path: Path, digest: str) -> Path:
    text = re.sub(
        r"^PBS_SHA256='[0-9a-f]{64}'$",
        f"PBS_SHA256='{digest}'",
        FETCH.read_text(encoding='utf-8'),
        count=1,
        flags=re.M,
    )
    dest = tmp_path / 'fetch_python.sh'
    dest.write_text(text, encoding='utf-8')
    dest.chmod(0o755)
    return dest


def _run_fetch(tmp_path: Path, script: Path, **shim_env: str) -> subprocess.CompletedProcess:
    shim_dir = _write_shim(tmp_path)
    log_path = tmp_path / 'curl.log'
    github_output = tmp_path / 'github_output'
    env = os.environ.copy()
    env['PATH'] = str(shim_dir) + os.pathsep + env['PATH']
    env['RUNNER_TEMP'] = str(tmp_path)
    env['GITHUB_OUTPUT'] = str(github_output)
    env['RUNNER_NAME'] = 'kf-runner-cpu-1'
    env['GITHUB_TOKEN'] = SECRET
    env['CURL_SHIM_LOG'] = str(log_path)
    env['CURL_SHIM_SECRET'] = SECRET
    env['KF_TOOL_CACHE'] = str(tmp_path / 'tool-cache')
    env.pop('RUNNER_TOOL_CACHE', None)
    env.update(shim_env)
    return subprocess.run(
        ['bash', str(script)],
        capture_output=True, text=True, timeout=60, check=False, env=env,
    )


def _entries(tmp_path: Path) -> list[dict]:
    log_path = tmp_path / 'curl.log'
    return [json.loads(line) for line in log_path.read_text(encoding='utf-8').splitlines() if line]


def _assert_secret_unprinted(result: subprocess.CompletedProcess, tmp_path: Path) -> None:
    combined = result.stdout + result.stderr
    log_text = (tmp_path / 'curl.log').read_text(encoding='utf-8') if (tmp_path / 'curl.log').exists() else ''
    assert SECRET not in combined, combined
    assert SECRET not in log_text, log_text


def _assert_curl_flags(entry: dict, *, retry: int, retry_delay: int, max_time: int) -> None:
    argv = entry['argv']
    vals = _timeouts()
    expected = {
        '--retry': str(retry),
        '--retry-delay': str(retry_delay),
        '--max-time': str(max_time),
        '--connect-timeout': str(vals['CURL_CONNECT_TIMEOUT']),
        '--speed-limit': str(vals['CURL_SPEED_LIMIT']),
        '--speed-time': str(vals['CURL_SPEED_TIME']),
    }
    for flag, value in expected.items():
        assert flag in argv, (flag, argv)
        assert argv[argv.index(flag) + 1] == value, (flag, value, argv)
    assert '--retry-all-errors' in argv


def _assert_primary_flags(entry: dict) -> None:
    vals = _timeouts()
    _assert_curl_flags(
        entry,
        retry=vals['PRIMARY_RETRY'],
        retry_delay=vals['PRIMARY_RETRY_DELAY'],
        max_time=vals['PRIMARY_MAX_TIME'],
    )


def _assert_fallback_flags(entry: dict) -> None:
    vals = _timeouts()
    _assert_curl_flags(
        entry,
        retry=vals['FALLBACK_RETRY'],
        retry_delay=vals['FALLBACK_RETRY_DELAY'],
        max_time=vals['FALLBACK_MAX_TIME'],
    )


def _assert_fallback_headers(primary: dict, fallback: dict) -> None:
    assert not primary['saw_auth']
    assert not any(h.startswith('Authorization:') for h in primary['headers'])
    assert ACCEPT not in primary['headers']
    assert fallback['saw_auth']
    assert ACCEPT in fallback['headers']
    assert any(h.startswith('Authorization: Bearer ') for h in fallback['headers'])
    assert fallback['secret_in_argv']
    assert not primary['secret_in_argv']


def _assert_no_extract(tmp_path: Path) -> None:
    dest = tmp_path / 'kf-python'
    assert not dest.exists()
    assert not (dest / 'bin' / 'python3.12').exists()
    github_output = tmp_path / 'github_output'
    assert not github_output.exists() or not github_output.read_text(encoding='utf-8').strip()


def _cached_python(tmp_path: Path, digest: str) -> Path:
    return tmp_path / 'tool-cache' / f'python-{digest}.tar.gz'


def _assert_not_cached(tmp_path: Path) -> None:
    cache = tmp_path / 'tool-cache'
    if not cache.exists():
        return
    leftover = list(cache.glob('python-*.tar.gz')) + list(cache.glob('*.tmp.*'))
    assert leftover == [], leftover


def test_fetch_python_retry_budget_under_270s():
    vals = _timeouts()
    assert vals['CURL_CONNECT_TIMEOUT'] == 20
    assert vals['CURL_SPEED_LIMIT'] == 10240
    assert vals['CURL_SPEED_TIME'] == 30
    primary = _worst_case(
        vals['PRIMARY_RETRY'], vals['PRIMARY_RETRY_DELAY'], vals['PRIMARY_MAX_TIME'],
    )
    fallback = _worst_case(
        vals['FALLBACK_RETRY'], vals['FALLBACK_RETRY_DELAY'], vals['FALLBACK_MAX_TIME'],
    )
    for path_worst in (primary, fallback):
        assert path_worst < 270, (primary, fallback)
    assert primary + fallback < 300, primary + fallback


@_LINUX
def test_fetch_python_falls_back_to_rest_asset_on_primary_504(tmp_path):
    payload, digest = _fixture_tarball(tmp_path)
    script = _script_with_sha(tmp_path, digest)
    result = _run_fetch(
        tmp_path, script,
        CURL_SHIM_PRIMARY='504',
        CURL_SHIM_FALLBACK='payload',
        CURL_SHIM_PAYLOAD=str(payload),
    )
    _assert_secret_unprinted(result, tmp_path)
    assert result.returncode == 0, result
    assert '::warning::' in result.stdout
    assert 'releases/download/' in result.stdout
    assert 'releases/assets/586643551' in result.stdout
    assert ': OK' in result.stdout
    entries = _entries(tmp_path)
    assert len(entries) == 2, entries
    assert 'releases/download/' in entries[0]['url']
    assert 'releases/assets/586643551' in entries[1]['url']
    _assert_primary_flags(entries[0])
    _assert_fallback_flags(entries[1])
    _assert_fallback_headers(entries[0], entries[1])
    python_path = tmp_path / 'kf-python' / 'bin' / 'python3.12'
    assert python_path.is_file()
    assert (tmp_path / 'github_output').read_text(encoding='utf-8').strip() == (
        f'python-path={python_path}'
    )
    got = subprocess.run(
        [str(python_path), '-c', 'import platform; print(platform.python_version())'],
        capture_output=True, text=True, check=True, timeout=30,
    )
    assert got.stdout.strip() == '3.12.14'
    cached = _cached_python(tmp_path, digest)
    assert cached.is_file()
    assert hashlib.sha256(cached.read_bytes()).hexdigest() == digest


@_LINUX
def test_fetch_python_falls_back_when_primary_stalls(tmp_path):
    payload, digest = _fixture_tarball(tmp_path)
    script = _script_with_sha(tmp_path, digest)
    result = _run_fetch(
        tmp_path, script,
        CURL_SHIM_PRIMARY='stall',
        CURL_SHIM_FALLBACK='payload',
        CURL_SHIM_PAYLOAD=str(payload),
        CURL_SHIM_STALL_SECONDS='0.2',
    )
    _assert_secret_unprinted(result, tmp_path)
    assert result.returncode == 0, result
    assert '::warning::' in result.stdout
    assert 'curl: (28) Operation timed out' in result.stderr
    entries = _entries(tmp_path)
    assert len(entries) == 2, entries
    _assert_primary_flags(entries[0])
    _assert_fallback_flags(entries[1])
    _assert_fallback_headers(entries[0], entries[1])
    assert ': OK' in result.stdout


@_LINUX
def test_fetch_python_rejects_mismatched_sha_on_primary(tmp_path):
    payload, digest = _fixture_tarball(tmp_path)
    pinned = re.search(r"^PBS_SHA256='([0-9a-f]{64})'$", FETCH.read_text(encoding='utf-8'), re.M)
    assert pinned and digest != pinned.group(1)
    result = _run_fetch(
        tmp_path, FETCH,
        CURL_SHIM_PRIMARY='payload',
        CURL_SHIM_PAYLOAD=str(payload),
    )
    _assert_secret_unprinted(result, tmp_path)
    assert result.returncode != 0, result
    assert 'FAILED' in result.stdout
    entries = _entries(tmp_path)
    assert len(entries) == 1, entries
    assert 'releases/download/' in entries[0]['url']
    _assert_primary_flags(entries[0])
    assert not entries[0]['saw_auth']
    assert not entries[0]['secret_in_argv']
    _assert_no_extract(tmp_path)
    _assert_not_cached(tmp_path)


@_LINUX
def test_fetch_python_rejects_mismatched_sha_on_fallback(tmp_path):
    payload, digest = _fixture_tarball(tmp_path)
    pinned = re.search(r"^PBS_SHA256='([0-9a-f]{64})'$", FETCH.read_text(encoding='utf-8'), re.M)
    assert pinned and digest != pinned.group(1)
    result = _run_fetch(
        tmp_path, FETCH,
        CURL_SHIM_PRIMARY='504',
        CURL_SHIM_FALLBACK='payload',
        CURL_SHIM_PAYLOAD=str(payload),
    )
    _assert_secret_unprinted(result, tmp_path)
    assert result.returncode != 0, result
    assert 'FAILED' in result.stdout
    assert '::warning::' in result.stdout
    entries = _entries(tmp_path)
    assert len(entries) == 2, entries
    assert 'releases/download/' in entries[0]['url']
    assert 'releases/assets/586643551' in entries[1]['url']
    _assert_primary_flags(entries[0])
    _assert_fallback_flags(entries[1])
    _assert_fallback_headers(entries[0], entries[1])
    _assert_no_extract(tmp_path)
    _assert_not_cached(tmp_path)


@_LINUX
def test_fetch_python_cache_hit_skips_the_network(tmp_path):
    payload, digest = _fixture_tarball(tmp_path)
    script = _script_with_sha(tmp_path, digest)
    cached = _cached_python(tmp_path, digest)
    cached.parent.mkdir(parents=True)
    cached.write_bytes(payload.read_bytes())
    result = _run_fetch(
        tmp_path, script,
        CURL_SHIM_PRIMARY='504',
        CURL_SHIM_FALLBACK='504',
    )
    _assert_secret_unprinted(result, tmp_path)
    assert result.returncode == 0, result
    log_path = tmp_path / 'curl.log'
    assert not log_path.exists() or not log_path.read_text(encoding='utf-8').strip()
    python_path = tmp_path / 'kf-python' / 'bin' / 'python3.12'
    assert python_path.is_file()
    assert (tmp_path / 'github_output').read_text(encoding='utf-8').strip() == (
        f'python-path={python_path}'
    )


@_LINUX
def test_fetch_python_ignores_a_corrupt_cache_entry_and_refetches(tmp_path):
    payload, digest = _fixture_tarball(tmp_path)
    script = _script_with_sha(tmp_path, digest)
    cached = _cached_python(tmp_path, digest)
    cached.parent.mkdir(parents=True)
    cached.write_bytes(b'corrupt-cache-bytes')
    result = _run_fetch(
        tmp_path, script,
        CURL_SHIM_PRIMARY='payload',
        CURL_SHIM_PAYLOAD=str(payload),
    )
    _assert_secret_unprinted(result, tmp_path)
    assert result.returncode == 0, result
    entries = _entries(tmp_path)
    assert len(entries) == 1, entries
    assert 'releases/download/' in entries[0]['url']
    _assert_primary_flags(entries[0])
    assert hashlib.sha256(cached.read_bytes()).hexdigest() == digest
    assert (tmp_path / 'kf-python' / 'bin' / 'python3.12').is_file()


@_LINUX
def test_fetch_python_does_not_cache_a_partial_download(tmp_path):
    payload, digest = _fixture_tarball(tmp_path)
    script = _script_with_sha(tmp_path, digest)
    result = _run_fetch(
        tmp_path, script,
        CURL_SHIM_PRIMARY='partial',
    )
    _assert_secret_unprinted(result, tmp_path)
    assert result.returncode != 0, result
    assert 'FAILED' in result.stdout
    entries = _entries(tmp_path)
    assert len(entries) == 1, entries
    _assert_no_extract(tmp_path)
    _assert_not_cached(tmp_path)
    assert hashlib.sha256(payload.read_bytes()).hexdigest() == digest
