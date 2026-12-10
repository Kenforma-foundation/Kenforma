"""
tests/test_pr_tier.py
=====================
The PR tier (three-tier plan; Lead 2, 2026-09-28 20:52 CT), pinned:
``ci/affected.py``'s selection, its data files, and ``pr-tier.yml``.

Selection, on a small synthetic tree (each rule on its own edit):

* a changed test file runs (``changed``); a test importing a changed
  module runs (``imports``); a test importing a module that imports it is
  an import neighbour at 1 hop, and one two modules away is not
  (``PR_TIER_NEIGHBOUR_HOPS`` = 1; 2 would take it);
* ``from pkg import Name`` follows ``pkg/__init__``'s re-export to the
  defining module, so an ``__init__`` is not a hub;
* a changed non-module file reaches a test that names its basename
  (``literal``) or a ci/affected_map.txt rule (``map``);
* the fixed smoke set always runs; files with no occ test are dropped
  and listed; the output is the same for the same input, sorted.

Real tree: ci/tiers.conf's knobs, the exact smoke list and its five
areas (each file occ-marked), every mapping glob still matching a file,
and pr-tier.yml (triggers = hardware.yml's allowlist, select / occ /
report routing, the selected set only, the recheck on main, the smoke
rule in the summary, the ``pr-tier`` check). In-test mutants of the
script and the workflow must each fail.

Owned by the QA seat. Pure Python, tmp dirs only.
"""

from __future__ import annotations

import copy
import importlib.util
import inspect
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_runner_labels import CI_LABELS, GATE_RUNNERS, matches


REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / 'ci' / 'affected.py'
WORKFLOW = REPO_ROOT / '.github' / 'workflows' / 'pr-tier.yml'
HARDWARE = REPO_ROOT / '.github' / 'workflows' / 'hardware.yml'


def _module(source: str | None = None, name: str = 'affected_under_test'):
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


affected = _module()

#: The smoke set, file for file (ci/pr_tier_smoke.txt).
SMOKE = (
    ('file-open', 'tests/test_runner_drawing.py'),
    ('file-open', 'tests/test_step_import_s1.py'),
    ('sketch', 'tests/test_sketch_to_face_loops.py'),
    ('extrude', 'tests/test_symmetric_extrude_occ.py'),
    ('drawing-export', 'tests/test_drawing_backend_dxf.py'),
    ('render', 'tests/test_viewport_step_parity_loops.py'),
    ('render', 'tests/test_render_sheets_script.py'),
)
OCC = 'import pytest\npytestmark = pytest.mark.occ\n'

TREE = {
    'kenforma/__init__.py': 'from .part import Part\n',
    'kenforma/part/__init__.py': 'from kenforma.sketch.core import Sketch\n\nclass Part:\n    pass\n',
    'kenforma/sketch/__init__.py': 'from .core import Sketch\n',
    'kenforma/sketch/core.py': 'class Sketch:\n    pass\n',
    'kenforma/leaf.py': 'X = 1\n',
    'kenforma/mid.py': 'from kenforma.leaf import X\n',
    'kenforma/top.py': 'import kenforma.mid\n',
    'tests/__init__.py': '',
    'tests/test_leaf.py': OCC + 'from kenforma.leaf import X\nimport kenforma.mid\n',
    'tests/test_mid.py': OCC + 'def test_x():\n    from kenforma import mid\n',
    'tests/test_far.py': OCC + 'import kenforma.top\n',
    'tests/test_pkg.py': OCC + 'from kenforma import Part\n',
    'tests/test_plain.py': 'from kenforma.leaf import X\n',
    'tests/test_reads.py': OCC + "NAME = 'thing.kendraw'\n",
    'tests/test_smoke.py': OCC + 'def test_ok():\n    pass\n',
    'examples/thing.kendraw': 'sheet\n',
    'examples/knob.cfg': 'x\n',
    'ci/tiers.conf': 'PR_TIER_NEIGHBOUR_HOPS=1\n',
    'ci/affected_map.txt': '# rules\nexamples/*.cfg -> tests/test_mid.py\n',
    'ci/pr_tier_smoke.txt': ''.join(f'{a} tests/test_smoke.py\n'
                                    for a in ('file-open', 'sketch', 'extrude',
                                              'drawing-export', 'render')),
}


@pytest.fixture
def tree(tmp_path) -> Path:
    for rel, text in TREE.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    return tmp_path


