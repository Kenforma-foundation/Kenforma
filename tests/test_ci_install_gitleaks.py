"""
tests/test_ci_install_gitleaks.py
=================================
``ci/install_gitleaks.sh`` checks a verified cache before any network
fetch, curls with a transfer deadline, verifies sha256, then extracts.
A checksum mismatch deletes the partial file and retries once.

The pin is a curl shim: no live GitHub download. Skip the bash runs on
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
INSTALL = REPO_ROOT / 'ci' / 'install_gitleaks.sh'
_TIMEOUT_NAMES = (
    'GITLEAKS_RETRY', 'GITLEAKS_RETRY_DELAY', 'GITLEAKS_MAX_TIME',
    'CURL_CONNECT_TIMEOUT', 'CURL_SPEED_LIMIT', 'CURL_SPEED_TIME',
)
_LINUX = pytest.mark.skipif(sys.platform != 'linux', reason='bash runner script')

_SHIM = r'''#!/usr/bin/env python3
import json
import os
import shutil
import sys
from pathlib import Path

log_path = Path(os.environ['CURL_SHIM_LOG'])
count_path = Path(os.environ['CURL_SHIM_COUNT'])
n = int(count_path.read_text(encoding='utf-8') or '0')
count_path.write_text(str(n + 1), encoding='utf-8')
actions = os.environ.get('CURL_SHIM_ACTIONS', 'payload').split(',')
action = actions[n] if n < len(actions) else actions[-1]
argv = sys.argv[1:]
url = next((a for a in argv if a.startswith('http://') or a.startswith('https://')), '')
out = None
i = 0
while i < len(argv):
    arg = argv[i]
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

entry = {'url': url, 'out': out, 'argv': argv, 'action': action, 'n': n}
with log_path.open('a', encoding='utf-8') as fh:
    fh.write(json.dumps(entry) + '\n')

if 'gitleaks/gitleaks/releases/download/' not in url:
    raise SystemExit(1)
if action == '504':
    print('curl: (22) The requested URL returned error: 504', file=sys.stderr)
    raise SystemExit(22)
if not out:
    raise SystemExit(1)
if action == 'payload':
    shutil.copyfile(os.environ['CURL_SHIM_PAYLOAD'], out)
    raise SystemExit(0)
if action in ('partial', 'bad'):
    Path(out).write_bytes(b'partial')
    raise SystemExit(0)
raise SystemExit(1)
'''


def _timeouts() -> dict[str, int]:
    text = INSTALL.read_text(encoding='utf-8')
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
    binary = tmp_path / 'gitleaks-bin'
    binary.write_text(
        '#!/bin/bash\n'
        'echo 8.28.0\n',
        encoding='utf-8',
    )
    binary.chmod(0o755)
    tar_path = tmp_path / 'fixture-gitleaks.tar.gz'
    with tarfile.open(tar_path, 'w:gz') as tar:
        tar.add(binary, arcname='gitleaks')
    digest = hashlib.sha256(tar_path.read_bytes()).hexdigest()
    return tar_path, digest


def _cached_gitleaks(tmp_path: Path, digest: str) -> Path:
    return tmp_path / 'tool-cache' / f'gitleaks-{digest}.tar.gz'


def _run_install(tmp_path: Path, digest: str, **shim_env: str) -> subprocess.CompletedProcess:
    shim_dir = _write_shim(tmp_path)
    log_path = tmp_path / 'curl.log'
    count_path = tmp_path / 'curl.count'
    count_path.write_text('0', encoding='utf-8')
    dest = tmp_path / 'out'
    run_temp = tmp_path / 'run'
    run_temp.mkdir(exist_ok=True)
    env = os.environ.copy()
    env['PATH'] = str(shim_dir) + os.pathsep + env['PATH']
    env['RUNNER_TEMP'] = str(run_temp)
    env['RUNNER_NAME'] = 'kf-runner-cpu-2'
    env['KF_TOOL_CACHE'] = str(tmp_path / 'tool-cache')
    env['GITLEAKS_VERSION'] = '8.28.0'
    env['GITLEAKS_SHA256'] = digest
    env['CURL_SHIM_LOG'] = str(log_path)
    env['CURL_SHIM_COUNT'] = str(count_path)
    env.pop('RUNNER_TOOL_CACHE', None)
    env.update(shim_env)
    return subprocess.run(
        ['bash', str(INSTALL), str(dest)],
        capture_output=True, text=True, timeout=60, check=False, env=env,
        cwd=str(tmp_path),
    )


def _entries(tmp_path: Path) -> list[dict]:
    log_path = tmp_path / 'curl.log'
    if not log_path.exists():
        return []
    return [json.loads(line) for line in log_path.read_text(encoding='utf-8').splitlines() if line]


def _assert_curl_flags(entry: dict) -> None:
    argv = entry['argv']
    vals = _timeouts()
    expected = {
        '--retry': str(vals['GITLEAKS_RETRY']),
        '--retry-delay': str(vals['GITLEAKS_RETRY_DELAY']),
        '--max-time': str(vals['GITLEAKS_MAX_TIME']),
        '--connect-timeout': str(vals['CURL_CONNECT_TIMEOUT']),
        '--speed-limit': str(vals['CURL_SPEED_LIMIT']),
        '--speed-time': str(vals['CURL_SPEED_TIME']),
    }
    for flag, value in expected.items():
        assert flag in argv, (flag, argv)
        assert argv[argv.index(flag) + 1] == value, (flag, value, argv)
    assert '--retry-all-errors' in argv
    assert '-fsSLo' in argv or ('-f' in argv and '-s' in argv) or any(
        a.startswith('-') and 'o' in a and a.startswith('-f') for a in argv
    )


def test_gitleaks_retry_budget_under_270s():
    vals = _timeouts()
    assert vals['CURL_CONNECT_TIMEOUT'] == 20
    assert vals['CURL_SPEED_LIMIT'] == 10240
    assert vals['CURL_SPEED_TIME'] == 30
    one = _worst_case(
        vals['GITLEAKS_RETRY'], vals['GITLEAKS_RETRY_DELAY'], vals['GITLEAKS_MAX_TIME'],
    )
    assert one < 270, one
    assert one * 2 < 270, one


@_LINUX
def test_gitleaks_cache_hit_skips_the_network(tmp_path):
    payload, digest = _fixture_tarball(tmp_path)
    cached = _cached_gitleaks(tmp_path, digest)
    cached.parent.mkdir(parents=True)
    cached.write_bytes(payload.read_bytes())
    result = _run_install(
        tmp_path, digest,
        CURL_SHIM_ACTIONS='504',
    )
    assert result.returncode == 0, result
    assert _entries(tmp_path) == []
    binary = tmp_path / 'out' / 'gitleaks'
    assert binary.is_file()
    got = subprocess.run(
        [str(binary), 'version'],
        capture_output=True, text=True, check=True, timeout=30,
    )
    assert got.stdout.strip() == '8.28.0'


@_LINUX
def test_gitleaks_ignores_a_corrupt_cache_entry_and_refetches(tmp_path):
    payload, digest = _fixture_tarball(tmp_path)
    cached = _cached_gitleaks(tmp_path, digest)
    cached.parent.mkdir(parents=True)
    cached.write_bytes(b'corrupt-cache-bytes')
    result = _run_install(
        tmp_path, digest,
        CURL_SHIM_ACTIONS='payload',
        CURL_SHIM_PAYLOAD=str(payload),
    )
    assert result.returncode == 0, result
    entries = _entries(tmp_path)
    assert len(entries) == 1, entries
    _assert_curl_flags(entries[0])
    assert hashlib.sha256(cached.read_bytes()).hexdigest() == digest
    assert (tmp_path / 'out' / 'gitleaks').is_file()


@_LINUX
def test_gitleaks_does_not_cache_a_partial_download(tmp_path):
    payload, digest = _fixture_tarball(tmp_path)
    result = _run_install(
        tmp_path, digest,
        CURL_SHIM_ACTIONS='partial,partial',
    )
    assert result.returncode != 0, result
    assert 'FAILED' in result.stdout
    leftover = list((tmp_path / 'tool-cache').glob('gitleaks-*.tar.gz')) if (
        tmp_path / 'tool-cache').exists() else []
    assert leftover == [], leftover
    assert not (tmp_path / 'out' / 'gitleaks').exists()
    assert hashlib.sha256(payload.read_bytes()).hexdigest() == digest


@_LINUX
def test_gitleaks_checksum_failure_retries_once_then_succeeds(tmp_path):
    payload, digest = _fixture_tarball(tmp_path)
    result = _run_install(
        tmp_path, digest,
        CURL_SHIM_ACTIONS='bad,payload',
        CURL_SHIM_PAYLOAD=str(payload),
    )
    assert result.returncode == 0, result
    assert 'deleted partial file, retrying once' in result.stdout
    assert 'FAILED' in result.stdout
    assert ': OK' in result.stdout
    entries = _entries(tmp_path)
    assert len(entries) == 2, entries
    assert entries[0]['action'] == 'bad'
    assert entries[1]['action'] == 'payload'
    _assert_curl_flags(entries[0])
    _assert_curl_flags(entries[1])
    cached = _cached_gitleaks(tmp_path, digest)
    assert cached.is_file()
    assert hashlib.sha256(cached.read_bytes()).hexdigest() == digest
    assert (tmp_path / 'out' / 'gitleaks').is_file()
