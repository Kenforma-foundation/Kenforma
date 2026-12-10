"""
tests/test_hardware_full_serial_tier.py
=======================================
hardware.yml ``full``: the serial GPU/display/latex tier survives a
worker crash, and says so when it cannot.

The tier used to run in one pytest process. A segfault in a Qt test
(the #427 family: main full 36377867529 at
``test_ui_radial_menu_wiring.py``, 36379113946 at ``test_ui_fba_wiring.py``;
later serial-tier offscreen sightings in ``docs/flake-register.md`` §1)
then ended the step with exit 139 and every test after it silently not
run: 77% and 35% of the tier. The tier now runs under one xdist worker
(still one test process at a time), so a crash costs the test that was
running and a fresh worker picks up the rest. A §1 known crash is then
rerun once in a fresh process by
``scripts/rerun_known_worker_crashes.py`` (the same script the
pure+occ ``-n 8`` step uses); the step goes green only when that
isolated rerun passes:

- ``-n 1 --dist worksteal``. Not the default ``load``: tests/conftest.py
  turns it into ``loadgroup``, which hangs after a crash (xdist 3.8.0),
  and ``loadfile`` reruns the crashed test.
- ``--max-worker-restart 5``. About one crash a run so far; each restart
  costs about a minute of collection, and the job's cap is 180 minutes
  (pure+occ about 23-26 on recent full runs, this tier 2035 s on
  38307246241 and 2283 s on 38402676441; 87.4 min at b797e528,
  then 5409.9 s / timeout at 1d00715a). A deterministic crash in a
  loop stops after the
  sixth.
- No ``-q``: xdist reports ``replacing crashed worker`` and ``maximum
  crashed workers reached`` only at verbosity >= 0. When the cap runs
  out, that one line is the only sign that the rest of the tier did not
  run, so the step keeps a copy of the output, looks for the line and
  fails with an ``::error::`` naming the last crash.
- ``-rfEs`` and ``COLUMNS=400``: the FAILED line carries the whole
  ``worker 'gw0' crashed while running '<id>'`` reason, for
  scripts/classify_worker_crash.py. The pure+occ tier gets ``-rA`` and
  the same ``COLUMNS``. Both steps tee the log and, when pytest is
  red, call ``scripts/rerun_known_worker_crashes.py`` so registered
  crash nodeids recover after one isolated rerun, even when the same
  step has other non-crash FAILED lines (those other reds still fail
  the step). Nothing is skipped or xfailed.
- Fail fast instead of hanging to the job cap. With ``-n 1`` every main
  full run from 36410383967 (23cfe1bf) on stalled silently in items
  393-784 and was cancelled at 60 minutes with no test name and no
  stack. ``-v`` prints one ``[gw0] ... <id>`` line per test;
  ``--timeout 300 --timeout-method thread`` dumps every thread's stack
  and ends the worker (xdist then reports the test as crashed and
  restarts, within the cap above); ``-o faulthandler_timeout=240`` dumps
  the stacks before that. The thread method, not signal: a hang inside
  one Qt/GL C++ call never returns to Python for SIGALRM to fire. occ
  tests keep their conftest ``timeout`` marker, which beats the command
  line. The step itself has ``timeout-minutes: 130`` (the tier took
  33m55s on 38307246241 and 38m03s on 38402676441; 87.4 min at
  b797e528; the 90-minute cap timed out at 5409.9 s on
  1d00715a so the known-crash rerun never ran). The job cap is
  180, at least the sum of the full job's step budgets plus
  25 minutes of untimed pre-steps, so a stall cannot take the
  rest of the job with it.

The step's own shell is run here with a fake pytest, so the checks are on
what the step does, not only on what it says.

Owned by the QA seat. Reads hardware.yml; the behaviour test needs bash.
"""

from __future__ import annotations

import copy
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
HARDWARE = REPO_ROOT / '.github' / 'workflows' / 'hardware.yml'
SERIAL = 'GPU and display tiers'
PURE = 'Pure-Python and occ tiers'
RERUN = 'scripts/rerun_known_worker_crashes.py'
RESTARTS = 5
TEST_TIMEOUT = '300'
FAULTHANDLER = 'faulthandler_timeout=240'
STEP_MINUTES = 130
JOB_MINUTES = 180
PRE_SERIAL_MINUTES = 25
CAP_LINE = f'maximum crashed workers reached: {RESTARTS}'
CRASH = "worker 'gw0' crashed while running 'tests/test_ui_x.py::test_y'"
CRASH_NODE = 'tests/test_ui_x.py::test_y'


