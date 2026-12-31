"""
tests/test_checkpoint_tier.py
=============================
The checkpoint tier (three-tier plan; Lead 2, 2026-09-28 20:52 CT),
pinned: ``ci/checkpoint.py`` and ``.github/workflows/checkpoint.yml``.

* **When** (``decide``): dispatch always runs; nothing runs while a
  checkpoint is queued or running; no earlier checkpoint, or one that is
  not an ancestor of main, runs; 0 merges since the last tested
  checkpoint never runs; the nightly cron runs from 1 merge; a push runs
  from ``CHECKPOINT_EVERY_MERGES`` (ci/tiers.conf) merges.
* **Anchors**: the last *tested* checkpoint is the newest run whose occ
  job started (queued, running, success, failure; not skipped or
  cancelled); the last *green* one needs occ and quick both success.
* **Count**: first-parent commits since the anchor, from git history (a
  tmp repo with merge commits and a squash); None off-ancestry.
* **Bisect**: one culprit, two culprits, the step budget, and a flaky
  id, against a fake ``fails``; and end to end on a tmp repo, where the
  report names the culprit PR and the missing ci/affected_map.txt line.
  Every pytest argv includes ``-p no:pytest-qt`` (``ci/occ-gate/run.sh``)
  and ``-p no:pytestqt``. A pytest exit 3/4 or a line-start
  ``INTERNALERROR>`` / usage-error line is INFRA, not "not
  reproducible". A junit failure whose message contains "internal
  error" is still placed. Argv and INFRA mutants edit the built argv
  or a classifier, not the source text.
* **checkpoint.yml**: push to main + the nightly cron + dispatch, no
  concurrency group, decide on cpu with actions: read, occ full on the
  gate runners with ``--absolute`` and the bisect, quick with
  hardware.yml quick's markers over the whole tree, and a non-occ
  slow job (``-m "slow and not occ" --run-slow``) so the hinge
  sweep is actually selected. No stored counter.

In-test mutants of the script and the workflow must each fail.
Owned by the QA seat. Pure Python, tmp dirs and tmp git repos only.
"""

from __future__ import annotations

import copy
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_runner_labels import CI_LABELS, GATE_RUNNERS, matches


REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / 'ci' / 'checkpoint.py'
WORKFLOW = REPO_ROOT / '.github' / 'workflows' / 'checkpoint.yml'
HARDWARE = REPO_ROOT / '.github' / 'workflows' / 'hardware.yml'


def _module(source: str | None = None, name: str = 'checkpoint_under_test'):
    text = SCRIPT.read_text(encoding='utf-8') if source is None else source
    spec = importlib.util.spec_from_loader(name, loader=None)
    module = importlib.util.module_from_spec(spec)
    module.__file__ = str(SCRIPT)
    sys.modules[name] = module
    try:
        exec(compile(text, str(SCRIPT), 'exec'), module.__dict__)
    finally:
        del sys.modules[name]
    return module


checkpoint = _module()


def _run(sha, occ, quick=('completed', 'success')):
    return {'id': sha, 'head_sha': sha, 'occ': occ, 'quick': quick}


OK = ('completed', 'success')
RED = ('completed', 'failure')
SKIP = ('completed', 'skipped')
GONE = ('completed', 'cancelled')
RUNNING = ('in_progress', None)
QUEUED = ('queued', None)


# ── decide and anchors ────────────────────────────────────────────────

def assert_decide_rules(m) -> None:
    every = 5
    idle = {'tested': 'a' * 40, 'green': 'a' * 40, 'running': ''}
    busy = dict(idle, running='b' * 40)
    fresh = {'tested': '', 'green': '', 'running': ''}
    assert m.decide('workflow_dispatch', 'h', busy, 0, every)[0] is True
    assert m.decide('workflow_dispatch', 'h', idle, 0, every)[0] is True
    assert m.decide('push', 'h', busy, 9, every)[0] is False
    assert m.decide('schedule', 'h', busy, 9, every)[0] is False
    assert m.decide('push', 'h', fresh, None, every)[0] is True
    assert m.decide('push', 'h', idle, None, every)[0] is True
    for event in ('push', 'schedule'):
        assert m.decide(event, 'h', idle, 0, every)[0] is False, event
    assert m.decide('schedule', 'h', idle, 1, every)[0] is True
    assert m.decide('push', 'h', idle, every - 1, every)[0] is False
    assert m.decide('push', 'h', idle, every, every)[0] is True
    assert m.decide('push', 'h', idle, every + 3, every)[0] is True
    assert m.decide('push', 'h', idle, 1, 1)[0] is True
    try:
        m.decide('push', 'h', idle, 3, 0)
    except ValueError:
        pass
    else:
        raise AssertionError('CHECKPOINT_EVERY_MERGES=0 was accepted')
    why = m.decide('push', 'h', idle, 3, every)[1]
    assert '3 of 5' in why, why

    history = [
        _run('s' * 40, SKIP),            # decide said no: its occ job skipped
        _run('c' * 40, GONE),            # cancelled: not a tested checkpoint
        _run('f' * 40, RED),             # tested, red
        _run('q' * 40, OK, RED),         # occ green but quick red: not green
        _run('g' * 40, OK),              # green
        _run('o' * 40, OK),
    ]
    marks = m.anchors(history)
    assert marks == {'tested': 'f' * 40, 'green': 'g' * 40, 'running': ''}, marks
    marks = m.anchors([_run('r' * 40, RUNNING)] + history)
    assert marks['tested'] == 'r' * 40 and marks['running'] == 'r' * 40
    assert m.anchors([_run('u' * 40, QUEUED)] + history)['running'] == 'u' * 40
    assert m.anchors([_run('n' * 40, (None, None))])['tested'] == ''
    assert m.anchors([]) == {'tested': '', 'green': '', 'running': ''}


