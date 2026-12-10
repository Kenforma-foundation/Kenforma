"""
tests/test_rerun_known_worker_crashes.py
=======================================
Pins `scripts/rerun_known_worker_crashes.py`.

A red hardware pytest log may become green only when
`classify_worker_crash` says KNOWN_CRASH, the only FAILED lines are the
xdist crashed nodeids, and each of those nodeids then passes once in a
fresh process. Nothing is skipped, xfailed, or deselected.

The four cases this file exists for:

* known crash + rerun pass → 0
* known crash + rerun fail → 1
* REGRESSION crash → 1
* known crash plus an unrelated real FAILED → 1, but the known
  crash is still rerun isolated (recovered; other reds remain)

#3070 (hardware full 37044782609) adds four more, built from that
job's real log lines:

* a perf-gate ``Timeout (0:04:00)!`` dump plus a §1 crash recovers
* a timeout inside the crashed test's section is refused
* an OOM is refused
* three §1 crashes recover at ``MAX_RECOVERED`` 3; four stay red
  and list the nodeids

Logs are the trimmed fixtures under
`tests/fixtures/worker_crash_logs/`, the same shape as
`known_crash_drawing_menu.log`. The script must call
`classify_worker_crash`, not a second classifier.

Owned by the QA seat. Pure Python; no network.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / 'scripts' / 'rerun_known_worker_crashes.py'
CLASSIFY = REPO_ROOT / 'scripts' / 'classify_worker_crash.py'
FIXTURES = Path(__file__).parent / 'fixtures' / 'worker_crash_logs'

sys.path.insert(0, str(REPO_ROOT / 'scripts'))
import classify_worker_crash as cwc  # noqa: E402
import rerun_known_worker_crashes as rkw  # noqa: E402

DRAWING = 'known_crash_drawing_menu.log'
DRAWING_NODE = (
    'tests/test_drawing_menu.py::test_palette_only_rows_stay_in_ctrl_k'
)
KNOWN = 'known_crash.log'
REGRESSION = 'regression.log'


def _fake_python(tmp_path: Path, exit_code: int) -> Path:
    """Interpreter that records argv and exits ``exit_code`` on ``-m pytest``."""
    path = tmp_path / 'fake-python'
    stamp = tmp_path / 'rerun-argv'
    path.write_text(
        '#!/usr/bin/env python3\n'
        'import sys\n'
        f'open({str(stamp)!r}, "a", encoding="utf-8").write("\\0".join(sys.argv) + "\\n")\n'
        f'sys.exit({exit_code})\n',
        encoding='utf-8',
    )
    path.chmod(0o755)
    return path


def _run(
    tmp_path: Path,
    fixture_name: str,
    *,
    rc: int = 1,
    rerun_exit: int = 0,
    extra: list[str] | None = None,
    log_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    fake = _fake_python(tmp_path, rerun_exit)
    if log_text is None:
        log_path = FIXTURES / fixture_name
    else:
        log_path = tmp_path / 'run.log'
        log_path.write_text(log_text, encoding='utf-8')
    summary = tmp_path / 'step-summary.md'
    env = {**os.environ, 'PYTHONPATH': '', 'GITHUB_STEP_SUMMARY': str(summary)}
    proc = subprocess.run(
        [
            sys.executable, str(SCRIPT),
            '--log', str(log_path),
            '--rc', str(rc),
            '--python', str(fake),
            '--', *(extra or []),
        ],
        capture_output=True, text=True, cwd=str(REPO_ROOT),
        env=env,
    )
    return proc


def _rerun_argv(tmp_path: Path) -> list[list[str]]:
    stamp = tmp_path / 'rerun-argv'
    if not stamp.is_file():
        return []
    return [line.split('\0') for line in stamp.read_text(encoding='utf-8').splitlines()]


def test_the_script_reuses_classify_worker_crash_not_a_second_classifier():
    """The register stays the single source; this file must not grow a copy."""
    source = SCRIPT.read_text(encoding='utf-8')
    assert 'import classify_worker_crash' in source
    assert 'classify_log' in source
    assert 'load_known_crash_patterns' in source
    assert 'crashed_nodeids' in source
    assert 'MAX_RECOVERED' in source
    assert 'fatal_errors' in source
    assert 'subprocess.run(cmd, timeout=' in source
    assert 'GITHUB_STEP_SUMMARY' in source
    assert 'if rc != 1:' in source
    assert 'known-crash-file-pattern' not in source
    assert CLASSIFY.is_file()


def test_known_crash_and_rerun_pass_exits_0(tmp_path):
    """Acceptance: known crash + isolated rerun pass → 0, with a warning."""
    proc = _run(tmp_path, DRAWING, rc=1, rerun_exit=0,
                extra=['-m', 'gpu or display'])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert 'KNOWN_CRASH' in proc.stdout
    warning = (
        f'::warning::known worker crash ({rkw.FLAKE_ENTRY}) in {DRAWING_NODE}; '
        'isolated rerun passed'
    )
    assert warning in proc.stdout
    summary = (tmp_path / 'step-summary.md').read_text(encoding='utf-8')
    assert (
        f'recovered 1 known worker crash(es) ({rkw.FLAKE_ENTRY})'
        in summary
    )
    argv = _rerun_argv(tmp_path)
    assert len(argv) == 1, argv
    assert argv[0][1:] == [
        '-m', 'pytest',
        '-p', 'no:xdist', '-p', 'no:cacheprovider',
        '-m', 'gpu or display',
        '--', DRAWING_NODE,
    ]


def test_known_crash_and_rerun_fail_exits_1(tmp_path):
    """Acceptance: known crash + isolated rerun fail → 1. No green warning."""
    proc = _run(tmp_path, DRAWING, rc=1, rerun_exit=1)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert 'KNOWN_CRASH' in proc.stdout
    assert f'isolated rerun failed: {DRAWING_NODE}' in proc.stdout
    assert '::warning::' not in proc.stdout
    assert _rerun_argv(tmp_path), 'the nodeid must have been rerun'


def test_regression_crash_exits_1_without_rerunning(tmp_path):
    """Acceptance: a crash outside the register is REGRESSION → 1."""
    plain = (FIXTURES / KNOWN).read_text(encoding='utf-8')
    rewritten = plain.replace(
        'tests/test_ui_shortcuts.py', 'tests/test_step_export.py',
    )
    assert rewritten != plain
    assert cwc.classify_log(rewritten, cwc.load_known_crash_patterns()) == 'REGRESSION'
    proc = _run(tmp_path, KNOWN, rc=1, rerun_exit=0, log_text=rewritten)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert 'REGRESSION' in proc.stdout
    assert 'not rerunning' in proc.stdout
    assert '::warning::' not in proc.stdout
    assert _rerun_argv(tmp_path) == []


def test_known_crash_plus_unrelated_failed_without_segfault_does_not_rerun(
    tmp_path,
):
    """regression.log has a known crash FAILED but no Fatal Python error.

    Timeouts/OOM stay refused; a crash without a segfault block is the
    same fail-closed path. Mixed reds *with* a segfault still rerun
    (test_known_crash_plus_unrelated_failed_still_reruns_known_crash).
    """
    proc = _run(tmp_path, REGRESSION, rc=1, rerun_exit=0)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert 'REGRESSION' in proc.stdout
    assert 'not rerunning' in proc.stdout
    assert '::warning::' not in proc.stdout
    assert _rerun_argv(tmp_path) == []


def test_a_zero_pytest_rc_does_not_classify_or_rerun(tmp_path):
    proc = _run(tmp_path, DRAWING, rc=0, rerun_exit=1)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _rerun_argv(tmp_path) == []
    assert '::warning::' not in proc.stdout


def test_the_restart_cap_fails_without_rerunning(tmp_path):
    log_text = (FIXTURES / DRAWING).read_text(encoding='utf-8')
    log_text += 'maximum crashed workers reached: 5\n'
    proc = _run(tmp_path, DRAWING, rc=1, rerun_exit=0, log_text=log_text)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert '::error::' in proc.stdout
    assert 'restart cap' in proc.stdout
    assert DRAWING_NODE in proc.stdout
    assert _rerun_argv(tmp_path) == []


def test_crashed_nodeids_reads_the_drawing_menu_fixture():
    """The extractor and the classifier see the same nodeid."""
    log_text = (FIXTURES / DRAWING).read_text(encoding='utf-8')
    assert cwc.crashed_nodeids(log_text) == [DRAWING_NODE]
    assert cwc.failed_nodeids_are_only(log_text, [DRAWING_NODE])
    assert cwc.classify_log(log_text, cwc.load_known_crash_patterns()) == 'KNOWN_CRASH'


def test_failed_nodeids_are_only_rejects_regression_log():
    log_text = (FIXTURES / REGRESSION).read_text(encoding='utf-8')
    crashed = cwc.crashed_nodeids(log_text)
    assert crashed == [
        'tests/test_ui_shortcuts.py::test_the_shortcut_still_exists[F5]',
    ]
    assert not cwc.failed_nodeids_are_only(log_text, crashed)


def test_handle_known_crash_reruns_forwards_markers():
    """The function the CLI wraps: markers ride along, pytest is not xdist."""
    log_text = (FIXTURES / DRAWING).read_text(encoding='utf-8')
    seen: list[list[str]] = []

    def run_pytest(cmd: list[str]) -> int:
        seen.append(cmd)
        return 0

    code = rkw.handle_known_crash_reruns(
        log_text=log_text, rc=1, python='/venv/bin/python',
        extra=['-m', 'gpu or display'], run_pytest=run_pytest,
    )
    assert code == 0
    assert seen == [[
        '/venv/bin/python', '-m', 'pytest',
        '-p', 'no:xdist', '-p', 'no:cacheprovider',
        '-m', 'gpu or display',
        '--', DRAWING_NODE,
    ]]


@pytest.mark.parametrize('other', [
    'tests/test_step_export.py::test_writes_a_valid_step_file',
    'tests/test_drawing_buckets.py::test_palette_only_rows_stay_in_ctrl_k',
])
def test_an_unregistered_crash_site_is_regression_even_if_rerun_would_pass(
    tmp_path, other,
):
    log_text = (FIXTURES / DRAWING).read_text(encoding='utf-8').replace(
        DRAWING_NODE, other,
    )
    assert log_text != (FIXTURES / DRAWING).read_text(encoding='utf-8')
    proc = _run(tmp_path, DRAWING, rc=1, rerun_exit=0, log_text=log_text)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert 'REGRESSION' in proc.stdout
    assert _rerun_argv(tmp_path) == []


def _timeout_killed_ui_log() -> str:
    """A §1-shaped ui crash that pytest-timeout killed: KNOWN_CRASH
    by file glob, plus the timeout markers, so it must not recover."""
    log_text = (FIXTURES / DRAWING).read_text(encoding='utf-8')
    return (
        log_text
        + '+++ Timeout +++\n'
        + 'Timeout (300.0s) from pytest-timeout.\n'
    )


def test_timeout_killed_ui_crash_is_not_recovered(tmp_path):
    """Binding: a timeout-killed ui worker is not recovered."""
    log_text = _timeout_killed_ui_log()
    assert cwc.classify_log(log_text, cwc.load_known_crash_patterns()) == 'KNOWN_CRASH'
    proc = _run(tmp_path, DRAWING, rc=1, rerun_exit=0, log_text=log_text)
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert 'not recover' in proc.stdout
    assert '::warning::' not in proc.stdout
    assert _rerun_argv(tmp_path) == []


def _n_known_crashes_log(n: int) -> str:
    """``n`` registered ui crashes, each with its own Segmentation fault."""
    nodeids = [f'tests/test_ui_{chr(ord("a") + i)}.py::test_{chr(ord("a") + i)}'
               for i in range(n)]
    lines = [
        '============================= test session starts ==============================',
    ]
    for i, nodeid in enumerate(nodeids):
        path = nodeid.split('::')[0]
        func = nodeid.rsplit('::', 1)[-1]
        worker = f'gw{i}'
        lines += [
            'Fatal Python error: Segmentation fault',
            '',
            'Current thread 0x1 (most recent call first):',
            f'  File "/home/user/kenforma/{path}", line 1 in {func}',
            f"worker '{worker}' crashed while running '{nodeid}'",
            f"FAILED {nodeid} - worker '{worker}' crashed while running '{nodeid}'",
        ]
    lines.append(f'= {n} failed, 100 passed in 10.00s =')
    return '\n'.join(lines) + '\n'


def _three_known_crashes_log() -> str:
    """Three registered ui crashes, each with its own Segmentation fault."""
    return _n_known_crashes_log(3)


def test_three_known_crashes_recover_at_max_recovered(tmp_path):
    """MAX_RECOVERED is 3: the 37044782609 serial-step count recovers."""
    assert rkw.MAX_RECOVERED == 3
    log_text = _three_known_crashes_log()
    assert cwc.classify_log(log_text, cwc.load_known_crash_patterns()) == 'KNOWN_CRASH'
    assert len(cwc.crashed_nodeids(log_text)) == 3
    proc = _run(tmp_path, DRAWING, rc=1, rerun_exit=0, log_text=log_text)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert '::warning::' in proc.stdout
    assert len(_rerun_argv(tmp_path)) == 3


def test_more_than_max_recovered_crashes_stays_red_and_lists_nodeids(tmp_path):
    """Binding: 4 known crashes exceed MAX_RECOVERED=3 and list the nodeids."""
    assert rkw.MAX_RECOVERED == 3
    log_text = _n_known_crashes_log(4)
    crashed = cwc.crashed_nodeids(log_text)
    assert cwc.classify_log(log_text, cwc.load_known_crash_patterns()) == 'KNOWN_CRASH'
    assert len(crashed) == 4
    proc = _run(tmp_path, DRAWING, rc=1, rerun_exit=0, log_text=log_text)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert '::error::' in proc.stdout
    assert 'MAX_RECOVERED' in proc.stdout
    for nodeid in crashed:
        assert nodeid in proc.stdout
    assert '::warning::' not in proc.stdout
    assert _rerun_argv(tmp_path) == []


@pytest.mark.parametrize('rc', [2, 3, 4, 5])
def test_nonzero_rc_without_failed_lines_keeps_rc(tmp_path, rc):
    """Binding: rc in {2,3,4,5} with no FAILED keeps that rc; no rerun."""
    proc = _run(tmp_path, 'clean.log', rc=rc, rerun_exit=0)
    assert proc.returncode == rc, proc.stdout + proc.stderr
    assert _rerun_argv(tmp_path) == []
    assert '::warning::' not in proc.stdout


@pytest.mark.parametrize('rc', [2, 3, 4, 5])
def test_known_crash_log_with_pytest_rc_other_than_one_keeps_rc(tmp_path, rc):
    """A1: rc 2–5 with a known-crash log stays that rc and does not rerun."""
    proc = _run(tmp_path, DRAWING, rc=rc, rerun_exit=0)
    assert proc.returncode == rc, proc.stdout + proc.stderr
    assert _rerun_argv(tmp_path) == []
    assert '::warning::' not in proc.stdout


def test_rc_not_one_guard_mutant_fails_open():
    """A1 pin: without ``if rc != 1: return rc`` a known-crash log + rc 2 greens."""
    source = SCRIPT.read_text(encoding='utf-8')
    guard = '    if rc != 1:\n        return rc\n'
    assert source.count(guard) == 1
    ns: dict = {'__file__': str(SCRIPT), '__name__': 'rkw_mutant'}
    exec(compile(source.replace(guard, '', 1), str(SCRIPT), 'exec'), ns)
    log_text = (FIXTURES / DRAWING).read_text(encoding='utf-8')
    seen: list[list[str]] = []

    def run_pytest(cmd: list[str]) -> int:
        seen.append(cmd)
        return 0

    code = ns['handle_known_crash_reruns'](
        log_text=log_text, rc=2, python='python', run_pytest=run_pytest,
    )
    assert code == 0, 'without the guard, rc 2 + known crash must fail open'
    assert seen, 'the mutant reran'


def test_known_crash_without_segfault_is_not_recovered(tmp_path):
    """UI: registered ui crash, node down only, no Fatal Python error."""
    log_text = (FIXTURES / KNOWN).read_text(encoding='utf-8')
    assert 'Fatal Python error' not in log_text
    assert 'node down' in log_text
    assert cwc.classify_log(log_text, cwc.load_known_crash_patterns()) == 'KNOWN_CRASH'
    assert cwc.fatal_errors(log_text) == []
    proc = _run(tmp_path, KNOWN, rc=1, rerun_exit=0)
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert 'Segmentation fault' in proc.stdout
    assert '::warning::' not in proc.stdout
    assert _rerun_argv(tmp_path) == []


@pytest.mark.parametrize('marker', ['+++ Timeout +++', 'Timeout (', 'Timeout >'])
def test_each_timeout_marker_alone_is_not_recovered(tmp_path, marker):
    """N2: each timeout marker by itself refuses recovery."""
    log_text = (FIXTURES / DRAWING).read_text(encoding='utf-8') + marker + '\n'
    assert cwc.classify_log(log_text, cwc.load_known_crash_patterns()) == 'KNOWN_CRASH'
    proc = _run(tmp_path, DRAWING, rc=1, rerun_exit=0, log_text=log_text)
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert 'not recover' in proc.stdout
    assert '::warning::' not in proc.stdout
    assert _rerun_argv(tmp_path) == []


def test_missing_log_flag_is_nonzero():
    """Binding: a missing --log is non-zero."""
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), '--rc', '1'],
        capture_output=True, text=True, cwd=str(REPO_ROOT),
    )
    assert proc.returncode != 0
    assert '--log' in proc.stderr or 'required' in proc.stderr.lower()


# ---------------------------------------------------------------------------
# #3070 / hardware full 37044782609. Literal lines from
# ``gh run view 37044782609 --log`` (job 110963392179, serial GPU /
# display / latex step). Issues are 403 to this agent; the job log
# is the evidence.

# faulthandler dump on the bladerow serial gate. The test then PASSED.
# Same ``Timeout (0:04:00)!`` shape as the clash gate's documented
# 240 s dump.
BLADE_TIMEOUT_37044782609 = (
    'tests/test_bladerow_perf.py::test_single_build_ratio_against_pre_change '
    'Timeout (0:04:00)!'
)
BLADE_PASSED_37044782609 = (
    '[gw0] [  0%] PASSED '
    'tests/test_bladerow_perf.py::test_single_build_ratio_against_pre_change'
)
BLADE_FRAME_37044782609 = (
    '  File "/home/runner/actions-runner/_work/kenforma/kenforma/'
    'tests/test_bladerow_perf.py", line 481 in '
    'test_single_build_ratio_against_pre_change'
)

ALIAS_NODE_37044782609 = (
    'tests/test_ui_alias_wiring.py::TestPlaceAliasWritesTheCall::'
    'test_features_menu_carries_the_row'
)
ALIAS_FATAL_37044782609 = (
    f'{ALIAS_NODE_37044782609} Fatal Python error: Segmentation fault'
)
ALIAS_FRAME_37044782609 = (
    '  File "/home/runner/actions-runner/_work/kenforma/kenforma/'
    'tests/test_ui_alias_wiring.py", line 43 in window'
)
ALIAS_CRASH_37044782609 = (
    "worker 'gw0' crashed while running "
    f"'{ALIAS_NODE_37044782609}'"
)
ALIAS_FAILED_37044782609 = (
    f'FAILED {ALIAS_NODE_37044782609} - {ALIAS_CRASH_37044782609}'
)

FEATURE_NODE_37044782609 = (
    'tests/test_ui_feature_edit_wiring.py::TestOpenEditWriteBack::'
    'test_a_tapped_left_writes_hand'
)
FEATURE_FATAL_37044782609 = (
    f'{FEATURE_NODE_37044782609} Fatal Python error: Segmentation fault'
)
FEATURE_FRAME_37044782609 = (
    '  File "/home/runner/actions-runner/_work/kenforma/kenforma/'
    'tests/test_ui_feature_edit_wiring.py", line 89 in window'
)
FEATURE_CRASH_37044782609 = (
    "worker 'gw1' crashed while running "
    f"'{FEATURE_NODE_37044782609}'"
)
FEATURE_FAILED_37044782609 = (
    f'FAILED {FEATURE_NODE_37044782609} - {FEATURE_CRASH_37044782609}'
)

RML_NODE_37044782609 = (
    'tests/test_ui_rml_wiring.py::TestPlaceRmlWritesTheCall::'
    'test_a_location_kind_refuses'
)
RML_FATAL_37044782609 = (
    f'{RML_NODE_37044782609} Fatal Python error: Segmentation fault'
)
RML_FRAME_37044782609 = (
    '  File "/home/runner/actions-runner/_work/kenforma/kenforma/'
    'tests/test_ui_rml_wiring.py", line 46 in window'
)
RML_CRASH_37044782609 = (
    "worker 'gw2' crashed while running "
    f"'{RML_NODE_37044782609}'"
)
RML_FAILED_37044782609 = (
    f'FAILED {RML_NODE_37044782609} - {RML_CRASH_37044782609}'
)

# pytest-timeout lines from classify_worker_crash.TIMEOUT_LINES, the
# same wording a genuine timeout death prints inside the item.
PYTEST_TIMEOUT_MARK = '+++ Timeout +++'
PYTEST_TIMEOUT_LINE = 'Timeout (300.0s) from pytest-timeout.'


def _hw37044782609_crash_block(
    fatal: str, frame: str, crash: str, failed: str,
) -> str:
    return (
        f'{fatal}\n'
        '\n'
        'Current thread 0x000072ddae4a5740 (most recent call first):\n'
        '  File "/home/runner/actions-runner/_work/kenforma/kenforma/'
        'kenforma/ui/mainwindow.py", line 13448 in _setup_menu\n'
        f'{frame}\n'
        '[gw0] node down: Not properly terminated\n'
        f'{crash}\n'
        f'{failed}\n'
    )


def _hw37044782609_alias_crash() -> str:
    return _hw37044782609_crash_block(
        ALIAS_FATAL_37044782609, ALIAS_FRAME_37044782609,
        ALIAS_CRASH_37044782609, ALIAS_FAILED_37044782609,
    )


def _hw37044782609_perf_gate_plus_alias() -> str:
    """Bladerow dump (then PASSED) plus the first §1 crash."""
    return (
        f'{BLADE_TIMEOUT_37044782609}\n'
        'Thread 0x000072d8837fe6c0 (most recent call first):\n'
        f'{BLADE_FRAME_37044782609}\n'
        f'{BLADE_PASSED_37044782609}\n'
        + _hw37044782609_alias_crash()
        + '= 1 failed, 3341 passed, 19 skipped in 1560.58s (0:26:00) =\n'
    )


def _hw37044782609_three_crashes() -> str:
    """The three serial-step §1 crashes, real nodeids and crash lines."""
    blocks = (
        _hw37044782609_alias_crash()
        + _hw37044782609_crash_block(
            FEATURE_FATAL_37044782609, FEATURE_FRAME_37044782609,
            FEATURE_CRASH_37044782609, FEATURE_FAILED_37044782609,
        )
        + _hw37044782609_crash_block(
            RML_FATAL_37044782609, RML_FRAME_37044782609,
            RML_CRASH_37044782609, RML_FAILED_37044782609,
        )
    )
    return blocks + (
        '= 3 failed, 3341 passed, 19 skipped, 11 warnings in 1560.58s '
        '(0:26:00) =\n'
    )


def test_perf_gate_dump_plus_section1_crash_recovers(tmp_path):
    """#3070: bladerow ``Timeout (0:04:00)!`` must not block the alias crash."""
    log_text = _hw37044782609_perf_gate_plus_alias()
    assert BLADE_TIMEOUT_37044782609 in log_text
    assert ALIAS_FATAL_37044782609 in log_text
    assert 'Timeout (' in log_text
    assert rkw._log_has_timeout(log_text)
    assert not rkw._timeout_in_crashed_sections(
        log_text, [ALIAS_NODE_37044782609],
    )
    blade = rkw._section_for_nodeid(
        log_text,
        'tests/test_bladerow_perf.py::test_single_build_ratio_against_pre_change',
    )
    assert blade is not None
    assert 'Timeout (' in blade
    alias = rkw._section_for_nodeid(log_text, ALIAS_NODE_37044782609)
    assert alias is not None
    assert 'Timeout (' not in alias
    assert cwc.classify_log(log_text, cwc.load_known_crash_patterns()) == 'KNOWN_CRASH'
    proc = _run(tmp_path, DRAWING, rc=1, rerun_exit=0, log_text=log_text)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert '::warning::' in proc.stdout
    assert ALIAS_NODE_37044782609 in proc.stdout
    assert _rerun_argv(tmp_path)


