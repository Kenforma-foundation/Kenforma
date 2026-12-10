"""
tests/test_probe_workflow.py
============================
``.github/workflows/probe.yml``, the dispatch-only serial DPI/font
probe on the Google ``kf-hw-quick`` pool, pinned.

What is pinned, and why:

* Trigger: ``workflow_dispatch`` only, with ``ref`` and ``pytest_args``
  required. A ``push`` / ``pull_request`` / ``schedule`` key would start
  heavy UI probes on every PR.
* Runner: ``[self-hosted, linux, kf-hw-quick]``, the same Google pool
  as ``hardware.yml`` quick. That set never matches ``aduggleby``,
  ``aduggleby-cpu-2``, or ``kf-laptop``. ``[self-hosted, linux, cpu]``
  would also land on the laptop's second runner.
* One job, a serial loop (``ci/probe/run_cells.py``), not a matrix.
  Timeout 60 minutes. Concurrency keyed on the ``ref`` and ``label``
  inputs, ``cancel-in-progress: false``.
* Permissions are exactly ``contents: read``. No ``secrets:`` block.
  User inputs reach the shell only through ``env:`` (quoted).
* Setup is the hardware.yml quick chain: ``ci/runner_kind.sh``,
  ``ci/preflight_conda.sh``, ``ci/setup_job_venv.sh``.
* Default pytest is ``-p no:xdist``; ``-n`` above 4 is refused.
  All cells run; a failed cell fails the process at the end.

Owned by the QA seat. Reads the workflow and runs the helper.
"""

from __future__ import annotations

