"""
tests/test_classify_worker_crash.py
====================================
Pins `scripts/classify_worker_crash.py` against real-shaped
`pytest -rfE` logs (`tests/fixtures/worker_crash_logs/`) plus a couple
of edge cases the fixtures don't cover on their own: an unattributed
`node down` (the "no test body on the stack" case
`docs/flake-register.md` §1 documents for this same crash family), and
that the known-crash pattern really does come from the register rather
than from a copy baked into this test.

Widened 2026-09-09: the register's own finding (#416, #427) is that
this crash needs *history*, not a fixed file — a stale sip wrapper
left behind by a window one test file built can be read back by a
completely different `tests/test_ui_*.py` file's `findChildren` call.
Matching on an enumerated two-file list undercounted the family twice
in one integration round: a crash in `test_ui_shortcuts.py` at a
parametrize case the register hadn't logged yet, and a crash in
`test_ui_face_highlight_wiring.py`, which wasn't on the list at all.
Both are exactly the shape the mechanism predicts, so the classifier
now matches by glob (`tests/test_ui_*.py`) instead.

Narrow add 2026-09-27 (Lead 2's ruling, option (a)): the register now
carries a second marker line naming one exact file,
`tests/test_drawing_menu.py`, which builds a real `KenformaMainWindow`
but sits outside the ui glob. Two sightings (#2750, #2743).
`known_crash_drawing_menu.log` is trimmed from the #2750 job log: the
crash block, the node-down lines and the FAILED lines. GitHub's
timestamps and the other workers' interleaved lines are dropped, and
runner paths are rewritten to `/home/user/...` like the other fixtures.
The add is exact-file on purpose, so the tests below also pin that
other non-ui files with the very same crash shape stay REGRESSION.

Serial crashes, 2026-09-28: the hardware full job's serial display tier
segfaulted on two main runs in a row, and both job logs came out CLEAN.
Trimmed from those logs, timestamps dropped and runner paths rewritten:
`known_crash_serial_fba.log` (36379113946: faulthandler's block, the
current thread in `tests/test_ui_fba_wiring.py`'s `window` fixture) and
`known_crash_serial_radial_qapp.log` (36377867529: in
`tests/test_ui_radial_menu_wiring.py`'s `qapp`). The same runs had a
real failure in the pure+occ tier, which ran without `-rfE`, so only the
FAILURES section and the closing count show it:
`regression_occ6_pure_tier.log`.

Verbose same-line fatals, 2026-10-02: hardware full 37033852285
(@25ea8f48) and 37026530985 (@58cb63a6) printed the pytest -v nodeid
on the same line as ``Fatal Python error: Segmentation fault``. The
^-anchored pattern missed both, so #3034 skipped the rerun. The
literal lines below are copied from ``gh run view --log``.

Glued progress-dot Fatal, 2026-10-19: hardware full 39289784814 job
118187114651 (#3457). pytest -q glued ``Fatal Python error:
Segmentation fault`` and ``[gw7] node down`` onto progress dots; the
current thread named no ``tests/test_*.py`` file. The classifier
returned REGRESSION. ``known_crash_drawing_menu_glued_fatal.log`` is
trimmed from that job log, timestamps kept. Source offsets in the
downloaded log: 327-363, 365-366, 432-436, 48461-48462 (364
Extension modules dropped).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parent.parent
SCRIPT = REPO_ROOT / 'scripts' / 'classify_worker_crash.py'
FIXTURES = Path(__file__).parent / 'fixtures' / 'worker_crash_logs'

sys.path.insert(0, str(REPO_ROOT / 'scripts'))
import classify_worker_crash as cwc  # noqa: E402


@pytest.mark.parametrize('fixture_name, expected', [
    ('clean.log', 'CLEAN'),
    ('known_crash.log', 'KNOWN_CRASH'),
    ('regression.log', 'REGRESSION'),
    ('known_crash_ui_shortcuts_variant.log', 'KNOWN_CRASH'),
    ('known_crash_ui_face_highlight.log', 'KNOWN_CRASH'),
    ('known_crash_drawing_menu.log', 'KNOWN_CRASH'),
    ('known_crash_drawing_menu_glued_fatal.log', 'KNOWN_CRASH'),
    ('known_crash_serial_fba.log', 'KNOWN_CRASH'),
    ('known_crash_serial_radial_qapp.log', 'KNOWN_CRASH'),
    ('regression_occ6_pure_tier.log', 'REGRESSION'),
])
def test_fixture_log_classifies_as_expected(fixture_name, expected):
    log_text = (FIXTURES / fixture_name).read_text(encoding='utf-8')
    known_patterns = cwc.load_known_crash_patterns()
    assert cwc.classify_log(log_text, known_patterns) == expected


@pytest.mark.parametrize('fixture_name, expected_exit', [
    ('clean.log', 0),
    ('known_crash.log', 0),
    ('regression.log', 1),
    ('known_crash_ui_shortcuts_variant.log', 0),
    ('known_crash_ui_face_highlight.log', 0),
    ('known_crash_drawing_menu.log', 0),
    ('known_crash_drawing_menu_glued_fatal.log', 0),
    ('known_crash_serial_fba.log', 0),
    ('known_crash_serial_radial_qapp.log', 0),
    ('regression_occ6_pure_tier.log', 1),
])
def test_cli_prints_verdict_and_exits_accordingly(fixture_name, expected_exit):
    """The lead runs this as a shell gate, so the exit code matters as
    much as the printed word."""
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), str(FIXTURES / fixture_name)],
        capture_output=True, text=True,
    )
    assert proc.returncode == expected_exit
    assert proc.stdout.strip() in ('CLEAN', 'KNOWN_CRASH', 'REGRESSION')


def test_cli_reads_stdin_when_no_path_given():
    log_text = (FIXTURES / 'clean.log').read_text(encoding='utf-8')
    proc = subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=log_text, capture_output=True, text=True,
    )
    assert proc.returncode == 0
    assert proc.stdout.strip() == 'CLEAN'


def _as_github_job_log(log_text: str) -> str:
    """`log_text` the way GitHub serves a job log: every line prefixed
    with a `YYYY-MM-DDTHH:MM:SS.fffffffZ ` timestamp, a UTF-8 BOM on the
    first line, and a blank line kept as its bare prefix plus a space."""
    lines = log_text.splitlines()
    out = [
        f'2026-09-27T23:16:{i % 60:02d}.{i:07d}Z {line}'
        for i, line in enumerate(lines)
    ]
    out.append('2026-09-27T23:17:00.0000000Z ')
    return '\ufeff' + '\n'.join(out) + '\n'


@pytest.mark.parametrize('fixture_name, expected', [
    ('known_crash.log', 'KNOWN_CRASH'),
    ('known_crash_ui_face_highlight.log', 'KNOWN_CRASH'),
    ('regression.log', 'REGRESSION'),
    ('clean.log', 'CLEAN'),
    ('known_crash_serial_fba.log', 'KNOWN_CRASH'),
    ('known_crash_serial_radial_qapp.log', 'KNOWN_CRASH'),
    ('regression_occ6_pure_tier.log', 'REGRESSION'),
])
def test_a_timestamped_github_job_log_classifies_like_the_plain_one(fixture_name, expected):
    """A log downloaded from GitHub Actions carries a timestamp on every
    line. The FAILED and `node down` patterns are anchored at the start
    of a line, so without stripping it a known crash or a regression
    came out CLEAN."""
    plain = (FIXTURES / fixture_name).read_text(encoding='utf-8')
    stamped = _as_github_job_log(plain)
    assert stamped != plain
    # The pattern is not what is under test here, so it is passed as a
    # literal; the CLI test below reads the register's own.
    assert cwc.classify_log(plain, 'tests/test_ui_*.py') == expected
    assert cwc.classify_log(stamped, 'tests/test_ui_*.py') == expected


@pytest.mark.parametrize('fixture_name, expected, expected_exit', [
    ('known_crash.log', 'KNOWN_CRASH', 0),
    ('regression.log', 'REGRESSION', 1),
])
def test_cli_classifies_a_timestamped_job_log_like_the_plain_one(
    tmp_path, fixture_name, expected, expected_exit,
):
    """The lead's gate is the CLI on a downloaded log, by path or stdin."""
    stamped = _as_github_job_log((FIXTURES / fixture_name).read_text(encoding='utf-8'))
    path = tmp_path / 'job.log'
    path.write_text(stamped, encoding='utf-8')
    for args, stdin in (([str(path)], None), ([], stamped)):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            input=stdin, capture_output=True, text=True,
        )
        assert proc.stdout.strip() == expected
        assert proc.returncode == expected_exit


