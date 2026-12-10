"""
tests/test_release_tier.py
==========================
The release tier, pinned: ``.github/workflows/release.yml``,
``ci/release_pinned_outputs.txt`` and ``ci/release_extras.txt``.

Andrew's three-tier plan (Lead 2, 2026-09-28 20:52 CT) and his ruling via
Lead 2 (2026-09-29 05:33 CT): the release tier runs the FULL suite, every
test and every marker, on pythonocc-core 8.0.1.2, judged absolutely.

* ``occ`` (gate runner): every ``-m occ`` test through ci/occ-gate/run.sh
  (side + gap-fill), then the release extras, the collect-only manifest,
  and the pure tier (no display, gpu, latex, timing or focus group);
* ``laptop``: ``display or gpu or latex or timing or xdist_group``,
  serially, with latexmk required and a GPU jax;
* ``judge``: ci/release_judge.py over all three shards, the manifest, the
  skip allowlist and the pinned-outputs subset; red unless it passes.

Every marker pytest.ini registers is routed or named as non-routing here,
so a new marker forces a decision; every marker combination lands in at
least one shard. In-test mutants of the workflow must each fail.
Owned by the QA seat.
"""

from __future__ import annotations

import configparser
import copy
import itertools
import json
import re
from pathlib import Path

from tests.test_runner_labels import GATE_RUNNERS, matches


REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = REPO_ROOT / '.github' / 'workflows' / 'release.yml'
GOLDENS = REPO_ROOT / 'ci' / 'release_pinned_outputs.txt'
EXTRAS = REPO_ROOT / 'ci' / 'release_extras.txt'
TOOLS = REPO_ROOT / 'ci' / 'release_tools.sh'
LIBREDWG_LOCK = REPO_ROOT / 'ci' / 'release-libredwg.lock'
CI = REPO_ROOT / '.github' / 'workflows' / 'ci.yml'

#: ci/release_pinned_outputs.txt, file for file.
GOLDEN_FILES = (
    'tests/test_geometry_hash_v1_pins.py',
    'tests/test_collab_geometry_pins.py',
    'tests/test_geometry_hash_feature_identity.py',
    'tests/test_drawing_title_block_fit.py',
    'tests/test_drawing_tikz_library.py',
    'tests/test_drawing_examples.py',
)

PURE_EXPR = 'not occ and not (display or gpu or latex or timing or xdist_group)'
LAPTOP_EXPR = 'display or gpu or latex or timing or xdist_group'
#: Markers the shard expressions route on.
ROUTED = {'occ', 'display', 'gpu', 'latex', 'timing', 'xdist_group'}
#: Registered markers that do not route: timeout is a per-test limit,
#: scale is opted in with --run-scale on every shard, slow is opted in
#: with --run-slow on checkpoint/release (not a shard selector; #2899),
#: quarantine is a non-strict xfail unless the nightly report job
#: sets KENFORMA_QUARANTINE_REPORT=1 (docs/ci-quarantine.md),
#: fresh_install runs wherever its other markers put it (the pure shard).
PASSIVE = {'timeout', 'scale', 'fresh_install', 'slow', 'quarantine'}


def _goldens() -> list[str]:
    lines = [ln.split('#', 1)[0].strip() for ln in GOLDENS.read_text(encoding='utf-8').splitlines()]
    return [ln for ln in lines if ln]


def test_the_goldens_list_is_pinned_and_every_file_exists():
    assert tuple(_goldens()) == GOLDEN_FILES
    for rel in GOLDEN_FILES:
        assert (REPO_ROOT / rel).is_file(), rel


def test_some_latex_tests_exist_for_the_release_tier_to_run():
    marked = [p for p in (REPO_ROOT / 'tests').glob('test_*.py') if p.name != Path(__file__).name
              and 'mark.latex' in p.read_text(encoding='utf-8', errors='replace')]
    assert marked, 'no latex-marked test left: the laptop shard would select nothing for latex'


def test_every_registered_marker_is_routed_or_named():
    ini = configparser.ConfigParser(interpolation=None)
    ini.read(REPO_ROOT / 'pytest.ini', encoding='utf-8')
    names = {ln.split(':', 1)[0].strip() for ln in ini['pytest']['markers'].splitlines() if ln.strip()}
    assert names == ROUTED | PASSIVE, sorted(names ^ (ROUTED | PASSIVE))