def test_decide_and_anchor_rules():
    assert_decide_rules(checkpoint)


def test_fetch_history_reads_the_job_names_of_checkpoint_yml():
    runs = {'workflow_runs': [{'id': 7, 'head_sha': 'x' * 40}, {'id': 6, 'head_sha': 'y' * 40},
                              {'id': 5, 'head_sha': 'z' * 40}]}
    jobs = {
        6: [{'name': 'decide (merges since the last checkpoint)', 'status': 'completed',
             'conclusion': 'success'},
            {'name': 'checkpoint occ (full -m occ, 8.0.1.2)', 'status': 'completed',
             'conclusion': 'failure'},
            {'name': 'checkpoint quick (full quick suite)', 'status': 'completed',
             'conclusion': 'success'}],
        5: [{'name': 'decide (merges since the last checkpoint)', 'status': 'completed',
             'conclusion': 'success'}],
    }
    urls = []

    def get(url, token):
        urls.append(url)
        if url.endswith('/jobs?per_page=50'):
            return {'jobs': jobs[int(url.split('/runs/')[1].split('/')[0])]}
        return runs

    got = checkpoint.fetch_history('o/r', 't', 'https://api', current_run='7', get=get)
    assert urls[0] == 'https://api/repos/o/r/actions/workflows/checkpoint.yml/runs?branch=main&per_page=40'
    assert [r['id'] for r in got] == [6, 5], 'the current run is not its own anchor'
    assert got[0]['occ'] == RED and got[0]['quick'] == OK
    assert got[1]['occ'] == (None, None)
    doc = _load(WORKFLOW)
    for key, prefix in (('occ', checkpoint.OCC_JOB), ('quick', checkpoint.QUICK_JOB)):
        assert doc['jobs'][key]['name'].startswith(prefix), key


DECIDE_MUTANTS = {
    'dispatch waits for a running checkpoint': (
        "    if event == 'workflow_dispatch':\n        return True, 'workflow_dispatch'\n"
        "    if marks['running']:\n",
        "    if marks['running'] and event != 'x':\n"),
    'a second checkpoint while one runs': ("    if marks['running']:\n", "    if False:\n"),
    'no anchor never runs': ("        return True, 'no earlier checkpoint ran'",
                             "        return False, 'no earlier checkpoint ran'"),
    'off-ancestry anchor skips': ('        return True, f"last checkpoint',
                                  '        return False, f"last checkpoint'),
    'nothing new still runs': ('    if count == 0:\n', '    if count == -1:\n'),
    'nightly waits for N': ("    if event == 'schedule':\n", "    if event == 'cron':\n"),
    'push runs early': ('    if count >= every:\n', '    if count >= every - 1:\n'),
    'push runs late': ('    if count >= every:\n', '    if count > every:\n'),
    'a skipped occ job is an anchor': (
        "conclusion in ('success', 'failure'))", "conclusion in ('success', 'failure', 'skipped'))"),
    'a cancelled occ job is an anchor': (
        "conclusion in ('success', 'failure'))", "conclusion != 'skipped')"),
    'green ignores quick': ("run['occ'] == ('completed', 'success') and run['quick'] == "
                            "('completed', 'success')", "run['occ'] == ('completed', 'success')"),
    'the oldest run is the anchor': ('    tested = next((r for r in history if started(r)), None)',
                                     '    tested = next((r for r in reversed(history) if started(r)), None)'),
    'zero N accepted': ('    if every < 1:\n', '    if every < 0:\n'),
}


@pytest.mark.parametrize('name', sorted(DECIDE_MUTANTS))
def test_each_decide_mutant_breaks_a_rule(name):
    old, new = DECIDE_MUTANTS[name]
    text = SCRIPT.read_text(encoding='utf-8')
    assert text.count(old) == 1, f'mutant anchor gone: {name}'
    mutant = _module(text.replace(old, new), name='checkpoint_mutant')
    with pytest.raises((AssertionError, ValueError, KeyError, TypeError)):
        assert_decide_rules(mutant)