import copy
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_runner_labels import (
    CI_LABELS,
    FULL_LABELS,
    GATE_LABEL,
    LAPTOP_DISPLAY_LABELS,
    QUARANTINE_LABELS,
    QUICK_CLOUD_RUNNERS,
    QUICK_LABELS,
    QUICK_ONLY_RUNNERS,
    RUNNERS,
    SETUP_CALL,
    assert_no_loader_env,
    matches,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = REPO_ROOT / '.github' / 'workflows' / 'probe.yml'
HELPER = REPO_ROOT / 'ci' / 'probe' / 'run_cells.py'
FONTS_CONF = REPO_ROOT / 'ci' / 'probe' / 'dejavu-only.conf'
DEFAULT_CELLS = 'box96,box120,box144,dv96,dv120,dv144'
REQUIRED_INPUTS = ('ref', 'pytest_args')
OPTIONAL_INPUTS = ('cells', 'patch_b64', 'label')
BANNED_TRIGGERS = ('push', 'pull_request', 'schedule', 'workflow_run')
LAPTOP_RUNNERS = frozenset({'aduggleby', 'aduggleby-cpu-2'})
CLOUD = QUICK_CLOUD_RUNNERS | QUICK_ONLY_RUNNERS
WANT_PERMS = {'contents': 'read'}
LOADER_VARS = (
    'LD_LIBRARY_PATH', 'LD_PRELOAD', 'QT_PLUGIN_PATH',
    'QT_QPA_PLATFORM_PLUGIN_PATH',
)


def _load() -> tuple[str, dict]:
    import yaml
    text = WORKFLOW.read_text(encoding='utf-8')
    return text, yaml.safe_load(text)


def _trigger(doc: dict) -> dict | str | None:
    return doc.get('on', doc.get(True))


def _job(doc: dict) -> dict:
    jobs = doc['jobs']
    assert set(jobs) == {'probe'}, sorted(jobs)
    return jobs['probe']


def _named(job: dict, name: str) -> dict:
    for step in job['steps']:
        if step.get('name') == name:
            return step
    raise AssertionError(name)


def assert_triggers(doc: dict) -> None:
    on = _trigger(doc)
    assert isinstance(on, dict), on
    keys = set(on)
    assert keys == {'workflow_dispatch'}, sorted(keys)
    value = on['workflow_dispatch'] or {}
    inputs = value.get('inputs') or {}
    for name in REQUIRED_INPUTS:
        assert name in inputs, inputs
        assert inputs[name].get('required') is True, name
        assert inputs[name].get('type', 'string') == 'string', name
    for name in OPTIONAL_INPUTS:
        assert name in inputs, inputs
        assert inputs[name].get('required') in (None, False), name
    assert inputs['cells'].get('default') == DEFAULT_CELLS
    for banned in BANNED_TRIGGERS:
        assert banned not in keys, banned


def assert_routing(doc: dict) -> None:
    job = _job(doc)
    labels = [str(label) for label in job['runs-on']]
    got = matches(labels)
    assert got == CLOUD, sorted(got)
    assert not (got & LAPTOP_RUNNERS), sorted(got & LAPTOP_RUNNERS)
    assert [label.lower() for label in labels] == QUICK_LABELS
    assert GATE_LABEL not in {label.lower() for label in labels}
    assert 'kf-laptop' not in {label.lower() for label in labels}
    assert 'gpu' not in {label.lower() for label in labels}


def assert_concurrency(doc: dict) -> None:
    block = doc.get('concurrency') or {}
    group = str(block.get('group', ''))
    assert 'inputs.ref' in group, group
    assert 'inputs.label' in group, group
    assert block.get('cancel-in-progress') is False
    assert _job(doc).get('timeout-minutes') == 60
    assert 'strategy' not in _job(doc)
    assert 'matrix' not in str(doc.get('jobs'))


def assert_permissions(doc: dict) -> None:
    assert doc.get('permissions') == WANT_PERMS
    assert 'secrets' not in doc
    assert 'secrets' not in _job(doc)
    job_perms = _job(doc).get('permissions')
    assert job_perms in (None, WANT_PERMS)


def assert_setup(doc: dict) -> None:
    job = _job(doc)
    runs = [str(step.get('run', '')) for step in job['steps']]
    joined = '\n'.join(runs)
    assert 'bash ci/runner_kind.sh' in joined
    assert 'bash ci/preflight_conda.sh' in joined
    assert SETUP_CALL in joined
    assert "-e '.[dev,ui]'" in joined
    assert 'ci/constraints-qt.txt' in joined
    assert 'ci/probe/run_cells.py' in joined
    assert 'apt-get' not in joined
    assert 'apt install' not in joined
    checkout = job['steps'][0]
    assert str(checkout.get('uses', '')).startswith('actions/checkout@')
    with_ = checkout.get('with') or {}
    assert 'inputs.ref' in str(with_.get('ref', ''))
    assert with_.get('persist-credentials') is False
    cells = _named(job, 'Run serial probe cells')
    env = cells.get('env') or {}
    for key in (
        'PROBE_CELLS', 'PYTEST_ARGS', 'PROBE_LABEL', 'PROBE_REF',
        'PROBE_PYTHON', 'DEJAVU_CONF',
    ):
        assert key in env, key
    assert 'inputs.cells' in str(env['PROBE_CELLS'])
    assert 'inputs.pytest_args' in str(env['PYTEST_ARGS'])
    patch = _named(job, 'Apply optional mutant patch')
    assert 'inputs.patch_b64' in str((patch.get('env') or {}).get('PATCH_B64', ''))
    assert 'git apply --' in str(patch.get('run', ''))
    refuse = _named(job, 'Refuse the laptop')
    run = str(refuse.get('run', ''))
    assert 'aduggleby' in run and 'aduggleby-cpu-2' in run
    assert '::error::' in run
    upload = _named(job, 'Upload probe logs')
    assert str(upload.get('uses', '')).startswith('actions/upload-artifact@')
    assert upload.get('if') == 'always()'
    upload_with = upload.get('with') or {}
    assert upload_with.get('name') == 'probe-${{ github.run_id }}'
    path = str(upload_with.get('path', ''))
    assert 'probe-logs' in path and 'probe-out' in path


def assert_no_unquoted_inputs(text: str) -> None:
    """No ``${{ }}`` expression inside a ``run:`` script at all.

    ``inputs.*`` and ``github.event.*`` (``toJSON(github.event)`` carries
    every input without the word ``inputs``) reach the shell only
    through ``env:`` / ``with:``. probe.yml has no expression in any
    ``run:`` today, so the rule is exact, not a name list.
    """
    in_run = False
    run_indent = 0
    for raw in text.splitlines():
        stripped = raw.lstrip()
        indent = len(raw) - len(stripped)
        if stripped.startswith('run:'):
            in_run = True
            run_indent = indent
            if '${{' in raw:
                raise AssertionError(raw)
            continue
        if in_run:
            if stripped and indent <= run_indent and not stripped.startswith('#'):
                in_run = False
            elif '${{' in raw:
                raise AssertionError(raw)


def assert_fonts_conf(text: str) -> None:
    assert '<dir>/usr/share/fonts/truetype/dejavu</dir>' in text
    assert 'apt-get' not in text
    assert '<cachedir>/tmp/kf-probe-fc-dejavu</cachedir>' in text


def test_probe_is_dispatch_only_on_the_google_quick_pool():
    text, doc = _load()
    assert_triggers(doc)
    assert_routing(doc)
    assert_concurrency(doc)
    assert_permissions(doc)
    assert_setup(doc)
    assert_no_unquoted_inputs(text)
    assert_no_loader_env('probe.yml', doc)
    assert_fonts_conf(FONTS_CONF.read_text(encoding='utf-8'))
    for var in LOADER_VARS:
        assert var not in text, var
    assert 'kf-laptop' not in text.split('runs-on:', 1)[1][:80]


def test_each_mutant_fails_the_probe_pins():
    _, doc = _load()

    def dies(check, mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            check(trial)
        except (AssertionError, KeyError, TypeError):
            return
        raise AssertionError('mutant survived')

    def job(trial):
        return trial['jobs']['probe']

    dies(assert_triggers, lambda t: t.__setitem__(
        True, {'push': {'branches': ['main']}, 'workflow_dispatch': _trigger(t)['workflow_dispatch']}))
    dies(assert_triggers, lambda t: _trigger(t).__setitem__('pull_request', {}))
    dies(assert_triggers, lambda t: _trigger(t).__setitem__('schedule', [{'cron': '0 9 * * *'}]))
    dies(assert_routing, lambda t: job(t).__setitem__('runs-on', CI_LABELS))
    dies(assert_routing, lambda t: job(t).__setitem__('runs-on', FULL_LABELS))
    dies(assert_routing, lambda t: job(t).__setitem__('runs-on', LAPTOP_DISPLAY_LABELS))
    dies(assert_routing, lambda t: job(t).__setitem__('runs-on', QUARANTINE_LABELS))
    dies(assert_routing, lambda t: job(t).__setitem__(
        'runs-on', ['self-hosted', 'linux', GATE_LABEL]))
    dies(assert_concurrency, lambda t: t['concurrency'].__setitem__(
        'cancel-in-progress', True))
    dies(assert_concurrency, lambda t: t['concurrency'].__setitem__(
        'group', 'probe-${{ github.run_id }}'))
    dies(assert_concurrency, lambda t: job(t).__setitem__('timeout-minutes', 20))
    dies(assert_concurrency, lambda t: job(t).__setitem__(
        'strategy', {'matrix': {'cell': ['box96', 'dv96']}, 'fail-fast': False}))
    dies(assert_permissions, lambda t: t.__setitem__(
        'permissions', {'contents': 'read', 'actions': 'write'}))
    dies(assert_permissions, lambda t: t.__setitem__('secrets', {'FOO': 'bar'}))

    def drop_setup(trial):
        steps = job(trial)['steps']
        steps[:] = [s for s in steps if SETUP_CALL not in str(s.get('run', ''))]
    dies(assert_setup, drop_setup)

    text = WORKFLOW.read_text(encoding='utf-8')
    mutant = text.replace('PYTEST_ARGS: ${{ inputs.pytest_args }}', '')
    mutant += '\n          run: python -m pytest ${{ inputs.pytest_args }}\n'
    try:
        assert_no_unquoted_inputs(mutant)
    except AssertionError:
        pass
    else:
        raise AssertionError('unquoted inputs mutant survived')


UNQUOTED_RUN_MUTANTS = {
    'inputs-one-line': '          run: python -m pytest ${{ inputs.pytest_args }}\n',
    'event-inputs': '          run: echo ${{ github.event.inputs.label }}\n',
    'event-tojson': '          run: echo \'${{ toJSON(github.event) }}\'\n',
    'event-block': (
        '          run: |\n'
        '            set -euo pipefail\n'
        '            echo "${{ github.event.inputs.cells }}"\n'),
    'head-ref-block': (
        '          run: |\n'
        '            echo start\n'
        '            git log -1 ${{ github.head_ref }}\n'),
}


@pytest.mark.parametrize('name', sorted(UNQUOTED_RUN_MUTANTS))
def test_any_expression_in_a_run_script_fails_the_pin(name):
    text = WORKFLOW.read_text(encoding='utf-8')
    assert_no_unquoted_inputs(text)
    mutant = text + '\n      - name: mutant\n' + UNQUOTED_RUN_MUTANTS[name]
    with pytest.raises(AssertionError):
        assert_no_unquoted_inputs(mutant)


def test_expressions_outside_run_scripts_still_pass():
    text = WORKFLOW.read_text(encoding='utf-8')
    extra = (
        '\n      - name: env-only\n'
        '        env:\n'
        '          EVENT: ${{ toJSON(github.event) }}\n'
        '        run: |\n'
        '          printf %s "$EVENT" > /dev/null\n')
    assert_no_unquoted_inputs(text + extra)


def _write_fake_python(bin_dir: Path, *, rc_by_dpi: dict[str, int] | None = None) -> Path:
    script = bin_dir / 'python'
    mapping = rc_by_dpi or {}
    body = (
        '#!/usr/bin/env python3\n'
        'import os, sys\n'
        'argv_log = os.environ["PROBE_ARGV_LOG"]\n'
        'with open(argv_log, "a", encoding="utf-8") as fh:\n'
        '    fh.write(" ".join(sys.argv) + "\\n")\n'
        '    fh.write("QT_FONT_DPI=" + os.environ.get("QT_FONT_DPI", "") + "\\n")\n'
        '    fh.write("FONTCONFIG_FILE=" + os.environ.get("FONTCONFIG_FILE", "") + "\\n")\n'
        '    fh.write("QT_QPA_PLATFORM=" + os.environ.get("QT_QPA_PLATFORM", "") + "\\n")\n'
        'if sys.argv[1:3] != ["-m", "pytest"]:\n'
        '    sys.exit("fake python expected -m pytest, got %r" % (sys.argv,))\n'
        'dpi = os.environ.get("QT_FONT_DPI", "")\n'
        'print("%s passed in 0.01s" % dpi)\n'
        'rcs = {\n'
    )
    for dpi, rc in mapping.items():
        body += f'    {dpi!r}: {int(rc)},\n'
    body += (
        '}\n'
        'sys.exit(int(rcs.get(dpi, 0)))\n'
    )
    script.write_text(body, encoding='utf-8')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


def _run_helper(tmp: Path, *, cells: str, pytest_args: str,
                fake: Path, extra_env: dict[str, str] | None = None
                ) -> subprocess.CompletedProcess:
    argv_log = tmp / 'argv.log'
    summary = tmp / 'summary.md'
    env = os.environ.copy()
    env.update({
        'PROBE_CELLS': cells,
        'PYTEST_ARGS': pytest_args,
        'PROBE_PYTHON': str(fake),
        'PROBE_REF': 'deadbeef',
        'PROBE_LABEL': 'mutant-1',
        'GITHUB_WORKSPACE': str(REPO_ROOT),
        'RUNNER_TEMP': str(tmp),
        'GITHUB_STEP_SUMMARY': str(summary),
        'PROBE_ARGV_LOG': str(argv_log),
        'DEJAVU_CONF': str(FONTS_CONF),
        'HOME': str(tmp),
    })
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, str(HELPER)],
        env=env, capture_output=True, text=True, timeout=30, check=False,
        cwd=str(REPO_ROOT),
    )