def _shards(marks: set) -> list[str]:
    env = {m: (m in marks) for m in ROUTED}
    got = []
    if env['occ']:
        got.append('occ')
    if eval(PURE_EXPR, {}, env):              # noqa: S307 - fixed expressions above
        got.append('pure')
    if eval(LAPTOP_EXPR, {}, env):          # noqa: S307
        got.append('laptop')
    return got


def test_every_marker_combination_lands_in_a_shard():
    for n in range(len(ROUTED) + 1):
        for combo in itertools.combinations(sorted(ROUTED), n):
            assert _shards(set(combo)), combo
    assert _shards(set()) == ['pure']
    assert _shards({'occ'}) == ['occ']
    assert _shards({'display'}) == ['laptop']
    assert _shards({'occ', 'display'}) == ['occ', 'laptop']
    assert _shards({'timing'}) == ['laptop'] and _shards({'occ', 'gpu'}) == ['occ', 'laptop']


def test_the_extras_pin_what_the_env_skips_were_missing():
    pins = [ln.strip() for ln in EXTRAS.read_text(encoding='utf-8').splitlines()
            if ln.strip() and not ln.lstrip().startswith('#')]
    assert pins == ['pypdfium2==5.13.0', 'cairosvg==2.9.1', 'pypdf==6.19.0', 'osqp==1.1.3', 'jax==0.10.0'], pins


def test_the_release_tools_are_pinned_and_verified():
    import yaml
    sh = TOOLS.read_text(encoding='utf-8')
    ci_env = yaml.safe_load(CI.read_text(encoding='utf-8'))['jobs']['secrets']['env']
    assert f"GITLEAKS_VERSION={ci_env['GITLEAKS_VERSION']}\n" in sh, 'same gitleaks as ci.yml'
    assert f"GITLEAKS_SHA256={ci_env['GITLEAKS_SHA256']}\n" in sh
    assert 'GITLEAKS_VERSION=8.28.0\n' in sh and 'LIBREDWG_VERSION=0.11.3876\n' in sh
    check = sh.index('sha256sum -c -')
    assert check < sh.index('tar -xzf'), 'verify before extracting'
    assert '-f "$tree/ci/release-libredwg.lock"' in sh
    assert 'for tool in dxf2dwg dwg2dxf dwgread; do' in sh
    assert sh.count('>> "$GITHUB_PATH"') == 2
    lock = LIBREDWG_LOCK.read_text(encoding='utf-8').splitlines()
    urls = [ln for ln in lock if ln.startswith('https://')]
    assert '@EXPLICIT' in lock and urls
    assert all(re.search(r'#[0-9a-f]{32}$', u) for u in urls), 'every package pinned by md5'
    assert any('/libredwg-0.11.3876-py310pl5321ha5446b1_2.' in u for u in urls)


def _load() -> dict:
    import yaml
    return yaml.safe_load(WORKFLOW.read_text(encoding='utf-8'))


def _on(doc: dict) -> dict:
    return doc.get('on', doc.get(True))


def _step(job: dict, prefix: str) -> dict:
    return next(s for s in job['steps'] if str(s.get('name', '')).startswith(prefix))