def test_strip_github_timestamps_leaves_a_plain_log_alone():
    """Only the GitHub prefix at the start of a line goes. A plain log,
    and a timestamp that is not at the start of a line, are unchanged."""
    plain = (FIXTURES / 'regression.log').read_text(encoding='utf-8')
    assert cwc.strip_github_timestamps(plain) == plain
    assert cwc.strip_github_timestamps(_as_github_job_log(plain)) == plain + '\n'
    inline = 'E   assert "2026-09-27T23:16:23.5741309Z x" == "y"\n'
    assert cwc.strip_github_timestamps(inline) == inline


def test_unattributed_node_down_with_nothing_else_failed_is_known_crash():
    """The register's own 'no test body on the stack' site: a worker
    dies between tests, so xdist has no crashitem to attribute a FAILED
    line to -- only the bare node-down line. Nothing else in the run
    failed, so this is still the known family, not a new regression."""
    log_text = (
        "[gw3] node down: Not properly terminated\n"
        "================= 9759 passed, 63 skipped in 340.12s =================\n"
    )
    known_patterns = cwc.load_known_crash_patterns()
    assert cwc.classify_log(log_text, known_patterns) == 'KNOWN_CRASH'


def test_crash_attributed_to_an_unregistered_file_is_a_regression():
    """Same shape as a known crash -- a FAILED line whose reason matches
    xdist's own crash-attribution string -- but at a file outside the
    tests/test_ui_*.py family this register's pattern covers. A new
    crash site in an unrelated file is news, not this entry."""
    log_text = (
        "[gw2] node down: Not properly terminated\n"
        "FAILED tests/test_step_export.py::test_writes_a_valid_step_file - "
        "worker 'gw2' crashed while running "
        "'tests/test_step_export.py::test_writes_a_valid_step_file'\n"
        "================= 1 failed, 9758 passed, 63 skipped in 340.12s ========\n"
    )
    known_patterns = cwc.load_known_crash_patterns()
    assert cwc.classify_log(log_text, known_patterns) == 'REGRESSION'