def assert_selection_rules(m, root: Path) -> None:
    sel = m.select(['kenforma/leaf.py'], root)
    assert sel['affected'] == {'tests/test_leaf.py': ['imports kenforma/leaf.py'],
                               'tests/test_plain.py': ['imports kenforma/leaf.py']}, sel
    assert sel['neighbours'] == {'tests/test_mid.py': ['hop 1 via kenforma/mid.py']}, sel
    assert sel['targets'] == ['tests/test_leaf.py', 'tests/test_mid.py', 'tests/test_smoke.py']
    assert sel['dropped_no_occ'] == ['tests/test_plain.py']
    two = m.select(['kenforma/leaf.py'], root, hops=2)
    assert 'tests/test_far.py' in two['neighbours'] and 'tests/test_far.py' in two['targets']
    # Re-exports: the part package's __init__ is what test_pkg imports.
    sel = m.select(['kenforma/part/__init__.py'], root)
    assert sel['affected'] == {'tests/test_pkg.py': ['imports kenforma/part/__init__.py']}, sel
    sel = m.select(['kenforma/sketch/core.py'], root)
    assert sel['neighbours'] == {'tests/test_pkg.py': ['hop 1 via kenforma/part/__init__.py']}, sel
    assert 'tests/test_leaf.py' not in sel['targets']
    # Non-module files: a literal basename, a map rule.
    sel = m.select(['examples/thing.kendraw'], root)
    assert sel['affected'] == {'tests/test_reads.py': ['literal examples/thing.kendraw']}, sel
    sel = m.select(['examples/knob.cfg'], root)
    assert sel['affected'] == {'tests/test_mid.py': ['map line 2 (examples/knob.cfg)']}, sel
    # A changed test runs; the smoke set runs whatever changed.
    sel = m.select(['tests/test_far.py'], root)
    assert sel['affected'] == {'tests/test_far.py': ['changed']}
    assert m.select(['README.md'], root)['targets'] == ['tests/test_smoke.py']
    # Same input, same output, in any input order.
    a = m.select(['kenforma/leaf.py', 'examples/knob.cfg'], root)
    b = m.select(['examples/knob.cfg', 'kenforma/leaf.py', 'kenforma/leaf.py'], root)
    assert a == b and a['targets'] == sorted(a['targets'])


def test_selection_rules_on_a_small_tree(tree):
    assert_selection_rules(affected, tree)


SCRIPT_MUTANTS = {
    'hops ignored (always 1)': ('for hop in range(1, hops + 1):', 'for hop in range(1, 2):'),
    'no re-export resolution': (
        "        if depth < REEXPORT_DEPTH and self.files.get(source, '').endswith('/__init__.py'):",
        "        if False:"),
    'no occ filter': (
        "        if path.is_file() and OCC_MARK.search(path.read_text(encoding='utf-8', errors='replace')):",
        "        if path.is_file():"),
    'smoke not added': ("    wanted = sorted({*affected, *neighbours, *(f for _, f in smoke)})",
                        "    wanted = sorted({*affected, *neighbours})"),
    'no literal rule': ("                if base in found or path in found:", "                if False:"),
    'map rule reads the wrong side': (
        "        hit = [c for c in changed if any(glob_re(g).match(c) for g in lefts)]",
        "        hit = [c for c in changed if any(glob_re(g).match(c) for g in rights)]"),
    'neighbours include the changed module\'s own importers twice': (
        "            if is_test_file(rel) and rel not in affected:",
        "            if is_test_file(rel):"),
    'imports inside functions missed': (
        "    r'^[ \\t]*((?:from", "    r'^((?:from"),
}


@pytest.mark.parametrize('name', sorted(SCRIPT_MUTANTS))
def test_each_script_mutant_breaks_a_rule(tree, name):
    old, new = SCRIPT_MUTANTS[name]
    source = SCRIPT.read_text(encoding='utf-8')
    assert source.count(old) == 1, (name, source.count(old))
    mutant = _module(source.replace(old, new), 'affected_mutant')
    try:
        assert_selection_rules(mutant, tree)
    except AssertionError:
        return
    raise AssertionError(f'mutant survived: {name}')


def test_glob_rules():
    g = affected.glob_re
    assert g('examples/*.kenforma').match('examples/bracket.kenforma')
    assert not g('examples/*.kenforma').match('examples/sub/bracket.kenforma')
    assert g('examples/**/*.kendraw').match('examples/bracket.kendraw')
    assert g('examples/**/*.kendraw').match('examples/a/b/bracket.kendraw')
    assert g('tests/**/test_*.py').match('tests/test_a.py')
    assert not g('tests/test_?.py').match('tests/test_ab.py')


# ── the real tree ──────────────────────────────────────────────────────

def test_tiers_conf_knobs():
    conf = affected.read_conf(REPO_ROOT)
    assert conf['OCC_VERSION'] == '8.0.1.2'
    assert conf['PR_TIER_NEIGHBOUR_HOPS'] == '1'
    assert conf['PR_TIER_SIDE_MINUTES'] == '45'
    assert conf['CHECKPOINT_EVERY_MERGES'] == '5'


def test_the_smoke_set_is_pinned_and_covers_the_five_areas():
    smoke = tuple(affected.read_smoke(REPO_ROOT))
    assert smoke == SMOKE
    assert {area for area, _ in smoke} == set(affected.SMOKE_AREAS) == {
        'file-open', 'sketch', 'extrude', 'drawing-export', 'render'}
    for _, rel in smoke:
        text = (REPO_ROOT / rel).read_text(encoding='utf-8')
        assert affected.OCC_MARK.search(text), f'{rel} has no occ test'


def _repo_files() -> list[str]:
    out = []
    for dirpath, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in ('.git', '__pycache__', 'node_modules')]
        rel = Path(dirpath).relative_to(REPO_ROOT).as_posix()
        out += [f if rel == '.' else f'{rel}/{f}' for f in files]
    return out


def test_every_mapping_glob_still_matches_a_file():
    files = _repo_files()
    tests = [f for f in files if affected.is_test_file(f)]
    rules = affected.read_map(REPO_ROOT)
    assert rules
    for lefts, rights, number in rules:
        for glob in lefts:
            assert any(affected.glob_re(glob).match(f) for f in files), (number, glob)
        for glob in rights:
            assert any(affected.glob_re(glob).match(f) for f in tests), (number, glob)