def _load() -> dict:
    # Imported here so the module collects without PyYAML.
    import yaml
    return yaml.safe_load(HARDWARE.read_text(encoding='utf-8'))


def _named(doc: dict, name: str) -> dict:
    steps = [s for s in doc['jobs']['full']['steps'] if s.get('name') == name]
    assert len(steps) == 1, (name, len(steps))
    return steps[0]


def _full_step_budget_sum(job: dict) -> int:
    return sum(
        int(step['timeout-minutes'])
        for step in job.get('steps') or []
        if step.get('timeout-minutes') is not None
    )


def assert_full_timeouts(doc: dict) -> None:
    """Serial step and job caps; job must cover every step budget."""
    job = doc['jobs']['full']
    step = _named(doc, SERIAL)
    assert step.get('timeout-minutes') == STEP_MINUTES, step.get(
        'timeout-minutes')
    minutes = job.get('timeout-minutes')
    assert minutes == JOB_MINUTES, (
        f'full timeout-minutes {minutes!r}; {STEP_MINUTES}-min serial '
        f'step plus {PRE_SERIAL_MINUTES} min untimed pre-steps, so '
        f'{JOB_MINUTES}')
    step_budgets = _full_step_budget_sum(job)
    floor = step_budgets + PRE_SERIAL_MINUTES
    assert minutes is not None and int(minutes) >= floor, (
        f'full timeout-minutes {minutes!r} < sum of step budgets '
        f'{step_budgets} + {PRE_SERIAL_MINUTES} untimed pre-steps '
        f'({floor})')


def _pytest_words(run: str) -> list[str]:
    """The words of the one ``-m pytest`` command, continuations joined."""
    joined = re.sub(r'\\\n', ' ', run)
    lines = [line for line in joined.splitlines()
             if '-m pytest' in line and not line.lstrip().startswith('#')]
    assert len(lines) == 1, lines
    return shlex.split(lines[0], comments=True)


def _flag(words: list[str], name: str) -> str | None:
    for i, word in enumerate(words):
        if word == name and i + 1 < len(words):
            return words[i + 1]
        if word.startswith(name + '='):
            return word.split('=', 1)[1]
    return None


def assert_serial_words(doc: dict) -> None:
    step = _named(doc, SERIAL)
    words = _pytest_words(step['run'])
    assert _flag(words, '-n') == '1', words
    assert _flag(words, '--dist') == 'worksteal', words
    assert _flag(words, '--max-worker-restart') == str(RESTARTS), words
    assert '-rfEs' in words, words
    assert not {'-q', '--quiet', '-qq'} & set(words), (
        'xdist prints the restart and cap lines only without -q')
    assert '-p' in words and 'no:xdist' not in words, words
    assert str((step.get('env') or {}).get('COLUMNS')) == '400', step.get('env')
    assert '-v' in words or '--verbose' in words, (
        'one [gw0] line per test names the one that hangs')
    assert _flag(words, '--timeout') == TEST_TIMEOUT, words
    assert _flag(words, '--timeout-method') == 'thread', words
    assert _flag(words, '-o') == FAULTHANDLER, words
    assert step.get('timeout-minutes') == STEP_MINUTES, step.get('timeout-minutes')
    assert_full_timeouts(doc)
    assert RERUN in step['run'], step['run']
    assert '--log "$log"' in step['run'] and '--rc "$rc"' in step['run']
    assert '-m "gpu or display"' in step['run']
    rerun_block = step['run'].split(RERUN, 1)[1]
    assert '--timeout 300' in rerun_block, rerun_block
    assert '--timeout-method thread' in rerun_block, rerun_block
    assert 'faulthandler_timeout=240' in rerun_block, rerun_block
    pure = _named(doc, PURE)
    pure_words = _pytest_words(pure['run'])
    assert '-rA' in pure_words, pure_words
    assert str((pure.get('env') or {}).get('COLUMNS')) == '400', pure.get('env')
    assert '| tee "$log"' in pure['run'], pure['run']
    assert RERUN in pure['run'], pure['run']
    assert '--log "$log"' in pure['run'] and '--rc "$rc"' in pure['run']