def test_any_ui_test_file_matches_the_pattern_not_just_the_two_named_first():
    """The widening's whole point: a third, previously-unregistered
    tests/test_ui_*.py file crashing is still KNOWN_CRASH, because the
    mechanism (a stale wrapper from a window a *different* file built)
    predicts the detector moves, not that these two files are special."""
    log_text = (
        "[gw1] node down: Not properly terminated\n"
        "FAILED tests/test_ui_right_button.py::test_a_held_press_opens_the_radial - "
        "worker 'gw1' crashed while running "
        "'tests/test_ui_right_button.py::test_a_held_press_opens_the_radial'\n"
        "================= 1 failed, 9758 passed, 63 skipped in 340.12s ========\n"
    )
    known_patterns = cwc.load_known_crash_patterns()
    assert cwc.classify_log(log_text, known_patterns) == 'KNOWN_CRASH'


def test_known_crash_pattern_comes_from_the_register_not_a_hardcoded_copy():
    """The register is the single source, per the script's own
    docstring -- assert that at least contractually, not just by not
    having duplicated the pattern anywhere in this test file. Two
    marker lines: the ui glob, and the one exact file Lead 2 ruled in."""
    known_patterns = cwc.load_known_crash_patterns()
    assert known_patterns == ('tests/test_ui_*.py', 'tests/test_drawing_menu.py')
    register_text = (REPO_ROOT / 'docs' / 'flake-register.md').read_text(encoding='utf-8')
    assert 'known-crash-file-pattern' in register_text


@pytest.mark.parametrize('other_file', [
    # Both build a real KenformaMainWindow too, outside tests/test_ui_*.py.
    'tests/test_shortcut_conflicts.py',
    'tests/test_assembly_context_menu.py',
    # A sibling of the registered file: the add is one exact file,
    # not tests/test_drawing_*.py.
    'tests/test_drawing_buckets.py',
])
def test_the_drawing_menu_crash_shape_in_another_non_ui_file_is_still_a_regression(other_file):
    """The #2750 fixture, unchanged except that the crashed file is renamed.
    The exact-file marker must not turn into a glob by accident. The
    same window-construction crash in any other non-ui file is still
    news, not this entry."""
    log_text = (FIXTURES / 'known_crash_drawing_menu.log').read_text(encoding='utf-8')
    assert 'tests/test_drawing_menu.py' in log_text
    renamed = log_text.replace('tests/test_drawing_menu.py', other_file)
    known_patterns = cwc.load_known_crash_patterns()
    assert cwc.classify_log(renamed, known_patterns) == 'REGRESSION'


def test_classify_log_still_accepts_a_single_pattern_string():
    """A single glob string is one pattern, not a sequence of
    one-character patterns."""
    log_text = (FIXTURES / 'known_crash_drawing_menu.log').read_text(encoding='utf-8')
    assert cwc.classify_log(log_text, 'tests/test_drawing_menu.py') == 'KNOWN_CRASH'
    assert cwc.classify_log(log_text, 'tests/test_ui_*.py') == 'REGRESSION'


