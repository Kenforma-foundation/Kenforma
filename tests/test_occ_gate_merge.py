"""
tests/test_occ_gate_merge.py
============================
``ci/occ-gate/merge.sh``: the occ gate's head side is the PR head merged
onto the pinned main sha, the same sha the base side runs.

Why: the gate used to run the raw head against today's main. #2651 at
24392340 was 74 commits behind main, and the gate reported 42 head-only
failures, none of them from the PR. Main had fixed those tests after the
branch point. QA reran 7 of them at the merge base 96c3e86f, and all 7
failed there too.

A synthetic repo reproduces that. At the branch point, ``test_answer``
fails; main fixes it afterwards; the PR adds an unrelated feature.

* The old head side (the raw head) reports ``test_answer`` as head-only,
  so the gate says FAIL.
* The new head side (the head merged onto main) reports nothing
  head-only, so the gate says PASS, and the PR's own test still runs.
* A PR that edits the line main fixed does not merge: exit 2, NOT RUN,
  and the checkout is left at main.
* The merge is deterministic, so the gpu2 job can check that it rebuilt
  the preflight's merge. The one-line repro in the summary rebuilds the
  same tree under any git identity.

Owned by the QA seat. Needs git (every runner has it).
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
MERGE_SH = REPO_ROOT / 'ci' / 'occ-gate' / 'merge.sh'
HELPER = REPO_ROOT / 'ci' / 'occ_gate.py'

if 'occ_gate' in sys.modules:
    occ_gate = sys.modules['occ_gate']
else:
    _spec = importlib.util.spec_from_file_location('occ_gate', HELPER)
    occ_gate = importlib.util.module_from_spec(_spec)
    sys.modules['occ_gate'] = occ_gate
    _spec.loader.exec_module(occ_gate)

BROKEN = 'def answer():\n    return 41\n'
FIXED = 'def answer():\n    return 42\n'
CLASH = 'def answer():\n    return 43\n'
TEST_ANSWER = 'from mod import answer\n\n\ndef test_answer():\n    assert answer() == 42\n'
FEATURE = 'def feature():\n    return "ok"\n'
TEST_FEATURE = 'from feature import feature\n\n\ndef test_feature():\n    assert feature() == "ok"\n'


def _env(home: Path, name: str = 'synthetic') -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(HOME=str(home), GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1',
               GIT_AUTHOR_NAME=name, GIT_AUTHOR_EMAIL=f'{name}@example.invalid',
               GIT_COMMITTER_NAME=name, GIT_COMMITTER_EMAIL=f'{name}@example.invalid')
    return env


def _git(cwd: Path, env: dict, *args: str) -> str:
    done = subprocess.run(['git', *args], cwd=cwd, env=env, capture_output=True,
                          text=True, timeout=60, check=True)
    return done.stdout.strip()


def _commit(repo: Path, env: dict, files: dict, msg: str, day: int) -> str:
    for name, text in files.items():
        (repo / name).write_text(text, encoding='utf-8')
    when = f'2026-01-{day:02d}T12:00:00+02:00'
    dated = dict(env, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    _git(repo, dated, 'add', '-A')
    _git(repo, dated, 'commit', '-q', '-m', msg)
    return _git(repo, env, 'rev-parse', 'HEAD')


@pytest.fixture
def world(tmp_path):
    """origin.git with main (fixed after the branch point), pr and clash."""
    env = _env(tmp_path)
    src = tmp_path / 'src'
    src.mkdir()
    _git(src, env, 'init', '-q', '-b', 'main')
    point = _commit(src, env, {'pytest.ini': '[pytest]\n', 'mod.py': BROKEN,
                               'test_mod.py': TEST_ANSWER}, 'branch point', 1)
    main = _commit(src, env, {'mod.py': FIXED}, 'main fixes answer()', 3)
    _git(src, env, 'checkout', '-q', '-b', 'pr', point)
    pr = _commit(src, env, {'feature.py': FEATURE, 'test_feature.py': TEST_FEATURE},
                 'the PR: an unrelated feature', 2)
    _git(src, env, 'checkout', '-q', '-b', 'clash', point)
    clash = _commit(src, env, {'mod.py': CLASH}, 'the PR edits the line main fixed', 2)
    # The PR after update-branch: main merged in, 0 behind.
    _git(src, env, 'checkout', '-q', '-b', 'uptodate', pr)
    when = '2026-01-04T12:00:00+02:00'
    _git(src, dict(env, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when),
         'merge', '-q', '--no-ff', '--no-edit', 'main')
    uptodate = _git(src, env, 'rev-parse', 'HEAD')
    origin = tmp_path / 'origin.git'
    _git(tmp_path, env, 'clone', '-q', '--bare', str(src), str(origin))
    _git(origin, env, 'config', 'uploadpack.allowAnySHA1InWant', 'true')
    return {'tmp': tmp_path, 'env': env, 'origin': origin, 'point': point,
            'main': main, 'pr': pr, 'clash': clash, 'uptodate': uptodate}


def _clone_main(w: dict, name: str) -> Path:
    """A checkout of main only, like actions/checkout at the pinned sha:
    the PR's commits are not in it, so merge.sh has to fetch the head."""
    dest = w['tmp'] / name
    _git(w['tmp'], w['env'], 'clone', '-q', '--no-local', '--single-branch',
         '--branch', 'main', str(w['origin']), str(dest))
    env = w['env']
    for sha in (w['pr'], w['clash'], w['uptodate']):
        missing = subprocess.run(['git', 'cat-file', '-e', f'{sha}^{{commit}}'], cwd=dest,
                                 env=env, capture_output=True, check=False)
        assert missing.returncode != 0, 'the PR commits must not be in a main checkout'
    return dest