def run_step(run: str, tmp_path: Path, output: str, code: int,
             rerun_code: int | None = None) -> tuple[int, str]:
    """Run the step's shell as Actions does, with pytest faked.

    The first ``-m pytest`` dumps ``output`` and exits ``code``. A later
    pytest (the isolated known-crash rerun) exits ``rerun_code`` when
    that is set, else ``code``. Invocations of
    ``rerun_known_worker_crashes.py`` are handed to this process's
    interpreter so the real script runs.
    """
    temp = tmp_path / 'runner_temp'
    fake = temp / 'kf-venv' / 'bin'
    fake.mkdir(parents=True)
    (tmp_path / 'out.txt').write_text(output, encoding='utf-8')
    calls = temp / 'pytest-calls'
    python = fake / 'python'
    later = code if rerun_code is None else rerun_code
    python.write_text(
        '#!/bin/sh\n'
        'for arg in "$@"; do\n'
        '  case "$arg" in\n'
        '    *rerun_known_worker_crashes.py)\n'
        f'      exec {shlex.quote(sys.executable)} "$@"\n'
        '      ;;\n'
        '  esac\n'
        'done\n'
        f'nfile={shlex.quote(str(calls))}\n'
        'n=0\n'
        'if [ -f "$nfile" ]; then n=$(cat "$nfile"); fi\n'
        'n=$((n + 1))\n'
        'echo "$n" > "$nfile"\n'
        'if [ "$n" -gt 1 ]; then\n'
        '  echo isolated-rerun\n'
        f'  exit {later}\n'
        'fi\n'
        f'cat {shlex.quote(str(tmp_path / "out.txt"))}\n'
        f'exit {code}\n', encoding='utf-8')
    python.chmod(0o755)
    stubs = tmp_path / 'bin'
    stubs.mkdir()
    conda = stubs / 'conda'
    conda.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
    conda.chmod(0o755)
    script = tmp_path / 'step.sh'
    script.write_text(run, encoding='utf-8')
    env = {
        'PATH': f'{stubs}{os.pathsep}/usr/bin{os.pathsep}/bin',
        'RUNNER_TEMP': str(temp),
        'KF_RUNNER_KIND': 'laptop',
        'HOME': str(tmp_path),
    }
    proc = subprocess.run(
        ['bash', '--noprofile', '--norc', '-eo', 'pipefail', str(script)],
        capture_output=True, text=True, env=env, timeout=60, check=False,
        cwd=str(REPO_ROOT))
    return proc.returncode, proc.stdout + proc.stderr


def _crash_log(crashes: int, cap: bool) -> str:
    lines = ['============================= test session starts =====',
             'created: 1/1 worker', '1 worker [148 items]', '', '....']
    for n in range(crashes):
        lines += [
            'Fatal Python error: Segmentation fault',
            '',
            'Current thread 0x1 (most recent call first):',
            '  File "/home/user/kenforma/tests/test_ui_x.py", line 1 in test_y',
            '[gw%d] node down: Not properly terminated' % n,
            f'F{"" if cap and n == crashes - 1 else "replacing crashed worker gw%d" % n}',
            '...']
    if cap:
        lines += ['', CAP_LINE]
    lines += ['=========================== short test summary info ===',
              f'FAILED tests/test_ui_x.py::test_y - {CRASH}',
              f'=== {crashes} failed, 40 passed in 60.00s ===']
    if cap:
        lines.insert(-2, f'=== xdist: {CAP_LINE} ===')
    return '\n'.join(lines) + '\n'


def assert_known_crash_recovery(run: str, tmp_path: Path) -> None:
    """Green, crash-stays-red, crash-then-rerun-pass, and usage rc 4."""
    code, out = run_step(run, tmp_path / 'green', '148 passed in 9.0s\n', 0)
    assert code == 0, out
    assert '148 passed' in out, out
    assert '::error::' not in out, out
    assert '::warning::' not in out, out
    code, out = run_step(run, tmp_path / 'one', _crash_log(1, False), 1)
    assert code == 1, out
    assert '::error::' not in out, out
    code, out = run_step(
        run, tmp_path / 'rerun_ok', _crash_log(1, False), 1, rerun_code=0)
    assert code == 0, out
    assert f'::warning::known worker crash (docs/flake-register.md §1) in {CRASH_NODE}' in out, out
    assert 'isolated rerun passed' in out, out
    code, out = run_step(run, tmp_path / 'usage', 'ERROR: usage\n', 4)
    assert code == 4, out