def test_the_real_selection_for_a_leaf_change_is_small_and_includes_the_smoke():
    sel = affected.select(['kenforma/drawing/backend/_tikz_y14_5.tex'], REPO_ROOT)
    assert set(sel['targets']) >= {f for _, f in SMOKE}
    assert len(sel['targets']) < 30, len(sel['targets'])


# ── pr-tier.yml ────────────────────────────────────────────────────────

def _load(path: Path) -> dict:
    import yaml
    return yaml.safe_load(path.read_text(encoding='utf-8'))


def _on(doc: dict) -> dict:
    return doc.get('on', doc.get(True))


def _step(job: dict, prefix: str) -> dict:
    return next(s for s in job['steps'] if str(s.get('name', '')).startswith(prefix))


def assert_workflow(doc: dict, hardware: dict) -> None:
    on = _on(doc)
    assert set(on) == {'pull_request', 'workflow_dispatch'}, sorted(on)
    pr = on['pull_request']
    assert pr['types'] == ['opened', 'reopened', 'synchronize', 'ready_for_review']
    hw = _on(hardware)['pull_request']['paths']
    want = [p if p != '.github/workflows/hardware.yml' else '.github/workflows/pr-tier.yml'
            for p in hw]
    assert pr['paths'] == want, pr['paths']
    jobs = doc['jobs']
    assert set(jobs) == {'select', 'occ', 'noocc', 'report'}, sorted(jobs)
    assert "github.event.pull_request.draft == false" in jobs['select']['if']
    for name in ('select', 'noocc', 'report'):
        assert jobs[name]['runs-on'] == CI_LABELS, name
    assert matches(jobs['occ']['runs-on']) == GATE_RUNNERS
    assert jobs['occ']['needs'] == 'select'
    assert jobs['occ']['concurrency'] == {
        'group': 'pr-tier-pr-${{ needs.select.outputs.pr }}', 'cancel-in-progress': True}
    assert_merge_head_side(jobs)
    pick = _step(jobs['select'], 'Select the test files')['run']
    assert '[[ "$(git rev-parse HEAD^1)" == "$BASE_SHA" ]]' in pick
    assert '"$PY" ci/affected.py --base "$BASE_SHA" --head HEAD' in pick
    fetch = _step(jobs['select'], 'Fetch Python')
    assert fetch['id'] == 'python' and fetch['run'] == 'bash gatetools/ci/fetch_python.sh'
    assert _step(jobs['select'], 'Select the test files')['env']['PY'] == (
        '${{ steps.python.outputs.python-path }}')
    assert_noocc_job(jobs)
    assert_red_job(jobs['occ'])
    side = _step(jobs['occ'], '8.0.1.2 selected')
    conf = affected.read_conf(REPO_ROOT)
    assert side['env']['OCC_GATE_SIDE_MINUTES'] == conf['PR_TIER_SIDE_MINUTES']
    assert 'run.sh side 8.0.1.2 head head "$OCC_VENV" "${files[@]}"' in side['run']
    assert 'read -r -a files <<< "$TARGETS"' in side['run']
    # No full-suite fallback (#2832's rule, kept): an empty selection fails
    # in select and again right before run.sh, which would run all of tests/.
    guard = '(( ${#files[@]} )) || { echo "::error::no selected files'
    assert guard in side['run'] and side['run'].index(guard) < side['run'].index('run.sh side')
    assert '[[ -n "$targets" ]] || { echo "::error::empty selection' in pick
    runs = '\n'.join(str(s.get('run', '')) for s in jobs['occ']['steps'])
    assert 'run.sh side 8.0.1.2 head head "$OCC_VENV"\n' not in runs + '\n', 'a full run'
    recheck = _step(jobs['occ'], 'Recheck the failing files on main')
    assert recheck['run'] == 'bash gatetools/ci/occ-gate/run.sh recheck 8.0.1.2 base "$OCC_VENV"'
    summary = _step(jobs['occ'], 'Summary')
    assert summary['if'] == 'always()'
    assert '--tier pr-tier' in summary['run'] and '--absolute' not in summary['run']
    assert '--require-pass gatetools/ci/pr_tier_smoke.txt' in summary['run']
    script = _step(jobs['report'], 'Sticky comment')['with']['script']
    for needle in ("name: 'pr-tier'", "const mark = '<!-- pr-tier -->';", '**STALE**',
                   "status = 'infra'; conclusion = 'neutral'", 'one rerun, not red',
                   "if (conclusion === 'failure') core.setFailed(",
                   # NOT RUN (a conflict, or no selection) is a red check run.
                   "if (process.env.READY !== 'true') {",
                   "status = 'not run'; conclusion = 'failure';",
                   # A red no-OCC shard makes the pr-tier check red.
                   "const nooccOk = process.env.NOOCC_RESULT === 'success';",
                   "if (!nooccOk) { status = `${status} + no-OCC fail`; conclusion = 'failure'; }",
                   # #3407: refuse another run's summary (artifact SHA vs this
                   # run's head and the live PR head).
                   'artHead !== head || artHead !== pr.head.sha',
                   "Refusing another run's summary.",
                   # QA2 B1: highest attempt dir, not a merged art/ smash.
                   'function summaryDir()',
                   r'/^pr-tier-pr\d+-attempt\d+$/',
                   "parseInt(a.replace(/^.*attempt/, ''), 10)",
                   'names[names.length - 1]',
                   '`${art}/summary.json`'):
        assert needle in script, needle
    assert 'art/summary.md' not in script
    assert "const art = 'art'" not in script
    report = jobs['report']
    assert 'always()' in report['if']
    assert report['needs'] == ['select', 'occ', 'noocc']
    env = _step(report, 'Sticky comment')['env']
    assert env['NOOCC_RESULT'] == '${{ needs.noocc.result }}'
    assert env['READY'] == '${{ needs.select.outputs.ready }}'
    assert_report_own_artifact(jobs)


