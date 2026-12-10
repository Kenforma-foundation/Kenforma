#!/usr/bin/env python3
"""Judge a release-tier run absolutely: every test, every marker, 8.0.1.2.

    python3 ci/release_judge.py \\
        --junit occ=occ/8.0.1.2/head.xml --junit occ=occ/8.0.1.2/head_gap.xml \\
        --junit pure=occ/pure.xml --junit laptop=laptop/laptop.xml \\
        --expect occ --expect pure --expect laptop \\
        --manifest occ/manifest.txt --repo "$GITHUB_REPOSITORY" \\
        --allowlist ci/release_skip_allowlist.txt \\
        --pinned ci/release_pinned_outputs.txt \\
        --summary summary.md --json verdict.json

Andrew's ruling (via Lead 2, 2026-09-29 05:33 CT): the release tier runs
the FULL suite, not only ci/release_pinned_outputs.txt, and it is judged
absolutely, never head against base. The run is red when any of these
holds:

* a test failed or errored (an XPASS(strict) is a pytest failure; a
  collection error is an error entry), in any shard;
* a test was skipped everywhere it was collected and its nodeid matches
  no entry of the skip allowlist;
* an allowlist entry is stale: it matched no skipped test in this run,
  either because the test now runs (``no longer skips``) or because no
  test by that name exists any more (``not found``). Stale entries fail
  rather than warn: an exemption nobody needs is an unreviewed hole that
  a later, unrelated skip could fall into, and failing makes the PR that
  fixed the skip also shrink the list, so the list only holds live,
  reviewed entries;
* an allowlist entry is malformed. A permanent entry (``by-design``,
  ``occ-8.0.1-gap``) is ``<nodeid or pattern> | <category> | <reason> |
  <owner>`` (``*`` and ``?`` are wildcards; ``[`` is literal, for
  parametrised ids), with a non-empty reason and an owner ``@handle``,
  ``seat:<name>``, ``#<issue>`` or an https link. An ``occ-8.0.1-gap``
  reason cites the missing pythonocc symbol (``OCC.Core.<module>.<name>``;
  Lead 2026-09-29 06:13 CT: only a proven wrapper gap is permanent). A
  missing dependency is never a category: install it in the release env;
* a waiver entry (``lead-waiver``, ``red-waiver``) has no issue: it is
  ``<pattern> | <category> | <reason> | <@handle or seat:X> | #<issue>``;
* a waiver's issue is closed, or its state cannot be read (no token, an
  HTTP or network error, an unexpected answer): ``cannot verify`` is red,
  never a silent pass. The judge job reads issue state with GITHUB_TOKEN
  (``permissions: issues: read``);
* an expected shard (``--expect``) sent no JUnit (it hung, was cancelled
  or never started), or a JUnit file holds no test case;
* with ``--manifest`` (``pytest --collect-only -q`` of the whole suite):
  a collected nodeid has no outcome in any shard (never run), or the
  manifest is missing or empty (coverage cannot be checked);
* a file listed in ``--pinned`` has no test case (it still gets its own
  report line either way).

Shards overlap on purpose. The gate runners set KF_RUNNER_KIND=cloud-gpu,
so tests marked ``timing``, ``gpu`` or in the ``real_display_focus``
group skip there by design and run on the laptop; ``-m occ`` runs every
occ test, including ones only the laptop can finish. Outcomes merge per
nodeid across shards: a failure or error anywhere is a failure; a test
that passed (or xfailed) on some shard is not a skip; a skip counts only
when every shard that collected the test skipped it. Within one shard a
later file overrides an earlier one for the same nodeid (the occ side's
serial gap-fill of crashed-worker ids, ci/occ-gate/run.sh gap); each
override is listed in the summary.

JUnit nodeids: pytest writes ``classname`` and ``name`` (xunit1 adds
``file``). With a manifest, each collected nodeid is mangled the way
pytest's junitxml does and looked up, which is exact. Without one, the
``file`` attribute locates the module. A collection-level entry (module
skipped or broken at import) is keyed by its file and covers every
manifest nodeid in that file.

Exit 0 pass, 1 fail, 2 usage or an unreadable input. Stdlib only.
Owned by the QA seat. Pins: tests/test_release_judge.py.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

#: Allowlist categories. Environment-missing skips are not one of them.
PERMANENT = ('by-design', 'occ-8.0.1-gap')
#: Waivers: allowed only while their GitHub issue is open.
WAIVERS = ('lead-waiver', 'red-waiver')
CATEGORIES = PERMANENT + WAIVERS
OWNER_RE = re.compile(r'^(@[\w.-]+|seat:[\w.-]+|#\d+|https://\S+)$')
SEAT_RE = re.compile(r'^(@[\w.-]+|seat:[\w.-]+)$')
ISSUE_RE = re.compile(r'^#(\d+)$')
SYMBOL_RE = re.compile(r'\bOCC\.Core\.\w+\.\w+')
RANK = {'failed': 4, 'error': 4, 'passed': 3, 'xfailed': 3, 'skipped': 1}


class Usage(Exception):
    pass


def mangle(nodeid: str) -> tuple:
    """pytest's junitxml mangle_test_address: (classname, name)."""
    names = nodeid.split('::')
    names[0] = re.sub(r'\.py$', '', names[0].replace('/', '.'))
    return '.'.join(names[:-1]), names[-1]