# ---------------------------------------------------------------------------
# Serial crashes (hardware full 36377867529, 36379113946).

UI = 'tests/test_ui_*.py'
FBA = 'tests/test_ui_fba_wiring.py'


def _fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding='utf-8')


def test_the_serial_segfault_is_read_from_the_current_thread():
    """The innermost tests/test_*.py frame names the file, a fixture's
    frame included; the checkout path in front of it does not count."""
    assert cwc.fatal_errors(_fixture('known_crash_serial_fba.log')) == [
        ('Segmentation fault', FBA)]
    assert cwc.fatal_errors(_fixture('known_crash_serial_radial_qapp.log')) == [
        ('Segmentation fault', 'tests/test_ui_radial_menu_wiring.py')]
    # The worker's block in the #2750 fixture, after another thread's.
    assert cwc.fatal_errors(_fixture('known_crash_drawing_menu.log')) == [
        ('Segmentation fault', 'tests/test_drawing_menu.py')]


def test_the_real_serial_crash_logs_are_no_longer_clean():
    """Both main full logs as the job served them: a serial segfault in
    a ui file plus the occ-6 failure only the closing count shows. The
    crash alone is the known family; with the failure it is REGRESSION,
    and before this change it was CLEAN."""
    serial = _fixture('known_crash_serial_fba.log')
    pure = _fixture('regression_occ6_pure_tier.log')
    job = _as_github_job_log(pure + serial)
    assert cwc.classify_log(job, UI) == 'REGRESSION'
    assert cwc.classify_log(_as_github_job_log(serial), UI) == 'KNOWN_CRASH'
    # The count is the reason: drop it and only the crash is left.
    healed = pure.replace('1 failed, 25095 passed', '25096 passed')
    assert healed != pure
    assert cwc.classify_log(healed + serial, UI) == 'KNOWN_CRASH'
    assert cwc.classify_log(healed, UI) == 'CLEAN'


@pytest.mark.parametrize('other_file', [
    'tests/test_step_export.py',
    'tests/test_drawing_menu_extra.py',
    'tests/gpu/test_ui_like.py',
])
def test_a_serial_segfault_in_an_unregistered_file_is_a_regression(other_file):
    renamed = _fixture('known_crash_serial_fba.log').replace(FBA, other_file)
    assert renamed != _fixture('known_crash_serial_fba.log')
    assert cwc.classify_log(renamed, cwc.load_known_crash_patterns()) == 'REGRESSION'


def test_a_serial_segfault_with_no_test_on_the_stack_is_a_regression():
    """One process, no worker went down, no test file running: not the
    family. With a node-down line it is the register's 'no test body'
    case, as before."""
    log_text = ''.join(
        line for line in _fixture('known_crash_serial_fba.log').splitlines(True)
        if FBA not in line)
    assert cwc.fatal_errors(log_text) == [('Segmentation fault', None)]
    assert cwc.classify_log(log_text, UI) == 'REGRESSION'
    down = '[gw0] node down: Not properly terminated\n'
    assert cwc.classify_log(log_text + down, UI) == 'KNOWN_CRASH'


def test_a_fatal_error_other_than_a_segfault_is_a_regression():
    log_text = _fixture('known_crash_serial_fba.log').replace(
        'Fatal Python error: Segmentation fault', 'Fatal Python error: Aborted')
    assert cwc.fatal_errors(log_text) == [('Aborted', FBA)]
    assert cwc.classify_log(log_text, UI) == 'REGRESSION'


def test_a_conftest_frame_does_not_name_the_file():
    """A fixture in tests/conftest.py can be the innermost tests frame;
    the file is still the test_*.py one further out."""
    log_text = _fixture('known_crash_serial_radial_qapp.log')
    frame = '  File "/home/user/kenforma/tests/test_ui_radial_menu_wiring.py"'
    assert frame in log_text
    log_text = log_text.replace(
        frame,
        '  File "/home/user/kenforma/tests/conftest.py", line 90 in qapp\n' + frame)
    assert cwc.classify_log(log_text, UI) == 'KNOWN_CRASH'


def test_a_checkout_under_a_tests_directory_still_resolves():
    """The path is cut at its last /tests/."""
    log_text = _fixture('known_crash_serial_fba.log').replace(
        '/home/user/kenforma/', '/home/user/tests/ksrc/')
    assert cwc.fatal_errors(log_text) == [('Segmentation fault', FBA)]
    assert cwc.classify_log(log_text, UI) == 'KNOWN_CRASH'


