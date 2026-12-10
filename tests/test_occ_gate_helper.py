"""
tests/test_occ_gate_helper.py
=============================
``ci/occ_gate.py``, the stdlib helper behind the three test tiers
(pr-tier.yml, checkpoint.yml, release.yml; pythonocc-core 8.0.1.2 only), pinned.

GPU seat 4's conditions that live in the helper:

* The env cache is ``~/.cache/kf-occ-envs/<env key>`` under the
  runner user (Lead 2, option (b)). The home comes from the password
  database, and a root inside ``$RUNNER_WORKSPACE`` or ``_work`` is
  INFRA (exit 3). The tests here use a temp HOME.
* A prune keeps only the 2 newest lock envs, and the other current
  lock's env is never pruned while this one is prepared.
* Under 20 GB free on the cache path's filesystem, env-prep is an INFRA
  result (exit 3) and nothing is created. The free-space reading is
  injected here, so no disk fills.
* A finished env and a stored baseline are sealed read-only (N1), and
  prune can still delete them.
* A lost runner, a timeout or a shutdown cancellation reads as INFRA
  (one rerun, not red), and every summary says so in one line.

It also pins the summary states (pass, fail, infra, incomplete when the
8.0.1.2 set was not given), the merged head side (``merge_lines``,
``--merged-sha`` / ``--merged-tree``), the gate job exit (``job_exit``,
``RED_JOB``), the head-vs-base comparison (a failure or an error on both
sides is shared and does not turn the PR tier red, N2), the checkpoint
and release tiers' ``--absolute`` mode (no base: every failure counts),
the PR tier's ``base.none`` (clean head, nothing ran on main), and the
smoke rule (a smoke file with no passed test fails). Owned by the QA seat. Pure Python, tmp dirs only.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
HELPER = REPO_ROOT / 'ci' / 'occ_gate.py'
LOCKS = REPO_ROOT / 'ci' / 'occ-gate'

_spec = importlib.util.spec_from_file_location('occ_gate', HELPER)
occ_gate = importlib.util.module_from_spec(_spec)
sys.modules['occ_gate'] = occ_gate
_spec.loader.exec_module(occ_gate)

SHA = [format(i, 'x') * 64 for i in range(1, 8)]      # 111..., 222..., ...


def _env(root: Path, name: str, age: int, complete: bool = True) -> Path:
    """A fake lock env whose age (mtime) is ``age`` seconds in the past."""
    path = root / name
    (path / 'bin').mkdir(parents=True)
    stamp = 1_700_000_000 - age
    if complete:
        marker = path / occ_gate.COMPLETE
        marker.write_text('', encoding='utf-8')
        os.utime(marker, (stamp, stamp))
    os.utime(path, (stamp, stamp))
    return path


def _cache_root(tmp_path: Path) -> Path:
    """The cache root under a temp HOME, as the workflow resolves it; not
    created yet (the workflow's mkdir does that)."""
    home = tmp_path / 'home' / 'runner'
    home.mkdir(parents=True, exist_ok=True)
    root = occ_gate.cache_root(home, tmp_path / 'home' / 'runner' / 'actions-runner'
                               / '_work' / 'kenforma')
    assert root == home / '.cache' / 'kf-occ-envs'
    return root


@pytest.fixture
def cache(tmp_path: Path) -> Path:
    root = _cache_root(tmp_path)
    root.mkdir(parents=True)
    return root


def _lock(tmp_path: Path, text: str = '@EXPLICIT\nhttps://x/a.conda#0\n') -> Path:
    lock = tmp_path / 'occ.lock'
    lock.write_text(text, encoding='utf-8')
    return lock


# ── the conditions' numbers ────────────────────────────────────────────

def test_the_seat_4_numbers():
    assert occ_gate.KEEP_LOCK_ENVS == 2
    assert occ_gate.MIN_FREE_GB == 20.0
    assert occ_gate.INFRA_EXIT == 3
    assert occ_gate.MAX_WORKERS == 16
    assert occ_gate.VERSIONS == ('8.0.1.2',)
    assert occ_gate.TIERS == ('pr-tier', 'checkpoint', 'release')
    assert [occ_gate.marker(t) for t in occ_gate.TIERS] == [
        '<!-- pr-tier -->', '<!-- checkpoint -->', '<!-- release -->']
    with pytest.raises(ValueError):
        occ_gate.marker('occ-gate')
    line = occ_gate.INFRA_LINE
    for needle in ('lost runner', 'shutdown cancellation', 'INFRA',
                   'one rerun, not red',
                   'never rerun, skipped or quarantined'):
        assert needle in line, needle


# ── prune ──────────────────────────────────────────────────────────────

def test_prune_keeps_the_two_newest_and_leaves_other_dirs(cache):
    for i, age in enumerate((50, 10, 40, 20, 30)):
        _env(cache, SHA[i], age)
    (cache / 'bin').mkdir()                          # micromamba lives here
    (cache / 'baselines').mkdir()
    (cache / 'notes.txt').write_text('x', encoding='utf-8')
    (cache / 'abc').mkdir()                          # not a sha
    removed = occ_gate.prune(cache, 2)
    left = sorted(p.name for p in cache.iterdir())
    assert sorted(removed) == sorted([SHA[0], SHA[2], SHA[4]])
    assert left == sorted([SHA[1], SHA[3], 'abc', 'baselines', 'bin',
                           'notes.txt'])


def test_prune_orders_by_the_complete_marker_not_the_dir(cache):
    old = _env(cache, SHA[0], 100)
    _env(cache, SHA[1], 50)
    _env(cache, SHA[2], 60)
    os.utime(old / occ_gate.COMPLETE, (1_700_000_000, 1_700_000_000))  # hit
    occ_gate.prune(cache, 2)
    assert sorted(p.name for p in cache.iterdir()) == sorted([SHA[0], SHA[1]])


def test_prune_protects_named_shas_and_counts_them_against_keep(cache):
    for i, age in enumerate((10, 20, 30, 40)):
        _env(cache, SHA[i], age)
    # The two current locks: one exists (oldest), one is about to be made.
    occ_gate.prune(cache, 2, protect={SHA[3], SHA[5]})
    assert sorted(p.name for p in cache.iterdir()) == [SHA[3]]
    # A single protected name as a string.
    _env(cache, SHA[0], 5)
    _env(cache, SHA[1], 6)
    occ_gate.prune(cache, 2, protect=SHA[3])
    assert sorted(p.name for p in cache.iterdir()) == sorted([SHA[0], SHA[3]])


def test_prune_removes_partial_tmp_dirs_and_refuses_keep_zero(cache):
    _env(cache, SHA[0], 10)
    (cache / f'{SHA[1]}.tmp' / 'pkgs').mkdir(parents=True)
    (cache / 'other.tmp').mkdir()
    removed = occ_gate.prune(cache, 2)
    assert removed == [f'{SHA[1]}.tmp']
    assert (cache / 'other.tmp').is_dir() and (cache / SHA[0]).is_dir()
    with pytest.raises(ValueError):
        occ_gate.prune(cache, 0)
    assert occ_gate.prune(cache / 'missing', 2) == []


def test_baseline_prune_uses_the_commit_pattern(cache):
    commits = [format(i, 'x') * 40 for i in range(1, 8)]
    for i, name in enumerate(commits):
        _env(cache, name, 10 * (i + 1))
    _env(cache, SHA[0], 1)                          # a lock sha: not a commit
    occ_gate.prune(cache, 5, occ_gate.BASELINE_DIR, protect=commits[6])
    left = {p.name for p in cache.iterdir()}
    assert left == {*commits[:4], commits[6], SHA[0]}


# ── env key: layout 2 (MAMBA_EXE fix) ──────────────────────────────────

def test_micromamba_is_installed_under_its_own_name():
    """micromamba 2.x refuses a MAMBA_EXE not named mamba or micromamba
    and skips post-link scripts (run 36375096167, both creates)."""
    assert occ_gate.MICROMAMBA == '2.0.5'
    assert occ_gate.MICROMAMBA_BIN == 'bin/micromamba-2.0.5/micromamba'
    assert Path(occ_gate.MICROMAMBA_BIN).name == 'micromamba'
    assert occ_gate.MICROMAMBA_BIN in occ_gate.ENV_LAYOUT
    assert f'micromamba {occ_gate.MICROMAMBA}' in occ_gate.ENV_LAYOUT


def test_env_key_folds_the_layout_into_the_lock_sha(tmp_path):
    lock = _lock(tmp_path)
    key = occ_gate.env_key(lock)
    assert occ_gate.LOCK_DIR.match(key)
    assert key != occ_gate.lock_sha(lock), 'layout 1 keys must never match'
    assert key == occ_gate.env_key(lock, occ_gate.ENV_LAYOUT)
    assert key != occ_gate.env_key(lock, occ_gate.ENV_LAYOUT + ' ')
    want = hashlib.sha256(occ_gate.ENV_LAYOUT.encode('utf-8') + b'\n'
                          + lock.read_bytes()).hexdigest()
    assert key == want
    other = tmp_path / 'other.lock'
    other.write_text('@EXPLICIT\nhttps://x/b.conda#1\n', encoding='utf-8')
    assert occ_gate.env_key(other) != key


def test_layout_1_envs_are_pruned_on_the_first_layout_2_prep(tmp_path):
    """The two sealed layout-1 envs (keyed on the bare lock sha) are never
    a hit, and preparing both layout-2 envs prunes them (prune-to-2)."""
    root = _cache_root(tmp_path)
    lold = _lock(tmp_path, '@EXPLICIT\nhttps://x/older.conda#0\n')
    l801 = tmp_path / 'occ-801.lock'
    l801.write_text('@EXPLICIT\nhttps://x/801.conda#0\n', encoding='utf-8')
    old = [occ_gate.lock_sha(lold), occ_gate.lock_sha(l801)]
    for age, name in enumerate(old, start=1):
        occ_gate.seal(_env(root, name, age))            # newest on disk
    (root / 'bin').mkdir()
    (root / 'bin' / 'micromamba-2.0.5').write_text('old binary', encoding='utf-8')
    kold, k801 = occ_gate.env_key(lold), occ_gate.env_key(l801)
    res = occ_gate.env_prep(root, lold, also_keep=[k801], free=lambda _: 99.0)
    assert res['action'] == 'create' and res['sha'] == kold
    assert not any((root / name).exists() for name in old)
    assert (root / 'bin').is_dir(), 'prune leaves bin/ alone'
    _env(root, kold, 0)
    res = occ_gate.env_prep(root, l801, also_keep=[kold], free=lambda _: 99.0)
    assert res['action'] == 'create' and res['sha'] == k801
    assert (root / kold).is_dir()


def test_cli_env_key_matches_env_prep(tmp_path):
    lock = _lock(tmp_path)
    result = _cli('env-key', str(lock))
    assert result.returncode == 0, result
    assert result.stdout.strip() == occ_gate.env_key(lock)
    assert _cli('lock-sha', str(lock)).returncode != 0, (
        'lock-sha is gone: a bare lock sha in --also-keep would prune the '
        'other version\'s env')


# ── env-prep: hit, create, infra ───────────────────────────────────────

def test_env_prep_hit_touches_and_prunes(tmp_path):
    root = _cache_root(tmp_path)
    lock = _lock(tmp_path)
    sha = occ_gate.env_key(lock)
    assert re.fullmatch(r'[0-9a-f]{64}', sha) and occ_gate.LOCK_DIR.match(sha)
    _env(root, sha, 500)
    for i, age in enumerate((10, 20, 30)):
        _env(root, SHA[i], age)
    res = occ_gate.env_prep(root, lock, also_keep=[SHA[2]],
                            free=lambda _: pytest.fail('no space check on a hit'))
    assert res == {'sha': sha, 'prefix': str(root / sha), 'action': 'hit'}
    assert sorted(p.name for p in root.iterdir()) == sorted([sha, SHA[2]])
    marker = root / sha / occ_gate.COMPLETE
    assert marker.stat().st_mtime > 1_700_000_000 - 500


def test_env_prep_create_makes_room_first_and_creates_nothing(tmp_path):
    root = _cache_root(tmp_path)
    lock = _lock(tmp_path)
    sha = occ_gate.env_key(lock)
    for i, age in enumerate((10, 20, 30)):
        _env(root, SHA[i], age)
    _env(root, sha, 1, complete=False)                  # half-made last time
    seen = []

    def free(path):
        assert Path(path) == root, path                 # the cache path's fs
        seen.append(sorted(p.name for p in Path(path).iterdir()))
        return 20.0                                     # exactly the floor
    res = occ_gate.env_prep(root, lock, also_keep=[SHA[1]], free=free)
    assert res['action'] == 'create' and res['free_gb'] == 20.0
    assert res['prefix'] == str(root / sha)
    # Pruned to the other current lock before measuring; the half-made
    # env is gone and nothing new exists.
    assert seen == [[SHA[1]]]
    assert sorted(p.name for p in root.iterdir()) == [SHA[1]]


@pytest.mark.parametrize('have', [0.0, 5.5, 19.99])
def test_env_prep_under_20_gb_is_infra_and_creates_nothing(tmp_path, have):
    root = _cache_root(tmp_path)
    root.mkdir(parents=True)
    lock = _lock(tmp_path)
    res = occ_gate.env_prep(root, lock, free=lambda _: have)
    assert res['action'] == 'infra'
    assert f'only {have:.1f} GB free' in res['reason']
    assert 'needs 20 GB' in res['reason']
    assert list(root.iterdir()) == []


def test_env_prep_threshold_is_a_parameter(tmp_path):
    root = _cache_root(tmp_path)
    lock = _lock(tmp_path)
    assert occ_gate.env_prep(root, lock, min_free_gb=50,
                             free=lambda _: 40.0)['action'] == 'infra'
    assert occ_gate.env_prep(root, lock, min_free_gb=30,
                             free=lambda _: 40.0)['action'] == 'create'


def test_free_gb_measures_the_cache_path_or_its_nearest_parent(
        tmp_path, monkeypatch):
    root = _cache_root(tmp_path)                        # not created yet
    asked = []

    def usage(path):
        asked.append(Path(path))
        return shutil._ntuple_diskusage(100, 50, 25 * 10**9)
    monkeypatch.setattr(occ_gate.shutil, 'disk_usage', usage)
    assert occ_gate.free_gb(root) == 25.0
    assert asked == [tmp_path / 'home' / 'runner']      # nearest existing
    root.mkdir(parents=True)
    occ_gate.free_gb(root)
    assert asked[-1] == root


# ── the cache root: ~/.cache/kf-occ-envs, never in _work ───────────────

def test_cache_root_is_under_the_runner_home_outside_work(tmp_path):
    home = tmp_path / 'home' / 'runner'
    ws = home / 'actions-runner' / '_work' / 'kenforma'
    assert occ_gate.cache_root(home, ws) == home / '.cache' / 'kf-occ-envs'
    assert occ_gate.CACHE_DIR == ('.cache', 'kf-occ-envs')


@pytest.mark.parametrize('home, ws', [
    ('/r/_work', '/r/_work/kenforma'),                  # inside _work
    ('/r/_work/kenforma', '/r/_work/kenforma'),         # inside the workspace
    ('/w/ws', '/w/ws'),                                 # workspace, no _work
    ('/x/_work/y', '/elsewhere/kenforma'),              # any _work
    ('relative/home', '/r/_work/kenforma'),
    ('', '/r/_work/kenforma'),
    ('/home/runner', ''),
    ('/home/runner', 'relative'),
])
def test_cache_root_refuses_work_and_bad_paths(home, ws):
    with pytest.raises(ValueError):
        occ_gate.cache_root(home, ws)


def test_cache_root_follows_a_symlinked_home_into_work(tmp_path):
    work = tmp_path / 'runner' / '_work'
    (work / 'kenforma').mkdir(parents=True)
    link = tmp_path / 'home'
    link.symlink_to(work)
    with pytest.raises(ValueError):
        occ_gate.cache_root(link, work / 'kenforma')


def test_occ_gate_imports_when_pwd_is_missing(monkeypatch):
    """Windows has no pwd. Three test modules load this file at collection."""
    monkeypatch.setitem(sys.modules, 'pwd', None)
    spec = importlib.util.spec_from_file_location('occ_gate_nopwd', HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert hasattr(module, 'runner_home')


def test_runner_home_ignores_the_home_variable(monkeypatch):
    import pwd
    monkeypatch.setenv('HOME', '/nowhere/fresh-pytest-home')
    assert occ_gate.runner_home() == Path(pwd.getpwuid(os.getuid()).pw_dir)


def test_cli_cache_root(tmp_path):
    home = tmp_path / 'home'
    ok = _cli('cache-root', '--home', str(home), '--workspace',
              str(tmp_path / 'runner' / '_work' / 'kenforma'))
    assert ok.returncode == 0 and ok.stdout == f'{home}/.cache/kf-occ-envs\n', ok
    assert not home.exists()                            # resolves, never creates
    bad = _cli('cache-root', '--home', str(tmp_path / '_work'), '--workspace',
               str(tmp_path / '_work' / 'kenforma'))
    assert bad.returncode == 3, bad
    assert bad.stdout.startswith('::error::INFRA: cache root ')
    assert 'Nothing was created.' in bad.stdout
    empty = _cli('cache-root', '--workspace', '')
    assert empty.returncode == 3 and 'RUNNER_WORKSPACE' in empty.stdout
    # No --home: the password-database home.
    import pwd
    real = _cli('cache-root', '--workspace', '/srv/runner/_work/kenforma')
    want = Path(pwd.getpwuid(os.getuid()).pw_dir) / '.cache' / 'kf-occ-envs'
    assert real.stdout.strip() == os.path.realpath(want)


# ── N1: sealed read-only, still prunable ───────────────────────────────

def _writable_bits(path: Path) -> list[str]:
    out = []
    for dirpath, dirs, files in os.walk(path):
        for name in [*dirs, *files, '.']:
            entry = os.path.join(dirpath, name)
            if not os.path.islink(entry) and os.stat(entry).st_mode & 0o222:
                out.append(os.path.relpath(entry, path))
    return out


def test_seal_makes_an_env_read_only_and_prune_still_removes_it(cache):
    env = _env(cache, SHA[0], 100)
    site = env / 'lib' / 'python3.12' / 'site-packages' / 'OCC'
    site.mkdir(parents=True)
    (site / '__init__.py').write_text('VERSION = "8.0.1.2"\n', encoding='utf-8')
    (env / 'bin' / 'python').write_text('', encoding='utf-8')
    (env / 'bin' / 'python3').symlink_to('python')
    assert _writable_bits(env)
    occ_gate.seal(env)
    assert _writable_bits(env) == []
    assert oct(os.stat(site / '__init__.py').st_mode & 0o777) == '0o444'
    assert os.stat(env / 'bin').st_mode & 0o555 == 0o555  # still readable
    if os.geteuid() != 0:                               # root ignores modes
        with pytest.raises(PermissionError):
            (site / '__init__.py').write_text('x', encoding='utf-8')
        with pytest.raises(PermissionError):
            (site / 'new.py').write_text('x', encoding='utf-8')
    # A hit still touches the marker (owner utime), and the prune deletes
    # sealed envs once they fall out of the 2 newest.
    _env(cache, SHA[1], 10)
    _env(cache, SHA[2], 20)
    occ_gate.seal(cache / SHA[1])
    removed = occ_gate.prune(cache, 2)
    assert removed == [SHA[0]] and not env.exists()
    occ_gate.remove(cache / SHA[1])
    assert not (cache / SHA[1]).exists()
    occ_gate.remove(cache / 'missing')                  # no-op


def test_env_prep_hit_on_a_sealed_env_and_a_sealed_half_made_one(tmp_path):
    root = _cache_root(tmp_path)
    lock = _lock(tmp_path)
    sha = occ_gate.env_key(lock)
    occ_gate.seal(_env(root, sha, 500))
    res = occ_gate.env_prep(root, lock, free=lambda _: 99.0)
    assert res['action'] == 'hit'
    assert (root / sha / occ_gate.COMPLETE).stat().st_mtime > 1_700_000_000
    other = _lock(tmp_path, '@EXPLICIT\nhttps://x/b.conda#1\n')
    half = _env(root, occ_gate.env_key(other), 1, complete=False)
    occ_gate.seal(half)
    assert occ_gate.env_prep(root, other, free=lambda _: 99.0)['action'] == 'create'
    assert not half.exists()


def test_cli_seal_and_remove(cache):
    base = cache / 'baselines' / ('a' * 40) / '8.0.1.2'
    base.mkdir(parents=True)
    (base / 'base.xml').write_text('<testsuites/>', encoding='utf-8')
    result = _cli('seal', '--path', str(base))
    assert result.returncode == 0 and 'sealed 2 entries' in result.stdout, result
    assert _writable_bits(base) == []
    assert _cli('prune-baselines', '--root', str(cache / 'baselines'),
                '--keep', '1', '--protect', 'b' * 40).returncode == 0
    assert not (cache / 'baselines' / ('a' * 40)).exists()
    base.mkdir(parents=True)
    _cli('seal', '--path', str(base))
    assert _cli('remove', '--path', str(base)).returncode == 0
    assert not base.exists()


def _cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(HELPER), *args],
                          capture_output=True, text=True, timeout=60,
                          check=False)