def assert_merge_head_side(jobs: dict) -> None:
    """#2794's head side: the head merged onto the pinned main (merge.sh)."""
    sel = jobs['select']
    assert 'refs/pull' not in json.dumps(jobs), 'the head side is never refs/pull/N/merge'
    pin = _step(sel, 'Pin the head and main')['with']['script']
    assert 'github.rest.repos.getBranch' in pin and "core.setOutput('base', main.commit.sha)" in pin
    tree = _step(sel, 'Check out the pinned main for the merge')['with']
    assert tree == {'ref': '${{ steps.pin.outputs.base }}', 'path': 'tree',
                    'fetch-depth': 0, 'filter': 'blob:none'}
    trial = _step(sel, 'Merge the head onto main')
    assert trial['id'] == 'merge'
    run = trial['run']
    assert 'bash gatetools/ci/occ-gate/merge.sh tree "$BASE_SHA" "$HEAD_SHA"' in run
    assert '0) echo "$out" | grep -E \'^(merged|tree)=\' >> "$GITHUB_OUTPUT"' in run
    assert '2) { echo "ok=false"; echo "why=conflict"' in run
    assert 'exit 1 ;;' in run  # infra is a failed select, never a green skip
    for step in ('Fetch Python', 'Select the test files'):
        assert _step(sel, step)['if'] == "steps.merge.outputs.ok == 'true'", step
    for out in ('merged', 'tree', 'merge_ok'):
        assert out in sel['outputs'], out
    assert sel['outputs']['ready'] == '${{ steps.pick.outputs.ready }}'
    for name in ('occ', 'noocc'):
        job = jobs[name]
        assert job['if'] == "needs.select.outputs.ready == 'true'", name
        assert job['env']['MERGED_SHA'] == '${{ needs.select.outputs.merged }}', name
        assert job['env']['MERGED_TREE'] == '${{ needs.select.outputs.tree }}', name
        rebuild = _step(job, 'Merge the head onto main')['run']
        assert 'occ-gate/merge.sh' in rebuild, name
        assert '[[ "$got" == "$MERGED_SHA" && "$tree" == "$MERGED_TREE" ]]' in rebuild, name
    occ = jobs['occ']
    head = _step(occ, 'Check out the pinned main for the head side')['with']
    assert head == {'ref': '${{ needs.select.outputs.base }}', 'path': 'head',
                    'fetch-depth': 0, 'filter': 'blob:none'}
    names = [s.get('name', '') for s in occ['steps']]
    merge_at = next(i for i, n in enumerate(names) if n.startswith('Merge the head onto main'))
    side_at = next(i for i, n in enumerate(names) if n.startswith('8.0.1.2 selected'))
    assert merge_at < side_at, 'the head side runs on the merge, not the raw main checkout'
    assert 'merge.sh head "$BASE_SHA" "$HEAD_SHA"' in occ['steps'][merge_at]['run']
    assert 'infra "merge' in occ['steps'][merge_at]['run']


def assert_noocc_job(jobs: dict) -> None:
    """The no-OCC shard: a Python-only venv on cpu, exactly the list.

    The fixed pins (list vs tree, this workflow) always run on the
    merge. They are not an affected_map rule.
    """
    job = jobs['noocc']
    assert job['needs'] == 'select'
    assert job['timeout-minutes'] <= 20
    assert 'kf-occ-gate' not in json.dumps(job['runs-on'])
    venv = _step(job, 'Python-only job venv')
    assert venv['run'] == "bash ci/setup_job_venv.sh -e '.[dev]'"
    assert venv['env']['KF_BOOTSTRAP_PYTHON'] == '${{ steps.python.outputs.python-path }}'
    blob = json.dumps(job)
    for banned in ('prep.sh', 'OCC_VENV', 'micromamba', 'conda', 'pythonocc-core'):
        assert banned not in blob, banned
    pins = _step(job, 'Fixed no-OCC pins')['run']
    assert 'tests/test_no_occ_shard.py' in pins
    assert 'tests/test_pr_tier.py' in pins
    assert 'tests/test_solver_hinge_as_drawn.py' in pins
    assert 'tests/test_hinge_corpus_parity.py' in pins
    assert '-p no:pytest-qt' in pins
    assert 'affected_map' not in pins
    run = _step(job, 'No-OCC shard')['run']
    assert '"$RUNNER_TEMP/kf-venv/bin/python" ci/no_occ_shard.py run --list ci/no_occ_tests.txt' in run
    assert 'set -uo pipefail' in run and '| tee ' in run
    names = [s.get('name', '') for s in job['steps']]
    pin_at = next(i for i, n in enumerate(names) if n.startswith('Fixed no-OCC pins'))
    shard_at = next(i for i, n in enumerate(names) if n.startswith('No-OCC shard'))
    assert pin_at < shard_at, 'stale list is red before the shard runs'
    up = _step(job, 'Upload junit and log')
    assert up['if'] == 'always()'


