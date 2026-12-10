"""
Batch L13 #3: Revolve Ctrl+K aliases, radian cap copy, Library rebuild
message.

Real KenformaMainWindow via the Auto-off no-save harness. Auto off.
A 900 px status-bar grab is ``widget.grab()`` under tmp_path —
not a GPU viewport.
"""

from __future__ import annotations

import sys

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtGui import QFont, QFontMetrics                  # noqa: E402
from PyQt6.QtWidgets import QApplication, QWIDGETSIZE_MAX    # noqa: E402

from kenforma.ui.app import application_stylesheet            # noqa: E402
from kenforma.ui.theme import PALETTE_A, set_current_theme    # noqa: E402

from kenforma.runner import Classification, RunResult         # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow         # noqa: E402
from kenforma.ui.primary_chrome import filter_commands        # noqa: E402
from kenforma.ui.product_command_loader import (              # noqa: E402
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_library import (                     # noqa: E402
    REBUILD_FAILED,
    apply_insert_to_host,
)
from kenforma.ui.product_revolve import (                     # noqa: E402
    REVOLVE_BOSS_KEYWORDS,
    REVOLVE_CUT_KEYWORDS,
    angle_must_message,
)
from kenforma.ui.sketch_emit import SourceEdit                # noqa: E402
from ._ui_window import closing, without_gl                   # noqa: E402


LIBRARY_PLAIN = (
    'Part did not rebuild. '
    'Undo (Ctrl+Z) restores the file, not library side effects.'
)
RUNNER_SEAM_ERROR = 'Execution error: l13 library boom'
FULL_STATUS = f'✗ {LIBRARY_PLAIN}'

LIBRARY_HOST = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='host',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Pad')
'''


def _ok_result(*, part=None, success=True, errors=()):
    return RunResult(
        file_path='',
        classification=Classification.UNCONTROLLED,
        success=success,
        run_time=0.0,
        part=part,
        errors=list(errors),
    )


def _status_metrics(label):
    try:
        metrics = QFontMetrics(label.font(), label)
    except TypeError:
        metrics = QFontMetrics(label.font())
    return metrics, max(0, int(label.contentsRect().width()))


def _status_fits_or_elided(label, full_shown: str) -> tuple[bool, bool, str]:
    shown = str(label.text() or '')
    metrics, available = _status_metrics(label)
    fits = metrics.horizontalAdvance(shown) <= available
    elided = shown != full_shown and (
        shown.endswith('…') or shown.endswith('...'))
    return fits, elided, shown


def _library_insert(window, monkeypatch, *, errors):
    def fail_run(source, **kwargs):
        return _ok_result(success=False, errors=list(errors))

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', fail_run)
    before = LIBRARY_HOST
    window._editor.setText(before)
    after = before.rstrip('\n') + '\n# library insert\n'
    edit = SourceEdit(
        text=after, call_line=1, summary='Insert library feature',
        base=before)
    return apply_insert_to_host(window, edit), after


def _pump(qapp):
    from PyQt6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    QTimer.singleShot(0, loop.quit)
    loop.exec()
    qapp.processEvents()
    qapp.processEvents()


def _visible_status_text_width(window) -> int:
    label = window._statusbar._msg_label
    win_w = int(window.contentsRect().width())
    left = label.mapTo(window, label.rect().topLeft()).x()
    right = min(win_w, left + int(label.width()))
    vis = max(0, right - max(0, left))
    extra = max(0, int(label.width()) - int(label.contentsRect().width()))
    return max(0, vis - extra)


def _apply_14pt_theme(qapp):
    previous = (qapp.styleSheet(), QFont(qapp.font()))
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A).replace(
        'font-size: 13px;', 'font-size: 14pt;')
    font = QFont(qapp.font())
    font.setPointSize(14)
    qapp.setStyleSheet(sheet)
    qapp.setFont(font)
    qapp.processEvents()
    return previous


def _restore_theme(qapp, previous) -> None:
    qapp.setStyleSheet(previous[0])
    qapp.setFont(previous[1])
    qapp.processEvents()


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module', autouse=True)
def _drop_palette_import():
    yield
    sys.modules.pop('kenforma.ui.command_palette', None)


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l13-revolve-library-copy.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)

    def fake_run(source, **kwargs):
        return _ok_result()

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', fake_run)
    with without_gl():
        built = KenformaMainWindow()
    built._refresh_overlay_lines = lambda: None
    built._refresh_sketch_on_plane_actions = lambda: None
    built._render_drawing_preview = lambda *a, **k: None
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    viewport.load_assembly = lambda *a, **k: None
    viewport.note_dof_stroke = lambda: None
    viewport.note_dof_constraint = lambda: None
    built._auto_run_cb.setChecked(False)
    yield built
    closing(built, destroy=True)


def test_revolve_keywords_include_lathe():
    assert 'lathe' in REVOLVE_BOSS_KEYWORDS
    assert 'lathe' in REVOLVE_CUT_KEYWORDS
    assert 'turned' in REVOLVE_BOSS_KEYWORDS
    assert 'turned' in REVOLVE_CUT_KEYWORDS


def test_discover_revolve_commands_answer_to_lathe():
    _clear_product_command_cache()
    found = discover_product_commands(force=True)
    bosses = [cmd for cmd in found if cmd.spec.key == 'revolve_boss']
    cuts = [cmd for cmd in found if cmd.spec.key == 'revolve_cut']
    assert len(bosses) == 1
    assert len(cuts) == 1
    assert 'lathe' in bosses[0].spec.keywords
    assert 'lathe' in cuts[0].spec.keywords
    assert 'turned' in bosses[0].spec.keywords
    assert 'turned' in cuts[0].spec.keywords


def test_palette_lathe_and_turned_return_exactly_the_two_revolve_rows():
    _clear_product_command_cache()
    specs = [row.spec for row in discover_product_commands(force=True)]
    expected = ['revolve_boss', 'revolve_cut']
    for query in ('lathe', 'turned'):
        hits = filter_commands(query, specs)
        keys = [cmd.key for cmd in hits]
        assert keys == expected, (query, keys)
        assert [cmd.title for cmd in hits] == [
            'Revolved Boss/Base…', 'Revolved Cut…']


def test_angle_must_message_radian_cap_is_two_pi():
    assert angle_must_message('radian') == (
        'Revolve angle must be a number in radian, greater than 0 '
        'and at most 2π (6.283185) radian.'
    )
    assert angle_must_message('rad') == (
        'Revolve angle must be a number in rad, greater than 0 '
        'and at most 2π (6.283185) rad.'
    )
    assert angle_must_message('degree') == (
        'Revolve angle must be a number in degree, greater than 0 '
        'and at most 360°.'
    )
    assert '6.283185307179586' not in angle_must_message('radian')


def test_library_runner_failure_is_plain_copy(window, monkeypatch, qapp):
    outcome, after = _library_insert(
        window, monkeypatch, errors=[RUNNER_SEAM_ERROR])
    qapp.processEvents()
    assert outcome.wrote is True
    assert REBUILD_FAILED == LIBRARY_PLAIN
    assert outcome.error == LIBRARY_PLAIN
    assert outcome.error == (
        'Part did not rebuild. '
        'Undo (Ctrl+Z) restores the file, not library side effects.')
    assert 'Execution error' not in outcome.error
    assert RUNNER_SEAM_ERROR not in outcome.error
    assert window._editor.text() == after
    label = window._statusbar._msg_label
    assert label.toolTip() == LIBRARY_PLAIN
    panel = window._error_panel
    assert panel._title.text() == 'Error'
    assert panel._body.toPlainText() == (
        LIBRARY_PLAIN + '\n' + RUNNER_SEAM_ERROR)


def test_library_rebuild_failed_fits_or_elides_at_900px(
        window, monkeypatch, qapp, tmp_path):
    window.show()
    window.resize(900, 600)
    _pump(qapp)
    outcome, after = _library_insert(
        window, monkeypatch, errors=[RUNNER_SEAM_ERROR])
    window.resize(900, 600)
    _pump(qapp)
    assert outcome.wrote is True
    assert outcome.error == LIBRARY_PLAIN
    assert window._editor.text() == after
    label = window._statusbar._msg_label
    fits, elided, shown = _status_fits_or_elided(label, FULL_STATUS)
    assert label.toolTip() == LIBRARY_PLAIN
    assert fits or elided
    if elided:
        assert shown != FULL_STATUS
        assert label.toolTip() == LIBRARY_PLAIN
    metrics, available = _status_metrics(label)
    if metrics.horizontalAdvance(FULL_STATUS) > available:
        assert elided
        assert label.toolTip() == LIBRARY_PLAIN
    shot = tmp_path / 'l13_library_rebuild_900.png'
    label.grab().save(str(shot))


def test_library_status_elides_when_narrow_and_restores_on_widen(
        window, monkeypatch, qapp):
    window.show()
    window.resize(900, 600)
    _pump(qapp)
    outcome, _after = _library_insert(
        window, monkeypatch, errors=[RUNNER_SEAM_ERROR])
    _pump(qapp)
    assert outcome.error == LIBRARY_PLAIN
    label = window._statusbar._msg_label
    assert label.toolTip() == LIBRARY_PLAIN
    label.setFixedWidth(80)
    window.resize(900, 601)
    _pump(qapp)
    shown = str(label.text() or '')
    assert shown != FULL_STATUS
    assert shown.endswith('…') or shown.endswith('...')
    assert label.toolTip() == LIBRARY_PLAIN
    label.setMinimumWidth(0)
    label.setMaximumWidth(QWIDGETSIZE_MAX)
    window.resize(1800, 600)
    _pump(qapp)
    shown = str(label.text() or '')
    assert shown == FULL_STATUS
    assert label.toolTip() == LIBRARY_PLAIN


def test_library_status_later_message_survives_resize(window, monkeypatch, qapp):
    window.show()
    window.resize(900, 600)
    _pump(qapp)
    outcome, _after = _library_insert(
        window, monkeypatch, errors=[RUNNER_SEAM_ERROR])
    _pump(qapp)
    assert outcome.error == LIBRARY_PLAIN
    label = window._statusbar._msg_label
    window.statusBar().showMessage('X')
    _pump(qapp)
    window.resize(1200, 600)
    _pump(qapp)
    shown = str(label.text() or '')
    assert shown == 'X'
    assert LIBRARY_PLAIN not in shown
    assert 'Part did not rebuild' not in shown


def test_library_status_show_message_survives_resize(window, monkeypatch, qapp):
    window.show()
    window.resize(900, 600)
    _pump(qapp)
    outcome, _after = _library_insert(
        window, monkeypatch, errors=[RUNNER_SEAM_ERROR])
    _pump(qapp)
    assert outcome.error == LIBRARY_PLAIN
    label = window._statusbar._msg_label
    window._statusbar.show_message('X')
    _pump(qapp)
    window.resize(1200, 600)
    _pump(qapp)
    shown = str(label.text() or '')
    assert shown == 'X'
    assert LIBRARY_PLAIN not in shown
    assert 'Part did not rebuild' not in shown


def test_library_status_ok_run_survives_resize(window, monkeypatch, qapp):
    window.show()
    window.resize(900, 600)
    _pump(qapp)
    outcome, _after = _library_insert(
        window, monkeypatch, errors=[RUNNER_SEAM_ERROR])
    _pump(qapp)
    assert outcome.error == LIBRARY_PLAIN
    bar = window._statusbar
    bar.update_from_result(_ok_result())
    bar.update_from_result(_ok_result())
    _pump(qapp)
    window.resize(1200, 600)
    _pump(qapp)
    shown = str(bar._msg_label.text() or '')
    assert shown == 'OK'
    assert LIBRARY_PLAIN not in shown
    assert 'Part did not rebuild' not in shown


def test_library_status_refits_14pt_900_1440_900(window, monkeypatch, qapp):
    previous = _apply_14pt_theme(qapp)
    try:
        window.show()
        label = window._statusbar._msg_label
        window.resize(900, 600)
        _pump(qapp)
        outcome, _after = _library_insert(
            window, monkeypatch, errors=[RUNNER_SEAM_ERROR])
        window.resize(900, 600)
        _pump(qapp)
        assert outcome.error == LIBRARY_PLAIN
        window.resize(1440, 600)
        _pump(qapp)
        shown_wide = str(label.text() or '')
        metrics_wide, available_wide = _status_metrics(label)
        if metrics_wide.horizontalAdvance(FULL_STATUS) <= available_wide:
            assert shown_wide == FULL_STATUS
        else:
            fits_wide, elided_wide, _ = _status_fits_or_elided(
                label, FULL_STATUS)
            assert fits_wide or elided_wide
        window.resize(900, 600)
        _pump(qapp)
        shown = str(label.text() or '')
        metrics, _available = _status_metrics(label)
        visible = _visible_status_text_width(window)
        assert metrics.horizontalAdvance(shown) <= visible
        if shown != FULL_STATUS:
            assert shown.endswith('…') or shown.endswith('...')
            assert label.toolTip() == LIBRARY_PLAIN
        if metrics.horizontalAdvance(FULL_STATUS) > visible:
            assert shown != FULL_STATUS
            assert shown.endswith('…') or shown.endswith('...')
            assert label.toolTip() == LIBRARY_PLAIN
    finally:
        _restore_theme(qapp, previous)