def test_anywhere_timeout_match_mutant_refuses_perf_gate_dump():
    """Mutation flip: revert to an anywhere-match and the first #3070 test fails."""
    source = SCRIPT.read_text(encoding='utf-8')
    scoped = '    if _timeout_in_crashed_sections(log_text, known):\n'
    anywhere = '    if _log_has_timeout(log_text):\n'
    assert source.count(scoped) == 1
    ns: dict = {'__file__': str(SCRIPT), '__name__': 'rkw_mutant'}
    exec(compile(source.replace(scoped, anywhere, 1), str(SCRIPT), 'exec'), ns)
    log_text = _hw37044782609_perf_gate_plus_alias()
    seen: list[list[str]] = []

    def run_pytest(cmd: list[str]) -> int:
        seen.append(cmd)
        return 0

    code = ns['handle_known_crash_reruns'](
        log_text=log_text, rc=1, python='python', run_pytest=run_pytest,
    )
    assert code != 0, 'anywhere-match must refuse the perf-gate dump'
    assert seen == []


def test_timeout_inside_crashed_test_section_is_refused(tmp_path):
    """A pytest-timeout dump on the crashed alias nodeid stays red."""
    log_text = (
        f'{ALIAS_FATAL_37044782609}\n'
        f'{PYTEST_TIMEOUT_MARK}\n'
        f'{PYTEST_TIMEOUT_LINE}\n'
        'Current thread 0x000072ddae4a5740 (most recent call first):\n'
        f'{ALIAS_FRAME_37044782609}\n'
        f'{ALIAS_CRASH_37044782609}\n'
        f'{ALIAS_FAILED_37044782609}\n'
        '= 1 failed, 3341 passed in 10.00s =\n'
    )
    assert rkw._timeout_in_crashed_sections(
        log_text, [ALIAS_NODE_37044782609],
    )
    assert cwc.classify_log(log_text, cwc.load_known_crash_patterns()) == 'KNOWN_CRASH'
    proc = _run(tmp_path, DRAWING, rc=1, rerun_exit=0, log_text=log_text)
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert 'not recover' in proc.stdout
    assert '::warning::' not in proc.stdout
    assert _rerun_argv(tmp_path) == []