def _crash_line(nodeid: str, worker: str = 'gw0') -> str:
    return f"worker '{worker}' crashed while running '{nodeid}'"


@pytest.mark.parametrize('nodeid, expected', [
    ('tests/test_ui_fba_wiring.py::test_the_fba_menu_exists', 'KNOWN_CRASH'),
    ('tests/test_step_export.py::test_writes_a_valid_step_file', 'REGRESSION'),
])
def test_xdist_crash_line_on_its_own_is_read(nodeid, expected):
    """No -rfE: only the FAILURES section's own line and the count."""
    log_text = (
        '[gw0] node down: Not properly terminated\n'
        'replacing crashed worker gw0\n'
        '=================================== FAILURES ===================================\n'
        f'_____ {nodeid.split("::")[0]} _____\n'
        '[gw0] linux -- Python 3.12.13 /home/user/kf-venv/bin/python\n'
        f'{_crash_line(nodeid)}\n'
        '1 failed, 147 passed, 3 skipped in 1380.10s (0:23:00)\n'
    )
    assert cwc.classify_log(log_text, UI) == expected
    assert cwc.classify_log(_as_github_job_log(log_text), UI) == expected


@pytest.mark.parametrize('nodeid, expected', [
    ('tests/test_ui_fba_wiring.py::test_the_fba_menu_exists', 'KNOWN_CRASH'),
    ('tests/test_step_export.py::test_writes_a_valid_step_file', 'REGRESSION'),
])
def test_a_failed_line_cut_off_after_crashed_is_a_crash_of_its_own_test(nodeid, expected):
    log_text = (
        '[gw0] node down: Not properly terminated\n'
        f"FAILED {nodeid} - worker 'gw0' crashed whi...\n"
        '= 1 failed, 147 passed in 1380.10s (0:23:00) =\n'
    )
    assert cwc.classify_log(log_text, UI) == expected
    # With xdist's whole line elsewhere in the log the verdict holds and
    # the crash counts once.
    both = log_text + _crash_line(nodeid) + '\n'
    assert cwc.classify_log(both, UI) == expected


@pytest.mark.parametrize('summary', [
    '================== 2 failed, 9758 passed, 63 skipped in 340.12s (0:05:40) ================',
    '2 failed, 9758 passed, 63 skipped in 340.12s (0:05:40)',
    '= 1 failed, 1 error, 9758 passed in 340.12s =',
    '1 failed, 2 errors in 3.00s',
])
def test_more_red_in_the_count_than_crashes_is_a_regression(summary):
    """known_crash.log with its count raised: a failure beyond the one
    crash, with no FAILED line of its own."""
    plain = _fixture('known_crash.log')
    old = '================== 1 failed, 9759 passed, 63 skipped in 340.12s (0:05:40) ================'
    assert old in plain
    assert cwc.classify_log(plain, UI) == 'KNOWN_CRASH'
    assert cwc.classify_log(plain.replace(old, summary), UI) == 'REGRESSION'


def test_two_crashes_and_a_count_of_two_is_still_known():
    """Option A's serial tier: xdist restarts the worker, so one run can
    hold several crashes, each with its FAILED line."""
    first = 'tests/test_ui_fba_wiring.py::test_a'
    second = 'tests/test_ui_radial_menu_wiring.py::test_b'
    log_text = (
        '[gw0] node down: Not properly terminated\n'
        'replacing crashed worker gw0\n'
        '[gw1] node down: Not properly terminated\n'
        'replacing crashed worker gw1\n'
        f'FAILED {first} - {_crash_line(first)}\n'
        f"FAILED {second} - {_crash_line(second, 'gw1')}\n"
        '= 2 failed, 146 passed in 1380.10s (0:23:00) =\n'
    )
    assert cwc.classify_log(log_text, UI) == 'KNOWN_CRASH'
    assert cwc.classify_log(log_text.replace('2 failed', '3 failed'), UI) == 'REGRESSION'


def test_a_clean_log_with_a_count_line_is_still_clean():
    for summary in ('45 passed, 28 deselected in 16.42s',
                    '= 9759 passed, 63 skipped, 20 xfailed in 340.12s ='):
        assert cwc.classify_log(summary + '\n', UI) == 'CLEAN'