def read_manifest(path: Path) -> list:
    out = []
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        line = line.strip()
        if '::' in line and not line.startswith(('=', '<')) and ' ' not in line.split('::', 1)[0]:
            out.append(line)
    return out


def matches(nodeid: str, pattern: str) -> bool:
    """fnmatch with ``*`` and ``?`` only: ``[`` is literal, so a
    parametrised id such as ``test_x[front]`` matches itself."""
    return nodeid == pattern or fnmatch.fnmatchcase(nodeid, pattern.replace('[', '[[]'))


def parse_allowlist(path: Path) -> tuple:
    entries, problems = [], []
    for no, raw in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        parts = [p.strip() for p in line.split('|')]
        waiver = len(parts) > 1 and parts[1] in WAIVERS
        if waiver and len(parts) == 4:
            problems.append(f'line {no}: waiver without an issue: want "pattern | category | reason | owner | #issue"')
            parts.append('')
        if len(parts) != (5 if waiver else 4):
            want = '5 fields "pattern | category | reason | owner | #issue"' if waiver else \
                '4 fields "pattern | category | reason | owner"'
            problems.append(f'line {no}: want {want}, got {len(parts)}')
            continue
        pattern, category, reason, owner = parts[:4]
        issue = None
        if waiver:
            hit = ISSUE_RE.match(parts[4])
            if hit:
                issue = int(hit.group(1))
            elif parts[4]:
                problems.append(f'line {no}: waiver issue {parts[4]!r} is not #<number>')
            if not SEAT_RE.match(owner):
                problems.append(f'line {no}: waiver owner {owner!r} is not @handle or seat:<name>')
        if category == 'occ-8.0.1-gap' and not SYMBOL_RE.search(reason):
            problems.append(f'line {no}: occ-8.0.1-gap reason cites no missing OCC.Core.<module>.<name> symbol')
        if not pattern.startswith('tests/'):
            problems.append(f'line {no}: pattern {pattern!r} does not start with tests/')
        if category not in CATEGORIES:
            problems.append(f'line {no}: category {category!r} is not one of {", ".join(CATEGORIES)}'
                            ' (a missing dependency is installed in the release env, never allowlisted)')
        if not reason:
            problems.append(f'line {no}: empty reason')
        if not OWNER_RE.match(owner):
            problems.append(f'line {no}: owner {owner!r} is not @handle, seat:<name>, #<issue> or an https link')
        entries.append({'line': no, 'pattern': pattern, 'category': category,
                        'reason': reason, 'owner': owner, 'issue': issue})
    seen = {}
    for e in entries:
        if e['pattern'] in seen:
            problems.append(f"line {e['line']}: duplicate of line {seen[e['pattern']]}")
        seen.setdefault(e['pattern'], e['line'])
    return entries, problems


