"""
tests/test_ui_l39_error_panel_header_font.py
============================================
The error panel's header text follows the chrome font.

Chrome size is the application QWidget ``font-size`` (the real window
does not change ``app.font()``). At the shipped 13 px QSS the header
is pixel-identical to main: 11 / 10 / 26 / 11 / 18. 12 pt / 14 pt /
26 px give title 14 / 16 / 22. The title keeps a quoted sketch or
feature name and elides the message tail; the full string is a
plain-text tooltip. Offscreen.

=====  ==============================================  ==========================
id     mutant                                          killed by
=====  ==============================================  ==========================
H1     sync never runs                                 every test
H2     title not scaled                                ``test_header_*`` / MainWindow
H3     arrow not scaled                                ``test_header_*``
H4     header height fixed at 26                       ``test_header_*``
H5     collapsed panel height fixed at 26              ``test_header_*``
H6     no re-sync on a live QSS change                 ``test_*live*`` / MainWindow
H7     scale floored, not rounded                      ``test_header_*[12pt]``
H8     warning re-syncs before it collapses            ``test_a_warning_after_*``
H9     StyleChange ignored                             ``test_a_style_change_alone_*``
Q1     chrome from app.font() only                     ``test_an_app_stylesheet_*``
C1     close not header-8                              MainWindow 14pt / 26px
E1     elide cuts the quoted name                      ``test_mainwindow_900_*``
A1     '&amp;' shown as typed name                     ``test_mainwindow_*amp*``
=====  ==============================================  ==========================
"""

from __future__ import annotations

import os
import re

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QEvent, Qt                            # noqa: E402
from PyQt6.QtGui import QFont, QFontDatabase, QPalette, QTextDocument  # noqa: E402
from PyQt6.QtWidgets import QApplication                       # noqa: E402

from kenforma.ui.app import application_stylesheet             # noqa: E402
from kenforma.ui.error_panel import (                          # noqa: E402
    ErrorPanel, _chrome_from_app_stylesheet,
)
from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme  # noqa: E402
from kenforma.ui.tooltip_text import plain_tooltip             # noqa: E402

CHROME_SPEC = ('13px', '12pt', '14pt', '26px')
WARN = "Sketch 'S1': Polyline 'o' starts and ends at the same point."
# A typical warning can fit at 900×26 px under a narrow glyph (hardware
# measured 784 < 800). Wide W's after the quoted name still overflow.
WARN_WIDE = "Sketch 'S1': " + ('W' * 80)
TITLE_70 = 'W' * 70
PROBE = 'S<b>1&'
PROBE_WARN = (
    f"Sketch '{PROBE}': Polyline 'o' starts and ends at the same point."
)
PROBE_ERR = f"Feature '{PROBE}' has no profile."


def _px(chrome: int, base: int) -> int:
    return max(base, round(chrome * base / 13))


def _clip_w(label) -> int:
    shown = label.elided_text()
    return label.fontMetrics().horizontalAdvance(shown) - label.contentsRect().width()


def _shown_tip(tip: str) -> str:
    if Qt.mightBeRichText(tip):
        doc = QTextDocument()
        doc.setHtml(tip)
        return doc.toPlainText()
    return tip


def _dejavu_family() -> str | None:
    names = list(QFontDatabase.families())
    for preferred in ('DejaVu Sans Mono', 'DejaVu Sans'):
        if preferred in names:
            return preferred
    for name in names:
        if 'DejaVu' in name:
            return name
    return None


def _qss_for(spec: str) -> str:
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    family = os.environ.get('KF_TEST_FONT')
    if family == 'DejaVu':
        family = _dejavu_family()
    if family:
        sheet = sheet.replace(
            "'JetBrains Mono', 'Fira Code', 'Cascadia Code', monospace",
            f"'{family}', monospace",
        )
    if spec == '13px':
        return sheet
    repl = {
        '12pt': 'font-size: 12pt;',
        '14pt': 'font-size: 14pt;',
        '26px': 'font-size: 26px;',
    }[spec]
    return sheet.replace('font-size: 13px;', repl, 1)