def test_cli_env_prep_exits_3_on_infra_and_creates_nothing(tmp_path):
    root = _cache_root(tmp_path)
    root.mkdir(parents=True)
    lock = _lock(tmp_path)
    result = _cli('env-prep', '--root', str(root), '--lock', str(lock),
                  '--min-free-gb', '1e12')
    assert result.returncode == 3, result
    assert 'action=infra' in result.stdout
    assert '::error::INFRA: only' in result.stdout
    assert 'Nothing was created.' in result.stdout
    assert list(root.iterdir()) == []
    ok = _cli('env-prep', '--root', str(root), '--lock', str(lock),
              '--min-free-gb', '0')
    assert ok.returncode == 0, ok
    sha = occ_gate.env_key(lock)
    assert ok.stdout.splitlines() == [
        f'sha={sha}', f'prefix={root / sha}', 'action=create']


# ── workers, builds, crashes ───────────────────────────────────────────

def test_check_workers(tmp_path):
    assert occ_gate.check_workers('4') == 4
    assert occ_gate.check_workers(' 16 ') == 16
    for bad in ('0', '17', '-1'):
        with pytest.raises(ValueError):
            occ_gate.check_workers(bad)
    with pytest.raises(ValueError):
        occ_gate.check_workers('auto')
    result = _cli('check-workers', '32')
    assert result.returncode == 4 and '::error::OCC_GATE_WORKERS' in result.stdout
    assert _cli('check-workers', 'auto').returncode == 4