def _merge(w: dict, checkout: Path, main: str, head: str) -> subprocess.CompletedProcess:
    return subprocess.run(['bash', str(MERGE_SH), str(checkout), main, head],
                          env=w['env'], capture_output=True, text=True, timeout=120,
                          check=False)


def _fields(stdout: str) -> dict:
    return dict(line.split('=', 1) for line in stdout.splitlines() if '=' in line
                and not line.startswith('::'))


def _side(tree: Path, vdir: Path, side: str, env: dict) -> None:
    """Run pytest on one tree the way the gate records a side."""
    vdir.mkdir(parents=True, exist_ok=True)
    run_env = dict(env, PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTHONDONTWRITEBYTECODE='1')
    run_env.pop('PYTHONPATH', None)
    done = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', '-o', 'addopts=',
         f'--junitxml={vdir / f"{side}.xml"}', '--rootdir', str(tree), str(tree)],
        cwd=tree, env=run_env, capture_output=True, text=True, timeout=120, check=False)
    (vdir / f'{side}.rc').write_text(f'{done.returncode}\n', encoding='utf-8')
    (vdir / f'{side}.wall').write_text('1\n', encoding='utf-8')
    (vdir / f'{side}.log').write_text(done.stdout + done.stderr, encoding='utf-8')


def _gate(w: dict, head_tree: Path, name: str) -> dict:
    base_tree = _clone_main(w, f'base-{name}')
    vdir = w['tmp'] / f'out-{name}' / '8.0.1.2'
    _side(head_tree, vdir, 'head', w['env'])
    _side(base_tree, vdir, 'base', w['env'])
    return occ_gate.version_result(vdir)


def _ids(res: dict, key: str) -> list[str]:
    return [i.rsplit('::', 1)[-1] for i in res['cmp'][key]]


# ── the #2651 shape: a PR that is behind main ──────────────────────────

def test_the_raw_head_shows_mains_fix_as_head_only(world):
    """The old head side, kept as the control: main's fix reads as the PR's failure."""
    raw = world['tmp'] / 'raw'
    _git(world['tmp'], world['env'], 'clone', '-q', str(world['origin']), str(raw))
    _git(raw, world['env'], 'checkout', '-q', '--detach', world['pr'])
    res = _gate(world, raw, 'raw')
    assert res['state'] == 'fail', res
    assert _ids(res, 'head_only') == ['test_answer'], res['cmp']


def test_the_merged_head_side_has_no_head_only_failure(world):
    head = _clone_main(world, 'head')
    done = _merge(world, head, world['main'], world['pr'])
    assert done.returncode == 0, done.stdout + done.stderr
    res = _gate(world, head, 'merged')
    assert res['state'] == 'pass', res
    assert res['cmp']['head_only'] == [], res['cmp']
    assert res['head']['counts']['passed'] == 2, res['head']['counts']
    assert res['base']['counts']['passed'] == 1, res['base']['counts']