def assert_workflow(doc: dict) -> None:
    on = _on(doc)
    assert set(on) == {'push', 'workflow_dispatch'}, sorted(on)
    assert on['push'] == {'tags': ['v*']}, 'tags only: never on a branch push'
    assert 'concurrency' not in doc
    jobs = doc['jobs']
    assert set(jobs) == {'occ', 'laptop', 'noocc', 'judge'}, sorted(jobs)

    occ = jobs['occ']
    assert matches(occ['runs-on']) == GATE_RUNNERS
    side = _step(occ, '8.0.1.2 full')['run']
    assert 'run.sh side 8.0.1.2 head head "$OCC_VENV"\n' in side
    assert 'run.sh gap 8.0.1.2' in side
    summary = _step(occ, 'Summary')
    assert '--tier release --absolute' in summary['run'] and summary['if'] == 'always()'
    red = _step(occ, 'Red unless')
    assert red['if'] == 'always()' and '[[ "$STATUS" == pass ]]' in red['run']
    tools = _step(occ, 'Release tools')
    assert 'if' not in tools and tools['run'] == (
        'bash head/ci/release_tools.sh head "$RUNNER_TEMP/release-tools" '
        '"$OCC_GATE_ROOT/bin/micromamba-2.0.5/micromamba"')
    extras = _step(occ, 'Release extras')
    assert extras['id'] == 'extras' and 'if' not in extras, 'a failed install stops the job'
    run = extras['run']
    assert '-c head/ci/constraints-qt.txt' in run and '-e "head[dev,ui]"' in run
    assert '-r head/ci/release_extras.txt' in run
    assert 'import OCC, PyQt6.QtWidgets, OpenGL, pypdfium2, cairosvg, pypdf, osqp, jax;' in run
    names = [s.get('name', '') for s in occ['steps']]
    order = [next(i for i, n in enumerate(names) if n.startswith(prefix))
             for prefix in ('Locked env', 'Release extras', 'Release tools', '8.0.1.2 full', 'Collect every', 'Pure tier',
                           'Upload junit')]
    assert order == sorted(order), ('extras go in before the occ side: occ tests need them', names)
    collect = _step(occ, 'Collect every test')
    assert "steps.extras.outcome == 'success'" in collect['if']
    assert '-m pytest tests --collect-only -q --run-scale' in collect['run']
    assert '> "$OUT/manifest.txt"' in collect['run']
    pure = _step(occ, 'Pure tier')
    assert "steps.extras.outcome == 'success'" in pure['if'] and '!cancelled()' in pure['if']
    run = pure['run']
    assert f'-m "{PURE_EXPR}" --run-scale' in run
    assert '60m "$OCC_VENV/bin/python" -m pytest tests' in run
    assert '--junitxml="$OUT/pure.xml"' in run and '-o junit_family=xunit1' in run
    assert 'no:pytest-qt' not in run, 'pure tests import Qt offscreen'
    assert pure['env']['QT_QPA_PLATFORM'] == 'offscreen'
    upload = _step(occ, 'Upload junit')
    assert upload['with']['path'] == '${{ runner.temp }}/occ-gate/'
    assert upload['with']['name'] == 'release-occ-${{ github.sha }}-attempt${{ github.run_attempt }}'

    lap = jobs['laptop']
    assert lap['runs-on'] == ['self-hosted', 'linux', 'gpu']
    assert _step(lap, 'Runner kind')['run'] == 'bash head/ci/runner_kind.sh laptop'
    assert _step(lap, 'Locked env')['run'] == 'bash head/ci/occ-gate/prep.sh head', '8.0.1.2 on the laptop too'
    lx = _step(lap, 'Release extras')['run']
    assert '-r head/ci/release_extras.txt' in lx and "'jax[cuda12]==0.10.0'" in lx
    assert 'jax.devices()' in lx
    tier = _step(lap, 'Laptop tiers')
    assert "steps.extras.outcome == 'success'" in tier['if']
    run = tier['run']
    assert f'-m "{LAPTOP_EXPR}" --run-scale' in run
    assert 'command -v latexmk || {' in run and 'exit 1; }' in run
    assert '--timeout 900' in run and '--max-worker-restart 5' in run
    assert '--junitxml="$OUT/laptop.xml"' in run and 'exit "$rc"' in run
    up = _step(lap, 'Upload junit')
    assert up['if'] == 'always()' and up['with']['path'] == '${{ runner.temp }}/release-laptop/'

    noocc = jobs['noocc']
    assert noocc['runs-on'] == ['self-hosted', 'linux', 'cpu'], 'never a gate runner'
    assert noocc['timeout-minutes'] <= 20
    assert 'needs' not in noocc, 'runs in parallel with the occ and laptop shards'
    venv = _step(noocc, 'Python-only job venv')
    assert venv['run'] == "bash ci/setup_job_venv.sh -e '.[dev]'"
    assert venv['env']['KF_BOOTSTRAP_PYTHON'] == '${{ steps.python.outputs.python-path }}'
    blob = json.dumps(noocc)
    for banned in ('prep.sh', 'OCC_VENV', 'micromamba', 'conda', 'pythonocc-core', 'release_extras'):
        assert banned not in blob, banned
    run = _step(noocc, 'No-OCC shard')['run']
    assert ('"$RUNNER_TEMP/kf-venv/bin/python" ci/no_occ_shard.py run --list ci/no_occ_tests.txt' in run
            and '--junit "$RUNNER_TEMP/release-noocc/noocc.xml"' in run)
    assert 'set -uo pipefail' in run and '| tee ' in run
    up = _step(noocc, 'Upload junit')
    assert up['if'] == 'always()' and up['with']['path'] == '${{ runner.temp }}/release-noocc/'

    judge = jobs['judge']
    assert judge['needs'] == ['occ', 'laptop', 'noocc'] and judge['if'] == '${{ always() }}'
    assert judge['runs-on'] == ['self-hosted', 'linux', 'cpu']
    assert judge['permissions'] == {'contents': 'read', 'issues': 'read'}, 'waiver issues are read'
    assert _step(judge, 'Judge')['env']['GITHUB_TOKEN'] == '${{ github.token }}'
    for prefix, name in (('Download the occ', 'release-occ-'), ('Download the laptop', 'release-laptop-'),
                         ('Download the no-OCC', 'release-noocc-')):
        step = _step(judge, prefix)
        assert step['continue-on-error'] is True and step['with']['name'].startswith(name)
    run = _step(judge, 'Judge')['run']
    for needle in ('ci/release_judge.py --repo "$GITHUB_REPOSITORY"',
                   '--junit occ=shards/occ/8.0.1.2/head.xml --junit occ=shards/occ/8.0.1.2/head_gap.xml',
                   '--junit pure=shards/occ/pure.xml --junit laptop=shards/laptop/laptop.xml',
                   '--junit noocc=shards/noocc/noocc.xml',
                   '--expect occ --expect pure --expect laptop --expect noocc',
                   '--manifest shards/occ/manifest.txt',
                   '--allowlist ci/release_skip_allowlist.txt',
                   '--pinned ci/release_pinned_outputs.txt',
                   'exit "$rc"'):
        assert needle in run, needle