def assert_report_own_artifact(jobs: dict) -> None:
    """#3407: report reads only this run's artifact; SHA must match the PR head.

    The download is ``actions/download-artifact`` scoped to
    ``github.run_id``. It must not search by workflow or branch (dawidd6 /
    ``gh run download`` without a run id), and must not key the name on
    ``github.run_attempt`` (a report-only rerun is attempt 2; occ's
    upload stays attempt 1). Leftover ``art/`` on a self-hosted runner
    is wiped first. ``merge-multiple`` is false so attempt dirs stay
    separate; the script reads the highest ``attemptN`` (QA2 B1).
    """
    report = jobs['report']
    blob = json.dumps(report)
    assert 'dawidd6' not in blob
    assert 'gh run download' not in blob
    names = [s.get('name', '') for s in report['steps']]
    wipe_at = next(i for i, n in enumerate(names) if n.startswith('Forget leftover'))
    fetch_at = next(i for i, n in enumerate(names) if n.startswith('Fetch the summary'))
    assert wipe_at < fetch_at, 'leftover art/ must be gone before download'
    wipe = report['steps'][wipe_at]
    assert 'rm -rf art' in wipe['run']
    fetch = report['steps'][fetch_at]
    assert str(fetch.get('uses', '')).startswith('actions/download-artifact@')
    dl = fetch['with']
    assert dl['run-id'] == '${{ github.run_id }}'
    assert dl['github-token'] == '${{ github.token }}'
    assert dl['pattern'] == 'pr-tier-pr${{ needs.select.outputs.pr }}-attempt*'
    assert dl.get('merge-multiple') is False
    assert 'name' not in dl
    assert '${{ github.run_attempt }}' not in json.dumps(dl)
    for banned in ('workflow', 'branch', 'pr', 'workflow_conclusion'):
        assert banned not in dl, banned


ATTEMPT_DIR = re.compile(r'^pr-tier-pr\d+-attempt(\d+)$')


def summary_dir(art: Path) -> Path | None:
    """Highest attemptN under art/. Same rule as report's summaryDir()."""
    found = []
    if not art.is_dir():
        return None
    for path in art.iterdir():
        match = ATTEMPT_DIR.match(path.name)
        if match:
            found.append((int(match.group(1)), path))
    if not found:
        return None
    return max(found, key=lambda item: item[0])[1]


def _two_attempts(tmp_path: Path) -> Path:
    """Attempt 1 INFRA, attempt 2 PASS — QA2 B1's rerun pair."""
    art = tmp_path / 'art'
    for n, status, conclusion in (
            (1, 'infra', 'neutral'),
            (2, 'pass', 'success')):
        dest = art / f'pr-tier-pr3401-attempt{n}'
        dest.mkdir(parents=True)
        (dest / 'summary.json').write_text(
            json.dumps({'status': status, 'conclusion': conclusion,
                        'head_sha': 'a' * 40}), encoding='utf-8')
        (dest / 'summary.md').write_text(
            f'## pr-tier: **{status.upper()}** on `{"a" * 40}`\n',
            encoding='utf-8')
    return art


def assert_highest_attempt(pick, art: Path) -> None:
    chosen = pick(art)
    assert chosen is not None
    doc = json.loads((chosen / 'summary.json').read_text(encoding='utf-8'))
    assert chosen.name.endswith('-attempt2'), chosen.name
    assert doc['status'] == 'pass', doc


def test_report_reads_the_highest_attempt(tmp_path):
    assert_highest_attempt(summary_dir, _two_attempts(tmp_path))


def test_b1_mutant_that_reads_an_older_attempt_fails_the_rule(tmp_path):
    """QA2 B1: a merge-multiple / lowest-attempt read posts attempt 1 INFRA."""
    art = _two_attempts(tmp_path)
    old = 'return max(found, key=lambda item: item[0])[1]'
    new = 'return min(found, key=lambda item: item[0])[1]'
    text = inspect.getsource(summary_dir)
    assert text.count(old) == 1
    ns: dict = {'Path': Path, 'ATTEMPT_DIR': ATTEMPT_DIR, 're': re}
    exec(compile(text.replace(old, new), '<mutant:lowest-attempt>', 'exec'), ns)
    try:
        assert_highest_attempt(ns['summary_dir'], art)
    except AssertionError:
        return
    raise AssertionError('lowest-attempt mutant survived')


def test_merge_multiple_smash_leaves_the_older_summary(tmp_path):
    """Flattening both artifacts into art/ (merge-multiple: true) can keep INFRA."""
    art = _two_attempts(tmp_path)
    smash = tmp_path / 'smash'
    smash.mkdir()
    for n in (2, 1):
        src = art / f'pr-tier-pr3401-attempt{n}'
        for path in src.iterdir():
            (smash / path.name).write_bytes(path.read_bytes())
    smashed = json.loads((smash / 'summary.json').read_text(encoding='utf-8'))
    assert smashed['status'] == 'infra'
    assert_highest_attempt(summary_dir, art)


