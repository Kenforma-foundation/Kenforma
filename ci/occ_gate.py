#!/usr/bin/env python3
"""The OCC tiers' helper: env cache, junit comparison and the summary.

The three test tiers call this with the runner's system python3:
.github/workflows/pr-tier.yml (the merge requirement), checkpoint.yml
(main, every CHECKPOINT_EVERY_MERGES merges and nightly) and release.yml.
All three run pythonocc-core 8.0.1.2 only (ci/occ-gate/occ-8.0.1.2.lock).
Stdlib only. Pinned by tests/test_occ_gate_helper.py.

    python3 ci/occ_gate.py cache-root --workspace "$RUNNER_WORKSPACE"
    python3 ci/occ_gate.py env-key ci/occ-gate/occ-8.0.1.2.lock
    python3 ci/occ_gate.py env-prep --root <cache root> --lock <lock>
    python3 ci/occ_gate.py check-workers 4
    python3 ci/occ_gate.py builds --prefix <cache root>/<sha>
    python3 ci/occ_gate.py crashed-ids --log head.log
    python3 ci/occ_gate.py failed-files --out <dir>
    python3 ci/occ_gate.py failed-ids --out <dir>
    python3 ci/occ_gate.py no-skips --junit latex.xml
    python3 ci/occ_gate.py job-exit --out <dir>
    python3 ci/occ_gate.py summary --tier pr-tier --out <dir> --head-sha ... --base-sha ... \
        --merged-sha ... --merged-tree ...

Env cache (GPU seat 4's condition 4; Lead 2's option (b)): one env per
lock file, at ``~/.cache/kf-occ-envs/<env key>`` under the runner user.
The env key is the sha256 of ENV_LAYOUT plus the lock's bytes, so a
change to how envs are made (the micromamba version or where it is
installed) moves every env to a new key; prune then drops the old ones. cache-root reads that user's home from the password
database, not from $HOME, and refuses (INFRA_EXIT) a root inside
$RUNNER_WORKSPACE or its ``_work`` directory, where a checkout or a
workspace clean could remove it. A finished env holds a ``.complete``
marker. env-prep first prunes to the newest KEEP lock envs (the current
lock's env is always kept). Before creating a new env it requires
MIN_FREE_GB free on the root's filesystem (the root, or its nearest
existing parent when the root is not made yet). A finished env and a
stored baseline are sealed read-only (``seal``); prune and ``remove``
give the owner write back on the directories only to delete them. Below that it exits
INFRA_EXIT without creating anything.

Status of a run:

* ``pass``: 0 head-only failures, and every smoke file (``--require-pass``)
  has at least one passed test.
* ``fail``: some head-only failure, or a smoke file with no passed test.
  In the PR tier a head-only failure failed or errored on the head and
  not when its file was run again on main (``run.sh recheck`` reruns only
  the files that failed on the head, so a clean head costs no base run).
  In the checkpoint and release tiers (``--absolute``) there is no base:
  every failure counts. A test failure is never rerun to green, skipped
  or quarantined.
* ``infra``: the run can't be read as a test result, e.g. a missing
  junit, pytest exit code not 0 or 1, a timeout, not enough disk, or a
  lost runner. Two kinds are named: ``timeout`` (the side cap hit before
  ``[100%]``, exit 124/137) and ``teardown-hang`` (``[100%]`` reached, still
  running after run.sh's grace, stacks dumped, exit 199). kf-runner-gpu2 is a Standard (on-demand) VM, so there
  is no preemption, but a lost runner or a shutdown cancellation is
  still infra. One rerun is allowed; it is not red.
* ``incomplete``: the 8.0.1.2 affected set was not given, so nothing ran.
  QA supplies the set.

Sides: base is main at ``--base-sha``. The head side is ``--merged-sha``,
the head merged onto that same main by ci/occ-gate/merge.sh (parents: main,
then head). The summary records the merge, both parents, its tree and a
one-line local repro. A run without merge metadata says the head side was
the raw head.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

INFRA_EXIT = 3
USAGE_EXIT = 4
MIN_FREE_GB = 20.0
KEEP_LOCK_ENVS = 2
KEEP_BASELINES = 5
MAX_WORKERS = 16
TIERS = ('pr-tier', 'checkpoint', 'release')
COMPLETE = '.complete'
LOCK_DIR = re.compile(r'^[0-9a-f]{64}$')
BASELINE_DIR = re.compile(r'^[0-9a-f]{40}$')
#: 8.0.1.2 only (Lead 2, 2026-10-21; 8.0.1 from 2026-09-28).
VERSIONS = ('8.0.1.2',)
INFRA_LINE = (
    '**Infra vs test:** a lost runner or a shutdown cancellation is an '
    'INFRA failure: one rerun, not red. Test failures are never rerun, skipped or '
    'quarantined.')
_CRASH = re.compile(r"worker '(gw\d+)' crashed while running '([^']+)'")
_NODE_DOWN = re.compile(r'\[(gw\d+)\] node down')
FAILED = ('failed', 'error')
#: pytest exits read as a test result: passed, failed, nothing collected.
OK_EXIT = ('0', '1', '5')
#: run.sh's teardown watchdog: [100%] reached, still running after the
#: grace, stacks dumped, killed. INFRA (teardown hang), not a timeout.
TEARDOWN_HANG_RC = '199'
#: ``timeout`` hit the side cap before [100%]: 124 after the SIGINT,
#: 137 when the SIGKILL 60 s later was needed. INFRA (timeout).
TIMEOUT_RC = ('124', '137')
INFRA_KIND_TEXT = {
    'teardown-hang': 'INFRA (teardown hang): the log reached [100%] and pytest '
                     'was still running after the grace; worker stacks in '
                     '{side}.stacks; killed',
    'timeout': 'TIMEOUT: hit the side cap before [100%] (exit {rc}); INFRA',
}


# ── env cache ──────────────────────────────────────────────────────────
CACHE_DIR = ('.cache', 'kf-occ-envs')
#: The micromamba that creates the envs, and its path under the cache
#: root. micromamba 2.x checks its own basename (MAMBA_EXE must be
#: ``mamba`` or ``micromamba``) before it runs a package's post-link
#: script, so the version goes in the directory name, not the file name.
#: ci/occ-gate/prep.sh installs it at exactly this path.
MICROMAMBA = '2.0.5'
MICROMAMBA_BIN = f'bin/micromamba-{MICROMAMBA}/micromamba'
#: Folded into every env key. Layout 1 keyed envs on the lock alone and
#: installed the binary as the file ``bin/micromamba-2.0.5``, so both
#: creates in run 36375096167 logged "Error unknown MAMBA_EXE" and skipped
#: the post-link step. Layout 2's keys never match those sealed envs, and
#: the two current keys take both KEEP_LOCK_ENVS slots, so the first
#: env-prep prunes them.
ENV_LAYOUT = f'kf-occ-envs layout 2; micromamba {MICROMAMBA} at {MICROMAMBA_BIN}'


def runner_home() -> Path:
    """The runner user's home from the password database. $HOME is not
    trusted: run.sh gives every pytest side a fresh HOME."""
    import pwd
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def cache_root(home, workspace) -> Path:
    """``<home>/.cache/kf-occ-envs``, refused (ValueError) when it lies in
    ``workspace`` ($RUNNER_WORKSPACE) or in any ``_work`` directory."""
    if not str(home or '').strip() or not Path(home).is_absolute():
        raise ValueError(f'runner home {home!r} is not an absolute path')
    if not str(workspace or '').strip() or not Path(workspace).is_absolute():
        raise ValueError(f'RUNNER_WORKSPACE {workspace!r} is not an absolute path')
    root = Path(os.path.realpath(Path(home).joinpath(*CACHE_DIR)))
    work = Path(os.path.realpath(workspace))
    fenced = [work, *(p for p in (work, *work.parents) if p.name == '_work')]
    for fence in fenced:
        if root == fence or fence in root.parents:
            raise ValueError(f'cache root {root} is inside {fence}; it must be '
                             'outside the runner\'s _work directory')
    if '_work' in root.parts:
        raise ValueError(f'cache root {root} is under a _work directory')
    return root


def lock_sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def env_key(path: Path, layout: str = ENV_LAYOUT) -> str:
    """The env's directory name: sha256 of ``layout``, a newline, then
    the lock's bytes. Same shape as a lock sha (LOCK_DIR), so prune
    treats a key from an older layout as an old env."""
    h = hashlib.sha256(layout.encode('utf-8') + b'\n')
    h.update(Path(path).read_bytes())
    return h.hexdigest()


def seal(path: Path) -> int:
    """``chmod -R a-w``: a finished env or a stored baseline is read-only,
    so no test can change what the next gate reads (GPU seat 4, N1).
    Symlinks are left alone. Returns the number of entries sealed."""
    path = Path(path)
    count = 0
    for dirpath, dirs, files in os.walk(path, topdown=False):
        for name in [*files, *dirs]:
            entry = os.path.join(dirpath, name)
            if not os.path.islink(entry):
                os.chmod(entry, os.stat(entry).st_mode & ~0o222)
                count += 1
    os.chmod(path, os.stat(path).st_mode & ~0o222)
    return count + 1


def remove(path: Path) -> None:
    """Delete a sealed tree: give the owner write on each directory first
    (the only place write comes back), then remove it."""
    path = Path(path)
    if not path.exists():
        return
    os.chmod(path, os.stat(path).st_mode | 0o700)
    for dirpath, dirs, _files in os.walk(path):
        for name in dirs:
            entry = os.path.join(dirpath, name)
            if not os.path.islink(entry):
                os.chmod(entry, os.stat(entry).st_mode | 0o700)
    shutil.rmtree(path)


def _age_key(entry: Path) -> float:
    marker = entry / COMPLETE
    return (marker if marker.exists() else entry).stat().st_mtime


def prune(root: Path, keep: int, pattern: re.Pattern = LOCK_DIR,
          protect=()) -> list[str]:
    """Remove all but the newest ``keep`` dirs named like ``pattern``.

    Names in ``protect`` (a name or an iterable of names) are never
    removed and each holds one of the ``keep`` slots, even before its
    dir exists, so a create never leaves more than ``keep``. Partial
    ``<name>.tmp`` dirs from an interrupted create are always removed.
    Anything else under ``root`` is left alone.
    """
    root = Path(root)
    if keep < 1:
        raise ValueError('keep must be at least 1')
    if not root.is_dir():
        return []
    removed = []
    for entry in sorted(root.iterdir()):
        if (entry.is_dir() and entry.name.endswith('.tmp')
                and pattern.match(entry.name[:-4])):
            remove(entry)
            removed.append(entry.name)
    named = [e for e in root.iterdir() if e.is_dir() and pattern.match(e.name)]
    named.sort(key=_age_key, reverse=True)
    protect = {protect} if isinstance(protect, str) else set(protect or ())
    limit = max(keep - len(protect), 0)
    others = [e for e in named if e.name not in protect]
    for entry in others[limit:]:
        remove(entry)
        removed.append(entry.name)
    return removed


def free_gb(path: Path) -> float:
    probe = Path(path)
    while not probe.exists():
        probe = probe.parent
    return shutil.disk_usage(probe).free / 1e9


def env_prep(root: Path, lock: Path, keep: int = KEEP_LOCK_ENVS,
             min_free_gb: float = MIN_FREE_GB, free=free_gb,
             also_keep=()) -> dict:
    """Decide hit / create / infra for one lock. Never creates the env.

    ``also_keep`` names the other current lock's env key, so preparing
    one version never prunes the other version's env.
    """
    root = Path(root)
    sha = env_key(lock)
    prefix = root / sha
    protect = {sha, *also_keep}
    if (prefix / COMPLETE).exists():
        (prefix / COMPLETE).touch()           # newest by use
        prune(root, keep, protect=protect)
        return {'sha': sha, 'prefix': str(prefix), 'action': 'hit'}
    # Make room first, then check the space that is left.
    prune(root, keep, protect=protect)
    if prefix.exists():                       # half-made, no marker
        remove(prefix)
    have = free(root)
    if have < min_free_gb:
        return {'sha': sha, 'prefix': str(prefix), 'action': 'infra',
                'reason': f'only {have:.1f} GB free under {root}; the gate '
                          f'needs {min_free_gb:.0f} GB to create an env'}
    return {'sha': sha, 'prefix': str(prefix), 'action': 'create',
            'free_gb': round(have, 1)}


def check_workers(value: str) -> int:
    count = int(str(value).strip())
    if not 1 <= count <= MAX_WORKERS:
        raise ValueError(f'OCC_GATE_WORKERS={value!r}; want 1..{MAX_WORKERS}')
    return count


def builds(prefix: Path) -> str:
    meta = Path(prefix) / 'conda-meta'
    found = []
    for name in ('pythonocc-core', 'occt', 'python'):
        for f in sorted(meta.glob(f'{name}-*.json')):
            d = json.loads(f.read_text(encoding='utf-8'))
            if d.get('name') == name:
                found.append(f"{name} {d['version']} {d['build']}")
    return '; '.join(found)


# ── junit and logs ─────────────────────────────────────────────────────
def _nodeid(classname: str, name: str) -> str:
    parts = classname.split('.')
    idx = next((i for i, p in enumerate(parts) if i and p.startswith('test')),
               len(parts) - 1)
    nid = '/'.join(parts[:idx + 1]) + '.py'
    rest = parts[idx + 1:]
    return '::'.join([nid, *rest, name])


def load_junit(path: Path) -> dict[str, tuple[str, str]]:
    """nodeid -> (passed|failed|error|skipped|xfailed, message)."""
    out = {}
    for case in ET.parse(path).getroot().iter('testcase'):
        state, message = 'passed', ''
        for child in case:
            if child.tag in ('failure', 'error', 'skipped'):
                state = {'failure': 'failed', 'error': 'error',
                         'skipped': 'skipped'}[child.tag]
                message = (child.get('message') or '')[:300]
                if state == 'skipped' and child.get('type') == 'pytest.xfail':
                    state = 'xfailed'
        out[_nodeid(case.get('classname', ''), case.get('name', ''))] = (
            state, message)
    return out


def crashes(log_text: str) -> dict:
    crashed = [nid for _, nid in _CRASH.findall(log_text)]
    return {'crashed_ids': sorted(set(crashed)),
            'node_down': len(_NODE_DOWN.findall(log_text))}


def overlay(results: dict, gap: dict | None) -> dict:
    merged = dict(results)
    if gap:
        merged.update(gap)
    return merged


def counts(results: dict) -> dict[str, int]:
    tally = {k: 0 for k in ('passed', 'failed', 'error', 'skipped', 'xfailed')}
    for state, _ in results.values():
        tally[state] = tally.get(state, 0) + 1
    return tally


def compare(head: dict, base: dict) -> dict:
    head_bad = {k for k, v in head.items() if v[0] in FAILED}
    base_bad = {k for k, v in base.items() if v[0] in FAILED}
    return {'head_only': sorted(head_bad - base_bad),
            'base_only': sorted(base_bad - head_bad),
            'shared': sorted(head_bad & base_bad)}


# ── summary ────────────────────────────────────────────────────────────
def _read(path: Path, default: str = '') -> str:
    return path.read_text(encoding='utf-8').strip() if path.exists() else default


def infra_kind(rc: str) -> str | None:
    """The named infra kind of a side's exit code, if it has one."""
    if rc == TEARDOWN_HANG_RC:
        return 'teardown-hang'
    if rc in TIMEOUT_RC:
        return 'timeout'
    return None