def test_builds_reads_conda_meta(tmp_path):
    meta = tmp_path / 'conda-meta'
    meta.mkdir()
    for name, version, build in (
            ('pythonocc-core', '8.0.1.2', 'all_hda4a682_200'),
            ('occt', '8.0.1.2', 'all_hbfeb9d6_201'),
            ('python', '3.12.14', 'h5f976f7_3_cpython'),
            ('python_abi', '3.12', '8_cp312')):
        (meta / f'{name}-{version}-{build}.json').write_text(
            json.dumps({'name': name, 'version': version, 'build': build}),
            encoding='utf-8')
    assert occ_gate.builds(tmp_path) == (
        'pythonocc-core 8.0.1.2 all_hda4a682_200; occt 8.0.1.2 all_hbfeb9d6_201; '
        'python 3.12.14 h5f976f7_3_cpython')


def test_crashes_parses_xdist_lines():
    log = (
        "[gw3] node down: Not properly terminated\n"
        "worker 'gw3' crashed while running 'tests/test_a.py::test_x[1]'\n"
        "[gw5] node down: Not properly terminated\n"
        "worker 'gw5' crashed while running 'tests/test_b.py::T::test_y'\n"
        "worker 'gw5' crashed while running 'tests/test_b.py::T::test_y'\n")
    assert occ_gate.crashes(log) == {
        'crashed_ids': ['tests/test_a.py::test_x[1]', 'tests/test_b.py::T::test_y'],
        'node_down': 2}
    assert occ_gate.crashes('') == {'crashed_ids': [], 'node_down': 0}