def assert_serial_behaviour(run: str, tmp_path: Path) -> None:
    assert_known_crash_recovery(run, tmp_path)
    code, out = run_step(run, tmp_path / 'one_msg', _crash_log(1, False), 1)
    assert 'replacing crashed worker gw0' in out, out
    # The cap ran out: an explicit error naming the last crash, and red
    # even if pytest's own status were 0.
    for status in (1, 0):
        code, out = run_step(
            run, tmp_path / f'cap{status}', _crash_log(RESTARTS + 1, True),
            status)
        assert code == 1, out
        errors = [line for line in out.splitlines()
                  if line.startswith('::error::')]
        assert len(errors) == 1, out
        assert f'({RESTARTS})' in errors[0], errors
        assert 'last crash in tests/test_ui_x.py::test_y;' in errors[0], errors
        assert 'did not run' in errors[0], errors
        assert CAP_LINE in out, out
    # The cap line without a crash line to name: still the error.
    code, out = run_step(run, tmp_path / 'unnamed', f'\n{CAP_LINE}\n', 1)
    assert code == 1, out
    assert '::error::' in out and 'an unnamed test' in out, out


def test_the_serial_tier_runs_under_one_restartable_worker():
    assert_serial_words(_load())


def _assert_pre_step_margin(doc: dict) -> None:
    job = doc['jobs']['full']
    minutes = job.get('timeout-minutes')
    floor = _full_step_budget_sum(job) + PRE_SERIAL_MINUTES
    assert minutes is not None and int(minutes) >= floor, (
        f'full timeout-minutes {minutes!r} leaves less than '
        f'{PRE_SERIAL_MINUTES} min over step budgets '
        f'{_full_step_budget_sum(job)}')


def test_full_job_keeps_twenty_five_minutes_of_untimed_pre_steps():
    """#3494 QA2: margin 24 over the step-budget sum must fail."""
    doc = _load()
    _assert_pre_step_margin(doc)
    thin = copy.deepcopy(doc)
    thin['jobs']['full']['timeout-minutes'] = (
        _full_step_budget_sum(thin['jobs']['full']) + 24)
    try:
        _assert_pre_step_margin(thin)
    except AssertionError:
        return
    raise AssertionError('step-sum+24 pre-step margin mutant survived')


@pytest.mark.skipif(sys.platform != 'linux', reason='bash step script')
def test_the_step_fails_loudly_when_the_restart_cap_runs_out(tmp_path):
    assert_serial_behaviour(_named(_load(), SERIAL)['run'], tmp_path)


@pytest.mark.skipif(sys.platform != 'linux', reason='bash step script')
def test_the_pure_tier_recovers_known_crashes_the_same_way(tmp_path):
    """N3: the pure+occ step uses the same recovery script, fail-closed."""
    assert_known_crash_recovery(_named(_load(), PURE)['run'], tmp_path)