def _set_qss_chrome(qapp, spec: str) -> int:
    qapp.setStyleSheet(_qss_for(spec))
    qapp.processEvents()
    QApplication.sendPostedEvents()
    qapp.processEvents()
    return _chrome_from_app_stylesheet()


def _snapshot_chrome(qapp):
    return (
        qapp.styleSheet(),
        QPalette(qapp.palette()),
        QFont(qapp.font()),
        current_theme(),
    )


def _restore_chrome(qapp, snap) -> None:
    sheet, palette, font, theme = snap
    set_current_theme(theme, settings=None)
    qapp.setStyleSheet(sheet)
    qapp.setPalette(palette)
    qapp.setFont(font)
    QApplication.sendPostedEvents()
    qapp.processEvents()


@pytest.fixture(scope='module')
def qapp():
    app = QApplication.instance() or QApplication([])
    app._kf_l39_snap = _snapshot_chrome(app)
    return app


@pytest.fixture(autouse=True)
def _restore_app_chrome(qapp):
    # Always return to the module-start chrome. A per-test "before"
    # can already be 26 px if a previous MainWindow deleteLater
    # re-applied the sheet after that test's finally.
    yield
    _restore_chrome(qapp, qapp._kf_l39_snap)


@pytest.fixture
def chrome(request, qapp):
    before = qapp.styleSheet()
    px = _set_qss_chrome(qapp, request.param)
    yield px
    qapp.setStyleSheet(before)
    qapp.processEvents()


@pytest.fixture
def panel(qapp):
    p = ErrorPanel()
    p.resize(800, 300)
    p.show()
    qapp.processEvents()
    yield p
    p.close()
    p.deleteLater()
    qapp.processEvents()


def _check(panel, chrome):
    title, arrow = panel._title, panel._arrow
    assert title.fontInfo().pixelSize() == _px(chrome, 11)
    assert arrow.fontInfo().pixelSize() == _px(chrome, 10)
    header = panel._header.height()
    assert header == _px(chrome, 26)
    assert header >= title.fontMetrics().height() + 4
    assert arrow.width() >= arrow.fontMetrics().horizontalAdvance('▼')
    assert panel._body.fontInfo().pixelSize() == _px(chrome, 11)
    close = panel._close_btn
    assert close.width() == header - 8
    assert close.height() == header - 8
    assert close.fontInfo().pixelSize() == _px(chrome, 14)
    return header


@pytest.mark.parametrize('chrome', list(CHROME_SPEC), indirect=True)
def test_header_follows_the_chrome_in_every_state(panel, qapp, chrome):
    panel.show_warning([WARN])
    qapp.processEvents()
    header = _check(panel, chrome)
    assert panel.maximumHeight() == header
    panel.show_error('boom', 'Traceback\nValueError: boom')
    qapp.processEvents()
    header = _check(panel, chrome)
    assert panel.maximumHeight() == header + 160
    panel.clear()
    panel.mark_stale()
    qapp.processEvents()
    header = _check(panel, chrome)
    assert panel.maximumHeight() == header
    panel.clear()
    qapp.processEvents()
    assert panel.maximumHeight() == 0


@pytest.mark.parametrize('chrome', ['13px'], indirect=True)
def test_the_shipped_header_is_unchanged(panel, qapp, chrome):
    panel.show_warning([WARN])
    qapp.processEvents()
    assert panel._title.fontInfo().pixelSize() == 11
    assert panel._arrow.fontInfo().pixelSize() == 10
    assert panel._header.height() == 26
    assert panel._arrow.width() == 14
    assert panel.maximumHeight() == 26
    assert panel._close_btn.width() == 18
    assert panel._close_btn.height() == 18
    assert panel._close_btn.fontInfo().pixelSize() == 14
    assert panel._body.fontInfo().pixelSize() == 11
    assert panel._body.height() == 160


@pytest.mark.parametrize('chrome', ['13px', '14pt'], indirect=True)
def test_a_warning_after_an_error_collapses_to_the_header(panel, qapp, chrome):
    panel.show_error('boom', 'Traceback\nValueError: boom')
    qapp.processEvents()
    panel.show_warning([WARN])
    qapp.processEvents()
    assert panel.maximumHeight() == _check(panel, chrome)