def side_results(vdir: Path, side: str) -> dict:
    """nodeid -> (state, message) for one side, gap-fill overlaid."""
    vdir = Path(vdir)
    xml = vdir / f'{side}.xml'
    results = load_junit(xml) if xml.exists() else {}
    gap = vdir / f'{side}_gap.xml'
    return overlay(results, load_junit(gap) if gap.exists() else None)


def failed_ids(vdir: Path, side: str = 'head') -> list[str]:
    return sorted(k for k, v in side_results(vdir, side).items() if v[0] in FAILED)


def failed_files(vdir: Path, side: str = 'head') -> list[str]:
    return sorted({k.split('::', 1)[0] for k in failed_ids(vdir, side)})


def passed_files(results: dict) -> set[str]:
    return {k.split('::', 1)[0] for k, v in results.items() if v[0] == 'passed'}


def version_result(vdir: Path, absolute: bool = False,
                   require_pass=()) -> dict:
    """Read one version's files. See ci/occ-gate/run.sh for the names.

    ``absolute``: no base side; every head failure counts. Otherwise a
    ``base.none`` marker (run.sh recheck: the head had no failure, so
    nothing ran on main) means an empty base. ``require_pass``: test
    files that must each have a passed test on the head (the smoke set).
    """
    vdir = Path(vdir)
    res = {'version': vdir.name}
    skipped = _read(vdir / 'skipped.txt')
    if skipped:
        res.update(state='not-run', reason=skipped)
        return res
    problems = []
    kinds = []
    sides = {}
    no_base = absolute or (vdir / 'base.none').exists()
    for side in ('head',) if no_base else ('head', 'base'):
        xml = vdir / f'{side}.xml'
        rc = _read(vdir / f'{side}.rc', '')
        kind = infra_kind(rc)
        if kind:
            kinds.append(f'{kind} ({vdir.name} {side})')
            problems.append(f'{side}: ' + INFRA_KIND_TEXT[kind].format(side=side, rc=rc))
            continue
        # pytest exit 5 = nothing collected (e.g. every affected file is
        # new on the head, so base has none of them): an empty side.
        if not xml.exists() and rc != '5':
            problems.append(f'{side}: no junit (rc {rc or "missing"})')
            continue
        if rc not in OK_EXIT:
            problems.append(f'{side}: pytest exit {rc or "missing"} '
                            '(interrupted, timed out or crashed)')
        gap = vdir / f'{side}_gap.xml'
        gapped = load_junit(gap) if gap.exists() else None
        log = _read(vdir / f'{side}.log')
        sides[side] = {
            'results': side_results(vdir, side),
            'crash': crashes(log),
            'gap_filled': sorted(gapped) if gapped else [],
            'wall_s': _read(vdir / f'{side}.wall', '?'),
            'cached': (vdir / f'{side}.cached').exists(),
        }
    res['build'] = _read(vdir / 'build.txt', '?')
    res['problems'] = problems
    res['infra_kinds'] = kinds
    for side, data in sides.items():
        res[side] = {'counts': counts(data['results']),
                     'crashed_ids': data['crash']['crashed_ids'],
                     'node_down': data['crash']['node_down'],
                     'gap_filled': data['gap_filled'],
                     'wall_s': data['wall_s'], 'cached': data['cached']}
    res['baseline'] = 'none' if absolute else (
        'head clean, main not run' if no_base else 'failing files rerun on main')
    if 'head' in sides and (no_base or 'base' in sides):
        base = {} if no_base else sides['base']['results']
        res['cmp'] = compare(sides['head']['results'], base)
        have = passed_files(sides['head']['results'])
        res['smoke_empty'] = sorted(f for f in require_pass if f not in have)
    res['state'] = 'infra' if problems or 'cmp' not in res else (
        'fail' if res['cmp']['head_only'] or res['smoke_empty'] else 'pass')
    return res


