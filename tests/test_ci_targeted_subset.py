"""
tests/test_ci_targeted_subset.py
================================
Pin for ci.yml's targeted job.

The list lives in ``tests/ci_targeted_subset.py``. This file checks
four things: every listed file exists, ``ci.yml`` runs that tuple on
the self-hosted runner, every test that reads a path outside
``hardware.yml``'s allowlist is on the list, and each node on
``TARGETED_DESELECT`` is left out of the targeted run while
``hardware.yml`` still collects it.
"""

from __future__ import annotations

import copy
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.ci_targeted_subset import (
    TARGETED_DESELECT,
    TARGETED_SUBSET,
    outside_reading_test_files,
    scan_source,
    targeted_pytest_args,
)
from tests.test_hardware_path_filter import collects


REPO = Path(__file__).resolve().parent.parent
CI = REPO / '.github' / 'workflows' / 'ci.yml'
HARDWARE = REPO / '.github' / 'workflows' / 'hardware.yml'

#: The load-flaky timing node (``refit_ms`` against ``compile_ms`` and
#: ``bvh_build_ms``). Named here so a rename in the GPU seat's file
#: fails these pins instead of leaving a dead ``--deselect``.
TIMING_FILE = 'tests/test_gl_render_benchmark.py'
TIMING_NODE = (
    TIMING_FILE + '::TestTheScaleSuite::'
    'test_one_thousand_brackets_report_cpu_times'
)
THREEFOLD_NODE = (
    TIMING_FILE + '::TestTheScaleSuite::'
    'test_a_threefold_refit_still_fails_the_cpu_budget'
)


def test_every_listed_file_exists():
    missing = [rel for rel in TARGETED_SUBSET if not (REPO / rel).is_file()]
    assert missing == []


def test_the_list_is_sorted_and_unique():
    assert list(TARGETED_SUBSET) == sorted(TARGETED_SUBSET)
    assert len(TARGETED_SUBSET) == len(set(TARGETED_SUBSET))


def test_the_scan_flags_a_directory_name_loop_that_rglobs():
    """``test_sketch_point_arguments`` walks docs/, spikes/ and tools/
    with ``base.rglob('*')`` inside ``for directory in (...)``.
    """
    from tests.ci_targeted_subset import _scan_file

    hits = _scan_file(REPO, REPO / 'tests' / 'test_sketch_point_arguments.py')
    assert 'docs/_walk' in hits
    assert 'spikes/_walk' in hits
    assert 'tools/_walk' in hits
    assert 'examples/_walk' not in hits
    assert 'tests/test_sketch_point_arguments.py' in outside_reading_test_files(REPO)


def test_every_outside_reader_is_listed():
    """A new test that opens docs/, README, ci.yml, fem/, spikes/ and
    is not added here fails. The scan is ``outside_reading_test_files``.
    """
    found = outside_reading_test_files(REPO)
    missing = sorted(set(found) - set(TARGETED_SUBSET))
    extra = sorted(set(TARGETED_SUBSET) - set(found))
    assert missing == [], missing
    assert extra == [], extra


def test_a_string_argument_helper_that_reads_readme_is_flagged():
    """``helper('README.md')`` is a read. ``os.walk`` is the pattern
    this scan does not model: a walk that never calls ``read_text``,
    ``rglob`` or ``glob`` on a resolved path stays invisible.
    """
    source = (
        'from pathlib import Path\n'
        'ROOT = Path(__file__).resolve().parent.parent\n'
        '\n'
        'def helper(rel):\n'
        '    return (ROOT / rel).read_text()\n'
        '\n'
        'def test_pin():\n'
        '    helper("README.md")\n'
    )
    hits = scan_source(REPO, 'tests/test_synthetic.py', source)
    assert 'README.md' in hits


def _load_ci():
    try:
        import yaml
    except ImportError:
        pytest.fail(
            "PyYAML is missing from this env. It is in setup.py's dev extra: "
            "python -m pip install -e '.[dev]'",
            pytrace=False,
        )
    text = CI.read_text(encoding='utf-8')
    return text, yaml.safe_load(text)