# ── junit, compare, states ─────────────────────────────────────────────

def _junit(path: Path, cases: dict) -> None:
    rows = []
    for nodeid, state in cases.items():
        mod, *rest = nodeid.split('::')
        classname = '.'.join([mod[:-3].replace('/', '.'), *rest[:-1]])
        body = {
            'passed': '',
            'failed': '<failure message="boom">x</failure>',
            'error': '<error message="err">x</error>',
            'skipped': '<skipped message="why" type="pytest.skip">x</skipped>',
            'xfailed': '<skipped message="known" type="pytest.xfail">x</skipped>',
        }[state]
        rows.append(f'<testcase classname="{classname}" name="{rest[-1]}">'
                    f'{body}</testcase>')
    path.write_text('<?xml version="1.0"?><testsuites><testsuite>'
                    + ''.join(rows) + '</testsuite></testsuites>',
                    encoding='utf-8')


def test_load_junit_maps_back_to_node_ids(tmp_path):
    xml = tmp_path / 'r.xml'
    cases = {'tests/test_a.py::test_one': 'passed',
             'tests/test_a.py::TestK::test_two[p1]': 'failed',
             'tests/sub/test_b.py::test_three': 'error',
             'tests/test_a.py::test_four': 'skipped',
             'tests/test_a.py::test_five': 'xfailed'}
    _junit(xml, cases)
    got = occ_gate.load_junit(xml)
    assert {k: v[0] for k, v in got.items()} == cases
    assert got['tests/test_a.py::TestK::test_two[p1]'][1] == 'boom'


def test_errors_compare_like_failures_n2(tmp_path):
    """N2: an error on both sides (EGLError at eglInitialize under
    offscreen Qt) is shared; an error on the head only is new; an error
    on one side and a failure on the other is shared."""
    egl = ('tests/test_gl_occ_view.py::test_render_occ_face',
           'tests/test_gl_occ_view.py::test_pick_occ_edge',
           'tests/test_gl_occ_view.py::test_new_error',
           'tests/test_gl_occ_view.py::test_err_vs_fail',
           'tests/test_gl_occ_view.py::test_skip_then_error')
    vdir = tmp_path / '8.0.1.2'
    _side(vdir, 'head', {egl[0]: 'error', egl[1]: 'error', egl[2]: 'error',
                         egl[3]: 'error', egl[4]: 'error'}, '1')
    _side(vdir, 'base', {egl[0]: 'error', egl[1]: 'error', egl[2]: 'passed',
                         egl[3]: 'failed', egl[4]: 'skipped'}, '1')
    res = occ_gate.version_result(vdir)
    assert res['cmp'] == {'head_only': [egl[2], egl[4]], 'base_only': [],
                          'shared': sorted([egl[0], egl[1], egl[3]])}, res['cmp']
    assert res['state'] == 'fail'
    assert res['head']['counts']['error'] == 5
    # Errors on both sides only: shared, so the version passes.
    vdir = tmp_path / 'both' / '8.0.1.2'
    _side(vdir, 'head', {egl[0]: 'error', egl[1]: 'passed'}, '1')
    _side(vdir, 'base', {egl[0]: 'error', egl[1]: 'passed'}, '1')
    res = occ_gate.version_result(vdir)
    assert res['state'] == 'pass' and res['cmp']['shared'] == [egl[0]]
    assert occ_gate.FAILED == ('failed', 'error')


