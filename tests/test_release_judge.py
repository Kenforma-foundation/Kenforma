"""
tests/test_release_judge.py
===========================
``ci/release_judge.py``, pinned: the release tier's absolute verdict over
every shard's JUnit (Andrew's ruling via Lead 2, 2026-09-29 05:33 CT:
the release tier is the FULL suite, every marker, on 8.0.1.2).

* A failure, an error (a collection error included) or an XPASS(strict)
  anywhere is red. An xfail is not a skip.
* A skip is red unless an allowlist entry matches its nodeid; a matching
  entry makes it green. A stale entry (the test now runs, or is gone) is
  red. Malformed entries, and a category for a missing dependency, are
  red.
* Shards merge per nodeid: a skip on the gate runner that ran on the
  laptop is not a skip. Within one shard, the gap-fill file overrides.
* A shard that sent no JUnit, an empty JUnit, and a collected test no
  shard reported are red.
* ci/release_pinned_outputs.txt is reported as its own subset.
* Lead's rulings (2026-09-29 06:13 CT): an ``occ-8.0.1-gap`` entry cites
  the missing ``OCC.Core.<module>.<name>``; a waiver (``lead-waiver``,
  ``red-waiver``) carries an owner and an issue, and is red when the
  issue is closed, when it has no issue, and when the issue state cannot
  be read (API error, no token): never a silent pass. The API is mocked.
* The shipped allowlist parses clean, names files that exist, carries
  only the seeded categories, keeps waivers in their own section, and
  allowlists no missing dependency.

Each scenario runs against the real module and against source mutants
of it; every mutant must fail at least one scenario. Owned by the QA seat.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import types
from pathlib import Path
from xml.sax.saxutils import quoteattr

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
JUDGE = REPO_ROOT / 'ci' / 'release_judge.py'
ALLOWLIST = REPO_ROOT / 'ci' / 'release_skip_allowlist.txt'
PINNED = REPO_ROOT / 'ci' / 'release_pinned_outputs.txt'


def _load(source: str | None = None) -> types.ModuleType:
    if source is None:
        spec = importlib.util.spec_from_file_location('release_judge_pin', JUDGE)
        mod = importlib.util.module_from_spec(spec)
        sys.modules['release_judge_pin'] = mod
        spec.loader.exec_module(mod)
        return mod
    mod = types.ModuleType('release_judge_mutant')
    sys.modules['release_judge_mutant'] = mod
    exec(compile(source, str(JUDGE), 'exec'), mod.__dict__)
    return mod


rj = _load()


# ── synthetic inputs ──────────────────────────────────────────────────

def _case(nodeid: str, outcome: str = 'passed', msg: str = 'why') -> str:
    cls, name = rj.mangle(nodeid)
    body = {
        'passed': '',
        'failed': f'<failure message={quoteattr(msg)}>trace</failure>',
        'error': f'<error message={quoteattr(msg)}>trace</error>',
        'skipped': f'<skipped type="pytest.skip" message={quoteattr(msg)}>{msg}</skipped>',
        'xfailed': f'<skipped type="pytest.xfail" message={quoteattr(msg)}/>',
    }[outcome]
    return f'<testcase classname={quoteattr(cls)} name={quoteattr(name)} time="0.1">{body}</testcase>'


def junit(tmp: Path, name: str, cases: list) -> str:
    path = tmp / name
    body = ''.join(_case(*c) if isinstance(c, tuple) else _case(c) for c in cases)
    path.write_text(f'<?xml version="1.0" encoding="utf-8"?><testsuites><testsuite name="pytest" '
                    f'tests="{len(cases)}">{body}</testsuite></testsuites>', encoding='utf-8')
    return str(path)


def allow(tmp: Path, *lines: str) -> Path:
    path = tmp / 'allow.txt'
    path.write_text('# test allowlist\n' + '\n'.join(lines) + '\n', encoding='utf-8')
    return path


def pinned(tmp: Path, *files: str) -> Path:
    path = tmp / 'pinned.txt'
    path.write_text('# pinned\n' + '\n'.join(files) + '\n', encoding='utf-8')
    return path


def manifest(tmp: Path, *nodeids: str) -> Path:
    path = tmp / 'manifest.txt'
    path.write_text('\n'.join(nodeids) + f'\n\n{len(nodeids)} tests collected in 0.5s\n', encoding='utf-8')
    return path


A = 'tests/test_a.py::test_one'
B = 'tests/test_a.py::TestK::test_two[x-1]'
C = 'tests/test_b.py::test_three'
ENTRY_B = f'{B} | by-design | the far side is covered elsewhere | seat:QA'
ENTRY_W = f'{B} | red-waiver | CAF colour reader finds no face labels | seat:OCC | #4242'
ENTRY_L = f'{B} | lead-waiver | invalid on base, Lead waived | seat:OCC | #4243'


def _state(value):
    def fetch(number):
        if isinstance(value, Exception):
            raise value
        return value
    return fetch


# ── scenarios: each takes the module under test and asserts ────────────

def s_clean_run_passes(m, tmp):
    v = m.judge([('occ', junit(tmp, 'o.xml', [A, B, C]))], ['occ'], allow(tmp))
    assert v['status'] == 'pass', v['reasons']
    assert v['tests'] == 3 and v['counts']['passed'] == 3


def s_unlisted_skip_fails(m, tmp):
    v = m.judge([('occ', junit(tmp, 'o.xml', [A, (B, 'skipped', 'no PyQt6')]))], ['occ'], allow(tmp))
    assert v['status'] == 'fail'
    assert v['unlisted_skips'] == [B]
    assert any(r.startswith('unlisted skip: ' + B) for r in v['reasons']), v['reasons']


def s_listed_skip_passes(m, tmp):
    v = m.judge([('occ', junit(tmp, 'o.xml', [A, (B, 'skipped')]))], ['occ'], allow(tmp, ENTRY_B))
    assert v['status'] == 'pass', v['reasons']
    assert [a['nodeid'] for a in v['allowlisted']] == [B]


def s_glob_entry_passes(m, tmp):
    entry = ('tests/test_a.py::TestK::test_two[* | occ-8.0.1-gap | '
             'OCC.Core.XCAFDoc.XCAFDoc_GeomTolerance not wrapped | #2839')
    v = m.judge([('occ', junit(tmp, 'o.xml', [A, (B, 'skipped')]))], ['occ'], allow(tmp, entry))
    assert v['status'] == 'pass', v['reasons']


def s_stale_entry_that_now_runs_fails(m, tmp):
    v = m.judge([('occ', junit(tmp, 'o.xml', [A, B]))], ['occ'], allow(tmp, ENTRY_B))
    assert v['status'] == 'fail'
    assert v['stale'] and 'no longer skips' in v['stale'][0]['why'], v['stale']


def s_stale_entry_that_is_gone_fails(m, tmp):
    gone = 'tests/test_gone.py::test_x | by-design | removed | seat:QA'
    v = m.judge([('occ', junit(tmp, 'o.xml', [A]))], ['occ'], allow(tmp, gone))
    assert v['status'] == 'fail'
    assert v['stale'] and 'not found' in v['stale'][0]['why'], v['stale']


def s_failure_error_and_strict_xpass_fail(m, tmp):
    for outcome, msg in (('failed', 'assert 1 == 2'), ('error', 'collection failure'),
                         ('failed', '[XPASS(strict)] should fail')):
        v = m.judge([('occ', junit(tmp, 'o.xml', [A, (B, outcome, msg)]))], ['occ'], allow(tmp))
        assert v['status'] == 'fail', (outcome, msg)
        assert any(B in r and msg[:10] in r for r in v['reasons']), v['reasons']


def s_collection_error_entry_fails(m, tmp):
    path = tmp / 'coll.xml'
    path.write_text('<testsuites><testsuite><testcase classname="" name="tests.test_broken">'
                    '<error message="collection failure">ImportError</error></testcase>'
                    '</testsuite></testsuites>', encoding='utf-8')
    v = m.judge([('occ', str(path))], ['occ'], allow(tmp))
    assert v['status'] == 'fail' and v['counts']['error'] == 1, v


def s_xfail_is_not_a_skip(m, tmp):
    v = m.judge([('occ', junit(tmp, 'o.xml', [A, (B, 'xfailed')]))], ['occ'], allow(tmp))
    assert v['status'] == 'pass', v['reasons']
    assert v['counts']['xfailed'] == 1 and v['counts']['skipped'] == 0


def s_skip_on_gate_that_ran_on_laptop_is_not_a_skip(m, tmp):
    v = m.judge([('occ', junit(tmp, 'o.xml', [A, (B, 'skipped', 'KF_RUNNER_KIND=cloud-gpu: timing')])),
                 ('laptop', junit(tmp, 'l.xml', [B]))], ['occ', 'laptop'], allow(tmp))
    assert v['status'] == 'pass', v['reasons']
    assert v['counts']['skipped'] == 0


def s_skip_everywhere_is_a_skip(m, tmp):
    v = m.judge([('occ', junit(tmp, 'o.xml', [A, (B, 'skipped')])),
                 ('laptop', junit(tmp, 'l.xml', [(B, 'skipped')]))], ['occ', 'laptop'], allow(tmp))
    assert v['status'] == 'fail' and v['unlisted_skips'] == [B]


def s_failure_on_one_shard_beats_a_pass_on_another(m, tmp):
    v = m.judge([('occ', junit(tmp, 'o.xml', [A, B])),
                 ('laptop', junit(tmp, 'l.xml', [(B, 'failed', 'boom')]))], ['occ', 'laptop'], allow(tmp))
    assert v['status'] == 'fail' and v['counts']['failed'] == 1


def s_gap_fill_overrides_within_a_shard(m, tmp):
    v = m.judge([('occ', junit(tmp, 'head.xml', [A, (B, 'failed', "worker 'gw1' crashed")])),
                 ('occ', junit(tmp, 'head_gap.xml', [B]))], ['occ'], allow(tmp))
    assert v['status'] == 'pass', v['reasons']
    assert v['overrides'] and B in v['overrides'][0]


def s_missing_or_empty_shard_fails(m, tmp):
    v = m.judge([('occ', junit(tmp, 'o.xml', [A]))], ['occ', 'laptop'], allow(tmp))
    assert v['status'] == 'fail'
    assert any('shard laptop sent no JUnit' in r for r in v['reasons']), v['reasons']
    v = m.judge([('occ', junit(tmp, 'o.xml', [A])), ('laptop', junit(tmp, 'l.xml', []))],
                ['occ', 'laptop'], allow(tmp))
    assert v['status'] == 'fail'
    assert any('holds no test case' in r for r in v['reasons']), v['reasons']


def s_manifest_catches_a_test_no_shard_ran(m, tmp):
    v = m.judge([('occ', junit(tmp, 'o.xml', [A, B]))], ['occ'], allow(tmp),
                manifest=manifest(tmp, A, B, C))
    assert v['status'] == 'fail' and v['never_run'] == 1
    assert any(r.startswith('never run: ' + C) for r in v['reasons']), v['reasons']
    v = m.judge([('occ', junit(tmp, 'o.xml', [A, B, C]))], ['occ'], allow(tmp),
                manifest=manifest(tmp, A, B, C))
    assert v['status'] == 'pass', v['reasons']


def s_bad_allowlist_entries_fail(m, tmp):
    for line, needle in (
            (f'{B} | env-missing | PyQt6 not installed | seat:QA', 'category'),
            (f'{B} | by-design |  | seat:QA', 'empty reason'),
            (f'{B} | by-design | reason | nobody', 'owner'),
            (f'{B} | by-design | reason', 'want 4 fields'),
            (f'{B} | occ-8.0.1-gap | XCAF wrapper missing | seat:OCC', 'cites no missing'),
            (f'{B} | red-waiver | reader gap | seat:OCC', 'waiver without an issue'),
            (f'{B} | lead-waiver | reader gap | seat:OCC | 4242', 'is not #<number>'),
            (f'{B} | red-waiver | reader gap | #4242 | #4242', 'waiver owner')):
        v = m.judge([('occ', junit(tmp, 'o.xml', [A, (B, 'skipped')]))], ['occ'], allow(tmp, line),
                    issue_state=_state('open'))
        assert v['status'] == 'fail', line
        assert any(needle in r for r in v['reasons']), (line, v['reasons'])


def s_pinned_subset_is_reported(m, tmp):
    p = pinned(tmp, 'tests/test_a.py', 'tests/test_b.py')
    v = m.judge([('occ', junit(tmp, 'o.xml', [A, (B, 'skipped'), C]))], ['occ'],
                allow(tmp, ENTRY_B), pinned=p)
    assert v['status'] == 'pass' and v['pinned_status'] == 'pass', v['reasons']
    rows = {r['file']: r for r in v['pinned']}
    assert rows['tests/test_a.py']['tests'] == 2 and rows['tests/test_a.py']['skipped_allowlisted'] == 1
    assert rows['tests/test_b.py']['passed'] == 1
    v = m.judge([('occ', junit(tmp, 'o.xml', [A, B, (C, 'skipped')]))], ['occ'], allow(tmp), pinned=p)
    assert v['pinned_status'] == 'fail' and v['status'] == 'fail'
    assert {r['file']: r['status'] for r in v['pinned']}['tests/test_b.py'] == 'fail'
    v = m.judge([('occ', junit(tmp, 'o.xml', [C]))], ['occ'], allow(tmp), pinned=p)
    assert any('pinned output file tests/test_a.py has no test case' in r for r in v['reasons'])


def s_waiver_with_an_open_issue_passes(m, tmp):
    for entry in (ENTRY_W, ENTRY_L):
        v = m.judge([('occ', junit(tmp, 'o.xml', [A, (B, 'skipped')]))], ['occ'], allow(tmp, entry),
                    issue_state=_state('open'))
        assert v['status'] == 'pass', v['reasons']
        assert [(w['issue'], w['state']) for w in v['waivers']] == [(int(entry[-4:]), 'open')]


def s_waiver_with_a_closed_issue_fails(m, tmp):
    for entry in (ENTRY_W, ENTRY_L):
        v = m.judge([('occ', junit(tmp, 'o.xml', [A, (B, 'skipped')]))], ['occ'], allow(tmp, entry),
                    issue_state=_state('closed'))
        assert v['status'] == 'fail'
        assert any(f'waiver issue #{entry[-4:]} is closed' in r for r in v['reasons']), v['reasons']


def s_waiver_whose_issue_cannot_be_read_fails(m, tmp):
    for fetch in (_state(RuntimeError('HTTP 502')), _state(OSError('network down')), None):
        v = m.judge([('occ', junit(tmp, 'o.xml', [A, (B, 'skipped')]))], ['occ'], allow(tmp, ENTRY_W),
                    issue_state=fetch)
        assert v['status'] == 'fail', fetch
        assert any(r.startswith('cannot verify waiver issue #4242') for r in v['reasons']), v['reasons']


def s_issue_state_reader_trusts_only_open_or_closed(m, tmp):
    import io
    import urllib.request

    class Resp(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    real = urllib.request.urlopen
    seen = []
    try:
        for body, want in ((b'{"state": "open"}', 'open'), (b'{"state": "closed"}', 'closed'),
                           (b'{"message": "Not Found"}', None)):
            urllib.request.urlopen = lambda req, timeout=None, b=body: (seen.append(req), Resp(b))[1]
            fetch = m.github_issue_state('o/r', 'tok')
            if want:
                assert fetch(7) == want
            else:
                with pytest.raises(RuntimeError):
                    fetch(7)
        assert seen[0].full_url == 'https://api.github.com/repos/o/r/issues/7'
        assert seen[0].get_header('Authorization') == 'Bearer tok'
        with pytest.raises(RuntimeError, match='GITHUB_TOKEN'):
            m.github_issue_state('o/r', '')(7)
    finally:
        urllib.request.urlopen = real


SCENARIOS = [v for k, v in sorted(globals().items()) if k.startswith('s_')]


@pytest.mark.parametrize('scenario', SCENARIOS, ids=[s.__name__[2:] for s in SCENARIOS])
def test_scenario(scenario, tmp_path):
    scenario(rj, tmp_path)


def test_mangle_matches_pytest_junitxml():
    assert rj.mangle('tests/test_a.py::TestK::test_two[x-1]') == ('tests.test_a.TestK', 'test_two[x-1]')
    assert rj.mangle('tests/sub/test_c.py::test_d') == ('tests.sub.test_c', 'test_d')
    assert rj.mangle('tests/test_a.py') == ('', 'tests.test_a')


def test_without_a_manifest_the_file_attribute_locates_the_module(tmp_path):
    import xml.etree.ElementTree as ET
    case = ET.fromstring('<testcase classname="tests.test_a.TestK" name="test_two" file="tests/test_a.py"/>')
    assert rj.nodeid_of(case, {}) == 'tests/test_a.py::TestK::test_two'
    case = ET.fromstring('<testcase classname="tests.test_a.TestK" name="test_two"/>')
    assert rj.nodeid_of(case, {}) == 'tests/test_a.py::TestK::test_two'


def test_the_cli_exit_codes_and_summary(tmp_path):
    ok = junit(tmp_path, 'o.xml', [A, (B, 'skipped')])
    args = [sys.executable, str(JUDGE), '--junit', f'occ={ok}', '--expect', 'occ',
            '--allowlist', str(allow(tmp_path, ENTRY_B)), '--pinned', str(pinned(tmp_path, 'tests/test_a.py')),
            '--summary', str(tmp_path / 's.md'), '--json', str(tmp_path / 'v.json')]
    done = subprocess.run(args, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    assert 'status=pass' in done.stdout and 'pinned_status=pass' in done.stdout
    text = (tmp_path / 's.md').read_text(encoding='utf-8')
    assert text.startswith('<!-- release -->') and 'Pinned outputs' in text
    bad = junit(tmp_path, 'b.xml', [A, (C, 'skipped')])
    done = subprocess.run(args[:3] + [f'occ={bad}'] + args[4:], capture_output=True, text=True)
    assert done.returncode == 1 and 'status=fail' in done.stdout
    done = subprocess.run(args[:3] + ['no-equals-sign'] + args[4:], capture_output=True, text=True)
    assert done.returncode == 2


def test_the_cli_is_red_when_it_cannot_read_a_waiver_issue(tmp_path):
    import os
    env = {k: v for k, v in os.environ.items() if k not in ('GITHUB_TOKEN', 'GITHUB_REPOSITORY')}
    args = [sys.executable, str(JUDGE), '--junit', f"occ={junit(tmp_path, 'o.xml', [A, (B, 'skipped')])}",
            '--expect', 'occ', '--allowlist', str(allow(tmp_path, ENTRY_W))]
    done = subprocess.run(args, capture_output=True, text=True, env=env)
    assert done.returncode == 1, done.stdout + done.stderr
    assert 'cannot verify waiver issue #4242' in done.stdout and 'GITHUB_TOKEN' in done.stdout


# ── the shipped allowlist ──────────────────────────────────────────────

#: Seed sizes by category: checkpoint 2f4a365a base skips and hardware quick
#: run 36542721755's pure-tier skips, rerun on the QA box under 8.0.1.2
#: (docs/self-hosted-runner.md section 0.1). Changing the list means
#: changing this. by-design went 22 -> 7 when the no-OCC shard took the 15
#: no-OCC-only tests (must run, ci/no_occ_tests.txt), lead-waiver
#: 2 -> 1 when #2780 put the micro_turbojet fixture in the tree, and
#: red-waiver 7 -> 0 when G17 (#2856 / #2857) closed the CAF-colour skips.
SEED = {'occ-8.0.1-gap': 25, 'by-design': 7, 'lead-waiver': 1}
#: The section marker the waivers live under (Lead: a separate section).
WAIVER_MARKER = '# ======== WAIVERS'


def test_the_shipped_allowlist_is_clean_and_seeded():
    entries, problems = rj.parse_allowlist(ALLOWLIST)
    assert problems == []
    got = {}
    for e in entries:
        got[e['category']] = got.get(e['category'], 0) + 1
        path = e['pattern'].split('::', 1)[0]
        assert (REPO_ROOT / path).is_file(), e
        low = e['reason'].lower()
        for dep in ('pyqt6', 'pypdfium2', 'cairosvg', 'pypdf', 'osqp', 'jax', 'opengl', 'gitleaks',
                    'libredwg', 'no module named', 'could not import', 'not on path',
                    'kf_runner_kind', 'latexmk'):
            assert dep not in low, ('environment skips are installed, not allowlisted', e)
    assert got == SEED, got
    lines = ALLOWLIST.read_text(encoding='utf-8').splitlines()
    marker = next(i for i, ln in enumerate(lines, 1) if ln.startswith(WAIVER_MARKER))
    for e in entries:
        assert (e['line'] > marker) == (e['category'] in rj.WAIVERS), e
        if e['category'] in rj.WAIVERS:
            assert e['issue'] and rj.SEAT_RE.match(e['owner']), e
        if e['category'] == 'occ-8.0.1-gap':
            assert rj.SYMBOL_RE.search(e['reason']), e


def test_the_pinned_outputs_file_still_lists_existing_files():
    for rel in rj.read_pinned(PINNED):
        assert (REPO_ROOT / rel).is_file(), rel


# ── source mutants: each must fail at least one scenario ───────────────

MUTANTS = {
    'stale entries ignored': ('        if used[e[\'line\']]:\n            continue\n',
                              '        if True:\n            continue\n'),
    'unlisted skips allowed': ("            unlisted.append(nid)\n            reasons.append(",
                               "            unlisted.append(nid)\n            (lambda *a: None)("),
    'skip outranks a pass': ("'skipped': 1}", "'skipped': 5}"),
    'failures not counted': ("if o in ('failed', 'error'))", "if o in ())"),
    'any category accepted': ('        if category not in CATEGORIES:', '        if False:'),
    'owner not checked': ('        if not OWNER_RE.match(owner):', '        if False:'),
    'missing shard accepted': ("        if shard not in shards_seen:", "        if False:"),
    'empty junit accepted': ("        if not cases:\n            reasons.append", "        if False:\n            reasons.append"),
    'manifest ignored': ('            reasons.append(f\'never run: {nid}', '            (lambda *a: None)(f\'never run: {nid}'),
    'glob matching off': ("    return nodeid == pattern or fnmatch.fnmatchcase(", "    return nodeid == pattern or False and ("),
    'brackets read as a class': (" or fnmatch.fnmatchcase(nodeid, pattern.replace('[', '[[]'))",
                                 " and fnmatch.fnmatchcase(nodeid, pattern)"),
    'gap file cannot override': ("            table[nid] = (outcome, msg)",
                                 "            table.setdefault(nid, (outcome, msg))"),
    'xfail read as skip': ("            return 'xfailed', el.get('message') or ''",
                           "            return 'skipped', el.get('message') or ''"),
    'pinned empty file accepted': ("            if not row['tests']:\n                reasons.append",
                                   "            if False:\n                reasons.append"),
    'closed issue accepted': ("        elif st != 'open':", "        elif False:"),
    'api error read as open': ("                    states[n] = ('cannot verify', f'{type(exc).__name__}: {exc}')",
                               "                    states[n] = ('open', '')"),
    'no lookup read as open': ("                states[n] = ('cannot verify', 'no issue lookup configured')",
                               "                states[n] = ('open', '')"),
    'cannot verify not red': ("        if st == 'cannot verify':\n            reasons.append(",
                              "        if st == 'cannot verify':\n            (lambda *a: None)("),
    'waiver without issue accepted': ("        if waiver and len(parts) == 4:\n            problems.append(",
                                      "        if waiver and len(parts) == 4:\n            (lambda *a: None)("),
    'waiver owner not checked': ("            if not SEAT_RE.match(owner):", "            if False:"),
    'symbol cite not required': ("        if category == 'occ-8.0.1-gap' and not SYMBOL_RE.search(reason):",
                                 "        if False:"),
    'unexpected issue state trusted': ("        if got not in ('open', 'closed'):", "        if False:"),
    'waivers are not checked': ("    waivers, waiver_reasons = check_waivers(entries, issue_state)",
                                "    waivers, waiver_reasons = [], []"),
}


@pytest.mark.parametrize('label', sorted(MUTANTS))
def test_each_judge_mutant_fails_a_scenario(label, tmp_path):
    old, new = MUTANTS[label]
    source = JUDGE.read_text(encoding='utf-8')
    assert source.count(old) == 1, (label, old)
    mutant = _load(source.replace(old, new))
    for i, scenario in enumerate(SCENARIOS):
        work = tmp_path / str(i)
        work.mkdir()
        try:
            scenario(mutant, work)
        except (AssertionError, KeyError, TypeError, IndexError, pytest.fail.Exception):
            return
    raise AssertionError(f'mutant survived every scenario: {label}')


def test_a_missing_manifest_is_red_not_a_usage_error(tmp_path):
    v = rj.judge([('occ', junit(tmp_path, 'o.xml', [A]))], ['occ'], allow(tmp_path),
                 manifest=tmp_path / 'absent.txt')
    assert v['status'] == 'fail'
    assert any('manifest' in r and 'missing or empty' in r for r in v['reasons']), v['reasons']
