"""
tests/test_ui_l9_dialog_sizing.py
================================
L9 dialog sizing: Cosmetic Thread and Export STL grow with wrapped
text (heightForWidth); Export STL live-scores refusals and disables
Export while invalid. Angular deflection has a 0.5 degree floor.

Offscreen Qt. Copy pins are the literals written here. UXC reviews
the reflow screenshots in futuristic_blue and ubuntu_purple; this
file does not author a UXC verdict.

Screenshots: /tmp/batch-l9-sizing-*.png
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QPoint  # noqa: E402
from PyQt6.QtGui import QFont, QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialogButtonBox, QWidget  # noqa: E402

pytest_plugins = ['tests._app_chrome_leaks']

from kenforma.ui.app import application_stylesheet  # noqa: E402
from kenforma.ui.product_cosmetic_thread_dialog import (  # noqa: E402
    CosmeticThreadDialog,
)
from kenforma.ui.product_stl_export import parse_export_settings  # noqa: E402
from kenforma.ui.product_stl_export_dialog import StlExportDialog  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A, PALETTE_B, current_theme, set_current_theme,
)
from tests.test_ui_product_stl_export import ExportHost  # noqa: E402


DISCLOSURE_LITERAL = (
    'Cosmetic: tags the face for drawings and STEP; '
    'no helical geometry is modelled or shown.'
)
NEED_CYLINDER_LITERAL = (
    'Cosmetic Thread needs a cylindrical face. '
    'Run the part with a hole or boss first.'
)
MISFIT_LITERAL = (
    'M10x1.5 does not fit this face (Ø 6.00 mm). OK still applies it.'
)
UNITS_NOTE_LITERAL = 'STL stores no unit. Kenforma writes millimetres.'
CUSTOM_SUMMARY_LITERAL = (
    'Part Bracket · Binary · Deflection 0.05 mm, 28.6°'
)
LINEAR_ZERO_LITERAL = 'Linear deflection must be a positive number in mm.'
ANGULAR_INVALID_LITERAL = (
    'Angular deflection must be a positive number of degrees, at most 180.'
)
ANGULAR_FLOOR_LITERAL = 'Angular deflection must be at least 0.5 degrees.'
LINEAR_TOO_SMALL_LITERAL = 'Linear deflection must be at least 0.001 mm.'

_THREAD_REFUSALS = (
    NEED_CYLINDER_LITERAL,
    'Already threaded — remove the existing thread first.',
    'Cosmetic Thread works on a part. Open a part document first.',
    'Unknown thread spec M99x9. Try M6x1 or 1/4-20.',
    'Depth must be a positive number in mm, or empty for Through.',
    'Depth must be at most 8 mm (the length of Boss1.lateral), '
    'or empty for Through.',
    'Use a point for decimals: 2.5, not 2,5.',
)
_STL_REFUSALS = (
    LINEAR_ZERO_LITERAL,
    LINEAR_TOO_SMALL_LITERAL,
    ANGULAR_INVALID_LITERAL,
    ANGULAR_FLOOR_LITERAL,
)
LONGEST_THREAD_REFUSAL = max(_THREAD_REFUSALS, key=len)
LONGEST_STL_REFUSAL = max(_STL_REFUSALS, key=len)

THREAD_DEFAULT_WIDTH = 460
STL_DEFAULT_WIDTH = 420
SHOT = '/tmp/batch-l9-sizing-{kind}-{theme}-{pt}pt.png'


@pytest.fixture
def qapp():
    yield QApplication.instance() or QApplication([])


def _snapshot_app(app):
    return (
        app.styleSheet(),
        QPalette(app.palette()),
        QFont(app.font()),
        current_theme(),
    )


def _assert_app_unchanged(app, sheet, palette, font, theme) -> None:
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert app.font() == font
    assert current_theme() is theme


def _restore_app(app, sheet, palette, font, theme) -> None:
    from tests._app_chrome_leaks import flush_pre_test_leaks
    flush_pre_test_leaks(app)
    set_current_theme(theme, settings=None)
    app.setFont(font)
    app.setStyleSheet(sheet)
    app.setPalette(palette)


def _close_dialog(dialog) -> None:
    from ._ui_window import teardown_dialog
    teardown_dialog(dialog)


def _apply_probe_chrome(app, *, kind: str, size: int, theme=PALETTE_A) -> None:
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    set_current_theme(theme, settings=None)
    sheet = application_stylesheet(theme)
    font = QFont(app.font())
    if kind == 'px':
        sheet = sheet.replace('font-size: 13px;', f'font-size: {size}px;')
        font.setPixelSize(size)
    else:
        sheet = sheet.replace('font-size: 13px;', f'font-size: {size}pt;')
        font.setPointSize(size)
    app.setStyleSheet(sheet)
    app.setFont(font)
    app.processEvents()


def _fill_thread_longest(dialog) -> None:
    dialog._disclosure.setText(DISCLOSURE_LITERAL)
    dialog._fit.setText(MISFIT_LITERAL)
    dialog.set_status(LONGEST_THREAD_REFUSAL)


def _fill_stl_longest(dialog) -> None:
    dialog.set_custom(True)
    dialog._linear.setText('0.05')
    dialog._angular.setText('28.6')
    dialog._units.setText(UNITS_NOTE_LITERAL)
    dialog._summary.setText(CUSTOM_SUMMARY_LITERAL)
    dialog.set_status(LONGEST_STL_REFUSAL)


def _assert_wrapped_and_buttons(dialog, labels, button, qapp) -> None:
    qapp.processEvents()
    box = dialog.findChild(QDialogButtonBox)
    assert box is not None
    for label in labels:
        assert label.isVisible() is True
        assert label.width() > 0
        assert label.height() >= label.heightForWidth(label.width()), (
            label.objectName(), label.text(), label.width(),
            label.height(), label.heightForWidth(label.width()),
        )
        bottom = label.mapTo(dialog, label.rect().bottomRight()).y()
        button_top = box.mapTo(dialog, box.rect().topLeft()).y()
        assert bottom < button_top, (
            label.objectName(), bottom, button_top, dialog.height())
    top_left = button.mapTo(dialog, QPoint(0, 0))
    inner = button.rect().adjusted(0, 0, -1, -1)
    bottom_right = button.mapTo(dialog, inner.bottomRight())
    assert dialog.rect().contains(top_left), (top_left, dialog.rect())
    assert dialog.rect().contains(bottom_right), (
        bottom_right, dialog.rect(), dialog.size())


def _shot(dialog, path: str) -> None:
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    pix = dialog.grab()
    assert not pix.isNull(), path
    assert pix.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 100


def test_stl_angular_deflection_floor_stated_in_copy():
    settings, error, focus = parse_export_settings(
        binary=True, custom=False,
        linear_text='', angular_text='0.1',
    )
    assert settings is None
    assert error == ANGULAR_FLOOR_LITERAL
    assert error == 'Angular deflection must be at least 0.5 degrees.'
    assert focus == 'angular'
    settings, error, focus = parse_export_settings(
        binary=True, custom=False,
        linear_text='', angular_text='0.5',
    )
    assert error is None
    assert focus is None
    assert settings is not None
    assert settings.angular_deg == 0.5
    settings, error, focus = parse_export_settings(
        binary=True, custom=False,
        linear_text='', angular_text='0',
    )
    assert settings is None
    assert error == ANGULAR_INVALID_LITERAL
    assert focus == 'angular'


@pytest.mark.xdist_group('app_chrome')
def test_thread_empty_note_takes_no_height(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    dialog = None
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        set_current_theme(PALETTE_A, settings=None)
        dialog = CosmeticThreadDialog()
        dialog.show()
        qapp.processEvents()
        dialog.set_status('')
        qapp.processEvents()
        assert dialog._note.text() == ''
        assert (not dialog._note.isVisible()) or dialog._note.height() == 0
        _restore_app(qapp, sheet, palette, font, theme)
        _assert_app_unchanged(qapp, sheet, palette, font, theme)
    finally:
        _close_dialog(dialog)
        _restore_app(qapp, sheet, palette, font, theme)


@pytest.mark.xdist_group('app_chrome')
def test_stl_empty_note_takes_no_height(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    dialog = None
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        set_current_theme(PALETTE_A, settings=None)
        dialog = StlExportDialog(window=ExportHost())
        dialog.show()
        qapp.processEvents()
        dialog.set_status('')
        qapp.processEvents()
        assert dialog._note.text() == ''
        assert (not dialog._note.isVisible()) or dialog._note.height() == 0
        _restore_app(qapp, sheet, palette, font, theme)
        _assert_app_unchanged(qapp, sheet, palette, font, theme)
    finally:
        _close_dialog(dialog)
        _restore_app(qapp, sheet, palette, font, theme)


@pytest.mark.xdist_group('app_chrome')
def test_stl_live_refusal_disables_export_without_click(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    dialog = None
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        set_current_theme(PALETTE_A, settings=None)
        dialog = StlExportDialog(window=ExportHost())
        dialog.show()
        qapp.processEvents()
        dialog.set_custom(True)
        dialog._linear.setText('0')
        qapp.processEvents()
        _, parsed_error, _ = parse_export_settings(
            binary=True, custom=True,
            linear_text='0', angular_text=dialog.angular_text(),
        )
        assert parsed_error == LINEAR_ZERO_LITERAL
        assert dialog._note.text() == parsed_error
        assert dialog._note.text() == (
            'Linear deflection must be a positive number in mm.')
        assert dialog._export_btn.isEnabled() is False
        dialog._linear.setText('0.05')
        qapp.processEvents()
        assert dialog._note.text() == ''
        assert dialog._export_btn.isEnabled() is True
        dialog._angular.setText('0.1')
        qapp.processEvents()
        assert dialog._note.text() == ANGULAR_FLOOR_LITERAL
        assert dialog._note.text() == (
            'Angular deflection must be at least 0.5 degrees.')
        assert dialog._export_btn.isEnabled() is False
        _restore_app(qapp, sheet, palette, font, theme)
        _assert_app_unchanged(qapp, sheet, palette, font, theme)
    finally:
        _close_dialog(dialog)
        _restore_app(qapp, sheet, palette, font, theme)


def _thread_cases():
    return (
        ('pt', 12, None, '12pt-default'),
        ('pt', 12, 360, '12pt-360'),
        ('pt', 14, None, '14pt-default'),
        ('pt', 14, 360, '14pt-360'),
        ('px', 13, 360, '13px-360'),
    )


def _stl_cases():
    return (
        ('pt', 12, None, '12pt-default'),
        ('pt', 12, 320, '12pt-320'),
        ('pt', 14, None, '14pt-default'),
        ('pt', 14, 320, '14pt-320'),
        ('px', 13, 320, '13px-320'),
    )


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize(
    'kind,size,width',
    [(k, s, w) for k, s, w, _id in _thread_cases()],
    ids=[_id for _k, _s, _w, _id in _thread_cases()],
)
def test_cosmetic_thread_wrapped_labels_above_ok(qapp, kind, size, width):
    sheet, palette, font, theme = _snapshot_app(qapp)
    dialog = None
    try:
        _apply_probe_chrome(qapp, kind=kind, size=size)
        dialog = CosmeticThreadDialog()
        dialog.show()
        qapp.processEvents()
        _fill_thread_longest(dialog)
        qapp.processEvents()
        assert dialog._disclosure.text() == DISCLOSURE_LITERAL
        assert dialog._note.text() == LONGEST_THREAD_REFUSAL
        assert LONGEST_THREAD_REFUSAL == NEED_CYLINDER_LITERAL
        target = THREAD_DEFAULT_WIDTH if width is None else width
        dialog.resize(target, max(dialog.height(), 1))
        dialog._refit()
        qapp.processEvents()
        _assert_wrapped_and_buttons(
            dialog,
            (dialog._disclosure, dialog._fit, dialog._note),
            dialog._ok,
            qapp,
        )
        _restore_app(qapp, sheet, palette, font, theme)
        _assert_app_unchanged(qapp, sheet, palette, font, theme)
    finally:
        _close_dialog(dialog)
        _restore_app(qapp, sheet, palette, font, theme)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize(
    'kind,size,width',
    [(k, s, w) for k, s, w, _id in _stl_cases()],
    ids=[_id for _k, _s, _w, _id in _stl_cases()],
)
def test_stl_wrapped_labels_above_export(qapp, kind, size, width):
    sheet, palette, font, theme = _snapshot_app(qapp)
    dialog = None
    try:
        _apply_probe_chrome(qapp, kind=kind, size=size)
        dialog = StlExportDialog(window=ExportHost())
        dialog.show()
        qapp.processEvents()
        _fill_stl_longest(dialog)
        qapp.processEvents()
        assert dialog._units.text() == UNITS_NOTE_LITERAL
        assert dialog._summary.text() == CUSTOM_SUMMARY_LITERAL
        assert dialog._note.text() == LONGEST_STL_REFUSAL
        assert LONGEST_STL_REFUSAL == ANGULAR_INVALID_LITERAL
        target = STL_DEFAULT_WIDTH if width is None else width
        dialog.resize(target, max(dialog.height(), 1))
        dialog._refit()
        qapp.processEvents()
        _assert_wrapped_and_buttons(
            dialog,
            (dialog._units, dialog._summary, dialog._note),
            dialog._export_btn,
            qapp,
        )
        _restore_app(qapp, sheet, palette, font, theme)
        _assert_app_unchanged(qapp, sheet, palette, font, theme)
    finally:
        _close_dialog(dialog)
        _restore_app(qapp, sheet, palette, font, theme)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', (12, 14), ids=('12pt', '14pt'))
def test_offscreen_screenshots_both_palettes(qapp, point_size):
    sheet, palette, font, theme = _snapshot_app(qapp)
    dialogs = []
    try:
        for pal in (PALETTE_A, PALETTE_B):
            _apply_probe_chrome(qapp, kind='pt', size=point_size, theme=pal)
            thread = CosmeticThreadDialog()
            dialogs.append(thread)
            thread.show()
            qapp.processEvents()
            _fill_thread_longest(thread)
            qapp.processEvents()
            _shot(thread, SHOT.format(
                kind='thread', theme=pal.name, pt=point_size))
            stl = StlExportDialog(window=ExportHost())
            dialogs.append(stl)
            stl.show()
            qapp.processEvents()
            _fill_stl_longest(stl)
            qapp.processEvents()
            _shot(stl, SHOT.format(
                kind='stl', theme=pal.name, pt=point_size))
        _restore_app(qapp, sheet, palette, font, theme)
        _assert_app_unchanged(qapp, sheet, palette, font, theme)
    finally:
        for dialog in dialogs:
            _close_dialog(dialog)
        _assert_app_unchanged(qapp, sheet, palette, font, theme)
        _restore_app(qapp, sheet, palette, font, theme)


@pytest.mark.xdist_group('app_chrome')
def test_flush_does_not_call_close(qapp, monkeypatch):
    """A leak flush must never close() — that can raise a modal."""
    from tests._app_chrome_leaks import flush_pre_test_leaks, live_top_levels

    leaked = QWidget()
    leaked.setObjectName('flush-no-close')
    leaked.show()
    qapp.processEvents()

    def _boom(*_args, **_kwargs):
        raise AssertionError('flush_pre_test_leaks must not call close()')

    monkeypatch.setattr(leaked, 'close', _boom)
    flush_pre_test_leaks(qapp, before=[leaked], held=())
    leftover = [
        widget for widget in live_top_levels(qapp)
        if widget.objectName() == 'flush-no-close'
    ]
    assert leftover == []


@pytest.mark.xdist_group('app_chrome')
def test_pin_catches_injected_top_level_leak(qapp):
    """The leftover-window pin fails when a parentless widget is injected."""
    from tests._app_chrome_leaks import (
        assert_no_new_top_levels, flush_pre_test_leaks, live_top_levels,
    )

    before = live_top_levels(qapp)
    leaked = QWidget()
    leaked.setObjectName('injected-l9-leak')
    leaked.show()
    qapp.processEvents()
    try:
        with pytest.raises(AssertionError, match='injected-l9-leak'):
            assert_no_new_top_levels(qapp, before)
    finally:
        leaked.hide()
        leaked.deleteLater()
        flush_pre_test_leaks(qapp, before=[leaked], held=())
        qapp.processEvents()


@pytest.mark.xdist_group('app_chrome')
def test_restore_app_does_not_delete_live_dialog(qapp):
    """_restore_app flushes earlier leaks, not the dialog this test still holds."""
    from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog

    from tests._app_chrome_leaks import (
        flush_pre_test_leaks, live_top_levels, widget_alive,
    )

    sheet, palette, font, theme = _snapshot_app(qapp)
    leaked = QWidget()
    leaked.setObjectName('injected-l9-restore-leak')
    leaked.show()
    qapp.processEvents()
    dialog = CosmeticThreadDialog()
    dialog.show()
    qapp.processEvents()
    try:
        flush_pre_test_leaks(qapp, before=[leaked], held=())
        _restore_app(qapp, sheet, palette, font, theme)
        assert widget_alive(dialog) is True
        assert dialog.isVisible() is True
        leftover = [
            widget for widget in live_top_levels(qapp)
            if widget.objectName() == 'injected-l9-restore-leak'
        ]
        assert leftover == []
        _assert_app_unchanged(qapp, sheet, palette, font, theme)
    finally:
        _close_dialog(dialog)
        _restore_app(qapp, sheet, palette, font, theme)


@pytest.mark.xdist_group('app_chrome')
def test_flush_dirty_main_window_does_not_hang(qapp, tmp_path, monkeypatch):
    """A leaked dirty KenformaMainWindow must not open Unsaved Changes."""
    from PyQt6.QtCore import QSettings, QTimer
    from PyQt6.QtWidgets import QMessageBox

    from kenforma.ui.mainwindow import KenformaMainWindow

    from tests._app_chrome_leaks import (
        flush_pre_test_leaks, live_top_levels, widget_alive,
    )
    from ._ui_window import without_gl

    settings_file = tmp_path / 'l9-dirty-flush.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)

    def _no_modal(*_args, **_kwargs):
        raise AssertionError('flush opened Unsaved Changes')

    monkeypatch.setattr(QMessageBox, 'question', _no_modal)

    def _reject_modal():
        modal = qapp.activeModalWidget()
        if modal is None:
            return
        try:
            modal.hide()
        except RuntimeError:
            pass
        pytest.fail('flush opened a modal Unsaved Changes box')

    timer = QTimer()
    timer.setInterval(50)
    timer.timeout.connect(_reject_modal)
    with without_gl():
        window = KenformaMainWindow()
    window._dirty = True
    timer.start()
    try:
        flush_pre_test_leaks(qapp, before=[window], held=())
        assert not any(
            type(widget).__name__ == 'KenformaMainWindow' and widget_alive(widget)
            for widget in qapp.topLevelWidgets()
        )
        assert qapp.activeModalWidget() is None
        assert not any(
            type(widget).__name__ == 'QMessageBox' and widget.isVisible()
            for widget in qapp.topLevelWidgets()
            if widget_alive(widget)
        )
    finally:
        timer.stop()
        try:
            window._dirty = False
        except (AttributeError, RuntimeError):
            pass
        flush_pre_test_leaks(qapp, before=live_top_levels(qapp))


def _probe_pytest(probe: Path, timeout: int = 60):
    env = dict(os.environ)
    env['QT_QPA_PLATFORM'] = env.get('QT_QPA_PLATFORM') or 'offscreen'
    return subprocess.run(
        [
            sys.executable, '-m', 'pytest', str(probe),
            '-p', 'tests._app_chrome_leaks',
            '-p', 'no:cacheprovider', '-q', '--tb=line',
        ],
        capture_output=True, text=True, check=False, timeout=timeout,
        env=env, cwd=str(Path(__file__).resolve().parents[1]),
    )


def _mutant_pytest(tmp_path, body: str, *nodeids: str, timeout: int = 90):
    plugin = tmp_path / 'kf_l9_mutant.py'
    plugin.write_text(textwrap.dedent(body), encoding='utf-8')
    env = dict(os.environ)
    env['QT_QPA_PLATFORM'] = env.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONPATH'] = os.pathsep.join(
        [str(tmp_path), env.get('PYTHONPATH', '')]).rstrip(os.pathsep)
    cmd = [
        sys.executable, '-m', 'pytest',
        '-p', 'kf_l9_mutant', '-p', 'no:cacheprovider',
        '-q', '--tb=line',
        *nodeids,
    ]
    return subprocess.run(
        cmd, capture_output=True, text=True, check=False,
        timeout=timeout, env=env, cwd=str(Path(__file__).resolve().parents[1]),
    )


@pytest.mark.xdist_group('app_chrome')
def test_unmarked_prior_leak_is_not_blamed(tmp_path):
    """A leak from an unmarked earlier test must not ERROR the next app_chrome test."""
    probe = tmp_path / 'test_kf_l9_unmarked_prior.py'
    probe.write_text(
        textwrap.dedent('''
        import os
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from tests._qt import require_qt
        require_qt()
        import pytest
        from PyQt6.QtWidgets import QApplication, QWidget

        _KEEP = []

        @pytest.fixture
        def qapp():
            yield QApplication.instance() or QApplication([])

        def test_unmarked_leaks(qapp):
            widget = QWidget()
            widget.setObjectName('shellOpeningsNote')
            widget.show()
            qapp.processEvents()
            _KEEP.append(widget)

        @pytest.mark.xdist_group('app_chrome')
        def test_later_app_chrome(qapp):
            pass
        '''),
        encoding='utf-8',
    )
    proc = _probe_pytest(probe)
    out = (proc.stdout or '') + (proc.stderr or '')
    assert proc.returncode == 0, out
    assert 'unexpected top-level windows survived' not in out


@pytest.mark.xdist_group('app_chrome')
def test_mutant_revert_destroy_true_is_killed(tmp_path):
    """Reverting destroy=True fails in the oring test itself (H-2)."""
    proc = _mutant_pytest(
        tmp_path,
        '''
        def pytest_configure(config):
            import tests._ui_window as uw
            real = uw.closing
            def closing(window, *, destroy=False):
                return real(window, destroy=False)
            uw.closing = closing
            from PyQt6.QtWidgets import QApplication
            config._kf_l9_qapp = QApplication.instance() or QApplication([])
        ''',
        'tests/test_ui_product_oring_groove.py::TestRebuildRollback'
        '::test_real_window_rebuild_raise_and_false',
    )
    out = (proc.stdout or '') + (proc.stderr or '')
    assert proc.returncode != 0, out
    assert 'unexpected top-level windows survived' in out


@pytest.mark.xdist_group('app_chrome')
def test_mutant_noop_autouse_is_killed(tmp_path):
    """A leftover top-level fails the autouse guard. A no-op guard would pass."""
    probe = tmp_path / 'test_kf_l9_noop_probe.py'
    probe.write_text(
        textwrap.dedent('''
        import os
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from tests._qt import require_qt
        require_qt()
        import pytest
        from PyQt6.QtWidgets import QApplication, QWidget

        _KEEP = []

        @pytest.fixture
        def qapp():
            yield QApplication.instance() or QApplication([])

        @pytest.mark.xdist_group('app_chrome')
        def test_leaks(qapp):
            widget = QWidget()
            widget.setObjectName('injected-l9-leak')
            widget.show()
            qapp.processEvents()
            _KEEP.append(widget)
        '''),
        encoding='utf-8',
    )
    proc = _probe_pytest(probe)
    out = (proc.stdout or '') + (proc.stderr or '')
    assert proc.returncode != 0, out
    assert 'unexpected top-level windows survived' in out


@pytest.mark.xdist_group('app_chrome')
def test_mutant_other_app_chrome_leak_is_killed(tmp_path):
    """A leak from another app_chrome test fails that test's group check."""
    probe = tmp_path / 'test_kf_l9_other_chrome.py'
    probe.write_text(
        textwrap.dedent('''
        import os
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from tests._qt import require_qt
        require_qt()
        import pytest
        from PyQt6.QtWidgets import QApplication, QWidget

        _KEEP = []

        @pytest.fixture
        def qapp():
            yield QApplication.instance() or QApplication([])

        @pytest.mark.xdist_group('app_chrome')
        def test_other_leaks(qapp):
            widget = QWidget()
            widget.setObjectName('other-app-chrome-leak')
            widget.show()
            qapp.processEvents()
            _KEEP.append(widget)

        @pytest.mark.xdist_group('app_chrome')
        def test_later_clean(qapp):
            pass
        '''),
        encoding='utf-8',
    )
    proc = _probe_pytest(probe)
    out = (proc.stdout or '') + (proc.stderr or '')
    assert proc.returncode != 0, out
    assert 'unexpected top-level windows survived' in out
    assert 'other-app-chrome-leak' in out


@pytest.mark.xdist_group('app_chrome')
def test_mutant_product_dialog_orphan_is_killed(tmp_path):
    """A product dialog that orphans a top-level fails the group check."""
    probe = tmp_path / 'test_kf_l9_dialog_orphan.py'
    probe.write_text(
        textwrap.dedent('''
        import os
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from tests._qt import require_qt
        require_qt()
        import pytest
        from PyQt6.QtWidgets import QApplication, QWidget
        from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog
        from tests._ui_window import teardown_dialog

        _KEEP = []

        @pytest.fixture
        def qapp():
            yield QApplication.instance() or QApplication([])

        @pytest.mark.xdist_group('app_chrome')
        def test_orphan(qapp):
            dialog = CosmeticThreadDialog()
            dialog.show()
            qapp.processEvents()
            orphan = QWidget()
            orphan.setObjectName('dialog-orphan')
            orphan.show()
            qapp.processEvents()
            _KEEP.append(orphan)
            teardown_dialog(dialog)
        '''),
        encoding='utf-8',
    )
    proc = _probe_pytest(probe)
    out = (proc.stdout or '') + (proc.stderr or '')
    assert proc.returncode != 0, out
    assert 'unexpected top-level windows survived' in out
    assert 'dialog-orphan' in out