def assert_red_job(occ: dict) -> None:
    """#2817's rule: the occ job is red on FAIL, INFRA (TIMEOUT) or no summary."""
    last = occ['steps'][-1]
    assert last['name'] == 'Red job on a FAIL, INFRA or TIMEOUT verdict'
    assert last['if'] == 'always()'
    run = last['run']
    assert '"$OUT/summary.json"' in run
    assert 'pass|incomplete) echo' in run
    for verdict in ('fail)', 'infra)', '*)'):
        seg = run.split(verdict, 1)[1].split(';;', 1)[0]
        assert 'exit 1' in seg, verdict


def test_the_workflow():
    assert_workflow(_load(WORKFLOW), _load(HARDWARE))


def test_the_workflow_header_names_its_inputs():
    text = WORKFLOW.read_text(encoding='utf-8')
    for needle in ('PR_TIER_NEIGHBOUR_HOPS', 'ci/pr_tier_smoke.txt', 'ci/affected_map.txt',
                   'ci/check_pr_body_ci.py', 'checkpoint.yml', 'release.yml',
                   'ci/occ-gate/merge.sh', 'ci/no_occ_tests.txt', 'ci/no_occ_shard.py',
                   'tests/test_no_occ_shard.py', 'tests/test_pr_tier.py'):
        assert needle in text, needle
    assert '7.9.3' not in text and 'full-occ' not in text