def test_oom_on_a_section1_crash_is_refused(tmp_path):
    """OOM is fail-closed even when the rest of the log is a §1 segfault."""
    log_text = _hw37044782609_alias_crash() + 'Out of memory\n'
    assert 'Out of memory' in log_text
    assert rkw._log_has_oom(log_text)
    assert cwc.classify_log(log_text, cwc.load_known_crash_patterns()) == 'KNOWN_CRASH'
    proc = _run(tmp_path, DRAWING, rc=1, rerun_exit=0, log_text=log_text)
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert 'OOM' in proc.stdout or 'Out of memory' in proc.stdout
    assert '::warning::' not in proc.stdout
    assert _rerun_argv(tmp_path) == []


def test_three_real_serial_crashes_from_37044782609_recover(tmp_path):
    """The three nodeids from the serial step recover at MAX_RECOVERED=3."""
    log_text = _hw37044782609_three_crashes()
    crashed = cwc.crashed_nodeids(log_text)
    assert crashed == [
        ALIAS_NODE_37044782609,
        FEATURE_NODE_37044782609,
        RML_NODE_37044782609,
    ]
    assert cwc.classify_log(log_text, cwc.load_known_crash_patterns()) == 'KNOWN_CRASH'
    proc = _run(tmp_path, DRAWING, rc=1, rerun_exit=0, log_text=log_text)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert len(_rerun_argv(tmp_path)) == 3
    for nodeid in crashed:
        assert nodeid in proc.stdout