def test_compare_head_only_base_only_shared():
    head = {'a': ('failed', ''), 'b': ('error', ''), 'c': ('passed', ''),
            'd': ('failed', ''), 'e': ('skipped', '')}
    base = {'a': ('failed', ''), 'b': ('passed', ''), 'c': ('failed', ''),
            'e': ('failed', '')}
    assert occ_gate.compare(head, base) == {
        'head_only': ['b', 'd'], 'base_only': ['c', 'e'], 'shared': ['a']}


def _side(vdir: Path, side: str, cases: dict | None, rc: str,
          log: str = '', gap: dict | None = None) -> None:
    vdir.mkdir(parents=True, exist_ok=True)
    if cases is not None:
        _junit(vdir / f'{side}.xml', cases)
    if rc is not None:
        (vdir / f'{side}.rc').write_text(rc + '\n', encoding='utf-8')
    (vdir / f'{side}.wall').write_text('798\n', encoding='utf-8')
    (vdir / f'{side}.log').write_text(log, encoding='utf-8')
    if gap is not None:
        _junit(vdir / f'{side}_gap.xml', gap)


T1, T2, T3 = ('tests/test_a.py::test_one', 'tests/test_a.py::test_two',
              'tests/test_bladerow_perf.py::test_compressor_row_identity')


def test_version_pass_when_failures_are_shared(tmp_path):
    vdir = tmp_path / '8.0.1.2'
    _side(vdir, 'head', {T1: 'passed', T3: 'failed'}, '1')
    _side(vdir, 'base', {T1: 'passed', T3: 'failed'}, '1')
    (vdir / 'build.txt').write_text('pythonocc-core 8.0.1.2 x\n', encoding='utf-8')
    res = occ_gate.version_result(vdir)
    assert res['state'] == 'pass', res
    assert res['cmp']['shared'] == [T3] and res['build'] == 'pythonocc-core 8.0.1.2 x'


def test_version_fail_on_a_head_only_failure(tmp_path):
    vdir = tmp_path / '8.0.1.2'
    _side(vdir, 'head', {T1: 'failed', T2: 'passed'}, '1')
    _side(vdir, 'base', {T1: 'passed', T2: 'failed'}, '1')
    res = occ_gate.version_result(vdir)
    assert res['state'] == 'fail'
    assert res['cmp'] == {'head_only': [T1], 'base_only': [T2], 'shared': []}


def test_gap_fill_overrides_the_crashed_id(tmp_path):
    vdir = tmp_path / '8.0.1.2'
    log = f"worker 'gw1' crashed while running '{T2}'\n[gw1] node down: x\n"
    _side(vdir, 'head', {T1: 'passed', T2: 'error'}, '1', log=log,
          gap={T2: 'passed'})
    _side(vdir, 'base', {T1: 'passed', T2: 'passed'}, '0')
    res = occ_gate.version_result(vdir)
    assert res['state'] == 'pass', res
    assert res['head']['crashed_ids'] == [T2] and res['head']['gap_filled'] == [T2]
    assert res['head']['counts']['passed'] == 2


@pytest.mark.parametrize('rc', ['2', '3', '4', '130', '143', '', None])
def test_an_interrupted_or_timed_out_side_is_infra(tmp_path, rc):
    vdir = tmp_path / '8.0.1.2'
    _side(vdir, 'head', {T1: 'passed'}, rc)
    _side(vdir, 'base', {T1: 'passed'}, '0')
    res = occ_gate.version_result(vdir)
    assert res['state'] == 'infra', (rc, res)
    assert any(p.startswith('head: pytest exit') for p in res['problems'])


@pytest.mark.parametrize('rc, kind, text', [
    ('124', 'timeout', 'head: TIMEOUT: hit the side cap before [100%] (exit 124)'),
    ('137', 'timeout', 'head: TIMEOUT: hit the side cap before [100%] (exit 137)'),
    ('199', 'teardown-hang', 'head: INFRA (teardown hang)'),
])
@pytest.mark.parametrize('junit', [True, False])
def test_a_timeout_and_a_teardown_hang_are_named_infra_kinds(tmp_path, rc, kind, text, junit):
    vdir = tmp_path / '8.0.1.2'
    _side(vdir, 'head', {T1: 'passed'} if junit else None, rc)
    _side(vdir, 'base', {T1: 'passed'}, '0')
    res = occ_gate.version_result(vdir)
    assert res['state'] == 'infra', res
    assert res['infra_kinds'] == [f'{kind} (8.0.1.2 head)']
    assert len(res['problems']) == 1 and res['problems'][0].startswith(text), res['problems']
    other = {'timeout': 'teardown hang', 'teardown-hang': 'TIMEOUT'}[kind]
    assert other not in res['problems'][0]


def test_a_missing_junit_is_infra_but_exit_5_is_an_empty_side(tmp_path):
    vdir = tmp_path / '8.0.1.2'
    _side(vdir, 'head', None, '1')
    _side(vdir, 'base', {T1: 'passed'}, '0')
    res = occ_gate.version_result(vdir)
    assert res['state'] == 'infra'
    assert res['problems'] == ['head: no junit (rc 1)']
    # Every affected file is new on the head: base collects nothing.
    vdir = tmp_path / 'new' / '8.0.1.2'
    _side(vdir, 'head', {T1: 'passed'}, '0')
    _side(vdir, 'base', None, '5')
    res = occ_gate.version_result(vdir)
    assert res['state'] == 'pass', res
    assert res['base']['counts']['passed'] == 0


def test_overall_and_conclusions():
    p, f, i = ({'state': s} for s in ('pass', 'fail', 'infra'))
    assert occ_gate.overall([p, p]) == 'pass'
    assert occ_gate.overall([p, f]) == 'fail'
    assert occ_gate.overall([f, i]) == 'infra'
    assert occ_gate.overall([p, p], 'runner lost') == 'infra'
    # The 7.9.3-clean / 8.0.1.2-missing incomplete is gone with 7.9.3.
    # incomplete remains for skipped.txt: the 8.0.1.2 set was not given.
    assert occ_gate.overall([{'state': 'not-run'}]) == 'incomplete'
    assert occ_gate.CONCLUSION == {'pass': 'success', 'fail': 'failure',
                                   'infra': 'neutral', 'incomplete': 'neutral'}


def _cli_summary(out: Path, *extra: str, tier: str = 'pr-tier') -> subprocess.CompletedProcess:
    return _cli('summary', '--tier', tier, '--out', str(out), '--head-sha', 'h' * 40,
                '--base-sha', 'b' * 40, '--job-url', 'https://x/job/1',
                '--workers', '4', '--attempt', '2', '--runner',
                'kf-runner-gpu2', *extra)