def _named_step(job: dict, name: str) -> dict:
    for step in job['steps']:
        if step.get('name') == name:
            return step
    raise AssertionError(name)


def _active_shell(run: str) -> str:
    """Drop unquoted ``#`` comments. ``true  # exit 1`` is not an exit."""
    lines: list[str] = []
    for line in run.splitlines():
        out: list[str] = []
        quote: str | None = None
        i = 0
        while i < len(line):
            ch = line[i]
            if quote is not None:
                out.append(ch)
                if ch == quote:
                    quote = None
                elif quote == '"' and ch == '\\' and i + 1 < len(line):
                    out.append(line[i + 1])
                    i += 2
                    continue
                i += 1
                continue
            if ch in ("'", '"'):
                quote = ch
                out.append(ch)
                i += 1
                continue
            if ch == '#' and (not out or out[-1] in ' \t;'):
                break
            out.append(ch)
            i += 1
        lines.append(''.join(out).rstrip())
    return '\n'.join(lines)


_QT_IMPORT = (
    'if ! "$RUNNER_TEMP/kf-venv/bin/python" -c '
    "'import PyQt6.QtWidgets, PyQt6.Qsci'; then"
)


def _qt_import_command(run: str) -> str:
    """The interpreter ``-c`` line, not the ``::error::`` text that quotes it."""
    found = [
        line.strip()
        for line in _active_shell(run).splitlines()
        if '-c ' in line and 'kf-venv/bin/python' in line
    ]
    assert found == [_QT_IMPORT], found
    return found[0]


