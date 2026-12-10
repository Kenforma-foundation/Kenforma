#!/usr/bin/env python3
"""The checkpoint tier: when to run, and which merge broke main.

    python3 ci/checkpoint.py decide --event push --head <sha> [--repo-dir .]
    python3 ci/checkpoint.py bisect --good <sha> --bad <sha> --ids-file F \\
        --python <venv>/bin/python --marker occ --out <dir>

.github/workflows/checkpoint.yml runs both. Stdlib only, Python 3.8+.
Pinned by tests/test_checkpoint_tier.py.

When (``decide``)
-----------------
A checkpoint runs full ``-m occ`` (8.0.1.2) and the full quick suite on
main. It runs once ``CHECKPOINT_EVERY_MERGES`` (ci/tiers.conf, 5) merges
have landed since the last checkpoint that ran its tests, on the
nightly cron if anything landed since, and on workflow_dispatch.

The merge count is derived, never stored. There is no counter file on
main and no counter anywhere else: every push to main starts a small
``decide`` job, which asks the Actions API for this workflow's recent
runs and their jobs, takes the newest run whose ``occ`` job actually
started (queued, running, success or failure; a skipped or cancelled
job does not count) as the anchor, and counts
``git rev-list --count --first-parent <anchor>..<head>``: one per PR
landed on main, merge commit or squash alike. A push that GitHub drops,
a decide job that fails, or two merges in one push lose nothing, because
the next decide recounts from history. A push-triggered counter would
miss exactly those. While a checkpoint is queued or running, decide
waits for it (no second one), except on dispatch.

Which merge (``bisect``)
------------------------
When a checkpoint fails, the job bisects the first-parent merges between
the last green checkpoint (occ and quick both success) and the failing
head. Each step checks the merge out in a ``git worktree`` and runs only
the failing tests' files there (``-n 0``, same marker, ``-p no:pytest-qt``
like ``ci/occ-gate/run.sh``), reading the failing node ids from the
junit. A pytest startup, plugin, internal or usage error (exit 3 or 4,
or a line starting with pytest's ``INTERNALERROR>`` / usage-error text)
is INFRA, not "not reproducible".
A binary search over at most ``CHECKPOINT_BISECT_MAX_STEPS`` steps. Ids
that still pass at the first culprit are bisected again in the rest of
the range, so two breakages give two culprits. For each culprit it
prints the PR, the files it changed, and whether ci/affected.py would
have selected the failing test file for that change. If not, that is
the missing mapping edge, printed as the exact ci/affected_map.txt
line to add. The report goes to the step summary and ``::error::``
annotations; nothing is filed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
import affected  # noqa: E402

WORKFLOW_FILE = 'checkpoint.yml'
#: Job names in checkpoint.yml; the API is matched on these prefixes.
OCC_JOB = 'checkpoint occ'
QUICK_JOB = 'checkpoint quick'
STARTED = ('queued', 'in_progress', 'waiting', 'pending', 'requested')
FAILED = ('failed', 'error')
#: pytest: 3 = internal error, 4 = usage / plugin-load error (no Qt + pytest-qt).
PYTEST_INFRA_RC = frozenset({3, 4})
#: pytest's own lines only, at line start. A test failure whose
#: message contains "internal error" or "usage error" is a result.
_PYTEST_INFRA_TEXT = re.compile(
    r'^(?:INTERNALERROR>|ERROR:\s*usage:|usage:\s+pytest\b)',
    re.M,
)


class BisectInfraError(RuntimeError):
    """pytest never produced a test result: startup, plugin, internal or usage."""

    def __init__(self, sha: str, rc: int, output: str = ''):
        self.sha, self.rc, self.output = sha, rc, output
        tail = '\n'.join((output or '').strip().splitlines()[-8:])
        detail = f'pytest exited {rc} at {sha}'
        if tail:
            detail += f'\n{tail}'
        super().__init__(f'INFRA: {detail}')


def pytest_is_infra(rc: int, output: str = '') -> bool:
    """True when pytest never got as far as a pass/fail result.

    Exit 3 is an internal error; 4 is a usage or plugin-load error
    (pytest-qt aborting because the OCC venv has no Qt is 4). Either is
    INFRA. The log text is only pytest's own ``INTERNALERROR>`` or
    usage-error line at the start of a line, so a real failure whose
    message contains "internal error" is still placed.
    """
    if rc in PYTEST_INFRA_RC:
        return True
    return bool(_PYTEST_INFRA_TEXT.search(output or ''))


def pytest_argv(python: str, files: list[str], marker: str, junit: Path,
                basetemp: Path, extra=()) -> list[str]:
    """The pytest argv bisect runs at one commit.

    ``-p no:pytest-qt`` matches ci/occ-gate/run.sh; ``-p no:pytestqt`` is
    the plugin module. The OCC venv has no Qt, and pytest-qt aborts at
    startup with rc 4 if the plugin loads.
    """
    return [python, '-m', 'pytest', *files, '-m', marker, '-n', '0',
            '-p', 'no:pytest-qt', '-p', 'no:pytestqt', '-p', 'no:cacheprovider',
            '-q', '-rfE', f'--junitxml={junit}', f'--basetemp={basetemp}',
            *list(extra)]


# ── decide ────────────────────────────────────────────────────────────
def api_get(url: str, token: str) -> dict:
    request = urllib.request.Request(url, headers={
        'Accept': 'application/vnd.github+json', 'User-Agent': 'kenforma-checkpoint'})
    if token:
        request.add_header('Authorization', f'Bearer {token}')
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_history(repo: str, token: str, api: str, current_run: str = '',
                  get=api_get, limit: int = 40) -> list[dict]:
    """Recent checkpoint runs on main, newest first, with their jobs:
    ``[{'id', 'head_sha', 'occ': (status, conclusion), 'quick': (...)}]``."""
    runs = get(f'{api}/repos/{repo}/actions/workflows/{WORKFLOW_FILE}/runs'
               f'?branch=main&per_page={limit}', token)['workflow_runs']
    out = []
    for run in runs:
        if str(run['id']) == str(current_run):
            continue
        jobs = get(f'{api}/repos/{repo}/actions/runs/{run["id"]}/jobs?per_page=50',
                   token)['jobs']
        entry = {'id': run['id'], 'head_sha': run['head_sha'],
                 'created_at': run.get('created_at', '')}
        for key, prefix in (('occ', OCC_JOB), ('quick', QUICK_JOB)):
            job = next((j for j in jobs if j['name'].startswith(prefix)), None)
            entry[key] = (job['status'], job.get('conclusion')) if job else (None, None)
        out.append(entry)
    return out


def started(run: dict) -> bool:
    status, conclusion = run['occ']
    return status in STARTED or (status == 'completed' and conclusion in ('success', 'failure'))


def running(run: dict) -> bool:
    return run['occ'][0] in STARTED


def green(run: dict) -> bool:
    return run['occ'] == ('completed', 'success') and run['quick'] == ('completed', 'success')


def anchors(history: list[dict]) -> dict:
    tested = next((r for r in history if started(r)), None)
    good = next((r for r in history if green(r)), None)
    return {'tested': tested['head_sha'] if tested else '',
            'green': good['head_sha'] if good else '',
            'running': next((r['head_sha'] for r in history if running(r)), '')}


def merges_since(anchor: str, head: str, repo_dir: Path) -> int | None:
    """First-parent commits in anchor..head, or None when anchor is not an
    ancestor of head (history rewritten, or a sha from another branch)."""
    ok = subprocess.run(['git', 'merge-base', '--is-ancestor', anchor, head],
                        cwd=repo_dir, capture_output=True)
    if ok.returncode != 0:
        return None
    out = subprocess.run(['git', 'rev-list', '--count', '--first-parent',
                          f'{anchor}..{head}'], cwd=repo_dir, check=True,
                         capture_output=True, text=True).stdout
    return int(out.strip())


def decide(event: str, head: str, marks: dict, count, every: int) -> tuple[bool, str]:
    """(run?, why). ``count`` is merges since the last tested checkpoint
    (None: no usable anchor)."""
    if every < 1:
        raise ValueError('CHECKPOINT_EVERY_MERGES must be at least 1')
    if event == 'workflow_dispatch':
        return True, 'workflow_dispatch'
    if marks['running']:
        return False, f"a checkpoint is already queued or running on {marks['running'][:12]}"
    if not marks['tested']:
        return True, 'no earlier checkpoint ran'
    if count is None:
        return True, f"last checkpoint {marks['tested'][:12]} is not an ancestor of main"
    if count == 0:
        return False, f"main is still {marks['tested'][:12]}, already checked"
    if event == 'schedule':
        return True, f"nightly: {count} merge(s) since {marks['tested'][:12]}"
    if count >= every:
        return True, f"{count} merges since {marks['tested'][:12]} (every {every})"
    return False, f"{count} of {every} merges since {marks['tested'][:12]}"


# ── bisect ────────────────────────────────────────────────────────────
def first_parent(good: str, bad: str, repo_dir: Path) -> list[str]:
    out = subprocess.run(['git', 'rev-list', '--first-parent', '--reverse',
                          f'{good}..{bad}'], cwd=repo_dir, check=True,
                         capture_output=True, text=True).stdout
    return out.split()


def git(repo_dir: Path, *args: str) -> str:
    return subprocess.run(['git', *args], cwd=repo_dir, check=True,
                          capture_output=True, text=True).stdout


def junit_failures(path: Path) -> set[str]:
    if not path.exists():
        return set()
    sys.path.insert(0, str(HERE))
    import occ_gate
    return {k for k, v in occ_gate.load_junit(path).items() if v[0] in FAILED}


class Runner:
    """Runs the failing tests' files at one commit, in a worktree."""

    def __init__(self, repo_dir: Path, python: str, marker: str, work: Path,
                 extra=()):
        self.repo_dir, self.python, self.marker = repo_dir, python, marker
        self.work, self.extra, self.cache = work, list(extra), {}

    def failing(self, sha: str, ids: list[str]) -> set[str]:
        key = (sha, tuple(ids))
        if key in self.cache:
            return self.cache[key]
        tree = self.work / f'wt-{sha[:12]}'
        if not tree.exists():
            git(self.repo_dir, 'worktree', 'add', '--detach', str(tree), sha)
        files = sorted({i.split('::', 1)[0] for i in ids if (tree / i.split('::', 1)[0]).exists()})
        if not files:
            self.cache[key] = set()
            return set()
        env = dict(os.environ, PYTHONPATH=str(tree), HOME=str(self.work / 'home'),
                   QT_QPA_PLATFORM='offscreen', PYTHONDONTWRITEBYTECODE='1')
        where = subprocess.run([self.python, '-c', 'import kenforma; print(kenforma.__file__)'],
                               cwd=tree, env=env, capture_output=True, text=True)
        if not where.stdout.strip().startswith(str(tree)):
            raise RuntimeError(f'kenforma imports from {where.stdout.strip() or where.stderr.strip()!r}, '
                               f'not the worktree {tree}')
        junit = self.work / f'{sha[:12]}.xml'
        log = self.work / f'{sha[:12]}.log'
        cmd = pytest_argv(self.python, files, self.marker, junit,
                          self.work / ('bt-' + sha[:12]), self.extra)
        with log.open('w', encoding='utf-8') as fh:
            proc = subprocess.run(cmd, cwd=tree, env=env, stdout=fh,
                                  stderr=subprocess.STDOUT)
        output = log.read_text(encoding='utf-8', errors='replace')
        if output:
            print(output, end='' if output.endswith('\n') else '\n')
        if pytest_is_infra(proc.returncode, output):
            raise BisectInfraError(sha, proc.returncode, output)
        got = junit_failures(junit) & set(ids)
        self.cache[key] = got
        return got