def test_run_cells_is_serial_no_xdist_and_summarizes(tmp_path):
    fake = _write_fake_python(tmp_path)
    result = _run_helper(
        tmp_path, cells='box96,box120',
        pytest_args='tests/test_ui_foo.py -k bar', fake=fake)
    assert result.returncode == 0, result
    argv = (tmp_path / 'argv.log').read_text(encoding='utf-8')
    assert argv.count('-m pytest') == 2
    assert '-p no:xdist' in argv
    assert 'QT_FONT_DPI=96' in argv
    assert 'QT_FONT_DPI=120' in argv
    assert 'QT_QPA_PLATFORM=offscreen' in argv
    # box cells must not leave FONTCONFIG_FILE set.
    assert 'FONTCONFIG_FILE=' + str(FONTS_CONF) not in argv
    summary = (tmp_path / 'summary.md').read_text(encoding='utf-8')
    assert '| box96 | pass |' in summary
    assert '| box120 | pass |' in summary
    assert 'deadbeef' in summary
    assert 'mutant-1' in summary
    assert (tmp_path / 'probe-logs' / 'box96.log').is_file()


def test_run_cells_runs_every_cell_then_fails(tmp_path):
    fake = _write_fake_python(tmp_path, rc_by_dpi={'96': 1})
    result = _run_helper(
        tmp_path, cells='box96,box120',
        pytest_args='tests/test_ui_foo.py', fake=fake)
    assert result.returncode == 1, result
    argv = (tmp_path / 'argv.log').read_text(encoding='utf-8')
    assert argv.count('-m pytest') == 2
    summary = (tmp_path / 'summary.md').read_text(encoding='utf-8')
    assert '| box96 | fail |' in summary
    assert '| box120 | pass |' in summary