def _drawing_timeout_before_fatal(insert: str) -> str:
    """QA2 A1: timeout in the dump, before Fatal, on a log with no -v start."""
    plain = (FIXTURES / DRAWING).read_text(encoding='utf-8')
    needle = 'Fatal Python error: Segmentation fault'
    assert needle in plain
    assert not any(
        line.startswith(DRAWING_NODE)
        for line in plain.splitlines()
    )
    return plain.replace(needle, insert + needle, 1)


@pytest.mark.parametrize('insert', [
    'Timeout (0:04:00)!\n'
    'Thread 0x0000730f3efff6c0 (most recent call first):\n'
    '  File "/home/user/kenforma/tests/test_drawing_menu.py", '
    'line 775 in test_palette_only_rows_stay_in_ctrl_k\n',
    '+++ Timeout +++\n',
])
def test_timeout_before_fatal_without_v_start_is_refused(tmp_path, insert):
    """A1: no -v start, dump timeout before Fatal — must refuse.

    Opening the section at FAILED or the crash line (both after the
    dump) would recover; the anywhere-match fallback is what refuses.
    """
    log_text = _drawing_timeout_before_fatal(insert)
    assert rkw._section_for_nodeid(log_text, DRAWING_NODE) is None
    assert rkw._timeout_in_crashed_sections(log_text, [DRAWING_NODE])
    assert cwc.classify_log(log_text, cwc.load_known_crash_patterns()) == 'KNOWN_CRASH'
    proc = _run(tmp_path, DRAWING, rc=1, rerun_exit=0, log_text=log_text)
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert 'not recover' in proc.stdout
    assert '::warning::' not in proc.stdout
    assert _rerun_argv(tmp_path) == []