def test_crashed_nodeids_reads_the_same_lines_classify_log_does():
    """The rerun script must not invent a second extractor."""
    known = _fixture('known_crash_drawing_menu.log')
    assert cwc.crashed_nodeids(known) == [
        'tests/test_drawing_menu.py::test_palette_only_rows_stay_in_ctrl_k']
    assert cwc.failed_nodeids_are_only(
        known, cwc.crashed_nodeids(known))
    mixed = _fixture('regression.log')
    assert cwc.crashed_nodeids(mixed) == [
        'tests/test_ui_shortcuts.py::test_the_shortcut_still_exists[F5]']
    assert not cwc.failed_nodeids_are_only(mixed, cwc.crashed_nodeids(mixed))


# ---------------------------------------------------------------------------
# Verbose same-line Fatal Python error (hardware full 37033852285,
# 37026530985). Literal lines copied from `gh run view --log`.

# main hardware full 37033852285 @ 25ea8f48
INLINE_FATAL_37033852285 = (
    'tests/test_ui_apm_wiring.py::TestPlaceApmWritesTheCall::'
    'test_a_basic_dimension_refuses Fatal Python error: Segmentation fault'
)

# main hardware full 37026530985 @ 58cb63a6
INLINE_FATAL_37026530985_CONTEXT = (
    'tests/test_ui_context_menu_wiring.py::TestProperties::'
    'test_no_target_at_all Fatal Python error: Segmentation fault'
)
INLINE_FATAL_37026530985_EMPHASIS = (
    'tests/test_ui_emphasis_settings_wiring.py::'
    'test_picking_a_part_tint_stores_and_applies '
    'Fatal Python error: Segmentation fault'
)

# Genuine timeout / OOM lines: not a Fatal Python error. Their classify
# verdict must stay what the ^-anchored pattern already produced.
TIMEOUT_LINES = (
    '+++ Timeout +++',
    'Timeout (300.0s) from pytest-timeout.',
    'Timeout (>300.0s) from pytest-timeout.',
    'Timeout >300s tests/test_geometry_split_face_edges.py::test_probe',
    'Timeout (0:04:00)!',
)
OOM_LINES = (
    'Killed',
    'MemoryError',
    'Out of memory',
)


def _inline_verbose_crash_log(inline_line: str, nodeid: str) -> str:
    """The verbose fatal line plus the current-thread frame that names
    the file, and xdist's crash attribution, as the #3034 rerun reads."""
    test_file = nodeid.split('::')[0]
    return (
        f'{inline_line}\n'
        '\n'
        'Current thread 0x000079a3290b3740 (most recent call first):\n'
        f'  File "/home/user/kenforma/{test_file}", line 46 in window\n'
        '[gw0] node down: Not properly terminated\n'
        f"worker 'gw0' crashed while running '{nodeid}'\n"
        f"FAILED {nodeid} - worker 'gw0' crashed while running '{nodeid}'\n"
        '= 1 failed, 3330 passed, 19 skipped, 11 warnings in 1190.40s '
        '(0:19:50) =\n'
    )


@pytest.mark.parametrize('inline_line, nodeid, test_file', [
    (
        INLINE_FATAL_37033852285,
        'tests/test_ui_apm_wiring.py::TestPlaceApmWritesTheCall::'
        'test_a_basic_dimension_refuses',
        'tests/test_ui_apm_wiring.py',
    ),
    (
        INLINE_FATAL_37026530985_CONTEXT,
        'tests/test_ui_context_menu_wiring.py::TestProperties::'
        'test_no_target_at_all',
        'tests/test_ui_context_menu_wiring.py',
    ),
    (
        INLINE_FATAL_37026530985_EMPHASIS,
        'tests/test_ui_emphasis_settings_wiring.py::'
        'test_picking_a_part_tint_stores_and_applies',
        'tests/test_ui_emphasis_settings_wiring.py',
    ),
])
def test_verbose_inline_fatal_from_hardware_full_is_read(
    inline_line, nodeid, test_file,
):
    """pytest -v glued the nodeid to Fatal Python error; a ^-anchored
    pattern missed it and #3034 skipped the known-crash rerun."""
    assert inline_line.endswith('Fatal Python error: Segmentation fault')
    assert not inline_line.startswith('Fatal Python error:')
    assert cwc.fatal_errors(inline_line + '\n') == [
        ('Segmentation fault', None)]
    log_text = _inline_verbose_crash_log(inline_line, nodeid)
    assert inline_line in log_text
    assert cwc.fatal_errors(log_text) == [('Segmentation fault', test_file)]
    assert cwc.classify_log(log_text, UI) == 'KNOWN_CRASH'
    assert cwc.classify_log(_as_github_job_log(log_text), UI) == 'KNOWN_CRASH'