def assert_ci_workflow(doc: dict) -> None:
    """Structural pin. Whole-file text search misses a change to one job."""
    secrets = doc['jobs']['secrets']
    targeted = doc['jobs']['targeted']
    assert secrets['runs-on'] == ['self-hosted', 'linux', 'cpu']
    assert secrets['steps'][0]['uses'] == 'actions/checkout@v5'
    assert targeted['runs-on'] == ['self-hosted', 'linux', 'cpu']
    assert targeted['timeout-minutes'] == 8
    # Draft + same-repo fork guard (tests/test_ci_triggers.py).
    assert targeted.get('if') == (
        "(github.event_name != 'pull_request' || "
        "github.event.pull_request.draft == false) && "
        "(github.event_name != 'pull_request' || "
        "github.event.pull_request.head.repo.full_name == github.repository)")
    assert 'continue-on-error' not in targeted
    assert targeted['steps'][0]['uses'] == 'actions/checkout@v5'
    for step in targeted['steps']:
        assert 'continue-on-error' not in step
        if step.get('name') == 'Remove job-local venv':
            assert step.get('if') == 'always()'
            continue
        if step.get('name') == 'Record Qt and PyOpenGL versions':
            assert step.get('id') == 'record'
            assert step.get('if') == (
                "${{ !cancelled() && steps.install.outcome == 'success' }}"
            )
            continue
        if step.get('name') == 'Cache pinned tool tarballs':
            assert step.get('if') == "runner.environment == 'github-hosted'"
            assert str(step.get('uses', '')).startswith('actions/cache@')
            key = str((step.get('with') or {}).get('key', ''))
            assert '269b2c99e4db15b242bf01832f4fea1e8f1a664f273cff519393f296e9820b41' in key
            continue
        assert 'if' not in step
    _named_step(targeted, 'Cache pinned tool tarballs')
    secrets_cache = _named_step(secrets, 'Cache pinned tool tarballs')
    assert secrets_cache.get('if') == "runner.environment == 'github-hosted'"
    assert str(secrets_cache.get('uses', '')).startswith('actions/cache@')
    secrets_key = str((secrets_cache.get('with') or {}).get('key', ''))
    assert '269b2c99e4db15b242bf01832f4fea1e8f1a664f273cff519393f296e9820b41' in secrets_key
    assert '${{ env.GITLEAKS_SHA256 }}' in secrets_key
    run = _named_step(targeted, 'Targeted subset')['run']
    assert '"${cleaned[@]}"' in run
    # The argv carries --deselect lines. It must come from
    # targeted_pytest_args, and must not follow a ``--``.
    assert 'targeted_pytest_args()' in _active_shell(run)
    assert 'print("\\n".join(TARGETED_SUBSET))' not in run
    assert '-- "${cleaned[@]}"' not in run
    assert 'pytest tests' not in run
    # The venv interpreter's ``-m pytest`` is the interpreter flag.
    # A marker is a second ``-m`` (QA's ``-m 'not display'``).
    venv_pytest = '"$RUNNER_TEMP/kf-venv/bin/python" -m pytest'
    assert venv_pytest in run
    assert '-m' not in run.replace(venv_pytest, 'pytest', 1)
    assert '-n 8' in run
    assert '-n auto' not in run
    assert 'no:cacheprovider' in run
    assert 'TARGETED_SUBSET is empty' in run
    env = _named_step(targeted, 'Targeted subset')['env']
    assert env['QT_QPA_PLATFORM'] == 'offscreen'
    install_step = _named_step(targeted, 'Install kenforma and the test tools')
    assert install_step.get('id') == 'install'
    install = install_step['run']
    assert 'ci/setup_job_venv.sh' in install
    assert "-e '.[dev,ui]'" in install
    assert '-c ci/constraints-qt.txt' in install
    record = _named_step(targeted, 'Record Qt and PyOpenGL versions')
    assert (
        '"$RUNNER_TEMP/kf-venv/bin/python" ci/record_qt_pins.py '
        'ci/constraints-qt.txt'
    ) in record['run']
    require = _named_step(targeted, 'Require PyQt6.QtWidgets')
    names = [step.get('name') for step in targeted['steps']]
    assert names.index('Require PyQt6.QtWidgets') < names.index('Targeted subset')
    require_run = require['run']
    active = _active_shell(require_run)
    _qt_import_command(require_run)
    assert '::error::import PyQt6.QtWidgets, PyQt6.Qsci failed in the job venv' in active
    assert 'include-system-site-packages' in active
    assert 'pyvenv.cfg' in active
    assert 'exit 1' in active
    assert '|| true' not in active
    assert '|| :' not in active
    assert '||:' not in active.replace(' ', '')
    assert 'pytest' not in active
    assert (require.get('env') or {}).get('QT_QPA_PLATFORM') == 'offscreen'
    setup = (REPO / 'ci' / 'setup_job_venv.sh').read_text(encoding='utf-8')
    assert 'conda activate "$KF_CONDA_ENV"' in setup
    assert '--no-user' in setup
    # PyYAML 1.1 reads the bare key ``on`` as True.
    trigger = doc.get('on', doc.get(True))
    pull_request = trigger['pull_request']
    assert pull_request is None or 'paths' not in pull_request
    assert pull_request is None or 'paths-ignore' not in pull_request
    # The live allowlist cases skip unless gitleaks is on PATH. The
    # secret-scan job is where that binary exists.
    names = [step.get('name') for step in secrets['steps']]
    assert names.index('Allowlist regression') > names.index('Install gitleaks')
    allow = _named_step(secrets, 'Allowlist regression')['run']
    assert 'export PATH="$PWD:$PATH"' in allow
    assert 'tests/test_gitleaks_allowlist.py' in allow
    assert '"$RUNNER_TEMP/kf-venv/bin/python" -m pytest' in allow


def test_ci_yml_runs_the_list_on_the_self_hosted_runner():
    text, doc = _load_ci()
    assert 'tests.ci_targeted_subset' in text
    assert 'TARGETED_SUBSET' in text
    assert 'name: targeted subset (self-hosted)' in text
    # Unfiltered, including comments. A docs-only pull request still
    # runs gitleaks and this subset.
    assert 'paths:' not in text
    assert 'paths-ignore:' not in text
    assert_ci_workflow(doc)