def test_bladerow_dump_after_the_crash_still_recovers(tmp_path):
    """N1: crash first, then the bladerow dump as the next -v start."""
    log_text = (
        _hw37044782609_alias_crash()
        + f'{BLADE_TIMEOUT_37044782609}\n'
        + f'{BLADE_FRAME_37044782609}\n'
        + f'{BLADE_PASSED_37044782609}\n'
        + '= 1 failed, 3341 passed in 1560.58s (0:26:00) =\n'
    )
    alias = rkw._section_for_nodeid(log_text, ALIAS_NODE_37044782609)
    assert alias is not None
    assert 'Timeout (' not in alias
    blade = rkw._section_for_nodeid(
        log_text,
        'tests/test_bladerow_perf.py::test_single_build_ratio_against_pre_change',
    )
    assert blade is not None
    assert 'Timeout (' in blade
    assert not rkw._timeout_in_crashed_sections(
        log_text, [ALIAS_NODE_37044782609],
    )
    assert cwc.classify_log(log_text, cwc.load_known_crash_patterns()) == 'KNOWN_CRASH'
    proc = _run(tmp_path, DRAWING, rc=1, rerun_exit=0, log_text=log_text)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _rerun_argv(tmp_path)


# ---------------------------------------------------------------------------
# #3460 / hardware full 39289784814 (glued Fatal) and #3454 mixed reds.