def test_the_merge_records_both_parents_and_is_deterministic(world):
    one, two = _clone_main(world, 'one'), _clone_main(world, 'two')
    a = _fields(_merge(world, one, world['main'], world['pr']).stdout)
    b = _fields(_merge(world, two, world['main'], world['pr']).stdout)
    assert a == b, (a, b)
    assert a['main'] == world['main'] and a['head'] == world['pr']
    env = world['env']
    assert _git(one, env, 'rev-parse', 'HEAD') == a['merged']
    assert _git(one, env, 'rev-parse', 'HEAD^1') == world['main']
    assert _git(one, env, 'rev-parse', 'HEAD^2') == world['pr']
    assert _git(one, env, 'rev-parse', 'HEAD^{tree}') == a['tree']
    # Fixed dates: the head's committer date, not the clock.
    assert _git(one, env, 'show', '-s', '--format=%cI', 'HEAD') == '2026-01-02T12:00:00+02:00'
    assert _git(one, env, 'show', '-s', '--format=%an %ae', 'HEAD') == (
        'occ-gate occ-gate@kenforma.invalid')
    # The summary's repro, run by someone else, rebuilds the same tree.
    meta = {'head_sha': world['pr'], 'base_sha': world['main'],
            'merged_sha': a['merged'], 'merged_tree': a['tree']}
    repro = next(line for line in occ_gate.merge_lines(meta) if line.startswith('- Repro: '))
    cmd = repro.split('`')[1]
    local = world['tmp'] / 'local'
    other = _env(world['tmp'], 'someone-else')
    _git(world['tmp'], other, 'clone', '-q', str(world['origin']), str(local))
    done = subprocess.run(['bash', '-c', cmd], cwd=local, env=other, capture_output=True,
                          text=True, timeout=60, check=True)
    assert done.stdout.strip().splitlines()[-1] == a['tree']


def test_a_pr_that_already_merged_main_still_gets_a_merge_commit(world):
    """0 behind: --no-ff keeps the two parents; the tree is the head's."""
    head = _clone_main(world, 'uptodate')
    done = _merge(world, head, world['main'], world['uptodate'])
    assert done.returncode == 0, done.stdout + done.stderr
    got = _fields(done.stdout)
    env = world['env']
    assert got['merged'] not in (world['main'], world['uptodate'])
    assert _git(head, env, 'rev-parse', 'HEAD^1') == world['main']
    assert _git(head, env, 'rev-parse', 'HEAD^2') == world['uptodate']
    assert got['tree'] == _git(head, env, 'rev-parse', world['uptodate'] + '^{tree}')


# ── a conflict is NOT RUN ──────────────────────────────────────────────

def test_a_conflicting_pr_is_not_run_and_leaves_main(world):
    head = _clone_main(world, 'conflict')
    done = _merge(world, head, world['main'], world['clash'])
    assert done.returncode == 2, done.stdout + done.stderr
    assert 'conflict=mod.py' in done.stdout.splitlines()
    assert '::error::NOT RUN:' in done.stdout
    assert 'merged=' not in done.stdout
    env = world['env']
    assert _git(head, env, 'rev-parse', 'HEAD') == world['main']
    assert _git(head, env, 'status', '--porcelain') == ''


# ── infra, never a test result ─────────────────────────────────────────

def test_infra_exits_3(world):
    head = _clone_main(world, 'infra')
    # The checkout is not at the pinned main.
    assert _merge(world, head, world['point'], world['pr']).returncode == 3
    # Not a full sha: a short main, a branch name for the head.
    assert _merge(world, head, world['main'][:12], world['pr']).returncode == 3
    assert _merge(world, head, world['main'], 'pr').returncode == 3
    # A head that is not in the repo at all.
    assert _merge(world, head, world['main'], 'f' * 40).returncode == 3
    # A head already in main: nothing to gate.
    done = _merge(world, head, world['main'], world['point'])
    assert done.returncode == 3 and 'already in main' in done.stdout, done.stdout