# ── merges_since and bisect ───────────────────────────────────────────

def _git(repo: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_AUTHOR_NAME='qa', GIT_AUTHOR_EMAIL='qa@example.invalid',
               GIT_COMMITTER_NAME='qa', GIT_COMMITTER_EMAIL='qa@example.invalid',
               HOME=str(repo.parent))
    return subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True,
                          text=True, env=env).stdout.strip()


def _write(repo: Path, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def _merge_pr(repo: Path, number: int, files: dict) -> str:
    """A 'Merge pull request #N' commit on main from a one-commit branch."""
    _git(repo, 'checkout', '-q', '-b', f'pr{number}')
    for rel, text in files.items():
        _write(repo, rel, text)
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', f'change {number}')
    _git(repo, 'checkout', '-q', 'main')
    _git(repo, 'merge', '-q', '--no-ff', f'pr{number}', '-m',
         f'Merge pull request #{number} from o/pr{number}')
    return _git(repo, 'rev-parse', 'HEAD')


def _squash_pr(repo: Path, number: int, files: dict) -> str:
    for rel, text in files.items():
        _write(repo, rel, text)
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', f'squashed change (#{number})')
    return _git(repo, 'rev-parse', 'HEAD')


OCC = 'import pytest\npytestmark = pytest.mark.occ\n'


@pytest.fixture
def repo(tmp_path) -> Path:
    root = tmp_path / 'repo'
    root.mkdir()
    _git(root, 'init', '-q', '-b', 'main')
    for rel in ('ci/affected.py', 'ci/tiers.conf', 'ci/affected_map.txt', 'ci/pr_tier_smoke.txt'):
        _write(root, rel, (REPO_ROOT / rel).read_text(encoding='utf-8'))
    _write(root, 'ci/pr_tier_smoke.txt', 'file-open tests/test_smoke.py\n')
    _write(root, 'ci/affected_map.txt', '')
    _write(root, 'kenforma/__init__.py', '')
    _write(root, 'kenforma/geom.py', 'X = 1\n')
    _write(root, 'kenforma/data/table.csv', 'a,b\n')
    _write(root, 'tests/test_smoke.py', OCC + 'def test_smoke():\n    pass\n')
    _write(root, 'tests/test_geom.py', OCC + 'from kenforma.geom import X\n'
           'def test_geom():\n    assert X == 1\n')
    _write(root, 'tests/test_table.py', OCC + 'def test_table():\n    pass\n')
    _git(root, 'add', '-A')
    _git(root, 'commit', '-q', '-m', 'root')
    return root


def test_merges_since_counts_first_parent_merges(repo):
    anchor = _git(repo, 'rev-parse', 'HEAD')
    _merge_pr(repo, 11, {'kenforma/a.py': '1\n'})
    _squash_pr(repo, 12, {'kenforma/b.py': '1\n'})
    head = _merge_pr(repo, 13, {'kenforma/c.py': '1\n'})
    assert checkpoint.merges_since(anchor, head, repo) == 3
    assert checkpoint.merges_since(head, head, repo) == 0
    _git(repo, 'checkout', '-q', '--orphan', 'other')
    _git(repo, 'commit', '-q', '--allow-empty', '-m', 'unrelated')
    other = _git(repo, 'rev-parse', 'HEAD')
    assert checkpoint.merges_since(other, head, repo) is None
    assert len(checkpoint.first_parent(anchor, head, repo)) == 3


def assert_bisect_rules(m) -> None:
    commits = [f'c{i}' for i in range(10)]

    def breaking(at: dict):
        """ids fail from commit index at[id] on."""
        calls = []

        def fails(sha, ids):
            calls.append(sha)
            return {i for i in ids if commits.index(sha) >= at[i]}
        return fails, calls

    fails, calls = breaking({'t::a': 3})
    assert m.bisect(commits, ['t::a'], fails, 8) == [{'sha': 'c3', 'ids': ['t::a'], 'steps': 4}]
    assert len(calls) == 4, 'three halvings of ten, then the confirming run'
    fails, _ = breaking({'t::a': 4})           # the first probe is the culprit itself
    assert m.bisect(commits, ['t::a'], fails, 8)[0]['sha'] == 'c4'
    fails, _ = breaking({'t::a': 0})
    assert m.bisect(commits, ['t::a'], fails, 8)[0]['sha'] == 'c0'
    fails, _ = breaking({'t::a': 9})
    assert m.bisect(commits, ['t::a'], fails, 8)[0]['sha'] == 'c9'
    fails, _ = breaking({'t::a': 2, 't::b': 7, 't::c': 2})
    got = m.bisect(commits, ['t::a', 't::b', 't::c'], fails, 20)
    assert [(g['sha'], g['ids']) for g in got] == [('c2', ['t::a', 't::c']), ('c7', ['t::b'])]
    fails, _ = breaking({'t::a': 6})
    got = m.bisect(commits, ['t::a'], fails, 2)
    assert got[0]['sha'] == '' and got[0]['ids'] == ['t::a'], got
    assert got[0]['range'][0] != got[0]['range'][1]
    got = m.bisect(commits, ['t::a'], lambda sha, ids: set(), 8)
    assert got[0]['sha'] == '' and got[0]['ids'] == ['t::a'], 'a flake is not a culprit'
    assert m.bisect(['c0'], ['t::a'], lambda sha, ids: set(ids), 8)[0]['sha'] == 'c0'


def test_bisect_rules():
    assert_bisect_rules(checkpoint)


BISECT_MUTANTS = {
    'lower half on a failure': ('                b = mid\n', '                b = mid - 1 if mid > a else mid\n'),
    'upper bound off by one': ('                a = mid + 1\n', '                a = mid\n'),
    'second culprit dropped': ('        lo = a + 1\n', '        break\n'),
    'flake called a culprit': ('        if not now:                            # flaky or order-dependent\n',
                               '        if now is None:\n'),
    'budget ignored': ('        while a < b and steps < max_steps:\n', '        while a < b:\n'),
    'all ids blamed on the first culprit': ("        out.append({'sha': commits[a], 'ids': now, 'steps': steps})",
                                            "        out.append({'sha': commits[a], 'ids': left, 'steps': steps})"),
}


@pytest.mark.parametrize('name', sorted(BISECT_MUTANTS))
def test_each_bisect_mutant_breaks_a_rule(name):
    old, new = BISECT_MUTANTS[name]
    text = SCRIPT.read_text(encoding='utf-8')
    assert text.count(old) == 1, f'mutant anchor gone: {name}'
    mutant = _module(text.replace(old, new), name='checkpoint_mutant')
    with pytest.raises((AssertionError, IndexError, KeyError, TypeError, ValueError)):
        assert_bisect_rules(mutant)


def _pytest_cmd():
    return checkpoint.pytest_argv(
        'python', ['tests/t.py'], 'occ', Path('j.xml'), Path('bt'))


def _drop_p_flag(cmd: list[str], name: str) -> list[str]:
    """Mutant: the built argv with ``-p <name>`` removed."""
    out, skip = [], False
    for i, arg in enumerate(cmd):
        if skip:
            skip = False
            continue
        if arg == '-p' and i + 1 < len(cmd) and cmd[i + 1] == name:
            skip = True
            continue
        out.append(arg)
    return out


def assert_bisect_pytest_cmd(cmd) -> None:
    """The occ-venv pytest line disables pytest-qt, same as run.sh."""
    joined = ' '.join(cmd)
    assert '-p no:pytestqt' in joined, joined
    assert '-p no:pytest-qt' in joined, joined
    assert cmd[:3] == ['python', '-m', 'pytest']
    assert '-p no:cacheprovider' in joined


def test_bisect_pytest_command_disables_pytestqt():
    assert_bisect_pytest_cmd(_pytest_cmd())


@pytest.mark.parametrize('flag', ['no:pytestqt', 'no:pytest-qt'])
def test_bisect_pytestqt_mutant_fails(flag):
    mutant = _drop_p_flag(_pytest_cmd(), flag)
    with pytest.raises(AssertionError):
        assert_bisect_pytest_cmd(mutant)


def assert_infra_rules(is_infra, report_infra, error_cls, report) -> None:
    assert is_infra(3, '')
    assert is_infra(4, '')
    assert is_infra(0, 'INTERNALERROR> boom')
    assert is_infra(1, 'ERROR: usage: pytest [options] [file_or_dir]')
    assert is_infra(1, 'usage: pytest [options] [file_or_dir]')
    assert not is_infra(
        1, 'pytest-qt requires either PySide6, PyQt5 or PyQt6 installed')
    assert not is_infra(0, '')
    assert not is_infra(1, 'FAILED tests/test_x.py::test_x')
    assert not is_infra(
        1, 'FAILED tests/test_x.py::test_x - AssertionError: internal error')
    assert not is_infra(1, 'the usage error was in the assertion')
    assert not is_infra(0, 'nested INTERNALERROR> not at line start')
    assert not is_infra(5, 'no tests ran')
    text = report_infra(error_cls('abc', 4, 'pytest-qt requires Qt'),
                        'g' * 40, 'b' * 40)
    assert '**INFRA**' in text
    assert 'not placed' not in text.lower()
    assert 'not reproducible' not in text.lower()
    unplaced = report([], [{'sha': '', 'ids': ['t::a'], 'range': ['c0', 'c1']}],
                      'g', 'b')
    assert 'not reproducible' in unplaced


def test_pytest_startup_error_is_infra():
    assert_infra_rules(checkpoint.pytest_is_infra, checkpoint.report_infra,
                       checkpoint.BisectInfraError, checkpoint.report)


def test_infra_mutant_exit_4_ignored_fails():
    def mutant(rc, output=''):
        return rc == 3 or bool(checkpoint._PYTEST_INFRA_TEXT.search(output or ''))
    with pytest.raises(AssertionError):
        assert_infra_rules(mutant, checkpoint.report_infra,
                           checkpoint.BisectInfraError, checkpoint.report)


def test_infra_mutant_text_signal_ignored_fails():
    def mutant(rc, output=''):
        return rc in checkpoint.PYTEST_INFRA_RC
    with pytest.raises(AssertionError):
        assert_infra_rules(mutant, checkpoint.report_infra,
                           checkpoint.BisectInfraError, checkpoint.report)


def test_infra_mutant_reported_as_unplaced_fails():
    def mutant_report(err, good, bad):
        return '- Not placed within the step budget or not reproducible.\n'
    with pytest.raises(AssertionError):
        assert_infra_rules(checkpoint.pytest_is_infra, mutant_report,
                           checkpoint.BisectInfraError, checkpoint.report)


_STUB_PY = r'''#!/usr/bin/env python3
import os
import sys
from pathlib import Path

args = sys.argv[1:]
if args[:1] == ["-c"] and "import kenforma" in (args[1] if len(args) > 1 else ""):
    print(os.environ["PYTHONPATH"] + "/kenforma/__init__.py")
    raise SystemExit(0)

if "-m" in args and "pytest" in args:
    Path(sys.argv[0] + ".argv").write_text("\0".join(sys.argv), encoding="utf-8")
    mode = Path(sys.argv[0] + ".mode").read_text(encoding="utf-8").strip()
    rc = int(mode.split()[0])
    msg = mode.split(" ", 1)[1] if " " in mode else ""
    if msg:
        print(msg)
    junit = next((a.split("=", 1)[1] for a in args if a.startswith("--junitxml=")), "")
    if rc == 1 and junit:
        fail_msg = msg.replace('"', "'") if msg else "assert 2 == 1"
        Path(junit).write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            "<testsuites><testsuite name=\"t\">"
            "<testcase classname=\"tests.test_geom\" name=\"test_geom\">"
            f'<failure message="{fail_msg}">FAILED</failure>'
            "</testcase></testsuite></testsuites>\n",
            encoding="utf-8",
        )
    raise SystemExit(rc)
raise SystemExit(2)
'''


def _stub_python(tmp_path: Path) -> tuple[Path, Path, Path]:
    stub = tmp_path / 'fake-python'
    stub.write_text(_STUB_PY, encoding='utf-8')
    stub.chmod(0o755)
    return stub, tmp_path / 'fake-python.mode', tmp_path / 'fake-python.argv'


def _cleanup_worktrees(repo: Path, work: Path) -> None:
    for tree in work.glob('wt-*'):
        subprocess.run(['git', 'worktree', 'remove', '--force', str(tree)],
                       cwd=repo, capture_output=True)


def test_runner_reproduces_a_real_failure(repo, tmp_path):
    sha = _git(repo, 'rev-parse', 'HEAD')
    stub, mode, argv_path = _stub_python(tmp_path)
    mode.write_text('1 FAILED tests/test_geom.py::test_geom\n', encoding='utf-8')
    work = tmp_path / 'work'
    work.mkdir()
    runner = checkpoint.Runner(repo, str(stub), 'occ', work)
    try:
        got = runner.failing(sha, ['tests/test_geom.py::test_geom'])
    finally:
        _cleanup_worktrees(repo, work)
    assert got == {'tests/test_geom.py::test_geom'}
    argv = argv_path.read_text(encoding='utf-8').split('\0')
    joined = ' '.join(argv)
    assert '-p no:pytestqt' in joined
    assert '-p no:pytest-qt' in joined


def test_runner_places_failure_whose_message_says_internal_error(repo, tmp_path):
    sha = _git(repo, 'rev-parse', 'HEAD')
    stub, mode, _ = _stub_python(tmp_path)
    mode.write_text(
        '1 FAILED tests/test_geom.py::test_geom - AssertionError: internal error\n',
        encoding='utf-8')
    work = tmp_path / 'work'
    work.mkdir()
    runner = checkpoint.Runner(repo, str(stub), 'occ', work)
    try:
        got = runner.failing(sha, ['tests/test_geom.py::test_geom'])
    finally:
        _cleanup_worktrees(repo, work)
    assert got == {'tests/test_geom.py::test_geom'}


def test_runner_plugin_error_is_infra_not_unplaced(repo, tmp_path):
    sha = _git(repo, 'rev-parse', 'HEAD')
    stub, mode, _ = _stub_python(tmp_path)
    mode.write_text(
        '4 pytest-qt requires either PySide6, PyQt5 or PyQt6 installed\n',
        encoding='utf-8')
    work = tmp_path / 'work'
    work.mkdir()
    runner = checkpoint.Runner(repo, str(stub), 'occ', work)
    try:
        with pytest.raises(checkpoint.BisectInfraError) as exc:
            runner.failing(sha, ['tests/test_geom.py::test_geom'])
    finally:
        _cleanup_worktrees(repo, work)
    assert exc.value.rc == 4
    assert 'not reproducible' not in str(exc.value).lower()


def test_bisect_cli_plugin_error_is_infra(repo, tmp_path, capsys):
    good = _git(repo, 'rev-parse', 'HEAD')
    bad = _merge_pr(repo, 41, {'kenforma/geom.py': 'X = 2\n'})
    stub, mode, _ = _stub_python(tmp_path)
    mode.write_text(
        '4 pytest-qt requires either PySide6, PyQt5 or PyQt6 installed\n',
        encoding='utf-8')
    ids = tmp_path / 'ids.txt'
    ids.write_text('tests/test_geom.py::test_geom\n', encoding='utf-8')
    out = tmp_path / 'out'
    rc = checkpoint.main([
        'bisect', '--good', good, '--bad', bad, '--ids-file', str(ids),
        '--python', str(stub), '--marker', 'occ', '--repo-dir', str(repo),
        '--out', str(out),
    ])
    assert rc == 3
    text = (out / 'bisect.md').read_text(encoding='utf-8')
    assert '**INFRA**' in text
    assert 'not reproducible' not in text
    printed = capsys.readouterr().out
    assert '::error::INFRA:' in printed


def test_explain_prints_the_missing_mapping_edge(repo):
    good = _git(repo, 'rev-parse', 'HEAD')
    _merge_pr(repo, 21, {'kenforma/geom.py': 'X = 2\n'})              # selected: imports
    culprit = _merge_pr(repo, 22, {'kenforma/data/table.csv': 'a,b\n1,2\n'})  # not selected
    bad = _merge_pr(repo, 23, {'kenforma/other.py': '1\n'})
    commits = checkpoint.first_parent(good, bad, repo)
    at = {'tests/test_table.py::test_table': commits.index(culprit)}
    found = checkpoint.bisect(commits, list(at),
                              lambda sha, ids: {i for i in ids if commits.index(sha) >= at[i]}, 8)
    assert [f['sha'] for f in found] == [culprit]
    item = checkpoint.explain(found[0], repo)
    assert item['pr'] == '22'
    assert item['changed'] == ['kenforma/data/table.csv']
    assert item['missed_files'] == ['tests/test_table.py']
    assert item['map_lines'] == ['kenforma/data/table.csv -> tests/test_table.py']
    text = checkpoint.report([item], [], good, bad)
    assert f'#### Culprit `{culprit}` (PR #22)' in text
    assert '**Missing mapping edge**' in text
    assert '```\nkenforma/data/table.csv -> tests/test_table.py\n```' in text

    geom = checkpoint.explain({'sha': commits[0], 'ids': ['tests/test_geom.py::test_geom']}, repo)
    assert geom['pr'] == '21' and geom['map_lines'] == []
    assert 'should have failed' in checkpoint.report([geom], [], good, bad)
    squashed = _squash_pr(repo, 24, {'kenforma/data/table.csv': 'x\n'})
    assert checkpoint.explain({'sha': squashed, 'ids': ['tests/test_table.py::t']}, repo)['pr'] == '24'
    worktrees = _git(repo, 'worktree', 'list')
    assert len(worktrees.splitlines()) == 1, worktrees


def test_the_mapping_line_it_prints_is_one_affected_reads(repo):
    """A printed edge, pasted into ci/affected_map.txt, makes the PR tier
    select the file."""
    sys.path.insert(0, str(repo / 'ci'))
    try:
        spec = importlib.util.spec_from_file_location('affected_in_tmp', repo / 'ci' / 'affected.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(str(repo / 'ci'))
    before = mod.select(['kenforma/data/table.csv'], repo)['targets']
    assert 'tests/test_table.py' not in before
    _write(repo, 'ci/affected_map.txt', 'kenforma/data/table.csv -> tests/test_table.py\n')
    after = mod.select(['kenforma/data/table.csv'], repo)['targets']
    assert 'tests/test_table.py' in after


def test_decide_cli_with_a_history_file(repo, tmp_path, capsys):
    anchor = _git(repo, 'rev-parse', 'HEAD')
    for n in range(31, 35):
        head = _merge_pr(repo, n, {f'kenforma/m{n}.py': '1\n'})
    hist = tmp_path / 'hist.json'
    import json
    hist.write_text(json.dumps([{'id': 1, 'head_sha': anchor, 'occ': list(OK), 'quick': list(OK)}]), encoding='utf-8')
    assert checkpoint.main(['decide', '--event', 'push', '--head', head, '--repo-dir', str(repo),
                            '--history-json', str(hist)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert 'run=false' in out and 'count=4' in out and f'last_green={anchor}' in out
    head = _merge_pr(repo, 35, {'kenforma/m35.py': '1\n'})
    checkpoint.main(['decide', '--event', 'push', '--head', head, '--repo-dir', str(repo),
                     '--history-json', str(hist)])
    out = capsys.readouterr().out.splitlines()
    assert 'run=true' in out and 'count=5' in out


def test_tiers_conf_sets_n_in_one_place():
    conf = checkpoint.affected.read_conf(REPO_ROOT)
    assert conf['CHECKPOINT_EVERY_MERGES'] == '5'
    assert int(conf['CHECKPOINT_BISECT_MAX_STEPS']) >= 4
    text = SCRIPT.read_text(encoding='utf-8')
    assert "int(conf['CHECKPOINT_EVERY_MERGES'])" in text
    wf = WORKFLOW.read_text(encoding='utf-8')
    assert 'CHECKPOINT_EVERY_MERGES' in wf and not any(
        f'every {n}' in wf.lower() for n in range(2, 20)), 'N is read from ci/tiers.conf only'


def test_no_counter_file_on_main():
    names = {p.name.lower() for p in (REPO_ROOT / 'ci').rglob('*')}
    assert not [n for n in names if 'counter' in n or n.endswith('.count')], names
    wf = WORKFLOW.read_text(encoding='utf-8')
    assert 'git push' not in wf and 'contents: write' not in wf


# ── checkpoint.yml ────────────────────────────────────────────────────

def _load(path: Path) -> dict:
    import yaml
    return yaml.safe_load(path.read_text(encoding='utf-8'))


def _on(doc: dict) -> dict:
    return doc.get('on', doc.get(True))


def _step(job: dict, prefix: str) -> dict:
    return next(s for s in job['steps'] if str(s.get('name', '')).startswith(prefix))


def _quick_markers(hardware: dict) -> str:
    run = _step(hardware['jobs']['quick-shard'], 'Pure-Python').get('run', '')
    return run.split('-m "', 1)[1].split('"', 1)[0]


def assert_workflow(doc: dict, hardware: dict) -> None:
    on = _on(doc)
    assert set(on) == {'push', 'schedule', 'workflow_dispatch'}, sorted(on)
    assert on['push'] == {'branches': ['main']}
    assert on['schedule'] == [{'cron': '17 8 * * *'}]
    assert 'concurrency' not in doc, 'a group cancels pending checkpoints'
    jobs = doc['jobs']
    assert set(jobs) == {'decide', 'occ', 'quick', 'slow'}, sorted(jobs)
    assert all('concurrency' not in j for j in jobs.values())
    decide = jobs['decide']
    assert decide['runs-on'] == CI_LABELS
    assert decide['permissions'] == {'contents': 'read', 'actions': 'read'}
    assert _step(decide, 'Check out')['with']['fetch-depth'] == 0
    run = _step(decide, 'Count merges')['run']
    assert '"$PY" ci/checkpoint.py decide --event "$EVENT" --head "$GITHUB_SHA"' in run
    fetch = _step(decide, 'Fetch Python')
    assert fetch['id'] == 'python' and fetch['run'] == 'bash ci/fetch_python.sh'
    assert _step(decide, 'Count merges')['env']['PY'] == '${{ steps.python.outputs.python-path }}'
    assert '>> "$GITHUB_OUTPUT"' in run
    assert decide['outputs']['run'] == '${{ steps.decide.outputs.run }}'
    for name in ('occ', 'quick'):
        job = jobs[name]
        assert job['needs'] == 'decide' and job['if'] == "needs.decide.outputs.run == 'true'", name
        assert job['env']['LAST_GREEN'] == '${{ needs.decide.outputs.last_green }}', name
        assert _step(job, 'Check out')['with']['fetch-depth'] == 0, name
        assert job['permissions'] == {'contents': 'read'}, name
    occ = jobs['occ']
    assert matches(occ['runs-on']) == GATE_RUNNERS
    side = _step(occ, '8.0.1.2 full')
    assert 'run.sh side 8.0.1.2 head head "$OCC_VENV"\n' in side['run']
    summary = _step(occ, 'Summary')
    assert '--tier checkpoint --absolute' in summary['run'] and summary['if'] == 'always()'
    bis = _step(occ, 'Bisect')
    assert bis['if'] == "steps.summary.outputs.status == 'fail'"
    assert '--good "$LAST_GREEN" --bad "$GITHUB_SHA"' in bis['run'] and '--marker occ' in bis['run']
    assert '[[ "$STATUS" == pass ]]' in _step(occ, 'Red unless')['run']
    quick = jobs['quick']
    assert quick['runs-on'] == ['self-hosted', 'linux', 'kf-hw-quick']
    assert quick['env']['QUICK_MARKERS'] == _quick_markers(hardware)
    tier = _step(quick, 'Full quick suite')['run']
    assert '-m pytest tests ' in tier and '-m "$QUICK_MARKERS"' in tier
    assert '--junitxml="$RUNNER_TEMP/quick/8.0.1.2/head.xml"' in tier
    qb = _step(quick, 'Bisect')
    assert qb['if'].startswith('failure()')
    assert '--marker "$QUICK_MARKERS"' in qb['run'] and '--good "$LAST_GREEN"' in qb['run']
    slow = jobs['slow']
    assert slow['needs'] == 'decide' and slow['if'] == "needs.decide.outputs.run == 'true'"
    assert slow['runs-on'] == ['self-hosted', 'linux', 'kf-hw-quick']
    assert slow['env']['SLOW_MARKERS'] == 'slow and not occ'
    slow_run = _step(slow, 'Non-occ slow')['run']
    assert '-m "$SLOW_MARKERS"' in slow_run
    assert '--run-slow' in slow_run
    assert '-m occ' not in slow_run
    assert 'not occ' in slow['env']['SLOW_MARKERS']


def test_the_workflow():
    assert_workflow(_load(WORKFLOW), _load(HARDWARE))


def test_each_workflow_mutant_fails_the_pin():
    doc, hardware = _load(WORKFLOW), _load(HARDWARE)

    def dies(mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            assert_workflow(trial, hardware)
        except (AssertionError, KeyError, TypeError, StopIteration, AttributeError, IndexError):
            return
        raise AssertionError('mutant survived')

    def edit(job, prefix, old, new, key='run'):
        def mutate(t):
            step = _step(t['jobs'][job], prefix)
            assert old in step[key], old
            step[key] = step[key].replace(old, new)
        return mutate

    j = lambda t, n: t['jobs'][n]  # noqa: E731
    dies(lambda t: _on(t).pop('schedule'))
    dies(lambda t: _on(t).__setitem__('schedule', [{'cron': '0 */6 * * *'}]))
    dies(lambda t: _on(t).pop('push'))
    dies(lambda t: _on(t).pop('workflow_dispatch'))
    dies(lambda t: _on(t).__setitem__('pull_request', {}))
    dies(lambda t: t.__setitem__('concurrency', {'group': 'checkpoint', 'cancel-in-progress': True}))
    dies(lambda t: j(t, 'occ').__setitem__('concurrency', {'group': 'c'}))
    dies(lambda t: j(t, 'decide').__setitem__('runs-on', ['self-hosted', 'linux', 'kf-occ-gate']))
    dies(lambda t: j(t, 'decide')['permissions'].pop('actions'))
    dies(lambda t: _step(j(t, 'decide'), 'Check out')['with'].__setitem__('fetch-depth', 1))
    dies(edit('decide', 'Count merges', '"$PY" ci/checkpoint.py', 'python3 ci/checkpoint.py'))
    dies(lambda t: j(t, 'occ').__setitem__('if', 'always()'))
    dies(lambda t: j(t, 'quick').pop('if'))
    dies(lambda t: j(t, 'occ').__setitem__('runs-on', ['self-hosted', 'linux', 'kf-hw-quick']))
    dies(edit('occ', 'Summary', ' --absolute', ''))
    dies(edit('occ', 'Summary', '--tier checkpoint', '--tier pr-tier'))
    dies(edit('occ', '8.0.1.2 full', 'head "$OCC_VENV"\n', 'head "$OCC_VENV" tests/test_x.py\n'))
    dies(lambda t: _step(j(t, 'occ'), 'Bisect').__setitem__('if', 'always()'))
    dies(edit('occ', 'Bisect', '"$LAST_GREEN"', '"${{ github.event.before }}"'))
    dies(edit('occ', 'Red unless', '[[ "$STATUS" == pass ]]', 'true'))
    dies(lambda t: j(t, 'quick')['env'].__setitem__('QUICK_MARKERS', 'not occ and not gpu'))
    dies(edit('quick', 'Full quick suite', '-m pytest tests ', '-m pytest tests/test_ci_triggers.py '))
    dies(edit('quick', 'Full quick suite', '/quick/8.0.1.2/head.xml', '/quick/head.xml'))
    dies(lambda t: j(t, 'quick').__setitem__('runs-on', ['self-hosted', 'linux', 'cpu']))
    dies(lambda t: j(t, 'quick')['permissions'].__setitem__('contents', 'write'))
    dies(lambda t: _step(j(t, 'quick'), 'Bisect').__setitem__('if', 'always()'))
    dies(lambda t: t['jobs'].pop('slow'))
    dies(lambda t: j(t, 'slow')['env'].__setitem__('SLOW_MARKERS', 'slow'))
    dies(edit('slow', 'Non-occ slow', '--run-slow', ''))
    dies(edit('slow', 'Non-occ slow', '-m "$SLOW_MARKERS"', '-m occ --run-slow'))