def test_each_workflow_mutant_fails_the_pin():
    doc, hardware = _load(WORKFLOW), _load(HARDWARE)

    def dies(mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            assert_workflow(trial, hardware)
        except (AssertionError, KeyError, TypeError, StopIteration, AttributeError):
            return
        raise AssertionError('mutant survived')

    def occ(t):
        return t['jobs']['occ']

    def edit(job, prefix, old, new, key='run'):
        def mutate(t):
            step = _step(t['jobs'][job], prefix)
            holder = step['with'] if key == 'script' else step
            assert old in holder[key], old
            holder[key] = holder[key].replace(old, new)
        return mutate

    dies(lambda t: _on(t).__setitem__('push', {'branches': ['main']}))
    dies(lambda t: _on(t)['pull_request']['paths'].append('docs/**'))
    dies(lambda t: _on(t)['pull_request']['paths'].remove('kenforma/**'))
    dies(lambda t: t['jobs']['select'].__setitem__('if', 'true'))
    dies(lambda t: occ(t).__setitem__('runs-on', ['self-hosted', 'linux', 'kf-hw-quick']))
    dies(lambda t: occ(t)['concurrency'].__setitem__('cancel-in-progress', False))
    dies(edit('occ', '8.0.1.2 selected', ' "${files[@]}"\n', '\n'))
    dies(edit('occ', '8.0.1.2 selected', '(( ${#files[@]} )) || {', 'true || {'))
    dies(edit('select', 'Select', '[[ -n "$targets" ]] || {', '[[ -n "$targets" ]] || true || {'))
    dies(lambda t: _step(occ(t), '8.0.1.2 selected')['env'].__setitem__('OCC_GATE_SIDE_MINUTES', '60'))
    dies(edit('occ', 'Recheck', 'recheck', 'side'))
    dies(edit('occ', 'Summary', ' --require-pass gatetools/ci/pr_tier_smoke.txt', ''))
    dies(edit('occ', 'Summary', '--tier pr-tier', '--tier pr-tier --absolute'))
    dies(edit('select', 'Select', 'HEAD^1', 'HEAD~5'))
    dies(edit('report', 'Sticky comment', "if (conclusion === 'failure') core.setFailed(", "if (false) (", 'script'))
    # #2794 port: the head side is the head merged onto the pinned main.
    dies(edit('select', 'Merge the head onto main', 'merge.sh tree', 'merge.sh ./tree-other'))
    dies(edit('select', 'Merge the head onto main', 'exit 1 ;;', 'exit 0 ;;'))
    dies(lambda t: _step(t['jobs']['select'], 'Check out the pinned main for the merge')['with'].__setitem__(
        'ref', 'refs/pull/${{ inputs.pr }}/merge'))
    dies(lambda t: _step(occ(t), 'Check out the pinned main for the head side')['with'].__setitem__(
        'ref', '${{ needs.select.outputs.head }}'))
    dies(lambda t: occ(t)['steps'].remove(_step(occ(t), 'Merge the head onto main')))
    dies(edit('occ', 'Merge the head onto main', '[[ "$got" == "$MERGED_SHA"', '[[ "$got" == "$got"'))
    dies(edit('noocc', 'Merge the head onto main', '[[ "$got" == "$MERGED_SHA"', '[[ "$got" == "$got"'))
    dies(lambda t: _step(t['jobs']['select'], 'Select the test files').pop('if'))
    dies(edit('select', 'Select', '--base "$BASE_SHA"', '--base "$HEAD_SHA"'))
    # #2817 port: red job on FAIL / INFRA / TIMEOUT / no summary, last step.
    dies(lambda t: occ(t)['steps'].pop())
    dies(lambda t: occ(t)['steps'][-1].__setitem__('if', 'success()'))
    dies(lambda t: (lambda st: st.insert(-1, st.pop()))(occ(t)['steps']))  # not last
    dies(edit('occ', 'Red job', 'infra) echo "::error::verdict INFRA (TIMEOUT and teardown hang included) on $HEAD_SHA: the pr-tier occ job fails"; exit 1',
              'infra) echo "infra"'))
    dies(edit('occ', 'Red job', 'pass|incomplete)', 'pass|incomplete|fail)'))
    # The no-OCC shard.
    dies(lambda t: t['jobs'].pop('noocc'))
    dies(lambda t: t['jobs']['noocc'].__setitem__('runs-on', ['self-hosted', 'linux', 'kf-occ-gate']))
    dies(edit('noocc', 'Python-only job venv', "'.[dev]'", "'.[dev,export]'"))
    dies(edit('noocc', 'Fixed no-OCC pins', 'tests/test_no_occ_shard.py', ''))
    dies(edit('noocc', 'Fixed no-OCC pins', 'tests/test_pr_tier.py', ''))
    dies(edit('noocc', 'Fixed no-OCC pins', 'tests/test_solver_hinge_as_drawn.py', ''))
    dies(edit('noocc', 'Fixed no-OCC pins', 'tests/test_hinge_corpus_parity.py', ''))
    dies(edit('noocc', 'No-OCC shard', '--list ci/no_occ_tests.txt', '--list /dev/null'))
    dies(edit('noocc', 'No-OCC shard', 'set -uo pipefail', 'set -u'))
    dies(lambda t: t['jobs']['noocc']['steps'].insert(3, {'name': 'x', 'run': 'bash ci/occ-gate/prep.sh head'}))
    dies(lambda t: t['jobs']['report'].__setitem__('needs', ['select', 'occ']))
    dies(edit('report', 'Sticky comment', "conclusion = 'failure'; }", "conclusion = conclusion; }", 'script'))
    dies(edit('report', 'Sticky comment', "status = 'not run'; conclusion = 'failure';",
              "status = 'not run'; conclusion = 'neutral';", 'script'))
    dies(edit('report', 'Sticky comment', "name: 'pr-tier'", "name: 'occ-gate'", 'script'))
    # #3407: this run's artifact only; SHA must match the PR head.
    dies(lambda t: _step(t['jobs']['report'], 'Fetch the summary')['with'].pop('run-id'))
    dies(lambda t: _step(t['jobs']['report'], 'Fetch the summary')['with'].__setitem__(
        'run-id', '${{ github.event.workflow_run.id }}'))
    dies(lambda t: _step(t['jobs']['report'], 'Fetch the summary')['with'].__setitem__(
        'name', 'pr-tier-pr${{ needs.select.outputs.pr }}-attempt${{ github.run_attempt }}'))
    dies(lambda t: _step(t['jobs']['report'], 'Fetch the summary')['with'].__setitem__(
        'pattern', 'pr-tier-pr${{ needs.select.outputs.pr }}-attempt${{ github.run_attempt }}'))
    dies(lambda t: _step(t['jobs']['report'], 'Fetch the summary').__setitem__(
        'uses', 'dawidd6/action-download-artifact@v6'))
    dies(lambda t: t['jobs']['report']['steps'].insert(
        0, {'name': 'x', 'run': 'gh run download --name pr-tier --repo "$GITHUB_REPOSITORY"'}))
    dies(lambda t: t['jobs']['report']['steps'].remove(
        _step(t['jobs']['report'], 'Forget leftover')))
    dies(edit('report', 'Sticky comment',
              'artHead !== head || artHead !== pr.head.sha', 'false', 'script'))
    dies(edit('report', 'Sticky comment', "Refusing another run's summary.", '', 'script'))
    # QA2 B1: do not smash attempts; read the highest attempt dir.
    dies(lambda t: _step(t['jobs']['report'], 'Fetch the summary')['with'].__setitem__(
        'merge-multiple', True))
    dies(edit('report', 'Sticky comment', 'const art = summaryDir();', "const art = 'art';",
              'script'))
    dies(edit('report', 'Sticky comment', 'names[names.length - 1]', 'names[0]', 'script'))


# ── ci/occ-gate/merge.sh, as the PR tier uses it (#2794's script) ──────

MERGE = REPO_ROOT / 'ci' / 'occ-gate' / 'merge.sh'


def _git(cwd: Path, *args: str, env: dict | None = None) -> str:
    return subprocess.run(['git', *args], cwd=cwd, env=env, check=True, capture_output=True,
                          text=True).stdout.strip()


@pytest.fixture()
def merge_world(tmp_path):
    """origin: main moved on after the branch point; ok and clash PRs."""
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@x', GIT_COMMITTER_NAME='t',
               GIT_COMMITTER_EMAIL='t@x', HOME=str(tmp_path), GIT_CONFIG_NOSYSTEM='1')
    origin = tmp_path / 'origin'
    origin.mkdir()
    run = lambda *a: _git(origin, *a, env=env)  # noqa: E731
    run('init', '-q', '-b', 'main')
    (origin / 'mod.py').write_text('x = 1\n', encoding='utf-8')
    run('add', '.'); run('commit', '-q', '-m', 'root')
    root = run('rev-parse', 'HEAD')
    (origin / 'mod.py').write_text('x = 2\n', encoding='utf-8')
    run('commit', '-q', '-am', 'main fix')
    main = run('rev-parse', 'HEAD')
    run('checkout', '-q', '-b', 'ok', root)
    (origin / 'feature.py').write_text('y = 1\n', encoding='utf-8')
    run('add', '.'); run('commit', '-q', '-m', 'feature')
    ok = run('rev-parse', 'HEAD')
    run('checkout', '-q', '-b', 'clash', root)
    (origin / 'mod.py').write_text('x = 3\n', encoding='utf-8')
    run('commit', '-q', '-am', 'clash')
    clash = run('rev-parse', 'HEAD')
    run('checkout', '-q', 'main')

    def checkout(name: str) -> Path:
        dest = tmp_path / name
        _git(tmp_path, 'clone', '-q', str(origin), str(dest), env=env)
        _git(dest, 'checkout', '-q', main, env=env)
        return dest
    return {'env': env, 'main': main, 'ok': ok, 'clash': clash, 'checkout': checkout}