def overall(results: list[dict], infra_reason: str = '') -> str:
    if infra_reason or any(r['state'] == 'infra' for r in results):
        return 'infra'
    if any(r['state'] == 'fail' for r in results):
        return 'fail'
    if any(r['state'] == 'not-run' for r in results):
        return 'incomplete'
    return 'pass'


CONCLUSION = {'pass': 'success', 'fail': 'failure', 'infra': 'neutral',
              'incomplete': 'neutral'}
#: Verdicts that turn the gate job itself red (nonzero exit): FAIL, so the
#: run's conclusion matches the verdict (the report job's occ-gate check run
#: carries ``failure`` too), and INFRA, TIMEOUT and teardown hang included,
#: so neither can pass for a green run. PASS and incomplete stay green.
RED_JOB = ('infra', 'fail')


def job_exit(out: Path) -> tuple[int, str]:
    """The gate job's last step: its exit code and a one-line reason."""
    path = Path(out) / 'summary.json'
    if not path.exists():
        return 1, 'no summary.json was written: INFRA, the gate job fails'
    doc = json.loads(path.read_text(encoding='utf-8'))
    status = doc.get('status', 'infra')
    if status in RED_JOB:
        if status == 'fail':
            return 1, ('verdict FAIL: the gate job fails; the summary, artifact, '
                       'sticky comment and occ-gate check run are posted regardless')
        kinds = ', '.join(doc.get('infra_kinds') or []) or 'none named'
        return 1, (f'verdict {status.upper()} (infra kinds: {kinds}): the gate '
                   'job fails; the summary, artifact and sticky comment are '
                   'posted regardless')
    return 0, f'verdict {status.upper()}: the gate job passes'