def test_run_cells_refuses_xdist_above_four(tmp_path):
    fake = _write_fake_python(tmp_path)
    result = _run_helper(
        tmp_path, cells='box96',
        pytest_args='tests/foo.py -n 8', fake=fake)
    assert result.returncode == 1, result
    assert 'probe refuses pytest -n 8' in result.stderr
    assert not (tmp_path / 'argv.log').exists() or not (
        tmp_path / 'argv.log').read_text(encoding='utf-8').strip()


@pytest.mark.parametrize('args,shown', [
    ('tests/foo.py -n 5', '5'),
    ('tests/foo.py -n5', '5'),
    ('tests/foo.py --numprocesses 5', '5'),
    ('tests/foo.py --numprocesses=5', '5'),
    ('tests/foo.py -n 0', '0'),
    ('tests/foo.py -n auto', 'auto'),
], ids=['n-5', 'n5-joined', 'numprocesses-5', 'numprocesses-eq-5', 'n-0', 'n-auto'])
def test_run_cells_refuses_just_past_the_bounds(tmp_path, args, shown):
    fake = _write_fake_python(tmp_path)
    result = _run_helper(tmp_path, cells='box96', pytest_args=args, fake=fake)
    assert result.returncode == 1, result
    assert f'probe refuses pytest -n {shown} (max 4)' in result.stderr
    log = tmp_path / 'argv.log'
    assert not log.exists() or not log.read_text(encoding='utf-8').strip()