def test_summary_every_status_carries_the_infra_line(tmp_path):
    out = tmp_path / 'out'
    _side(out / '8.0.1.2', 'head', {T1: 'passed', T2: 'failed'}, '1',
          log=f"worker 'gw0' crashed while running '{T2}'\n")
    _side(out / '8.0.1.2', 'base', {T1: 'passed', T2: 'passed'}, '0')
    # A 7.9.3 directory from an old runner is not read.
    _side(out / '7.9.3', 'head', {T1: 'failed'}, '1')
    result = _cli_summary(out)
    assert result.returncode == 0 and result.stdout == 'status=fail\n', result
    md = (out / 'summary.md').read_text(encoding='utf-8')
    doc = json.loads((out / 'summary.json').read_text(encoding='utf-8'))
    assert md.startswith(f'<!-- pr-tier -->\n## pr-tier: **FAIL** on `{"h" * 40}` '
                         '(pythonocc-core 8.0.1.2)')
    assert '7.9.3' not in md and [v['version'] for v in doc['versions']] == ['8.0.1.2']
    for needle in ('h' * 40, 'b' * 40, '`-n 4` (OCC_GATE_WORKERS)',
                   'attempt 2', '`kf-runner-gpu2`', 'https://x/job/1',
                   occ_gate.INFRA_LINE, '| 8.0.1.2 | head | 1 | 1 | 0 | 0 | 0 | 798 | 1 | 0 |',
                   '- Baseline: failing files rerun on main', f'- Head-only failures (1):\n  - `{T2}`',
                   'Crash count = crashed workers'):
        assert needle in md, needle
    assert 'Infra rerun' not in md
    assert doc['status'] == 'fail' and doc['conclusion'] == 'failure'
    assert doc['workers'] == '4' and doc['runner'] == 'kf-runner-gpu2'


def test_summary_infra_says_rerun_not_red(tmp_path):
    out = tmp_path / 'out'
    out.mkdir()
    result = _cli_summary(out, '--infra-reason',
                          'the runner was lost or shut down')
    assert result.stdout == 'status=infra\n', result
    md = (out / 'summary.md').read_text(encoding='utf-8')
    assert '**INFRA**' in md and occ_gate.INFRA_LINE in md
    assert '- Infra: the runner was lost or shut down' in md
    assert '- Infra rerun: this was attempt 2. One rerun is allowed' in md
    doc = json.loads((out / 'summary.json').read_text(encoding='utf-8'))
    assert doc['conclusion'] == 'neutral'
    # No version directory and no reason is still infra, never pass.
    empty = tmp_path / 'empty'
    empty.mkdir()
    assert _cli_summary(empty).stdout == 'status=infra\n'
    assert 'no version directory was written' in (
        empty / 'summary.md').read_text(encoding='utf-8')


def test_summary_records_the_merged_head_side(tmp_path):
    """Merge sha, both parents (main, then head), tree and a one-line repro."""
    out = tmp_path / 'out'
    _side(out / '8.0.1.2', 'head', {T1: 'passed'}, '0')
    _side(out / '8.0.1.2', 'base', {T1: 'passed'}, '0')
    merged, tree = 'm' * 40, 't' * 40
    result = _cli_summary(out, '--merged-sha', merged, '--merged-tree', tree)
    assert result.stdout == 'status=pass\n', result
    md = (out / 'summary.md').read_text(encoding='utf-8')
    head, base = 'h' * 40, 'b' * 40
    assert (f'- Head side: merge `{merged}` = head `{head}` merged onto main `{base}` '
            f'(parents: main `{base}`, head `{head}`; tree `{tree}`)') in md
    assert (f'- Repro: `git checkout --detach {base} && git merge --no-ff --no-edit '
            f'{head} && git rev-parse HEAD^{{tree}}` (expect `{tree}`)') in md
    doc = json.loads((out / 'summary.json').read_text(encoding='utf-8'))
    assert doc['merged_sha'] == merged and doc['merged_tree'] == tree
    assert doc['merge_parents'] == [base, head]
    # Without merge metadata the summary says the head side was the raw head.
    raw = tmp_path / 'raw'
    _side(raw / '8.0.1.2', 'head', {T1: 'passed'}, '0')
    _side(raw / '8.0.1.2', 'base', {T1: 'passed'}, '0')
    _cli_summary(raw)
    assert '- Head side: the raw head (no merge metadata)' in (
        raw / 'summary.md').read_text(encoding='utf-8')
    assert 'merge_parents' not in json.loads(
        (raw / 'summary.json').read_text(encoding='utf-8'))


# #2832's pin, kept: the verdict and summary.json come from the 8.0.1.2
# sides alone; a 7.9.3 directory left in $OUT (an old runner layout) is
# never read, and 7.9.3 back in VERSIONS (either order) or 8.0.1.2 dropped
# from it fails.
def _verdict_801_only(out: Path) -> None:
    status, doc = occ_gate.summary(out, {'tier': 'pr-tier', 'head_sha': 'h' * 40,
                                         'base_sha': 'b' * 40, 'job_url': 'https://x/job/1',
                                         'workers': '4'})
    md = (out / 'summary.md').read_text(encoding='utf-8')
    assert status == 'pass' and doc['conclusion'] == 'success', (status, doc)
    assert [v['version'] for v in doc['versions']] == ['8.0.1.2'], doc['versions']
    assert '| 8.0.1.2 | head |' in md and '7.9.3' not in md


def _two_version_out(tmp_path: Path) -> Path:
    out = tmp_path / 'out'
    _side(out / '8.0.1.2', 'head', {T1: 'passed'}, '0')
    _side(out / '8.0.1.2', 'base', {T1: 'passed'}, '0')
    _side(out / '7.9.3', 'head', {T1: 'failed'}, '1')
    _side(out / '7.9.3', 'base', {T1: 'passed'}, '0')
    return out


def test_the_verdict_comes_from_the_801_sides_only(tmp_path):
    _verdict_801_only(_two_version_out(tmp_path))


def test_each_versions_mutant_fails_the_801_only_pin(tmp_path):
    survivors = []
    real = occ_gate.VERSIONS
    for i, versions in enumerate([('7.9.3', '8.0.1.2'), ('8.0.1.2', '7.9.3'), ('7.9.3',), ()]):
        occ_gate.VERSIONS = versions
        try:
            _verdict_801_only(_two_version_out(tmp_path / str(i)))
        except AssertionError:
            continue
        finally:
            occ_gate.VERSIONS = real
        survivors.append(versions)
    assert not survivors, f'VERSIONS mutants survived: {survivors}'


# ── the lock files ─────────────────────────────────────────────────────

BUILDS = {
    '8.0.1.2': ('pythonocc-core-8.0.1.2-all_hda4a682_0.conda',
              'occt-8.0.1-all_hbfeb9d6_201.conda', 295),
}


@pytest.mark.parametrize('version', sorted(BUILDS))
def test_lock_files_pin_the_measured_builds(version):
    text = (LOCKS / f'occ-{version}.lock').read_text(encoding='utf-8')
    urls = [line for line in text.splitlines()
            if line and not line.startswith(('#', '@'))]
    occ, occt, count = BUILDS[version]
    assert '@EXPLICIT' in text.splitlines()
    assert len(urls) == count
    for url in urls:
        assert re.fullmatch(
            r'https://conda\.anaconda\.org/conda-forge/(linux-64|noarch)/'
            r'[^/#\s]+\.(conda|tar\.bz2)#[0-9a-f]{32}', url), url
    names = [u.rsplit('/', 1)[1].split('#')[0] for u in urls]
    assert occ in names and occt in names
    assert 'python-3.12.15-h5f976f7_2_cpython.conda' in names
    assert len(set(names)) == len(names)