def test_both_inline_fatals_from_37026530985_are_read():
    """Two verbose same-line fatals in one log, as on 37026530985."""
    first = _inline_verbose_crash_log(
        INLINE_FATAL_37026530985_CONTEXT,
        'tests/test_ui_context_menu_wiring.py::TestProperties::'
        'test_no_target_at_all',
    )
    second = _inline_verbose_crash_log(
        INLINE_FATAL_37026530985_EMPHASIS,
        'tests/test_ui_emphasis_settings_wiring.py::'
        'test_picking_a_part_tint_stores_and_applies',
    )
    log_text = first + second
    assert INLINE_FATAL_37026530985_CONTEXT in log_text
    assert INLINE_FATAL_37026530985_EMPHASIS in log_text
    assert cwc.fatal_errors(log_text) == [
        ('Segmentation fault', 'tests/test_ui_context_menu_wiring.py'),
        ('Segmentation fault', 'tests/test_ui_emphasis_settings_wiring.py'),
    ]
    assert cwc.classify_log(log_text, UI) == 'KNOWN_CRASH'


@pytest.mark.parametrize('line', TIMEOUT_LINES + OOM_LINES)
def test_timeout_and_oom_lines_stay_clean_and_are_not_fatals(line):
    """A genuine timeout or OOM line is not a Fatal Python error, even
    when a verbose nodeid sits in front of it the same way as the
    hardware-full inline segfault."""
    prefixed = (
        'tests/test_ui_apm_wiring.py::TestPlaceApmWritesTheCall::'
        f'test_a_basic_dimension_refuses {line}'
    )
    for text in (line + '\n', prefixed + '\n'):
        assert cwc.fatal_errors(text) == []
        assert cwc.classify_log(text, UI) == 'CLEAN'


def test_a_start_of_line_oom_fatal_stays_a_regression():
    """``Fatal Python error: Out of memory`` was already REGRESSION
    (kind is not a segfault). Un-anchoring must not reclass it."""
    log_text = 'Fatal Python error: Out of memory\n'
    assert cwc.fatal_errors(log_text) == [('Out of memory', None)]
    assert cwc.classify_log(log_text, UI) == 'REGRESSION'


def test_timeout_markers_on_a_known_crash_keep_known_crash():
    """classify_log does not read pytest-timeout markers; a registered
    crash plus those lines stays KNOWN_CRASH, as before this change."""
    plain = _fixture('known_crash_drawing_menu.log')
    patterns = cwc.load_known_crash_patterns()
    assert cwc.classify_log(plain, patterns) == 'KNOWN_CRASH'
    for line in TIMEOUT_LINES:
        assert cwc.classify_log(plain + line + '\n', patterns) == 'KNOWN_CRASH'


# ---------------------------------------------------------------------------
# Glued Fatal / node-down (hardware full 39289784814 job 118187114651).
# pytest -q prefixed both lines with progress dots; the current thread
# named no tests/test_*.py (only pytest/xdist). Lead 2's theory was a
# missing Fatal; the real miss was tying that Fatal to the crashed node.

GLUED = 'known_crash_drawing_menu_glued_fatal.log'
GLUED_NODE = (
    'tests/test_drawing_menu.py::'
    'test_drawing_menu_everyday_top_and_group_submenus'
)


def test_glued_fatal_fixture_has_the_job_log_shape():
    """Timestamps kept; Fatal and node-down are not at column 0.

    Source offsets in job 118187114651: 327-363, 365-366, 432-436,
    48461-48462 (364 Extension modules dropped).
    """
    log_text = _fixture(GLUED)
    assert '118187114651' in log_text
    assert '327-363' in log_text
    assert '365-366' in log_text
    assert '432-436' in log_text
    assert '48461-48462' in log_text
    assert '2026-10-19T19:06:33.2454298Z' in log_text
    body_lines = [
        line for line in log_text.splitlines()
        if not line.lstrip().startswith('#')]
    fatal = next(
        line for line in body_lines
        if 'Fatal Python error: Segmentation fault' in line)
    fatal_body = cwc.strip_github_timestamps(fatal + '\n').strip()
    assert not fatal_body.startswith('Fatal Python error:')
    assert fatal_body.endswith('Fatal Python error: Segmentation fault')
    down = next(line for line in body_lines if 'node down' in line)
    down_body = cwc.strip_github_timestamps(down + '\n').strip()
    assert not down_body.startswith('[gw')
    assert '[gw7] node down: Not properly terminated' in down_body
    assert GLUED_NODE in log_text
    assert "worker 'gw7' crashed while running" in log_text