@pytest.mark.parametrize('args', [
    'tests/foo.py -n 1', 'tests/foo.py -n4', 'tests/foo.py --numprocesses=4',
], ids=['n-1', 'n4-joined', 'numprocesses-eq-4'])
def test_run_cells_allows_the_edges_one_and_four(tmp_path, args):
    fake = _write_fake_python(tmp_path)
    result = _run_helper(tmp_path, cells='box96', pytest_args=args, fake=fake)
    assert result.returncode == 0, result
    argv = (tmp_path / 'argv.log').read_text(encoding='utf-8')
    assert '-p no:xdist' not in argv


def test_run_cells_allows_n_four_without_no_xdist(tmp_path):
    fake = _write_fake_python(tmp_path)
    result = _run_helper(
        tmp_path, cells='box96',
        pytest_args='tests/foo.py -n 4', fake=fake)
    assert result.returncode == 0, result
    argv = (tmp_path / 'argv.log').read_text(encoding='utf-8')
    assert '-n 4' in argv
    assert '-p no:xdist' not in argv


def test_run_cells_does_not_eval_pytest_args(tmp_path):
    fake = _write_fake_python(tmp_path)
    marker = tmp_path / 'pwned'
    result = _run_helper(
        tmp_path, cells='box96',
        pytest_args=f'tests/foo.py ; touch {marker}', fake=fake)
    assert result.returncode == 0, result
    assert not marker.exists()
    argv = (tmp_path / 'argv.log').read_text(encoding='utf-8')
    assert '; touch' in argv


def test_run_cells_refuses_empty_pytest_args_and_unknown_cells(tmp_path):
    fake = _write_fake_python(tmp_path)
    empty = _run_helper(tmp_path, cells='box96', pytest_args='  ', fake=fake)
    assert empty.returncode == 1
    assert 'pytest_args is empty' in empty.stderr
    bad = _run_helper(
        tmp_path, cells='box96,gpu96', pytest_args='tests/foo.py', fake=fake)
    assert bad.returncode == 1
    assert 'unknown probe cell' in bad.stderr


@pytest.mark.skipif(
    not any(path.is_dir() for path in (
        Path('/usr/share/fonts/truetype/dejavu'),
        Path('/usr/share/fonts/truetype/ttf-dejavu'),
    )),
    reason='DejaVu fonts not installed on this host',
)
def test_run_cells_sets_fontconfig_for_dv_cells(tmp_path):
    fake = _write_fake_python(tmp_path)
    result = _run_helper(
        tmp_path, cells='dv96',
        pytest_args='tests/foo.py', fake=fake)
    assert result.returncode == 0, result
    argv = (tmp_path / 'argv.log').read_text(encoding='utf-8')
    assert f'FONTCONFIG_FILE={FONTS_CONF}' in argv
    assert 'QT_FONT_DPI=96' in argv