@pytest.mark.parametrize('chrome', ['13px'], indirect=True)
def test_a_live_font_change_rescales_the_open_header(panel, qapp, chrome):
    panel.show_warning([WARN])
    qapp.processEvents()
    for _ in range(10):
        px = _set_qss_chrome(qapp, '26px')
        header = _check(panel, px)
        assert panel.maximumHeight() == header
        px = _set_qss_chrome(qapp, '13px')
        header = _check(panel, px)
        assert panel.maximumHeight() == header


@pytest.mark.parametrize('chrome', ['13px'], indirect=True)
def test_a_style_change_alone_rescales_the_open_header(panel, qapp, chrome):
    panel.show_warning([WARN])
    qapp.processEvents()
    px = _set_qss_chrome(qapp, '26px')
    _check(panel, px)
    stomped = re.sub(
        r'font-size: \d+px;', 'font-size: 11px;', panel._title.styleSheet())
    panel._title.setStyleSheet(stomped)
    QApplication.sendEvent(panel, QEvent(QEvent.Type.StyleChange))
    qapp.processEvents()
    header = _check(panel, px)
    assert panel.maximumHeight() == header


def test_a_70_char_title_fits_at_1400_by_26px(panel, qapp):
    before = qapp.styleSheet()
    try:
        _set_qss_chrome(qapp, '26px')
        panel.resize(1400, 300)
        panel.show_warning([TITLE_70])
        qapp.processEvents()
        title = panel._title
        full = title.full_text()
        assert len(TITLE_70) == 70
        assert TITLE_70 in full
        assert title.text() == full
        shown = title.elided_text()
        fits = title.fontMetrics().horizontalAdvance(full) <= title.contentsRect().width()
        if fits:
            assert shown == full
        else:
            # DejaVu Math TeX Gyre is wider than JetBrains Mono: a 70-W
            # title mid-elides at 1400×26 px on the hardware runner.
            assert shown != full
            assert '…' in shown or '...' in shown
        assert _clip_w(title) <= 0
        assert title.toolTip() == plain_tooltip(full)
        _check(panel, _chrome_from_app_stylesheet())
    finally:
        qapp.setStyleSheet(before)
        qapp.processEvents()


@pytest.mark.parametrize('chrome', ['13px'], indirect=True)
def test_an_app_stylesheet_change_rescales_the_open_header(panel, qapp, chrome):
    """The real window sets chrome in the application QSS, not app.font()."""
    before_sheet = qapp.styleSheet()
    try:
        _set_qss_chrome(qapp, '13px')
        panel.show_warning([WARN])
        qapp.processEvents()
        _check(panel, 13)
        header = _check(panel, _set_qss_chrome(qapp, '26px'))
        assert panel.maximumHeight() == header
    finally:
        qapp.setStyleSheet(before_sheet)
        qapp.processEvents()


def _open_mainwindow(qapp):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import without_gl

    with without_gl():
        window = KenformaMainWindow()
    window.show()
    qapp.processEvents()
    return window


def test_mainwindow_qss_13px_is_pixel_identical_to_main(qapp):
    from ._ui_window import closing

    before = qapp.styleSheet()
    window = _open_mainwindow(qapp)
    try:
        _set_qss_chrome(qapp, '13px')
        window.resize(1400, 900)
        qapp.processEvents()
        panel = window._error_panel
        panel.show_warning([WARN])
        qapp.processEvents()
        _check(panel, 13)
        assert panel._title.fontInfo().pixelSize() == 11
        assert panel._arrow.fontInfo().pixelSize() == 10
        assert panel._header.height() == 26
        assert panel._close_btn.width() == 18
        assert panel._body.fontInfo().pixelSize() == 11
    finally:
        closing(window, destroy=True)
        qapp.setStyleSheet(before)
        qapp.processEvents()