def _merge(w, dest: Path, head: str):
    return subprocess.run(['bash', str(MERGE), str(dest), w['main'], head], env=w['env'],
                          capture_output=True, text=True, timeout=60)


def test_merge_sh_is_the_deterministic_head_side(merge_world):
    w = merge_world
    got = []
    for name in ('select', 'occ'):
        dest = w['checkout'](name)
        done = _merge(w, dest, w['ok'])
        assert done.returncode == 0, done.stdout + done.stderr
        out = dict(ln.split('=', 1) for ln in done.stdout.splitlines() if '=' in ln)
        assert out['main'] == w['main'] and out['head'] == w['ok']
        assert _git(dest, 'rev-parse', 'HEAD^1', 'HEAD^2', env=w['env']).split() == [w['main'], w['ok']]
        # The head side carries main's fix and the PR's change.
        assert (dest / 'mod.py').read_text(encoding='utf-8') == 'x = 2\n' and (dest / 'feature.py').is_file()
        got.append((out['merged'], out['tree']))
    # select and occ (different clones) rebuild the same sha: the check the tier jobs make.
    assert got[0] == got[1]


def test_merge_sh_conflict_is_not_run_and_leaves_main(merge_world):
    w = merge_world
    dest = w['checkout']('conflict')
    done = _merge(w, dest, w['clash'])
    assert done.returncode == 2, done.stdout + done.stderr
    assert 'conflict=mod.py' in done.stdout.splitlines()
    assert _git(dest, 'rev-parse', 'HEAD', env=w['env']) == w['main']
    assert _git(dest, 'status', '--porcelain', env=w['env']) == ''


def test_merge_sh_infra_exits_3(merge_world):
    w = merge_world
    dest = w['checkout']('infra')
    assert _merge(w, dest, 'abc').returncode == 3
    _git(dest, 'checkout', '-q', w['ok'], env=w['env'])
    assert _merge(w, dest, w['ok']).returncode == 3  # checkout not at main


def test_pr_tier_occ_cap_falls_back_to_direct_importers(tmp_path):
    """When hops=1 fans out above PR_TIER_OCC_CAP, fall back to hops=0 + smoke."""
    affected = _module()
    conf = affected.read_conf(REPO_ROOT)
    assert int(conf['PR_TIER_OCC_CAP']) == 40
    # Synthetic repo: hub.py imported by mod_a/b/c, each imported by an occ test.
    files = {
        'ci/tiers.conf': 'PR_TIER_NEIGHBOUR_HOPS=1\nPR_TIER_OCC_CAP=2\n',
        'ci/affected_map.txt': '',
        'ci/pr_tier_smoke.txt': 'sketch tests/test_smoke.py\n',
        'kenforma/__init__.py': '',
        'kenforma/hub.py': 'X = 1\n',
        'kenforma/a.py': 'import kenforma.hub\n',
        'kenforma/b.py': 'import kenforma.hub\n',
        'kenforma/c.py': 'import kenforma.hub\n',
        'tests/test_smoke.py': 'import pytest\n@pytest.mark.occ\ndef test_s(): pass\n',
        'tests/test_direct.py': 'import pytest, kenforma.hub\n@pytest.mark.occ\ndef test_d(): pass\n',
        'tests/test_a.py': 'import pytest, kenforma.a\n@pytest.mark.occ\ndef test_a(): pass\n',
        'tests/test_b.py': 'import pytest, kenforma.b\n@pytest.mark.occ\ndef test_b(): pass\n',
        'tests/test_c.py': 'import pytest, kenforma.c\n@pytest.mark.occ\ndef test_c(): pass\n',
        'tests/test_plain.py': 'import kenforma.hub\ndef test_p(): pass\n',
    }
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')
    sel = affected.select(['kenforma/hub.py'], tmp_path)
    assert sel['capped_from_hops'] == 1
    assert sel['uncapped_occ_count'] == 5
    assert sel['hops'] == 0
    assert sel['targets'] == ['tests/test_direct.py', 'tests/test_smoke.py']
    assert sel['neighbours'] == {}
    assert sel['plain_targets'] == [
        'tests/test_direct.py', 'tests/test_plain.py', 'tests/test_smoke.py',
    ]
    md = affected.markdown(sel)
    assert 'PR_TIER_OCC_CAP=2' in md and 'checkpoint.yml' in md
    # Explicit occ_cap=0 disables capping.
    uncapped = affected.select(['kenforma/hub.py'], tmp_path, occ_cap=0)
    assert 'capped_from_hops' not in uncapped
    assert len(uncapped['targets']) == 5