def test_the_parsed_pin_kills_the_review_mutants():
    """The mutants that survived a whole-file text search."""
    _, doc = _load_ci()

    def dies(mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            assert_ci_workflow(trial)
        except AssertionError:
            return
        raise AssertionError('mutant survived')

    def targeted_run(trial) -> dict:
        return _named_step(trial['jobs']['targeted'], 'Targeted subset')

    dies(lambda trial: trial['jobs']['targeted'].__setitem__(
        'runs-on', ['ubuntu-latest']))
    dies(lambda trial: targeted_run(trial).__setitem__(
        'run', targeted_run(trial)['run'].replace('"${cleaned[@]}"', 'tests')))
    dies(lambda trial: trial['jobs']['targeted'].__setitem__('if', False))
    # The pre-exclusion line: the files only, so no --deselect reaches pytest.
    dies(lambda trial: targeted_run(trial).__setitem__(
        'run', targeted_run(trial)['run'].replace(
            'import targeted_pytest_args; print("\\n".join(targeted_pytest_args()))',
            'import TARGETED_SUBSET; print("\\n".join(TARGETED_SUBSET))')))
    dies(lambda trial: targeted_run(trial).__setitem__(
        'run', targeted_run(trial)['run'].replace(
            '"${cleaned[@]}"', '-- "${cleaned[@]}"')))
    dies(lambda trial: trial['jobs']['targeted'].__setitem__(
        'continue-on-error', True))
    dies(lambda trial: targeted_run(trial).__setitem__(
        'run', targeted_run(trial)['run'].replace(
            'pytest -q', "pytest -q -m 'not display'", 1)))
    dies(lambda trial: trial['jobs']['secrets'].__setitem__(
        'runs-on', ['ubuntu-latest']))
    dies(lambda trial: trial['jobs']['targeted'].__setitem__(
        'steps', [
            step for step in trial['jobs']['targeted']['steps']
            if step.get('name') != 'Cache pinned tool tarballs'
        ]))
    dies(lambda trial: trial['jobs']['secrets'].__setitem__(
        'steps', [
            step for step in trial['jobs']['secrets']['steps']
            if step.get('name') != 'Cache pinned tool tarballs'
        ]))
    dies(lambda trial: _named_step(
        trial['jobs']['secrets'], 'Allowlist regression').__setitem__(
        'run', 'python -m pytest tests/test_repo_path_length.py'))
    dies(lambda trial: _named_step(
        trial['jobs']['targeted'],
        'Install kenforma and the test tools').__setitem__(
        'run', "bash ci/setup_job_venv.sh -e '.[dev]'\n"))
    dies(lambda trial: _named_step(
        trial['jobs']['targeted'],
        'Install kenforma and the test tools').__setitem__(
        'run', "bash ci/setup_job_venv.sh -e '.[dev,ui]'\n"))
    dies(lambda trial: trial['jobs']['targeted'].__setitem__(
        'steps', [
            step for step in trial['jobs']['targeted']['steps']
            if step.get('name') != 'Record Qt and PyOpenGL versions'
        ]))
    dies(lambda trial: _named_step(
        trial['jobs']['targeted'],
        'Install kenforma and the test tools').__setitem__('id', None))
    dies(lambda trial: trial['jobs']['targeted'].__setitem__(
        'steps', [
            step for step in trial['jobs']['targeted']['steps']
            if step.get('name') != 'Require PyQt6.QtWidgets'
        ]))
    def require_run_of(trial) -> str:
        return _named_step(
            trial['jobs']['targeted'], 'Require PyQt6.QtWidgets')['run']

    dies(lambda trial: _named_step(
        trial['jobs']['targeted'], 'Require PyQt6.QtWidgets').__setitem__(
        'run', require_run_of(trial).replace('::error::', '::notice::')))
    # Q9 / Q9b: the ::error:: text still says QtWidgets, the -c line does not.
    dies(lambda trial: _named_step(
        trial['jobs']['targeted'], 'Require PyQt6.QtWidgets').__setitem__(
        'run', require_run_of(trial).replace(
            "-c 'import PyQt6.QtWidgets, PyQt6.Qsci'",
            "-c 'import PyQt6'",
        )))
    dies(lambda trial: _named_step(
        trial['jobs']['targeted'], 'Require PyQt6.QtWidgets').__setitem__(
        'run', require_run_of(trial).replace(
            "-c 'import PyQt6.QtWidgets, PyQt6.Qsci'",
            "-c 'import PyQt6.QtCore'",
        )))
    # Q3e: exit 1 survives only as a comment.
    dies(lambda trial: _named_step(
        trial['jobs']['targeted'], 'Require PyQt6.QtWidgets').__setitem__(
        'run', require_run_of(trial).replace('exit 1', 'true  # exit 1')))
    # Q3f: the failure is echoed and then swallowed.
    dies(lambda trial: _named_step(
        trial['jobs']['targeted'], 'Require PyQt6.QtWidgets').__setitem__(
        'run', (
            '"$RUNNER_TEMP/kf-venv/bin/python" -c '
            "'import PyQt6.QtWidgets, PyQt6.Qsci'"
            ' || echo "::error::import PyQt6.QtWidgets, PyQt6.Qsci failed'
            ' exit 1" || :\n'
        )))


def _write_fake_venv(
    runner_temp: Path,
    *,
    widgets: str,
    qsci: str,
    cfg: str | None,
) -> None:
    """A venv whose python is the system interpreter plus a stub PyQt6.

    Execing the real test interpreter would import the installed PyQt6
    and hide a guard that no longer names QtWidgets.
    """
    site = runner_temp / 'kf-venv' / 'site'
    package = site / 'PyQt6'
    package.mkdir(parents=True)
    (package / '__init__.py').write_text('', encoding='utf-8')
    (package / 'QtWidgets.py').write_text(widgets, encoding='utf-8')
    (package / 'Qsci.py').write_text(qsci, encoding='utf-8')
    bindir = runner_temp / 'kf-venv' / 'bin'
    bindir.mkdir()
    python_bin = shutil.which('python3')
    assert python_bin
    wrapper = bindir / 'python'
    wrapper.write_text(
        '#!/bin/sh\n'
        f'export PYTHONPATH="{site}${{PYTHONPATH:+:$PYTHONPATH}}"\n'
        f'exec {python_bin} "$@"\n',
        encoding='utf-8',
    )
    wrapper.chmod(0o755)
    if cfg is not None:
        (runner_temp / 'kf-venv' / 'pyvenv.cfg').write_text(cfg, encoding='utf-8')


_HEALTHY_CFG = (
    'home = /usr/bin\n'
    'include-system-site-packages = false\n'
    'version = 3.12.3\n'
)
_SYSTEM_SITE_CFG = (
    'home = /usr/bin\n'
    'include-system-site-packages = true\n'
    'version = 3.12.3\n'
)
_QT_611 = "raise ImportError(\"version 'Qt_6.11' not found\")\n"


def _run_guard(script: str, runner_temp: Path) -> subprocess.CompletedProcess[str]:
    """Match Actions' ``bash --noprofile --norc -eo pipefail``."""
    env = os.environ.copy()
    env['RUNNER_TEMP'] = str(runner_temp)
    env['QT_QPA_PLATFORM'] = 'offscreen'
    return subprocess.run(
        ['bash', '--noprofile', '--norc', '-eo', 'pipefail', '-c', script],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_qt_guard_exits_on_the_laptop_import_error(tmp_path: Path):
    """Run the step's own script. A comment or ``|| :`` must not count as failure."""
    _, doc = _load_ci()
    script = _named_step(
        doc['jobs']['targeted'], 'Require PyQt6.QtWidgets')['run']
    healthy = tmp_path / 'healthy'
    broken = tmp_path / 'broken'
    qsci_broken = tmp_path / 'qsci'
    system_site = tmp_path / 'system-site'
    missing_cfg = tmp_path / 'missing-cfg'
    _write_fake_venv(healthy, widgets='', qsci='', cfg=_HEALTHY_CFG)
    _write_fake_venv(broken, widgets=_QT_611, qsci='', cfg=_HEALTHY_CFG)
    _write_fake_venv(
        qsci_broken,
        widgets='',
        qsci="raise ImportError('Qsci broken')\n",
        cfg=_HEALTHY_CFG,
    )
    _write_fake_venv(system_site, widgets='', qsci='', cfg=_SYSTEM_SITE_CFG)
    _write_fake_venv(missing_cfg, widgets='', qsci='', cfg=None)

    good = _run_guard(script, healthy)
    assert good.returncode == 0, good.stdout + good.stderr

    bad = _run_guard(script, broken)
    assert bad.returncode == 1, bad.stdout + bad.stderr
    assert '::error::' in bad.stdout
    assert "Qt_6.11" in bad.stderr

    for root in (qsci_broken, system_site, missing_cfg):
        failed = _run_guard(script, root)
        assert failed.returncode == 1, (root.name, failed.stdout, failed.stderr)
        assert '::error::' in failed.stdout

    # Q3e and Q3f still print a failure and still contain the text ``exit 1``.
    # They must not be treated as a failing step.
    q3e = script.replace('exit 1', 'true  # exit 1')
    commented = _run_guard(q3e, broken)
    assert commented.returncode == 0, commented.stdout + commented.stderr
    q3f = (
        '"$RUNNER_TEMP/kf-venv/bin/python" -c '
        "'import PyQt6.QtWidgets, PyQt6.Qsci'"
        ' || echo "::error::import PyQt6.QtWidgets, PyQt6.Qsci failed exit 1" || :\n'
    )
    swallowed = _run_guard(q3f, broken)
    assert swallowed.returncode == 0, swallowed.stdout + swallowed.stderr
    assert 'exit 1' in q3f


def test_the_module_collects_without_pyyaml():
    proc = subprocess.run(
        [sys.executable, '-c',
         "import sys; sys.modules['yaml'] = None; import tests.test_ci_targeted_subset"],
        cwd=REPO, capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr


# ── TARGETED_DESELECT: out of targeted, still in hardware ───────────────


def _pytest(*args: str) -> subprocess.CompletedProcess[str]:
    """A serial collect-only run from the repo root, as the jobs run it."""
    env = os.environ.copy()
    env.setdefault('QT_QPA_PLATFORM', 'offscreen')
    return subprocess.run(
        [sys.executable, '-m', 'pytest', '--collect-only', '-q',
         '-p', 'no:cacheprovider', '-p', 'no:xdist', *args],
        cwd=REPO, env=env, capture_output=True, text=True, check=False,
    )


def _selected_by(node: str, args: tuple[str, ...]) -> bool:
    """Would a pytest run over ``args`` run ``node``?

    A file argument selects its nodes. ``--deselect`` drops a node whose
    id starts with the given prefix, which is pytest's own rule
    (``_pytest.main.pytest_collection_modifyitems``).
    ``test_real_pytest_agrees_on_the_timing_node`` checks this against
    a real collection.
    """
    files = [arg for arg in args if not arg.startswith('-')]
    prefixes = tuple(
        arg.split('=', 1)[1] for arg in args if arg.startswith('--deselect=')
    )
    listed = any(node == f or node.startswith(f + '::') for f in files)
    return listed and not node.startswith(prefixes)


def assert_docs_only_run_leaves_out_the_timing_node(
    args: tuple[str, ...],
) -> None:
    """What a docs-only pull request runs in ``ci.yml``.

    The docs ``tests/test_gl_render_benchmark.py`` reads are outside
    ``hardware.yml``'s allowlist, so a pull request touching only them
    wakes ci.yml alone. ci.yml has no paths filter and does not read the
    diff (``assert_ci_workflow``), so that run is ``args`` whichever docs
    changed. The file stays on it for its doc pins; the timing node does
    not run.
    """
    from tests.ci_targeted_subset import _scan_file

    reads = _scan_file(REPO, REPO / TIMING_FILE)
    docs = sorted(rel for rel in reads if rel.startswith('docs/'))
    assert docs, reads
    assert not any(collects(rel) for rel in docs), docs
    assert TIMING_FILE in args
    assert not _selected_by(TIMING_NODE, args), args
    assert not _selected_by(THREEFOLD_NODE, args), args
    # A sibling in the same class, which reads no clock, still runs.
    sibling = TIMING_FILE + '::TestTheScaleSuite::test_the_choice_is_offered'
    assert _selected_by(sibling, args)


def test_the_deselect_list_is_sorted_node_ids_in_listed_files():
    assert list(TARGETED_DESELECT) == sorted(set(TARGETED_DESELECT))
    for node in TARGETED_DESELECT:
        path, sep, _rest = node.partition('::')
        assert sep, node
        assert path in TARGETED_SUBSET, node
    assert TIMING_NODE in TARGETED_DESELECT
    assert THREEFOLD_NODE in TARGETED_DESELECT


def test_the_args_are_the_files_then_one_deselect_per_node():
    args = targeted_pytest_args()
    assert args[:len(TARGETED_SUBSET)] == TARGETED_SUBSET
    assert args[len(TARGETED_SUBSET):] == tuple(
        f'--deselect={node}' for node in TARGETED_DESELECT)


def test_an_empty_list_still_trips_the_workflow_guard(monkeypatch):
    """A lone ``--deselect`` would make pytest collect all of tests/."""
    import tests.ci_targeted_subset as subset

    monkeypatch.setattr(subset, 'TARGETED_SUBSET', ())
    assert subset.targeted_pytest_args() == ()


def test_a_docs_only_pr_does_not_run_the_timing_node():
    assert_docs_only_run_leaves_out_the_timing_node(targeted_pytest_args())


def test_removing_the_exclusion_fails_the_docs_only_pin(monkeypatch):
    """The mutant: the pin above must go red without the entry."""
    import tests.ci_targeted_subset as subset

    monkeypatch.setattr(subset, 'TARGETED_DESELECT', ())
    with pytest.raises(AssertionError):
        assert_docs_only_run_leaves_out_the_timing_node(
            subset.targeted_pytest_args())


def test_real_pytest_agrees_on_the_timing_node():
    """The targeted args for the one file, collected by pytest itself."""
    args = [
        arg for arg in targeted_pytest_args()
        if arg == TIMING_FILE or arg.startswith('--deselect=' + TIMING_FILE)
    ]
    assert args[0] == TIMING_FILE
    proc = _pytest(*args)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    ids = {line.strip() for line in proc.stdout.splitlines()}
    assert TIMING_NODE not in ids
    assert THREEFOLD_NODE not in ids
    assert TIMING_FILE + '::TestTheScaleSuite::test_the_choice_is_offered' in ids
    assert '2 deselected' in proc.stdout, proc.stdout[-500:]


def _marker_expr(run: str, *, expected_count: int = 1) -> str:
    found = [
        line.strip()[len('-m "'):-len('" \\')]
        for line in run.splitlines()
        if line.strip().startswith('-m "') and line.strip().endswith('" \\')
    ]
    assert len(found) == expected_count, run
    assert len(set(found)) == 1, found
    return found[0]


def test_hardware_still_collects_the_timing_node():
    """quick/full -n 8 still *collect* these (no deselect, no not timing).

    Under ``-n 8`` they then SKIP via ``PYTEST_XDIST_WORKER``. Only
    full's isolated serial step runs them. Collection here is the
    half that must stay: neither step reads TARGETED_DESELECT.
    """
    try:
        import yaml
    except ImportError:
        pytest.fail(
            "PyYAML is missing from this env. It is in setup.py's dev extra: "
            "python -m pip install -e '.[dev]'",
            pytrace=False,
        )
    doc = yaml.safe_load(HARDWARE.read_text(encoding='utf-8'))
    quick = _named_step(doc['jobs']['quick-shard'], 'Pure-Python tier')['run']
    full = _named_step(doc['jobs']['full'], 'Pure-Python and occ tiers')['run']
    exprs = []
    # quick-shard has two mutually-exclusive affected/full branches (#4700);
    # both must carry the exact same marker expression.
    for run, count in ((quick, 2), (full, 1)):
        assert '-m pytest tests ' in run or (
            'scripts/shard_pytest_targets.py' in run and '--test-dir tests' in run
        )
        assert '--deselect' not in run
        assert 'ci_targeted_subset' not in run
        exprs.append(_marker_expr(run, expected_count=count))
    assert exprs[0] == 'not occ and not gpu and not display and not latex'
    both = ' and '.join(f'({expr})' for expr in exprs)
    proc = _pytest('-m', both, TIMING_NODE, THREEFOLD_NODE)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    ids = {line.strip() for line in proc.stdout.splitlines()}
    assert TIMING_NODE in ids, proc.stdout[-500:]
    assert THREEFOLD_NODE in ids, proc.stdout[-500:]
    assert 'deselected' not in proc.stdout, proc.stdout[-500:]


ISOLATED_STEP = 'Isolated paint and CPU-ratio timing'
_OLD_PAINT_ONLY_STEP = 'Isolated 50-dim paint timing'
_ISOLATED_STEP_MARKER = f'- name: {ISOLATED_STEP}'
_OLD_PAINT_ONLY_STEP_MARKER = f'- name: {_OLD_PAINT_ONLY_STEP}'


def _isolated_step_run(text: str) -> str:
    try:
        import yaml
    except ImportError:
        pytest.fail(
            "PyYAML is missing from this env. It is in setup.py's dev extra: "
            "python -m pip install -e '.[dev]'",
            pytrace=False,
        )
    doc = yaml.safe_load(text)
    job = doc['jobs'].get('laptop-display') or doc['jobs']['full']
    return str(_named_step(job, ISOLATED_STEP)['run'])


def assert_isolated_step_runs_cpu_ratio_nodes(text: str) -> None:
    """full's isolated step names both nodes and stays serial."""
    run = _isolated_step_run(text)
    assert TIMING_NODE in run
    assert THREEFOLD_NODE in run
    assert 'tests/test_ui_sketch_dimension_paint_timing.py' in run
    assert '-p no:xdist' in run
    assert '-p no:cacheprovider' in run
    assert ': "${KF_RUNNER_KIND:?set by the Runner kind step}"' in run


def test_hardware_full_isolated_step_runs_the_cpu_ratio_nodes():
    """full's isolated serial step is the only job that runs these pins."""
    assert_isolated_step_runs_cpu_ratio_nodes(
        HARDWARE.read_text(encoding='utf-8'))


def test_dropping_a_cpu_ratio_node_from_the_isolated_step_fails():
    text = HARDWARE.read_text(encoding='utf-8')
    for node in (TIMING_NODE, THREEFOLD_NODE):
        with pytest.raises(AssertionError):
            assert_isolated_step_runs_cpu_ratio_nodes(
                text.replace(node, '', 1))


def test_the_old_paint_only_step_name_fails_the_cpu_ratio_pin():
    text = HARDWARE.read_text(encoding='utf-8')
    assert _ISOLATED_STEP_MARKER in text
    assert _OLD_PAINT_ONLY_STEP_MARKER not in text
    with pytest.raises(AssertionError):
        assert_isolated_step_runs_cpu_ratio_nodes(
            text.replace(_ISOLATED_STEP_MARKER, _OLD_PAINT_ONLY_STEP_MARKER, 1))


def test_cpu_ratio_nodes_skip_when_xdist_worker_is_set():
    """quick ``-n 8`` collects then SKIPPED; only full's isolated step runs."""
    env = os.environ.copy()
    env.setdefault('QT_QPA_PLATFORM', 'offscreen')
    env['PYTEST_XDIST_WORKER'] = 'gw3'
    env['KF_RUNNER_KIND'] = 'laptop'
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', TIMING_NODE, THREEFOLD_NODE,
         '-q', '--tb=line', '-p', 'no:cacheprovider', '-p', 'no:xdist'],
        cwd=REPO, env=env, capture_output=True, text=True, check=False,
    )
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-1500:]
    assert '2 skipped' in out, out[-1500:]
    assert 'passed' not in out, out[-1500:]