def test_only_the_8_0_1_lock_is_left():
    """7.9.3 left every tier on 2026-09-28 (Lead 2, 20:52 CT)."""
    assert sorted(p.name for p in LOCKS.glob('*.lock')) == ['occ-8.0.1.2.lock']


# ── the three tiers: absolute, base.none, smoke, failed ids, no-skips ──

SMOKE_FILE = 'tests/test_smoke_a.py'
S1, S2 = f'{SMOKE_FILE}::test_opens', f'{SMOKE_FILE}::test_needs_a_display'


def assert_tier_rules(m, tmp: Path) -> None:
    """Each tier rule on its own fixture; ``m`` is the helper or a mutant."""
    # Checkpoint / release (--absolute): no base, a head failure is red,
    # and a base directory left behind is not read.
    vdir = tmp / 'abs' / '8.0.1.2'
    _side(vdir, 'head', {T1: 'passed', T2: 'failed'}, '1')
    _side(vdir, 'base', {T1: 'passed', T2: 'failed'}, '1')
    res = m.version_result(vdir, absolute=True)
    assert res['state'] == 'fail' and res['cmp']['head_only'] == [T2], res
    assert res['baseline'] == 'none' and 'base' not in res
    clean = tmp / 'abs-clean' / '8.0.1.2'
    _side(clean, 'head', {T1: 'passed'}, '0')
    assert m.version_result(clean, absolute=True)['state'] == 'pass'
    # PR tier, head clean: run.sh recheck wrote base.none and ran nothing.
    none = tmp / 'none' / '8.0.1.2'
    _side(none, 'head', {T1: 'passed', T2: 'passed'}, '0')
    (none / 'base.none').write_text('the head had no failure\n', encoding='utf-8')
    res = m.version_result(none)
    assert res['state'] == 'pass' and res['baseline'] == 'head clean, main not run', res
    # No base.none and no base side is infra, never a silent pass.
    lost = tmp / 'lost' / '8.0.1.2'
    _side(lost, 'head', {T1: 'passed'}, '0')
    assert m.version_result(lost)['state'] == 'infra'
    # A smoke file with no passed test fails, even with no failure.
    smoke = tmp / 'smoke' / '8.0.1.2'
    _side(smoke, 'head', {T1: 'passed', S1: 'skipped', S2: 'skipped'}, '0')
    (smoke / 'base.none').write_text('x\n', encoding='utf-8')
    res = m.version_result(smoke, require_pass=[SMOKE_FILE])
    assert res['state'] == 'fail' and res['smoke_empty'] == [SMOKE_FILE], res
    ok = tmp / 'smoke-ok' / '8.0.1.2'
    _side(ok, 'head', {S1: 'passed', S2: 'skipped'}, '0')
    (ok / 'base.none').write_text('x\n', encoding='utf-8')
    assert m.version_result(ok, require_pass=[SMOKE_FILE])['state'] == 'pass'
    # failed ids / files: gap-fill overrides a crashed id.
    gap = tmp / 'gap' / '8.0.1.2'
    _side(gap, 'head', {T1: 'failed', T2: 'error', T3: 'passed'}, '1', gap={T2: 'passed'})
    assert m.failed_ids(gap) == [T1]
    assert m.failed_files(gap) == ['tests/test_a.py']
    # no-skips: a skip in the release tier's latex or goldens run is red.
    assert m.skipped_ids({T1: ('passed', ''), T2: ('skipped', 'no latexmk'),
                          T3: ('xfailed', '')}) == [T2]


def _helper_mutant(old: str, new: str):
    source = HELPER.read_text(encoding='utf-8')
    assert source.count(old) == 1, old
    spec = importlib.util.spec_from_loader('occ_gate_mutant', loader=None)
    module = importlib.util.module_from_spec(spec)
    module.__file__ = str(HELPER)
    sys.modules['occ_gate_mutant'] = module
    try:
        exec(compile(source.replace(old, new), str(HELPER), 'exec'), module.__dict__)
    finally:
        del sys.modules['occ_gate_mutant']
    return module


def test_tier_rules_hold(tmp_path):
    assert_tier_rules(occ_gate, tmp_path)


TIER_MUTANTS = {
    'absolute still reads the base': (
        "no_base = absolute or (vdir / 'base.none').exists()",
        "no_base = (vdir / 'base.none').exists()"),
    'base.none ignored': (
        "no_base = absolute or (vdir / 'base.none').exists()",
        "no_base = absolute"),
    'smoke rule dropped': (
        "'fail' if res['cmp']['head_only'] or res['smoke_empty'] else 'pass')",
        "'fail' if res['cmp']['head_only'] else 'pass')"),
    'a skipped smoke test counts as passed': (
        "return {k.split('::', 1)[0] for k, v in results.items() if v[0] == 'passed'}",
        "return {k.split('::', 1)[0] for k, v in results.items() if v[0] != 'failed'}"),
    'failed ids without the gap-fill': (
        "    return overlay(results, load_junit(gap) if gap.exists() else None)",
        "    return results"),
    'no-skips lets xfail count as a skip': (
        "return sorted(k for k, v in results.items() if v[0] == 'skipped')",
        "return sorted(k for k, v in results.items() if v[0] in ('skipped', 'xfailed'))"),
    'no-skips finds nothing': (
        "return sorted(k for k, v in results.items() if v[0] == 'skipped')",
        "return []"),
}


@pytest.mark.parametrize('name', sorted(TIER_MUTANTS))
def test_each_tier_mutant_breaks_a_rule(tmp_path, name):
    mutant = _helper_mutant(*TIER_MUTANTS[name])
    try:
        assert_tier_rules(mutant, tmp_path)
    except AssertionError:
        return
    raise AssertionError(f'mutant survived: {name}')


def test_cli_failed_files_ids_and_no_skips(tmp_path):
    out = tmp_path / 'out'
    _side(out / '8.0.1.2', 'head', {T1: 'failed', T2: 'passed', T3: 'error'}, '1')
    ids = _cli('failed-ids', '--out', str(out))
    assert ids.returncode == 0 and ids.stdout.split() == sorted([T1, T3]), ids
    files = _cli('failed-files', '--out', str(out))
    assert files.stdout.split() == ['tests/test_a.py', 'tests/test_bladerow_perf.py']
    junit = tmp_path / 'latex.xml'
    _junit(junit, {T1: 'passed', T2: 'skipped'})
    bad = _cli('no-skips', '--junit', str(junit))
    assert bad.returncode == 1 and f'::error::skipped where it must run: {T2}' in bad.stdout
    _junit(junit, {T1: 'passed', T2: 'passed'})
    assert _cli('no-skips', '--junit', str(junit)).returncode == 0
    assert _cli('no-skips', '--junit', str(tmp_path / 'missing.xml')).returncode == 1