def _ids(label: str, ids: list[str], limit: int = 40) -> list[str]:
    if not ids:
        return [f'- {label}: none']
    lines = [f'- {label} ({len(ids)}):']
    lines += [f'  - `{i}`' for i in ids[:limit]]
    if len(ids) > limit:
        lines.append(f'  - … {len(ids) - limit} more in the artifact')
    return lines


def skipped_ids(results: dict) -> list[str]:
    """The release tier's latex and goldens steps: a skip is a failure there."""
    return sorted(k for k, v in results.items() if v[0] == 'skipped')


def marker(tier: str) -> str:
    if tier not in TIERS:
        raise ValueError(f'tier {tier!r}; want one of {", ".join(TIERS)}')
    return f'<!-- {tier} -->'


def merge_lines(meta: dict) -> list[str]:
    """The head side's provenance: the merge, its parents, a repro."""
    head, base = meta['head_sha'], meta['base_sha']
    merged, tree = meta.get('merged_sha'), meta.get('merged_tree')
    if not merged:
        return ['- Head side: the raw head (no merge metadata)']
    return [
        f'- Head side: merge `{merged}` = head `{head}` merged onto main '
        f'`{base}` (parents: main `{base}`, head `{head}`; tree `{tree}`)',
        f'- Repro: `git checkout --detach {base} && git merge --no-ff '
        f'--no-edit {head} && git rev-parse HEAD^{{tree}}` (expect `{tree}`)',
    ]