def bisect(commits: list[str], ids: list[str], fails, max_steps: int) -> list[dict]:
    """Culprits for ``ids``, which fail at ``commits[-1]`` and passed
    before ``commits[0]``. ``fails(sha, ids)`` returns the ids failing at
    sha. Returns ``[{'sha', 'ids', 'steps'}]``, or an entry with
    ``sha: ''`` for ids it could not place within the step budget."""
    out, left, lo, steps = [], sorted(ids), 0, 0
    while left and lo < len(commits):
        a, b = lo, len(commits) - 1          # the first failing index is in [a, b]
        while a < b and steps < max_steps:
            mid = (a + b) // 2
            steps += 1
            if fails(commits[mid], left):
                b = mid
            else:
                a = mid + 1
        if a < b:
            out.append({'sha': '', 'ids': left, 'steps': steps,
                        'range': [commits[a], commits[b]]})
            break
        now = sorted(fails(commits[a], left))
        steps += 1
        if not now:                            # flaky or order-dependent
            out.append({'sha': '', 'ids': left, 'steps': steps,
                        'range': [commits[a], commits[-1]]})
            break
        out.append({'sha': commits[a], 'ids': now, 'steps': steps})
        left = sorted(set(left) - set(now))
        lo = a + 1
    return out


PR_NUMBER = re.compile(r'(?:Merge pull request #|\(#)(\d+)')


