"""
tests/test_ui_l39_error_panel_title_reason.py
=============================================
Above the shipped 13 px chrome the error title carries a short reason
after the exception type (Andrew, 2026-11-25, on the #4411 follow-up):
at 26 px the selected frame line can start the body's view and push
the sentence below the fold, so the title says what went wrong.

The title string (``full_text``) is unchanged and never elides to make
room; the reason is painted after it in the whole words that fit,
ending in '…' when cut; when not even its first word fits, that word
is cut to the room if at least 12 characters show. At 13 px the title
is unchanged. Also pins the
exception type in the title (#4411 UXC LOW). Offscreen; no display
marker, no widget grabs.

=====  ==============================================  ==============================
id     mutant                                          killed by
=====  ==============================================  ==============================
T1     headline skips exc_type (last error instead)    ``test_the_title_names_*``
T2     reason shown at 13 px too                       ``test_13px_title_is_unchanged``
T3     reason never synced on a live chrome change     ``test_live_13_26_13_*``
T4     reason not cut at the first full stop           ``test_the_short_reason_*``
T5     reason may elide the title (no fit check)       ``test_26px_title_*``
T6     reason kept outside the error state             ``test_a_warning_*``
T7     first-word cut below 12 characters              ``test_26px_reason_cuts_*``
T8     a new title keeps the old reason state          ``test_a_second_error_*``
=====  ==============================================  ==============================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.error_panel import ErrorPanel  # noqa: E402
from kenforma.ui.tooltip_text import plain_tooltip  # noqa: E402
from tests.test_ui_l39_error_panel_header_font import (  # noqa: E402
    _open_mainwindow, _restore_chrome, _set_qss_chrome, _snapshot_chrome,
)
from tests.test_ui_l39_error_panel_reason_in_view import TB  # noqa: E402

TITLE = 'Error  ·  line 14  ·  ValueError'
SHORT = "Part.surface_extend(mode='linear') is not in v1"
SEP = '  ·  '


@pytest.fixture(scope='module')
def qapp():
    app = QApplication.instance() or QApplication([])
    app._kf_l39_reason_snap = _snapshot_chrome(app)
    return app


@pytest.fixture(autouse=True)
def _restore_app_chrome(qapp):
    yield
    _restore_chrome(qapp, qapp._kf_l39_reason_snap)


def _panel(qapp, width):
    p = ErrorPanel()
    p.resize(width, 300)
    p.show()
    qapp.processEvents()
    return p


def _close(qapp, p):
    p.close()
    p.deleteLater()
    qapp.processEvents()


def _fits(title, text) -> bool:
    return (title.fontMetrics().horizontalAdvance(text)
            <= title.contentsRect().width())


def test_the_title_names_the_exception_type(qapp):
    _set_qss_chrome(qapp, '13px')
    p = _panel(qapp, 1400)
    try:
        p.show_error('x', TB)
        qapp.processEvents()
        assert p._title.full_text() == TITLE
        assert 'ValueError' in p._title.full_text()
    finally:
        _close(qapp, p)


def test_13px_title_is_unchanged(qapp):
    _set_qss_chrome(qapp, '13px')
    p = _panel(qapp, 1400)
    try:
        p.show_error('x', TB)
        qapp.processEvents()
        title = p._title
        assert title.reason_text() == ''
        assert title.elided_text() == TITLE
        assert title.toolTip() == plain_tooltip(TITLE)
    finally:
        _close(qapp, p)


@pytest.mark.parametrize('width', [1400, 1114, 900])
def test_26px_title_keeps_the_type_whole_and_adds_whole_reason_words(qapp, width):
    _set_qss_chrome(qapp, '26px')
    p = _panel(qapp, width)
    try:
        p.show_error('x', TB)
        qapp.processEvents()
        title = p._title
        assert title.full_text() == TITLE
        assert title.reason_text() == SHORT
        assert title.toolTip() == plain_tooltip(TITLE + SEP + SHORT)
        shown = title.elided_text()
        assert _fits(title, shown)
        assert shown.startswith(TITLE + SEP), shown
        said = shown[len(TITLE + SEP):]
        if said.endswith('…'):
            assert len(said) - 1 >= 12
            assert SHORT.startswith(said[:-1])
        else:
            assert said == SHORT
    finally:
        _close(qapp, p)


def test_26px_reason_cuts_whole_words_then_the_first_word_then_drops(qapp):
    _set_qss_chrome(qapp, '26px')
    p = _panel(qapp, 1400)
    try:
        p.show_error('x', TB)
        qapp.processEvents()
        title = p._title
        fm = title.fontMetrics()
        extra = p.width() - title.contentsRect().width()
        first = SHORT.split(' ')[0]

        def at(room):
            p.resize(room + extra, 300)
            qapp.processEvents()
            assert title.contentsRect().width() == room
            return title.elided_text()

        two = TITLE + SEP + first + ' is…'
        assert at(fm.horizontalAdvance(two)) == two
        cut = TITLE + SEP + first[:12] + '…'
        assert at(fm.horizontalAdvance(cut)) == cut
        assert at(fm.horizontalAdvance(cut) - 1) == TITLE
        assert at(fm.horizontalAdvance(TITLE)) == TITLE
        shown = at(300)
        assert SEP + first[:4] not in shown
        assert '…' in shown
    finally:
        _close(qapp, p)


def test_live_13_26_13_shows_then_drops_the_reason(qapp):
    _set_qss_chrome(qapp, '13px')
    p = _panel(qapp, 1400)
    try:
        p.show_error('x', TB)
        qapp.processEvents()
        assert p._title.elided_text() == TITLE
        _set_qss_chrome(qapp, '26px')
        qapp.processEvents()
        assert p._title.reason_text() == SHORT
        live = p._title.elided_text()
        fresh = _panel(qapp, 1400)
        try:
            fresh.show_error('x', TB)
            qapp.processEvents()
            assert live == fresh._title.elided_text()
        finally:
            _close(qapp, fresh)
        assert live.startswith(TITLE + SEP)
        _set_qss_chrome(qapp, '13px')
        qapp.processEvents()
        assert p._title.reason_text() == ''
        assert p._title.elided_text() == TITLE
        assert p._title.toolTip() == plain_tooltip(TITLE)
    finally:
        _close(qapp, p)


def test_a_warning_after_an_error_has_no_reason(qapp):
    _set_qss_chrome(qapp, '26px')
    p = _panel(qapp, 1400)
    try:
        p.show_error('x', TB)
        p.show_warning(['the parts list has no rows'])
        qapp.processEvents()
        assert p._title.reason_text() == ''
        assert p._title.full_text() == '1 warning  ·  the parts list has no rows'
        assert SHORT not in p._title.toolTip()
    finally:
        _close(qapp, p)


def test_a_second_error_keeps_the_reason_in_the_tooltip(qapp):
    _set_qss_chrome(qapp, '26px')
    p = _panel(qapp, 1400)
    try:
        p.show_error('x', TB)
        p.show_error('x', TB)
        qapp.processEvents()
        assert p._title.reason_text() == SHORT
        assert p._title.toolTip() == plain_tooltip(TITLE + SEP + SHORT)
    finally:
        _close(qapp, p)


@pytest.mark.parametrize('tb, short', [
    (TB, SHORT),
    ('ValueError: no stop here', 'no stop here'),
    ('Traceback\nValueError: v1.2 is fine. Second.', 'v1.2 is fine'),
    ('Traceback\nValueError: wrapped\n  over two lines. Next.', 'wrapped over two lines'),
    ('Traceback\nValueError:', ''),
    ('Traceback\nTypeError: other type.', ''),
])
def test_the_short_reason_is_the_sentence_to_its_first_full_stop(tb, short):
    assert ErrorPanel._short_reason(tb, 'ValueError') == short


def test_a_title_that_already_quotes_the_message_gets_no_reason(qapp):
    _set_qss_chrome(qapp, '26px')
    p = _panel(qapp, 1400)
    try:
        p.show_error('the sketch profile is open', 'Traceback\n  File "p.py", line 3\n')
        qapp.processEvents()
        assert p._title.reason_text() == ''
    finally:
        _close(qapp, p)


@pytest.mark.parametrize('spec, size', [
    ('13px', (1400, 900)), ('26px', (1400, 900)), ('26px', (900, 600)),
])
def test_mainwindow_title_at_1400_and_900(qapp, spec, size):
    from ._ui_window import closing

    before = qapp.styleSheet()
    window = _open_mainwindow(qapp)
    try:
        _set_qss_chrome(qapp, spec)
        for _ in range(2):
            window.resize(*size)
            qapp.processEvents()
        assert window.width() == size[0]
        panel = window._error_panel
        panel.show_error('x', TB)
        qapp.processEvents()
        title = panel._title
        shown = title.elided_text()
        assert title.full_text() == TITLE
        assert _fits(title, shown)
        if spec == '13px':
            assert shown == TITLE
        else:
            assert shown.startswith(TITLE + SEP), shown
            said = shown[len(TITLE + SEP):]
            assert said == SHORT or (
                said.endswith('…') and len(said) - 1 >= 12
                and SHORT.startswith(said[:-1]))
    finally:
        closing(window, destroy=True)
        qapp.setStyleSheet(before)
        qapp.processEvents()