def test_cli_summary_checkpoint_is_absolute_and_pr_tier_needs_the_smoke(tmp_path):
    out = tmp_path / 'cp'
    _side(out / '8.0.1.2', 'head', {T1: 'passed', T2: 'failed'}, '1')
    result = _cli_summary(out, '--absolute', tier='checkpoint')
    assert result.stdout == 'status=fail\n', result
    md = (out / 'summary.md').read_text(encoding='utf-8')
    assert md.startswith('<!-- checkpoint -->\n## checkpoint: **FAIL**')
    assert '- Baseline: none' in md
    smoke = tmp_path / 'smoke.txt'
    smoke.write_text(f'# area file\nrender {SMOKE_FILE}\n', encoding='utf-8')
    pr = tmp_path / 'pr'
    _side(pr / '8.0.1.2', 'head', {T1: 'passed', S1: 'skipped'}, '0')
    (pr / '8.0.1.2' / 'base.none').write_text('x\n', encoding='utf-8')
    result = _cli_summary(pr, '--require-pass', str(smoke))
    assert result.stdout == 'status=fail\n', result
    assert f'Smoke files with no passed test (1):\n  - `{SMOKE_FILE}`' in (
        pr / 'summary.md').read_text(encoding='utf-8')
    assert _cli_summary(pr, tier='occ-gate').returncode == 2


# ── the gate job's exit: FAIL, INFRA and TIMEOUT red, PASS green ────────
META = {'head_sha': 'a' * 40, 'base_sha': 'b' * 40, 'workers': '4',
        'job_url': 'https://example.invalid/job'}


def _verdict_dirs(root: Path) -> dict[str, Path]:
    """One out dir per verdict the gate can reach, summarised for real."""
    cases = {
        'teardown-hang': ({T1: 'passed'}, '199', {T1: 'passed'}, '0'),
        'timeout': (None, '124', {T1: 'passed'}, '0'),
        'pass': ({T1: 'passed'}, '0', {T1: 'passed'}, '0'),
        'fail': ({T1: 'failed'}, '1', {T1: 'passed'}, '0'),
    }
    outs = {}
    for name, (head, hrc, base, brc) in cases.items():
        out = root / name
        _side(out / '8.0.1.2', 'head', head, hrc)
        _side(out / '8.0.1.2', 'base', base, brc)
        outs[name] = out
    skipped = root / 'incomplete'
    (skipped / '8.0.1.2').mkdir(parents=True)
    (skipped / '8.0.1.2' / 'skipped.txt').write_text('no affected set given\n', encoding='utf-8')
    outs['incomplete'] = skipped
    for out in outs.values():
        occ_gate.summary(out, dict(META))
    (root / 'nothing').mkdir()
    outs['no summary'] = root / 'nothing'
    return outs


#: verdict -> (summary status, gate job exit). FAIL is red like INFRA, so the
#: job conclusion matches the verdict (the occ-gate check run also fails).
EXPECTED_EXIT = {'teardown-hang': ('infra', 1), 'timeout': ('infra', 1),
                 'pass': ('pass', 0), 'fail': ('fail', 1),
                 'incomplete': ('incomplete', 0), 'no summary': (None, 1)}


def _exit_mismatches(module, root: Path) -> list[str]:
    bad = []
    for name, out in _verdict_dirs(root).items():
        status, code = EXPECTED_EXIT[name]
        if status is not None:
            got = json.loads((out / 'summary.json').read_text(encoding='utf-8'))['status']
            if got != status:
                bad.append(f'{name}: status {got}')
        if module.job_exit(out)[0] != code:
            bad.append(f'{name}: exit {module.job_exit(out)[0]}')
    return bad


def test_fail_infra_and_timeout_turn_the_gate_job_red_pass_does_not(tmp_path):
    assert _exit_mismatches(occ_gate, tmp_path) == []
    outs = _verdict_dirs(tmp_path / 'again')
    assert 'teardown-hang (8.0.1.2 head)' in occ_gate.job_exit(outs['teardown-hang'])[1]
    assert 'timeout (8.0.1.2 head)' in occ_gate.job_exit(outs['timeout'])[1]
    assert 'verdict FAIL: the gate job fails' in occ_gate.job_exit(outs['fail'])[1]
    # The summary a red job leaves behind is the same one a green job would.
    doc = json.loads((outs['timeout'] / 'summary.json').read_text(encoding='utf-8'))
    assert doc['conclusion'] == 'neutral' and doc['infra_kinds'] == ['timeout (8.0.1.2 head)']


@pytest.mark.parametrize('name, code', [('timeout', 1), ('fail', 1), ('pass', 0)])
def test_job_exit_cli_returns_the_code(tmp_path, name, code):
    out = _verdict_dirs(tmp_path)[name]
    proc = subprocess.run([sys.executable, str(HELPER), 'job-exit', '--out', str(out)],
                          capture_output=True, text=True, check=False)
    assert proc.returncode == code, proc.stdout + proc.stderr
    assert proc.stdout.startswith('::error::') == bool(code), proc.stdout


JOB_EXIT_MUTANTS = {
    'INFRA stays green': ("RED_JOB = ('infra', 'fail')", "RED_JOB = ('fail',)"),
    'FAIL stays green': ("RED_JOB = ('infra', 'fail')", "RED_JOB = ('infra',)"),
    'PASS turns red too': ("RED_JOB = ('infra', 'fail')", "RED_JOB = ('infra', 'fail', 'pass')"),
    'a missing summary is green': (
        "return 1, 'no summary.json was written", "return 0, 'no summary.json was written"),
    'reads the check conclusion, not the verdict': (
        "status = doc.get('status', 'infra')\n    if status in RED_JOB",
        "status = doc.get('conclusion', 'infra')\n    if status in RED_JOB"),
}


@pytest.mark.parametrize('name', sorted(JOB_EXIT_MUTANTS))
def test_each_job_exit_mutant_is_caught(tmp_path, name):
    old, new = JOB_EXIT_MUTANTS[name]
    code = HELPER.read_text(encoding='utf-8')
    assert code.count(old) == 1, name
    path = tmp_path / 'occ_gate_mutant.py'
    path.write_text(code.replace(old, new), encoding='utf-8')
    spec = importlib.util.spec_from_file_location('occ_gate_mutant', path)
    mutant = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mutant)
    real = occ_gate.summary
    try:
        occ_gate.summary = mutant.summary          # the dirs are summarised by the mutant
        bad = _exit_mismatches(mutant, tmp_path / 'w')
    finally:
        occ_gate.summary = real
    assert bad, f'mutant survived: {name}'


def test_801_lock_carries_threadpoolctl():
    """The core DOF path imports threadpoolctl (setup.py install_requires).

    #2698 added it to setup.py only; an env built from the lock alone
    had no threadpoolctl. Mutant killed: the lock line dropped.
    """
    text = (LOCKS / 'occ-8.0.1.2.lock').read_text(encoding='utf-8')
    names = [line.rsplit('/', 1)[1].split('#')[0] for line in text.splitlines()
             if line and not line.startswith(('#', '@'))]
    assert 'threadpoolctl-3.7.0-pyhc455866_0.conda' in names
    setup = (REPO_ROOT / 'setup.py').read_text(encoding='utf-8')
    assert "'threadpoolctl>=3.1.0'" in setup