def explain(culprit: dict, repo_dir: Path) -> dict:
    """PR, changed files, and the missing mapping edge for one culprit."""
    sha = culprit['sha']
    subject = git(repo_dir, 'log', '-1', '--format=%s', sha).strip()
    number = PR_NUMBER.search(subject)
    changed = [line for line in git(repo_dir, 'diff', '--name-only', '--no-renames',
                                     f'{sha}^1', sha).split() if line]
    tree = Path(tempfile.mkdtemp(prefix='kf-explain-'))
    try:
        git(repo_dir, 'worktree', 'add', '--detach', str(tree), sha)
        selected = set(affected.select(changed, tree)['targets'])
    finally:
        subprocess.run(['git', 'worktree', 'remove', '--force', str(tree)],
                       cwd=repo_dir, capture_output=True)
        shutil.rmtree(tree, ignore_errors=True)
    files = sorted({i.split('::', 1)[0] for i in culprit['ids']})
    sources = [c for c in changed if not affected.is_test_file(c)] or changed
    missing = [f for f in files if f not in selected]
    return {'sha': sha, 'subject': subject, 'pr': number.group(1) if number else '',
            'changed': changed, 'ids': culprit['ids'], 'missed_files': missing,
            'map_lines': [f"{' '.join(sources)} -> {f}" for f in missing]}