GLUED = 'known_crash_drawing_menu_glued_fatal.log'
GLUED_NODE = (
    'tests/test_drawing_menu.py::'
    'test_drawing_menu_everyday_top_and_group_submenus'
)
_MIXED_FAILED = (
    'FAILED tests/test_assembly_solver.py::TestWarmStart::'
    'test_warm_start_flag_set[dense] - AssertionError: assert False\n'
)


def _mixed_with_real_failed(plain: str) -> str:
    """A known-crash log plus an unrelated assertion FAILED."""
    old = '1 failed,'
    assert old in plain
    return plain.replace(old, '2 failed,', 1) + _MIXED_FAILED


def test_glued_fatal_known_crash_recovers(tmp_path):
    """#3457: glued Fatal + registered FAILED crash line still reruns."""
    log_text = (FIXTURES / GLUED).read_text(encoding='utf-8')
    assert cwc.classify_log(log_text, cwc.load_known_crash_patterns()) == 'KNOWN_CRASH'
    assert cwc.fatal_errors(cwc.strip_github_timestamps(log_text)) == [
        ('Segmentation fault', None)]
    proc = _run(tmp_path, GLUED, rc=1, rerun_exit=0)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert 'KNOWN_CRASH' in proc.stdout
    assert GLUED_NODE in proc.stdout
    assert 'isolated rerun passed' in proc.stdout
    assert _rerun_argv(tmp_path)