def test_the_workflow():
    assert_workflow(_load())


def test_the_header_states_the_ruling():
    text = WORKFLOW.read_text(encoding='utf-8')
    for needle in ('release "goldens" means the FULL', 'ci/release_skip_allowlist.txt', '8.0.1.2', '--run-scale'):
        assert needle in text, needle
    assert 'hardware.yml' not in re.sub(r'#.*', '', text), 'no dispatch of hardware.yml any more'


def test_each_workflow_mutant_fails_the_pin():
    doc = _load()

    def dies(mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            assert_workflow(trial)
        except (AssertionError, KeyError, TypeError, StopIteration, AttributeError, IndexError, ValueError):
            return
        raise AssertionError('mutant survived')

    def edit(job, prefix, old, new, key='run'):
        def mutate(t):
            step = _step(t['jobs'][job], prefix)
            assert old in step[key], old
            step[key] = step[key].replace(old, new)
        return mutate

    j = lambda t, n: t['jobs'][n]  # noqa: E731
    dies(lambda t: _on(t).pop('workflow_dispatch'))
    dies(lambda t: _on(t).__setitem__('push', {'branches': ['main']}))
    dies(lambda t: t['jobs'].pop('laptop'))
    dies(lambda t: t['jobs'].pop('judge'))
    dies(lambda t: j(t, 'occ').__setitem__('runs-on', ['self-hosted', 'linux', 'cpu']))
    dies(edit('occ', 'Summary', ' --absolute', ''))
    dies(edit('occ', 'Red unless', '[[ "$STATUS" == pass ]]', 'true'))
    dies(edit('occ', 'Release extras', ' -r head/ci/release_extras.txt', ''))
    dies(edit('occ', 'Release extras', '"head[dev,ui]"', '"head[dev]"'))
    dies(edit('occ', 'Collect every', ' --run-scale', ''))
    dies(edit('occ', 'Pure tier', 'not occ and not (display or ', 'not ('))
    dies(edit('occ', 'Pure tier', ' or xdist_group)', ')'))
    dies(edit('occ', 'Pure tier', ' --run-scale', ''))
    dies(edit('occ', 'Pure tier', '60m "$OCC_VENV', '"$OCC_VENV'))
    dies(edit('occ', 'Pure tier', ' -p no:cacheprovider', ' -p no:pytest-qt -p no:cacheprovider'))
    dies(lambda t: _step(j(t, 'occ'), 'Pure tier').__setitem__('if', 'false'))
    dies(lambda t: _step(j(t, 'occ'), 'Release extras').__setitem__('if', '${{ !cancelled() }}'))
    dies(lambda t: j(t, 'occ')['steps'].insert(5, j(t, 'occ')['steps'].pop(
        next(i for i, s in enumerate(j(t, 'occ')['steps']) if s.get('name', '').startswith('Release extras')))))
    dies(lambda t: j(t, 'occ')['steps'].insert(3, j(t, 'occ')['steps'].pop(
        next(i for i, s in enumerate(j(t, 'occ')['steps']) if s.get('name', '').startswith('Pure tier')))))
    dies(lambda t: j(t, 'laptop').__setitem__('runs-on', ['self-hosted', 'linux', 'kf-hw-quick']))
    dies(edit('laptop', 'Runner kind', 'runner_kind.sh laptop', 'runner_kind.sh'))
    dies(edit('laptop', 'Locked env', 'prep.sh head', 'prep.sh head && true'))
    dies(edit('laptop', 'Laptop tiers', 'display or gpu or latex or timing or xdist_group', 'gpu or latex or timing or xdist_group'))
    dies(edit('laptop', 'Laptop tiers', 'or timing or xdist_group"', '"'))
    dies(edit('laptop', 'Laptop tiers', 'command -v latexmk || {', 'command -v latexmk && {'))
    dies(edit('laptop', 'Laptop tiers', ' --timeout 900', ''))
    dies(edit('laptop', 'Laptop tiers', 'exit "$rc"', 'exit 0'))
    dies(edit('laptop', 'Release extras', "'jax[cuda12]==0.10.0'", 'jax'))
    dies(lambda t: _step(j(t, 'laptop'), 'Upload junit').__setitem__('if', 'success()'))
    dies(lambda t: j(t, 'judge').__setitem__('if', '${{ success() }}'))
    dies(lambda t: j(t, 'judge')['permissions'].pop('issues'))
    dies(lambda t: _step(j(t, 'judge'), 'Judge')['env'].pop('GITHUB_TOKEN'))
    dies(edit('judge', 'Judge', ' --repo "$GITHUB_REPOSITORY"', ''))
    dies(lambda t: j(t, 'occ')['steps'].remove(_step(j(t, 'occ'), 'Release tools')))
    dies(lambda t: _step(j(t, 'occ'), 'Release tools').__setitem__('if', '${{ !cancelled() }}'))
    dies(edit('occ', 'Release tools', 'release_tools.sh head', 'release_tools.sh head || true;'))
    dies(lambda t: j(t, 'judge').__setitem__('needs', ['occ']))
    dies(lambda t: _step(j(t, 'judge'), 'Download the laptop').pop('continue-on-error'))
    dies(edit('judge', 'Judge', ' --expect laptop', ''))
    dies(edit('judge', 'Judge', ' --junit pure=shards/occ/pure.xml', ''))
    dies(edit('judge', 'Judge', '--manifest shards/occ/manifest.txt', ''))
    dies(edit('judge', 'Judge', '--allowlist ci/release_skip_allowlist.txt', '--allowlist /dev/null'))
    dies(edit('judge', 'Judge', '--pinned ci/release_pinned_outputs.txt', '--pinned /dev/null'))
    dies(edit('judge', 'Judge', 'exit "$rc"', 'exit 0'))
    # The no-OCC shard (Lead 2026-09-29 06:26 CT): must run, never on a gate runner.
    dies(lambda t: t['jobs'].pop('noocc'))
    dies(lambda t: j(t, 'noocc').__setitem__('runs-on', ['self-hosted', 'linux', 'kf-occ-gate']))
    dies(lambda t: j(t, 'noocc').__setitem__('needs', 'occ'))
    dies(edit('noocc', 'Python-only job venv', "'.[dev]'", "'.[dev,export]'"))
    dies(lambda t: j(t, 'noocc')['steps'].insert(2, {'name': 'x', 'run': 'bash ci/occ-gate/prep.sh head'}))
    dies(edit('noocc', 'No-OCC shard', '--list ci/no_occ_tests.txt', '--list /dev/null'))
    dies(edit('noocc', 'No-OCC shard', 'set -uo pipefail', 'set -u'))
    dies(lambda t: _step(j(t, 'noocc'), 'Upload junit').__setitem__('if', 'success()'))
    dies(lambda t: j(t, 'judge').__setitem__('needs', ['occ', 'laptop']))
    dies(edit('judge', 'Judge', ' --expect noocc', ''))
    dies(edit('judge', 'Judge', '--junit noocc=shards/noocc/noocc.xml', ''))
    dies(lambda t: _step(j(t, 'judge'), 'Download the no-OCC').pop('continue-on-error'))