def test_mainwindow_qss_12pt_14pt_26px_titles(qapp):
    from ._ui_window import closing

    before = qapp.styleSheet()
    window = _open_mainwindow(qapp)
    try:
        window.resize(1400, 900)
        qapp.processEvents()
        panel = window._error_panel
        expected_title = {'12pt': 14, '14pt': 16, '26px': 22}
        expected_close = {'14pt': 30, '26px': 44}
        for spec in ('12pt', '14pt', '26px'):
            px = _set_qss_chrome(qapp, spec)
            panel.show_error('boom', 'Traceback\nValueError: boom')
            qapp.processEvents()
            header = _check(panel, px)
            assert panel._title.fontInfo().pixelSize() == expected_title[spec]
            if spec in expected_close:
                assert panel._close_btn.width() == expected_close[spec]
            assert panel._close_btn.width() == header - 8
            panel.show_warning([TITLE_70])
            qapp.processEvents()
            _check(panel, px)
            assert _clip_w(panel._title) <= 0
            assert window.width() == 1400
    finally:
        closing(window, destroy=True)
        qapp.setStyleSheet(before)
        qapp.processEvents()


def test_mainwindow_live_qss_round_trip_ten_times(qapp):
    from ._ui_window import closing

    before = qapp.styleSheet()
    window = _open_mainwindow(qapp)
    try:
        window.resize(1400, 900)
        qapp.processEvents()
        panel = window._error_panel
        panel.show_warning([WARN])
        qapp.processEvents()
        for _ in range(10):
            _set_qss_chrome(qapp, '26px')
            _check(panel, 26)
            assert panel._title.fontInfo().pixelSize() == 22
            assert panel._close_btn.width() == 44
            _set_qss_chrome(qapp, '13px')
            _check(panel, 13)
            assert panel._title.fontInfo().pixelSize() == 11
            assert panel._close_btn.width() == 18
            assert panel._header.height() == 26
    finally:
        closing(window, destroy=True)
        qapp.setStyleSheet(before)
        qapp.processEvents()


def test_mainwindow_900_by_26px_keeps_the_quoted_name(qapp):
    from ._ui_window import closing

    before = qapp.styleSheet()
    window = _open_mainwindow(qapp)
    try:
        _set_qss_chrome(qapp, '26px')
        window.resize(900, 600)
        qapp.processEvents()
        window.resize(900, 600)
        qapp.processEvents()
        assert window.width() == 900
        panel = window._error_panel
        panel.show_warning([WARN_WIDE])
        qapp.processEvents()
        title = panel._title
        full = title.full_text()
        elided = title.elided_text()
        assert title.text() == full
        assert "Sketch 'S1'" in full
        assert title.fontMetrics().horizontalAdvance(full) > title.contentsRect().width()
        assert elided != full
        assert "Sketch 'S1'" in elided
        assert '…' in elided or '...' in elided
        assert _clip_w(title) <= 0
        assert title.toolTip() == plain_tooltip(full)
        _check(panel, 26)
    finally:
        closing(window, destroy=True)
        qapp.setStyleSheet(before)
        qapp.processEvents()


def test_mainwindow_probe_name_renders_as_typed(qapp):
    from ._ui_window import closing

    before = qapp.styleSheet()
    window = _open_mainwindow(qapp)
    try:
        _set_qss_chrome(qapp, '13px')
        window.resize(1400, 900)
        qapp.processEvents()
        panel = window._error_panel
        panel.show_warning([PROBE_WARN])
        qapp.processEvents()
        title = panel._title
        body = panel._body.toPlainText()
        assert PROBE in title.text()
        assert '&amp;' not in title.text()
        assert '<' in title.text() and '&' in title.text()
        assert PROBE in body
        assert '&amp;' not in body
        shown = _shown_tip(title.toolTip())
        assert PROBE in shown
        assert '&amp;' not in shown
        from types import SimpleNamespace
        panel.show_result(SimpleNamespace(
            success=False, warnings=[], exception='',
            errors=['Run stopped.', PROBE_ERR]))
        qapp.processEvents()
        assert PROBE in panel._title.text()
        assert '&amp;' not in panel._title.text()
        assert PROBE in panel._body.toPlainText()
        assert '&amp;' not in panel._body.toPlainText()
        shown = _shown_tip(panel._title.toolTip())
        assert PROBE in shown
        assert '&amp;' not in shown
    finally:
        closing(window, destroy=True)
        qapp.setStyleSheet(before)
        qapp.processEvents()