def test_known_crash_plus_unrelated_failed_still_reruns_known_crash(tmp_path):
    """#3454: other reds must not skip the known-crash isolated rerun.

    The step stays red because of the real FAILED; the known crash is
    recovered so it does not add a red of its own.
    """
    plain = (FIXTURES / DRAWING).read_text(encoding='utf-8')
    mixed = _mixed_with_real_failed(plain)
    assert mixed != plain
    assert cwc.classify_log(mixed, cwc.load_known_crash_patterns()) == 'REGRESSION'
    proc = _run(tmp_path, DRAWING, rc=1, rerun_exit=0, log_text=mixed)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert 'REGRESSION' in proc.stdout
    assert 'other failures remain' in proc.stdout
    assert 'recovered 1 known worker crash' in proc.stdout
    warning = (
        f'::warning::known worker crash ({rkw.FLAKE_ENTRY}) in {DRAWING_NODE}; '
        'isolated rerun passed'
    )
    assert warning in proc.stdout
    argv = _rerun_argv(tmp_path)
    assert len(argv) == 1, argv
    assert DRAWING_NODE in argv[0]
    summary = (tmp_path / 'step-summary.md').read_text(encoding='utf-8')
    assert 'other failures remain' in summary


def test_glued_fatal_plus_unrelated_failed_still_reruns(tmp_path):
    """Glued Fatal (no test file on the stack) plus another red still reruns."""
    plain = (FIXTURES / GLUED).read_text(encoding='utf-8')
    mixed = _mixed_with_real_failed(plain)
    assert cwc.classify_log(mixed, cwc.load_known_crash_patterns()) == 'REGRESSION'
    proc = _run(tmp_path, GLUED, rc=1, rerun_exit=0, log_text=mixed)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert 'other failures remain' in proc.stdout
    assert GLUED_NODE in proc.stdout
    assert _rerun_argv(tmp_path)