def report_infra(err: BisectInfraError, good: str, bad: str) -> str:
    """Step-summary text for a pytest startup / plugin / usage INFRA."""
    return (
        '### Checkpoint bisect\n\n'
        f'- Range: last green checkpoint `{good}` .. failing head `{bad}`\n'
        f'- **INFRA**: pytest exited {err.rc} at `{err.sha}` '
        '(startup, plugin, internal or usage error).\n'
    )


def report(found: list[dict], unplaced: list[dict], good: str, bad: str) -> str:
    lines = ['### Checkpoint bisect', '',
             f'- Range: last green checkpoint `{good}` .. failing head `{bad}`']
    for item in found:
        pr = f"PR #{item['pr']}" if item['pr'] else 'no PR number in the subject'
        lines += ['', f"#### Culprit `{item['sha']}` ({pr}): {item['subject']}",
                  f"- Changed: {', '.join(f'`{c}`' for c in item['changed'][:20])}"]
        lines += [f'- First fails here: `{i}`' for i in item['ids'][:20]]
        if item['map_lines']:
            lines.append('- **Missing mapping edge**: the PR tier did not select '
                         f"{', '.join(f'`{f}`' for f in item['missed_files'])}. Add to "
                         '`ci/affected_map.txt`:')
            lines += ['', '```', *item['map_lines'], '```']
        else:
            lines.append('- The PR tier selected these files for that change, so its '
                         'PR tier run should have failed: check that run (a flake, an '
                         'env difference, or two PRs that only fail together).')
    for item in unplaced:
        lines += ['', f"- Not placed within the step budget or not reproducible: "
                      f"{len(item['ids'])} id(s) in `{item['range'][0]}`..`{item['range'][1]}`"]
        lines += [f'  - `{i}`' for i in item['ids'][:20]]
    return '\n'.join(lines) + '\n'