def test_each_serial_tier_mutant_fails_the_pin(tmp_path):
    """One mutant per property. A survivor means the pin is decorative."""
    doc = _load()
    serial_run = _named(doc, SERIAL)['run']

    def dies(mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            assert_serial_words(trial)
        except (AssertionError, KeyError):
            return
        raise AssertionError('mutant survived')

    def edit(name, old, new):
        def mutate(trial):
            step = _named(trial, name)
            assert old in step['run'], old
            step['run'] = step['run'].replace(old, new, 1)
        return mutate

    dies(edit(SERIAL, '-n 1 ', '-n 2 '))
    dies(edit(SERIAL, '-n 1 ', ''))
    dies(edit(SERIAL, '--dist worksteal', '--dist load'))
    dies(edit(SERIAL, '--dist worksteal', ''))
    dies(edit(SERIAL, '--max-worker-restart 5', '--max-worker-restart 4'))
    dies(edit(SERIAL, '--max-worker-restart 5', ''))
    dies(edit(SERIAL, '-rfEs', '-rs'))
    dies(edit(SERIAL, '-rfEs', '-q -rfEs'))
    dies(edit(SERIAL, '-p no:cacheprovider', '-p no:xdist'))
    dies(lambda trial: _named(trial, SERIAL)['env'].pop('COLUMNS'))
    dies(edit(SERIAL, ' -v ', ' '))
    dies(edit(SERIAL, '--timeout 300 ', ''))
    dies(edit(SERIAL, '--timeout 300 ', '--timeout 0 '))
    dies(edit(SERIAL, '--timeout-method thread ', ''))
    dies(edit(SERIAL, '--timeout-method thread ', '--timeout-method signal '))
    dies(edit(SERIAL, '-o faulthandler_timeout=240 ', ''))
    dies(lambda trial: _named(trial, SERIAL).pop('timeout-minutes'))
    dies(lambda trial: _named(trial, SERIAL).update({'timeout-minutes': 40}))
    dies(lambda trial: _named(trial, SERIAL).update({'timeout-minutes': 60}))
    dies(lambda trial: _named(trial, SERIAL).update({'timeout-minutes': 90}))
    dies(lambda trial: trial['jobs']['full'].pop('timeout-minutes'))
    dies(lambda trial: trial['jobs']['full'].__setitem__(
        'timeout-minutes', 120))
    dies(lambda trial: trial['jobs']['full'].__setitem__(
        'timeout-minutes', 145))
    dies(lambda trial: trial['jobs']['full'].__setitem__(
        'timeout-minutes', 170))
    dies(lambda trial: next(
        s for s in trial['jobs']['full']['steps']
        if s.get('name') == 'Quick display tier (xvfb, llvmpipe)'
    ).__setitem__('timeout-minutes', 50))
    # #3494 QA2: +25 untimed pre-step margin. Job cap at step-sum+24
    # must fail; raising the xvfb step to 30 must overflow 180.
    dies(lambda trial: trial['jobs']['full'].__setitem__(
        'timeout-minutes',
        _full_step_budget_sum(trial['jobs']['full']) + 24))
    dies(lambda trial: next(
        s for s in trial['jobs']['full']['steps']
        if s.get('name') == 'Quick display tier (xvfb, llvmpipe)'
    ).__setitem__('timeout-minutes', 30))
    dies(edit(PURE, ' -rA ', ' '))
    dies(lambda trial: _named(trial, PURE)['env'].pop('COLUMNS'))
    dies(edit(SERIAL, RERUN, 'scripts/missing_rerun.py'))
    dies(edit(PURE, RERUN, 'scripts/missing_rerun.py'))
    dies(edit(PURE, '| tee "$log"', '> "$log"'))
    dies(edit(
        SERIAL,
        '--timeout 300 --timeout-method thread -o faulthandler_timeout=240 \\\n'
        '  -m "gpu or display"',
        '-m "gpu or display"',
    ))

    if sys.platform != 'linux':
        return
    count = 0

    def dies_run(old: str, new: str) -> None:
        nonlocal count
        count += 1
        assert old in serial_run, old
        try:
            assert_serial_behaviour(serial_run.replace(old, new, 1),
                                    tmp_path / f'm{count}')
        except AssertionError:
            return
        raise AssertionError(f'behaviour mutant survived: {old!r} -> {new!r}')

    dies_run(' || rc=$?', '')
    dies_run('| tee "$log"', '> "$log"')
    dies_run(RERUN, 'scripts/missing_rerun.py')
    dies_run('  exit 1\n', '')
    dies_run("'^maximum crashed workers reached: [0-9]+'",
             "'^maximum crashed worker reached: [0-9]+'")
    dies_run('grep -Eq', 'grep -Eqv')
    dies_run('did not run', 'may have run')
    dies_run('tail -n 1', 'head -n 0')
    dies_run("sed -nE", "grep -E")

    pure_run = _named(doc, PURE)['run']
    old_rerun_end = '-m "not gpu and not display and not latex"'
    idx = pure_run.rfind(old_rerun_end)
    assert idx != -1 and idx == pure_run.rfind(old_rerun_end)
    mutant_pure = (
        pure_run[:idx] + old_rerun_end + ' || true' +
        pure_run[idx + len(old_rerun_end):]
    )
    assert mutant_pure != pure_run
    try:
        assert_known_crash_recovery(mutant_pure, tmp_path / 'pure_or_true')
    except AssertionError:
        pass
    else:
        raise AssertionError('pure-tier || true on the rerun survived')