def test_verdict_not_known_crash_short_circuit_mutant_skips_mixed_reds():
    """Old `if verdict != KNOWN_CRASH: return rc` skipped the #3454 rerun."""
    source = SCRIPT.read_text(encoding='utf-8')
    needle = '    if not known:\n'
    insert = (
        '    if verdict != cwc.KNOWN_CRASH:\n'
        "        print('not an isolated flake-register §1 crash; "
        "not rerunning', flush=True)\n"
        '        return rc\n'
        '\n'
    )
    assert source.count(needle) == 1
    ns: dict = {'__file__': str(SCRIPT), '__name__': 'rkw_mutant'}
    exec(compile(source.replace(needle, insert + needle, 1), str(SCRIPT), 'exec'), ns)
    mixed = _mixed_with_real_failed(
        (FIXTURES / DRAWING).read_text(encoding='utf-8'))
    seen: list[list[str]] = []

    def run_pytest(cmd: list[str]) -> int:
        seen.append(cmd)
        return 0

    code = ns['handle_known_crash_reruns'](
        log_text=mixed, rc=1, python='python', run_pytest=run_pytest,
    )
    assert code == 1
    assert seen == [], 'old short-circuit must not rerun mixed reds'
    # Production still reruns.
    seen_now: list[list[str]] = []

    def run_now(cmd: list[str]) -> int:
        seen_now.append(cmd)
        return 0

    code_now = rkw.handle_known_crash_reruns(
        log_text=mixed, rc=1, python='python', run_pytest=run_now,
    )
    assert code_now == 1
    assert seen_now, 'production must rerun the known crash'


def test_file_match_only_segfault_cover_mutant_refuses_glued_fatal():
    """Old remaining.remove(test_file) missed a Fatal with no test file."""
    source = SCRIPT.read_text(encoding='utf-8')
    old = (
        '        if test_file in remaining:\n'
        '            remaining.remove(test_file)\n'
        '        elif None in remaining:\n'
        '            remaining.remove(None)\n'
        '        else:\n'
        '            return False\n'
    )
    new = (
        '        try:\n'
        '            remaining.remove(test_file)\n'
        '        except ValueError:\n'
        '            return False\n'
    )
    assert source.count(old) == 1
    ns: dict = {'__file__': str(SCRIPT), '__name__': 'rkw_mutant'}
    exec(compile(source.replace(old, new, 1), str(SCRIPT), 'exec'), ns)
    log_text = (FIXTURES / GLUED).read_text(encoding='utf-8')
    seen: list[list[str]] = []

    def run_pytest(cmd: list[str]) -> int:
        seen.append(cmd)
        return 0

    code = ns['handle_known_crash_reruns'](
        log_text=log_text, rc=1, python='python', run_pytest=run_pytest,
    )
    assert code != 0, 'file-only cover must refuse the glued Fatal'
    assert seen == []
    code_now = rkw.handle_known_crash_reruns(
        log_text=log_text, rc=1, python='python', run_pytest=run_pytest,
    )
    assert code_now == 0
    assert seen, 'production must recover the glued Fatal'