# ── CLI ───────────────────────────────────────────────────────────────
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog='ci/checkpoint.py')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('decide')
    p.add_argument('--event', required=True)
    p.add_argument('--head', required=True)
    p.add_argument('--repo-dir', default='.')
    p.add_argument('--history-json', help='use this instead of the Actions API (tests)')
    p = sub.add_parser('anchors')
    p.add_argument('--history-json')
    p = sub.add_parser('bisect')
    p.add_argument('--good', required=True)
    p.add_argument('--bad', required=True)
    p.add_argument('--ids-file', required=True)
    p.add_argument('--python', required=True)
    p.add_argument('--marker', required=True)
    p.add_argument('--repo-dir', default='.')
    p.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    conf = affected.read_conf(REPO)

    def history() -> list[dict]:
        if getattr(a, 'history_json', None):
            doc = json.loads(Path(a.history_json).read_text(encoding='utf-8'))
            for run in doc:
                run['occ'], run['quick'] = tuple(run['occ']), tuple(run['quick'])
            return doc
        return fetch_history(os.environ['GITHUB_REPOSITORY'],
                             os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN', ''),
                             os.environ.get('GITHUB_API_URL', 'https://api.github.com'),
                             os.environ.get('GITHUB_RUN_ID', ''))

    if a.cmd in ('decide', 'anchors'):
        marks = anchors(history())
        if a.cmd == 'anchors':
            print(json.dumps(marks))
            return 0
        count = merges_since(marks['tested'], a.head, Path(a.repo_dir)) if marks['tested'] else None
        go, why = decide(a.event, a.head, marks, count,
                         int(conf['CHECKPOINT_EVERY_MERGES']))
        print(f'run={"true" if go else "false"}')
        print(f'reason={why}')
        print(f"last_tested={marks['tested']}")
        print(f"last_green={marks['green']}")
        print(f"count={'' if count is None else count}")
        return 0
    if a.cmd == 'bisect':
        repo_dir, out = Path(a.repo_dir), Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        ids = sorted({line.strip() for line in Path(a.ids_file).read_text(
            encoding='utf-8').splitlines() if line.strip()})
        if not ids:
            print('no failing ids: nothing to bisect')
            return 0
        if not a.good:
            text = ('### Checkpoint bisect\n\nNo green checkpoint yet, so there is no '
                    'range to bisect. Failing ids:\n' + ''.join(f'- `{i}`\n' for i in ids))
            (out / 'bisect.md').write_text(text, encoding='utf-8')
            print(text)
            return 0
        commits = first_parent(a.good, a.bad, repo_dir)
        runner = Runner(repo_dir, a.python, a.marker, out)
        places, found, infra = [], [], None
        try:
            places = bisect(commits, ids, runner.failing,
                            int(conf['CHECKPOINT_BISECT_MAX_STEPS']))
            found = [explain(p, repo_dir) for p in places if p['sha']]
        except BisectInfraError as err:
            infra = err
        finally:
            for tree in out.glob('wt-*'):
                subprocess.run(['git', 'worktree', 'remove', '--force', str(tree)],
                               cwd=repo_dir, capture_output=True)
        if infra is not None:
            text = report_infra(infra, a.good, a.bad)
            (out / 'bisect.md').write_text(text, encoding='utf-8')
            (out / 'bisect.json').write_text(json.dumps(
                {'good': a.good, 'bad': a.bad, 'infra': {'sha': infra.sha, 'rc': infra.rc},
                 'culprits': [], 'unplaced': []},
                indent=1), encoding='utf-8')
            print(text)
            print(f'::error::INFRA: checkpoint bisect pytest exited {infra.rc} '
                  f'at {infra.sha}')
            return 3
        unplaced = [p for p in places if not p['sha']]
        text = report(found, unplaced, a.good, a.bad)
        (out / 'bisect.md').write_text(text, encoding='utf-8')
        (out / 'bisect.json').write_text(json.dumps(
            {'good': a.good, 'bad': a.bad, 'culprits': found, 'unplaced': unplaced},
            indent=1), encoding='utf-8')
        print(text)
        for item in found:
            pr = f" (PR #{item['pr']})" if item['pr'] else ''
            edge = f"; missing mapping edge: {item['map_lines'][0]}" if item['map_lines'] else ''
            print(f"::error::checkpoint culprit {item['sha'][:12]}{pr}: "
                  f"{len(item['ids'])} test(s) first fail here{edge}")
        return 0
    return 2


if __name__ == '__main__':
    sys.exit(main())