def test_glued_fatal_current_thread_names_no_test_file():
    """The stack is pytest/xdist only; xdist's FAILED line names the node."""
    log_text = _fixture(GLUED)
    stripped = cwc.strip_github_timestamps(log_text)
    assert cwc.fatal_errors(stripped) == [('Segmentation fault', None)]
    assert 'tests/test_drawing_menu.py' not in ''.join(
        line for line in stripped.splitlines()
        if line.startswith('  File "'))
    assert cwc.crashed_nodeids(log_text) == [GLUED_NODE]
    patterns = cwc.load_known_crash_patterns()
    assert cwc.classify_log(log_text, patterns) == 'KNOWN_CRASH'


def test_glued_fatal_without_the_node_down_line_is_still_known():
    """A registered crash FAILED line is enough even if node-down is missed."""
    log_text = '\n'.join(
        line for line in _fixture(GLUED).splitlines()
        if 'node down' not in line
    ) + '\n'
    assert '[gw7] node down' not in log_text
    assert 'Fatal Python error: Segmentation fault' in log_text
    assert f'FAILED {GLUED_NODE}' in log_text
    patterns = cwc.load_known_crash_patterns()
    assert cwc.classify_log(log_text, patterns) == 'KNOWN_CRASH'


def test_glued_fatal_without_xdist_attribution_is_a_regression():
    """Fatal, no test file on the stack, no worker crash: not the family."""
    drop = ('node down', "worker 'gw7' crashed", 'FAILED ', '1 failed,')
    log_text = '\n'.join(
        line for line in _fixture(GLUED).splitlines()
        if not any(token in line for token in drop)
    ) + '\n'
    assert 'Fatal Python error: Segmentation fault' in log_text
    assert cwc.crashed_nodeids(log_text) == []
    patterns = cwc.load_known_crash_patterns()
    assert cwc.classify_log(log_text, patterns) == 'REGRESSION'


def test_glued_progress_dots_node_down_alone_is_known_crash():
    """Un-anchoring node-down recovers the register's unattributed case."""
    log_text = (
        '....[gw7] node down: Not properly terminated\n'
        '================= 9759 passed, 63 skipped in 340.12s =================\n'
    )
    assert cwc.classify_log(log_text, UI) == 'KNOWN_CRASH'


def test_old_fatal_none_requires_node_downs_mutant_misses_glued_log():
    """Old `if not node_downs` ignored the xdist-attributed nodeid."""
    source = SCRIPT.read_text(encoding='utf-8')
    old = (
        '            if not node_downs and not crashed:\n'
        '                return REGRESSION\n'
    )
    new = (
        '            if not node_downs:\n'
        '                return REGRESSION\n'
    )
    assert source.count(old) == 1
    ns: dict = {'__file__': str(SCRIPT), '__name__': 'cwc_mutant'}
    exec(compile(source.replace(old, new, 1), str(SCRIPT), 'exec'), ns)
    # Un-anchoring node-down would still save the full fixture; strip
    # that line so only the crashed-nodeid fallback is under test.
    log_text = '\n'.join(
        line for line in _fixture(GLUED).splitlines()
        if 'node down' not in line
    ) + '\n'
    assert '[gw7] node down' not in log_text
    patterns = cwc.load_known_crash_patterns()
    assert ns['classify_log'](log_text, patterns) == 'REGRESSION'
    assert cwc.classify_log(log_text, patterns) == 'KNOWN_CRASH'


def test_caret_anchored_node_down_mutant_misses_glued_progress_dots():
    """Old `^[(gwN)] node down` classified a dotted node-down as CLEAN."""
    source = SCRIPT.read_text(encoding='utf-8')
    old = r"r'\[(?P<worker>gw\d+)\] node down: (?P<reason>.*)$'"
    new = r"r'^\[(?P<worker>gw\d+)\] node down: (?P<reason>.*)$'"
    assert source.count(old) == 1
    ns: dict = {'__file__': str(SCRIPT), '__name__': 'cwc_mutant'}
    exec(compile(source.replace(old, new, 1), str(SCRIPT), 'exec'), ns)
    log_text = (
        '....[gw7] node down: Not properly terminated\n'
        '================= 9759 passed, 63 skipped in 340.12s =================\n'
    )
    assert ns['classify_log'](log_text, UI) == 'CLEAN'
    assert cwc.classify_log(log_text, UI) == 'KNOWN_CRASH'