def render(meta: dict, results: list[dict], status: str) -> str:
    head = meta['head_sha']
    tier = meta.get('tier', 'pr-tier')
    lines = [marker(tier),
             f'## {tier}: **{status.upper()}** on `{head}` (pythonocc-core '
             f'{", ".join(VERSIONS)})', '',
             f'- Head: `{head}`; base main: `{meta["base_sha"]}`',
             *merge_lines(meta),
             f'- Workers: `-n {meta["workers"]}` (OCC_GATE_WORKERS); '
             f'attempt {meta.get("attempt", "1")}; runner '
             f'`{meta.get("runner", "?")}`',
             f'- Job: {meta["job_url"]}']
    if meta.get('infra_reason'):
        lines.append(f'- Infra: {meta["infra_reason"]}')
    kinds = [k for r in results for k in r.get('infra_kinds', [])]
    if kinds:
        lines.append(f'- Infra kind: {", ".join(kinds)}')
    if status == 'infra':
        lines.append(f'- Infra rerun: this was attempt {meta.get("attempt", "1")}.'
                     ' One rerun is allowed (Re-run jobs); a second infra '
                     'result goes to Lead.')
    lines += ['', INFRA_LINE, '',
              '| version | side | passed | failed | error | skipped | '
              'xfailed | wall (s) | crashed workers | gap-filled |',
              '|---|---|---|---|---|---|---|---|---|---|']
    for r in results:
        if r['state'] == 'not-run':
            lines.append(f'| {r["version"]} | not run | | | | | | | | '
                         f'{r["reason"]} |')
            continue
        for side in ('head', 'base'):
            s = r.get(side)
            if not s:
                continue
            c = s['counts']
            wall = s['wall_s'] + (' (cached)' if s['cached'] else '')
            lines.append(
                f'| {r["version"]} | {side} | {c["passed"]} | {c["failed"]} '
                f'| {c["error"]} | {c["skipped"]} | {c["xfailed"]} | {wall} '
                f'| {max(len(s["crashed_ids"]), s["node_down"])} '
                f'| {len(s["gap_filled"])} |')
    for r in results:
        if r['state'] == 'not-run':
            continue
        lines += ['', f'### {r["version"]}: {r["state"]}',
                  f'- Build: {r.get("build", "?")}',
                  f'- Baseline: {r.get("baseline", "?")}']
        lines += [f'- Problem: {p}' for p in r.get('problems', [])]
        lines += _ids('Smoke files with no passed test', r.get('smoke_empty', []))
        if 'cmp' in r:
            lines += _ids('Head-only failures', r['cmp']['head_only'])
            lines += _ids('Base-only failures', r['cmp']['base_only'], 20)
            lines += _ids('Shared failures', r['cmp']['shared'], 30)
        for side in ('head', 'base'):
            s = r.get(side)
            if s and s['crashed_ids']:
                lines += _ids(f'{side} crashed-worker ids (gap-filled '
                              'serially, once)', s['crashed_ids'])
    lines += ['', 'Crash count = crashed workers (the larger of `crashed while '
              'running` ids and `node down` lines).']
    return '\n'.join(lines) + '\n'