def github_issue_state(repo: str, token: str, timeout: float = 20.0):
    """``n -> 'open' | 'closed'`` from the GitHub REST API. Raises on
    anything else, so the caller reports ``cannot verify``."""
    import urllib.request

    def state(number: int) -> str:
        if not repo or not token:
            raise RuntimeError('no GITHUB_TOKEN or repository: cannot query issue state')
        req = urllib.request.Request(
            f'https://api.github.com/repos/{repo}/issues/{number}',
            headers={'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
                     'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'kenforma-release-judge'})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                raise RuntimeError(f'HTTP {resp.status}')
            got = json.loads(resp.read().decode('utf-8')).get('state')
        if got not in ('open', 'closed'):
            raise RuntimeError(f'unexpected issue state {got!r}')
        return got
    return state


def check_waivers(entries: list, issue_state) -> tuple:
    """(rows, reasons) for every waiver entry, used in this run or not."""
    rows, reasons, states = [], [], {}
    for e in entries:
        if e['category'] not in WAIVERS or e.get('issue') is None:
            continue
        n = e['issue']
        if n not in states:
            if issue_state is None:
                states[n] = ('cannot verify', 'no issue lookup configured')
            else:
                try:
                    states[n] = (issue_state(n), '')
                except Exception as exc:                  # noqa: BLE001 - any failure is red
                    states[n] = ('cannot verify', f'{type(exc).__name__}: {exc}')
        st, err = states[n]
        rows.append({'line': e['line'], 'pattern': e['pattern'], 'category': e['category'],
                     'owner': e['owner'], 'issue': n, 'state': st})
        if st == 'cannot verify':
            reasons.append(f"cannot verify waiver issue #{n} (line {e['line']}): {err}")
        elif st != 'open':
            reasons.append(f"waiver issue #{n} is {st} (line {e['line']} {e['pattern']!r}): "
                           'fix the skip or drop the entry')
    return rows, reasons


def read_pinned(path: Path) -> list:
    lines = [ln.split('#', 1)[0].strip() for ln in path.read_text(encoding='utf-8').splitlines()]
    return [ln for ln in lines if ln]


def _outcome(case: ET.Element) -> tuple:
    for tag, outcome in (('failure', 'failed'), ('error', 'error')):
        el = case.find(tag)
        if el is not None:
            text = (el.text or '').strip().splitlines()
            return outcome, el.get('message') or (text[0] if text else '')
    el = case.find('skipped')
    if el is not None:
        if (el.get('type') or '') == 'pytest.xfail':
            return 'xfailed', el.get('message') or ''
        return 'skipped', el.get('message') or (el.text or '').strip()
    return 'passed', ''


def nodeid_of(case: ET.Element, lookup: dict) -> str:
    cls, name = case.get('classname') or '', case.get('name') or ''
    hit = lookup.get((cls, name))
    if hit:
        return hit
    f = (case.get('file') or '').replace('\\', '/')
    if not cls and name.startswith('tests'):
        # collection-level entry: classname '' and name = dotted module
        return (f if f.endswith('.py') else name.replace('.', '/') + '.py')
    if f.endswith('.py'):
        mod = f[:-3].replace('/', '.')
        if cls == mod:
            return f'{f}::{name}'
        if cls.startswith(mod + '.'):
            return '::'.join([f] + cls[len(mod) + 1:].split('.') + [name])
    parts = cls.split('.')
    # No manifest and no file attribute: the module ends at the first test_* part.
    for i, part in enumerate(parts):
        if part.startswith('test_'):
            return '::'.join(['/'.join(parts[:i + 1]) + '.py'] + parts[i + 1:] + [name])
    return f'{cls}::{name}'


def read_junit(path: Path, lookup: dict) -> list:
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise Usage(f'{path}: unreadable JUnit ({exc})')
    return [(nodeid_of(c, lookup),) + _outcome(c) for c in root.iter('testcase')]


def judge(junits: list, expect: list, allowlist: Path, pinned: Path = None,
          manifest: Path = None, issue_state=None) -> dict:
    reasons, notes = [], []
    entries, problems = parse_allowlist(allowlist)
    reasons += [f'allowlist: {p}' for p in problems]
    waivers, waiver_reasons = check_waivers(entries, issue_state)
    reasons += waiver_reasons
    collected = []
    if manifest is not None:
        if Path(manifest).is_file():
            collected = read_manifest(Path(manifest))
        if not collected:
            reasons.append(f'manifest {manifest} is missing or empty: coverage (every collected test ran) cannot be checked')
    lookup = {mangle(n): n for n in collected}

    per_shard: dict = {}
    overrides = []
    shards_seen = set()
    for shard, path in junits:
        p = Path(path)
        if not p.is_file():
            notes.append(f'{shard}: {path} is missing')
            continue
        cases = read_junit(p, lookup)
        if not cases:
            reasons.append(f'{shard}: {path} holds no test case')
            continue
        shards_seen.add(shard)
        table = per_shard.setdefault(shard, {})
        for nid, outcome, msg in cases:
            if nid in table and table[nid][0] != outcome:
                overrides.append(f'{shard}: {nid} {table[nid][0]} -> {outcome} ({p.name})')
            table[nid] = (outcome, msg)
    for shard in expect:
        if shard not in shards_seen:
            reasons.append(f'shard {shard} sent no JUnit (hung, cancelled or never started)')

    merged: dict = {}
    where: dict = {}
    for shard, table in per_shard.items():
        for nid, (outcome, msg) in table.items():
            where.setdefault(nid, []).append(f'{shard}:{outcome}')
            old = merged.get(nid)
            if old is None or RANK[outcome] > RANK[old[0]]:
                merged[nid] = (outcome, msg)

    counts = {k: 0 for k in RANK}
    for outcome, _ in merged.values():
        counts[outcome] += 1
    failed = sorted(n for n, (o, _) in merged.items() if o in ('failed', 'error'))
    for nid in failed:
        reasons.append(f'{merged[nid][0]}: {nid} ({merged[nid][1][:160]}) [{", ".join(where[nid])}]')

    skipped = sorted(n for n, (o, _) in merged.items() if o == 'skipped')
    used = {e['line']: [] for e in entries}
    allowed, unlisted = [], []
    for nid in skipped:
        hit = [e for e in entries if matches(nid, e['pattern'])]
        if hit:
            for e in hit:
                used[e['line']].append(nid)
            allowed.append((nid, hit[0]))
        else:
            unlisted.append(nid)
            reasons.append(f'unlisted skip: {nid} ({merged[nid][1][:160]}) [{", ".join(where[nid])}]')

    stale = []
    for e in entries:
        if used[e['line']]:
            continue
        ran = [n for n in merged if matches(n, e['pattern'])]
        why = 'no longer skips (ran: %s)' % ', '.join(sorted(ran)[:3]) if ran else 'not found in this run'
        stale.append((e, why))
        reasons.append(f"stale allowlist entry line {e['line']} {e['pattern']!r}: {why}")

    never_run = []
    if collected:
        files_reported = {n for n in merged if '::' not in n}
        for nid in collected:
            if nid not in merged and nid.split('::', 1)[0] not in files_reported:
                never_run.append(nid)
        for nid in never_run[:50]:
            reasons.append(f'never run: {nid} (collected, but no shard reported it)')
        if len(never_run) > 50:
            reasons.append(f'never run: {len(never_run) - 50} more')
        extra = [n for n in merged if '::' in n and n not in set(collected)]
        if extra:
            notes.append(f'{len(extra)} reported nodeids were not in the manifest (collected only on another runner), e.g. {extra[0]}')

    pinned_report = []
    if pinned:
        for rel in read_pinned(pinned):
            mine = {n: o for n, (o, _) in merged.items() if n == rel or n.startswith(rel + '::')}
            row = {'file': rel, 'tests': len(mine)}
            for k in ('passed', 'xfailed', 'failed', 'error'):
                row[k] = sum(1 for o in mine.values() if o == k)
            row['skipped_allowlisted'] = sum(1 for n, e in allowed if n in mine)
            row['skipped_unlisted'] = sum(1 for n in unlisted if n in mine)
            row['status'] = ('pass' if row['tests'] and not (row['failed'] or row['error']
                                                                or row['skipped_unlisted']) else 'fail')
            if not row['tests']:
                reasons.append(f'pinned output file {rel} has no test case in this run')
            pinned_report.append(row)

    return {
        'status': 'fail' if reasons else 'pass',
        'reasons': reasons,
        'notes': notes,
        'counts': counts,
        'tests': len(merged),
        'shards': {s: len(t) for s, t in sorted(per_shard.items())},
        'overrides': overrides,
        'allowlisted': [{'nodeid': n, 'line': e['line'], 'category': e['category'], 'issue': e.get('issue')}
                        for n, e in allowed],
        'waivers': waivers,
        'unlisted_skips': unlisted,
        'stale': [{'line': e['line'], 'pattern': e['pattern'], 'why': w} for e, w in stale],
        'never_run': len(never_run),
        'pinned': pinned_report,
        'pinned_status': ('pass' if pinned_report and all(r['status'] == 'pass' for r in pinned_report)
                          else ('fail' if pinned_report else 'n/a')),
    }


def render(v: dict) -> str:
    c = v['counts']
    out = ['<!-- release -->', f"## Release tier: {v['status'].upper()}", '',
           f"{v['tests']} tests: {c['passed']} passed, {c['xfailed']} xfailed, {c['failed']} failed, "
           f"{c['error']} errors, {c['skipped']} skipped ({len(v['allowlisted'])} allowlisted, "
           f"{len(v['unlisted_skips'])} unlisted). Stale allowlist entries: {len(v['stale'])}. "
           f"Never run: {v['never_run']}.", '',
           '| shard | test cases |', '|---|---|']
    out += [f'| {s} | {n} |' for s, n in v['shards'].items()]
    if v['pinned']:
        out += ['', f"### Pinned outputs (ci/release_pinned_outputs.txt): {v['pinned_status'].upper()}", '',
                '| file | tests | passed | failed | errors | skipped (allowlisted) | skipped (unlisted) | status |',
                '|---|---|---|---|---|---|---|---|']
        out += [f"| `{r['file']}` | {r['tests']} | {r['passed']} | {r['failed']} | {r['error']} | "
                f"{r['skipped_allowlisted']} | {r['skipped_unlisted']} | {r['status']} |" for r in v['pinned']]
    if v.get('waivers'):
        out += ['', '### Waivers (allowed only while the issue is open)', '',
                '| line | category | issue | state | owner | pattern |', '|---|---|---|---|---|---|']
        out += [f"| {w['line']} | {w['category']} | #{w['issue']} | {w['state']} | {w['owner']} | `{w['pattern']}` |"
                for w in v['waivers']]
    if v['reasons']:
        out += ['', '### Why it is red', ''] + [f'- {r}' for r in v['reasons'][:200]]
    if v['overrides']:
        out += ['', '### Gap-fill overrides (same shard, later file)', ''] + [f'- {o}' for o in v['overrides']]
    if v['notes']:
        out += ['', '### Notes', ''] + [f'- {n}' for n in v['notes']]
    return '\n'.join(out) + '\n'


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--junit', action='append', default=[], metavar='SHARD=PATH', required=True)
    ap.add_argument('--expect', action='append', default=[], metavar='SHARD')
    ap.add_argument('--allowlist', required=True, type=Path)
    ap.add_argument('--pinned', type=Path)
    ap.add_argument('--manifest', type=Path)
    ap.add_argument('--summary', type=Path)
    ap.add_argument('--json', type=Path)
    ap.add_argument('--repo', default=os.environ.get('GITHUB_REPOSITORY', ''),
                    help='owner/name for waiver issue state (default $GITHUB_REPOSITORY); token: $GITHUB_TOKEN')
    a = ap.parse_args(argv)
    try:
        junits = []
        for item in a.junit:
            if '=' not in item:
                raise Usage(f'--junit wants SHARD=PATH, got {item!r}')
            shard, path = item.split('=', 1)
            junits.append((shard, path))
        for p in [a.allowlist] + ([a.pinned] if a.pinned else []):
            if not p.is_file():
                raise Usage(f'{p} does not exist')
        v = judge(junits, a.expect, a.allowlist, a.pinned, a.manifest,
                  issue_state=github_issue_state(a.repo, os.environ.get('GITHUB_TOKEN', '')))
    except Usage as exc:
        print(f'::error::release_judge: {exc}')
        return 2
    text = render(v)
    if a.summary:
        a.summary.write_text(text, encoding='utf-8')
    if a.json:
        a.json.write_text(json.dumps(v, indent=1), encoding='utf-8')
    print(text)
    print(f"status={v['status']}")
    print(f"pinned_status={v['pinned_status']}")
    return 0 if v['status'] == 'pass' else 1


if __name__ == '__main__':
    sys.exit(main())