def summary(out: Path, meta: dict, absolute: bool = False,
            require_pass=()) -> tuple[str, dict]:
    out = Path(out)
    marker(meta.get('tier', 'pr-tier'))
    results = [version_result(out / v, absolute, require_pass)
               for v in VERSIONS if (out / v).is_dir()]
    if not results and not meta.get('infra_reason'):
        meta['infra_reason'] = 'no version directory was written'
    status = overall(results, meta.get('infra_reason', ''))
    doc = {'status': status, 'conclusion': CONCLUSION[status], **meta,
           'infra_kinds': [k for r in results for k in r.get('infra_kinds', [])],
           'versions': results}
    (out / 'summary.md').write_text(render(meta, results, status),
                                    encoding='utf-8')
    (out / 'summary.json').write_text(json.dumps(doc, indent=1),
                                      encoding='utf-8')
    return status, doc


# ── CLI ────────────────────────────────────────────────────────────────
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog='ci/occ_gate.py')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('cache-root')
    p.add_argument('--workspace', required=True)
    p.add_argument('--home', default=None,
                   help="default: the runner user's home (password database)")
    p = sub.add_parser('seal')
    p.add_argument('--path', required=True)
    p = sub.add_parser('remove')
    p.add_argument('--path', required=True)
    p = sub.add_parser('env-key')
    p.add_argument('lock')
    p = sub.add_parser('env-prep')
    p.add_argument('--root', required=True)
    p.add_argument('--lock', required=True)
    p.add_argument('--keep', type=int, default=KEEP_LOCK_ENVS)
    p.add_argument('--min-free-gb', type=float, default=MIN_FREE_GB)
    p.add_argument('--also-keep', action='append', default=[])
    p = sub.add_parser('prune-baselines')
    p.add_argument('--root', required=True)
    p.add_argument('--keep', type=int, default=KEEP_BASELINES)
    p.add_argument('--protect', default=None)
    p = sub.add_parser('check-workers')
    p.add_argument('value')
    p = sub.add_parser('job-exit')
    p.add_argument('--out', required=True)
    p = sub.add_parser('builds')
    p.add_argument('--prefix', required=True)
    p = sub.add_parser('crashed-ids')
    p.add_argument('--log', required=True)
    for name in ('failed-files', 'failed-ids'):
        p = sub.add_parser(name)
        p.add_argument('--out', required=True)
        p.add_argument('--side', default='head', choices=('head', 'base'))
    p = sub.add_parser('no-skips')
    p.add_argument('--junit', required=True)
    p = sub.add_parser('summary')
    p.add_argument('--tier', required=True, choices=TIERS)
    p.add_argument('--absolute', action='store_true',
                   help='no base side: every failure counts (checkpoint, release)')
    p.add_argument('--require-pass', default=None,
                   help='a file of "<area> <test file>" lines (the smoke set)')
    p.add_argument('--out', required=True)
    for name in ('head-sha', 'base-sha', 'job-url', 'workers'):
        p.add_argument(f'--{name}', required=True)
    p.add_argument('--attempt', default='1')
    p.add_argument('--runner', default='?')
    p.add_argument('--infra-reason', default='')
    p.add_argument('--merged-sha', default='')
    p.add_argument('--merged-tree', default='')
    a = ap.parse_args(argv)

    if a.cmd == 'cache-root':
        try:
            print(cache_root(a.home or runner_home(), a.workspace))
        except ValueError as exc:
            print(f'::error::INFRA: {exc}. Nothing was created.')
            return INFRA_EXIT
    elif a.cmd == 'seal':
        print(f'sealed {seal(Path(a.path))} entries read-only under {a.path}')
    elif a.cmd == 'remove':
        remove(Path(a.path))
    elif a.cmd == 'env-key':
        print(env_key(Path(a.lock)))
    elif a.cmd == 'env-prep':
        res = env_prep(Path(a.root), Path(a.lock), a.keep, a.min_free_gb,
                       also_keep=a.also_keep)
        for key in ('sha', 'prefix', 'action'):
            print(f'{key}={res[key]}')
        if res['action'] == 'infra':
            print(f'::error::INFRA: {res["reason"]}. Nothing was created.')
            return INFRA_EXIT
    elif a.cmd == 'prune-baselines':
        for name in prune(Path(a.root), a.keep, BASELINE_DIR,
                          a.protect or ()):
            print(f'pruned baseline {name}')
    elif a.cmd == 'check-workers':
        try:
            print(check_workers(a.value))
        except ValueError as exc:
            print(f'::error::{exc}')
            return USAGE_EXIT
    elif a.cmd == 'job-exit':
        code, why = job_exit(Path(a.out))
        print(f'::error::{why}' if code else why)
        return code
    elif a.cmd == 'builds':
        print(builds(Path(a.prefix)))
    elif a.cmd == 'crashed-ids':
        text = Path(a.log).read_text(encoding='utf-8', errors='replace')
        for nid in crashes(text)['crashed_ids']:
            print(nid)
    elif a.cmd in ('failed-files', 'failed-ids'):
        for version in VERSIONS:
            vdir = Path(a.out) / version
            pick = failed_files if a.cmd == 'failed-files' else failed_ids
            for item in pick(vdir, a.side):
                print(item)
    elif a.cmd == 'no-skips':
        path = Path(a.junit)
        results = load_junit(path) if path.exists() else {}
        if not results:
            print(f'::error::{a.junit}: no test ran')
            return 1
        skipped = skipped_ids(results)
        for nid in skipped:
            print(f'::error::skipped where it must run: {nid}: {results[nid][1]}')
        if skipped:
            return 1
        print(f'{len(results)} tests, none skipped')
    elif a.cmd == 'summary':
        meta = {'tier': a.tier, 'head_sha': a.head_sha, 'base_sha': a.base_sha,
                'job_url': a.job_url, 'workers': a.workers,
                'attempt': a.attempt, 'runner': a.runner}
        if a.merged_sha:
            meta['merged_sha'] = a.merged_sha
            meta['merged_tree'] = a.merged_tree
            meta['merge_parents'] = [a.base_sha, a.head_sha]
        if a.infra_reason:
            meta['infra_reason'] = a.infra_reason
        require = []
        if a.require_pass:
            for raw in Path(a.require_pass).read_text(encoding='utf-8').splitlines():
                line = raw.split('#', 1)[0].split()
                if len(line) == 2:
                    require.append(line[1])
        status, _ = summary(Path(a.out), meta, a.absolute, require)
        print(f'status={status}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
