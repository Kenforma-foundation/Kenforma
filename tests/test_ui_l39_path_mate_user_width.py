"""#4405 UXC MED + LOW: Path Mate keeps a user width; its note hugs the sentence.

MED (r926_ / r949_): after ``resize(500)``, a bare 533 -> 1000
availableGeometry grow put Path Mate back at 533 (13 px), or at its
fresh 426 / 442 (14 pt / 26 px). ``_fit_to_font`` ``adjustSize()``d over
the user width; the 12 Clear dialogs keep 500. It now resizes back to
the user width (floored by the layout minimum, capped by the screen).

LOW: Path Mate's note was taller than its heightForWidth (13 px 50 vs
36, 26 px 46 vs 36). ``QLabel.heightForWidth`` is floored by the label's
minimum height, so the 36 px empty floor read back as the sentence
height, and the scroll viewport kept the ``adjustSize()`` slack. The note
is now measured without that floor, the scroll holds to the sentence,
and the slack is dropped, so a fresh open equals the same dialog after a
live note change, and a live 13 -> 26 -> 13 equals a fresh open (the
Clear 13 px home no longer overrides Path Mate's own fit).
"""

from __future__ import annotations

import pytest

from tests.test_ui_l39_path_mate import (  # noqa: F401
    _assert_buttons_clear_of_body, _assert_frame_and_buttons_on_screen,
    _chrome, _load_assembly, _open_dialog, _park_at_bottom, _settle,
    _teardown, _write_stack, qapp, window,
)

from PyQt6.QtCore import QRect  # noqa: E402
from PyQt6.QtGui import QScreen  # noqa: E402

from kenforma.ui.product_path_mate_dialog import (  # noqa: E402
    _NOTE_EMPTY_HEIGHT, PathMateDialog,
)

SHORT = 533
BIG = 1000
USER = 500
FONTS = ['13px', '14pt', '26px']
LONG = ('The path start and the path end are the same point, so there is '
        'no direction for the point to slide along. Type or pick a path '
        'end that is away from the start, then click OK.')


class _Avail:
    side = SHORT


@pytest.fixture
def avail(monkeypatch):
    state = _Avail()
    monkeypatch.setattr(
        QScreen, 'availableGeometry',
        lambda self: QRect(0, 0, state.side, state.side))
    return state


def _grow(dialog, qapp, avail, side):
    avail.side = side
    dialog.screen().availableGeometryChanged.emit(QRect(0, 0, side, side))
    _settle(qapp, 10)


def _open_assembly(window, qapp, tmp_path, font_spec):
    dest, _source = _write_stack(tmp_path)
    _load_assembly(window, qapp, dest)
    _chrome(qapp, font_spec)
    dialog = _open_dialog(window, qapp)
    _settle(qapp, 8)
    return dialog


def _open_refusing(window, qapp, font_spec):
    # No assembly loaded: the note carries a refusal from the first show.
    _chrome(qapp, font_spec)
    dialog = PathMateDialog(window, window=window)
    dialog.show()
    _settle(qapp, 8)
    assert dialog._note.text(), 'expected a refusal note at open'
    return dialog


def _true_hfw(note) -> int:
    """heightForWidth without the label's own minimum-height floor."""
    floor = int(note.minimumHeight())
    note.setMinimumHeight(0)
    try:
        return int(note.heightForWidth(max(int(note.width()), 1)))
    finally:
        note.setMinimumHeight(floor)


def _geo(dialog):
    scroll = dialog._note_scroll
    return (int(dialog.width()), int(dialog.height()),
            int(dialog._note.height()), int(scroll.geometry().y()),
            int(scroll.height()))


def _uw(dialog) -> int:
    return int(getattr(dialog, '_user_width', 0) or 0)


# MED: a user width holds.

@pytest.mark.parametrize('font_spec', FONTS)
def test_user_width_holds_on_a_grow_and_shrink(
        font_spec, window, qapp, tmp_path, avail):
    dialog = _open_assembly(window, qapp, tmp_path, font_spec)
    try:
        dialog.resize(USER, dialog.height())
        _settle(qapp, 8)
        assert dialog.width() == USER and _uw(dialog) == USER
        _grow(dialog, qapp, avail, BIG)
        assert dialog.width() == USER, (font_spec, dialog.width())
        assert _uw(dialog) == USER
        _grow(dialog, qapp, avail, SHORT)
        assert dialog.width() == USER, (font_spec, dialog.width())
        assert dialog.frameGeometry().width() <= SHORT
        _assert_frame_and_buttons_on_screen(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


def test_user_width_holds_across_a_live_13_26_13(
        window, qapp, tmp_path, avail):
    avail.side = BIG
    dialog = _open_assembly(window, qapp, tmp_path, '13px')
    try:
        dialog.resize(USER, dialog.height())
        _settle(qapp, 8)
        for spec in ('26px', '13px'):
            _chrome(qapp, spec)
            _settle(qapp, 10)
            dialog.layout().activate()
            floor = int(dialog.minimumSizeHint().width())
            assert dialog.width() == max(USER, floor), (
                spec, dialog.width(), floor)
        assert dialog.width() == USER
        assert _uw(dialog) == USER
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


@pytest.mark.parametrize('font_spec', FONTS)
def test_a_bare_grow_still_matches_a_fresh_open(
        font_spec, window, qapp, tmp_path, avail):
    avail.side = BIG
    fresh = _open_assembly(window, qapp, tmp_path / 'f', font_spec)
    fresh_w = fresh.width()
    _teardown(fresh)
    avail.side = SHORT
    dialog = _open_assembly(window, qapp, tmp_path / 'g', font_spec)
    try:
        _grow(dialog, qapp, avail, BIG)
        assert dialog.width() == fresh_w, (font_spec, dialog.width(), fresh_w)
        assert _uw(dialog) == 0
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


# LOW: the note hugs its sentence.

@pytest.mark.parametrize('side', [SHORT, BIG])
@pytest.mark.parametrize('font_spec', FONTS)
def test_open_note_is_its_sentence_height(
        font_spec, side, window, qapp, avail):
    avail.side = side
    dialog = _open_refusing(window, qapp, font_spec)
    try:
        note, scroll = dialog._note, dialog._note_scroll
        hfw = _true_hfw(note)
        assert note.height() == hfw, (font_spec, note.height(), hfw)
        assert scroll.height() == hfw, (font_spec, scroll.height(), hfw)
        dialog.layout().activate()
        assert dialog.height() == dialog.minimumSizeHint().height(), (
            font_spec, dialog.height(), dialog.minimumSizeHint().height())
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


@pytest.mark.parametrize('font_spec', FONTS)
def test_live_note_change_matches_a_fresh_open(
        font_spec, window, qapp, avail):
    avail.side = BIG
    dialog = _open_refusing(window, qapp, font_spec)
    try:
        fresh = _geo(dialog)
        dialog.set_status(LONG)
        _settle(qapp, 8)
        assert dialog._note.height() >= _true_hfw(dialog._note)
        dialog._refresh_validity()
        _settle(qapp, 8)
        assert _geo(dialog) == fresh, (font_spec, _geo(dialog), fresh)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


@pytest.mark.parametrize('start,other', [('13px', '26px'), ('26px', '13px')])
def test_live_rezoom_matches_a_fresh_open(start, other, window, qapp, avail):
    avail.side = BIG
    dialog = _open_refusing(window, qapp, start)
    try:
        fresh = _geo(dialog)
        _chrome(qapp, other)
        _settle(qapp, 10)
        _chrome(qapp, start)
        _settle(qapp, 10)
        assert _geo(dialog) == fresh, (start, _geo(dialog), fresh)
        assert _uw(dialog) == 0
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


@pytest.mark.parametrize('font_spec', FONTS)
def test_an_empty_note_keeps_its_floor(
        font_spec, window, qapp, tmp_path, avail):
    avail.side = BIG
    dialog = _open_assembly(window, qapp, tmp_path, font_spec)
    try:
        assert not dialog._note.text()
        assert dialog._note_scroll.height() == _NOTE_EMPTY_HEIGHT
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


def test_a_long_note_at_26px_on_533_parked_at_the_bottom(
        window, qapp, avail):
    avail.side = SHORT
    dialog = _open_refusing(window, qapp, '26px')
    try:
        dialog.set_status(LONG)
        _settle(qapp, 8)
        _park_at_bottom(dialog, qapp)
        _assert_frame_and_buttons_on_screen(dialog)
        _assert_buttons_clear_of_body(dialog)
        note, scroll = dialog._note, dialog._note_scroll
        hfw = _true_hfw(note)
        inner = scroll.widget()
        content = max(int(inner.height()), int(inner.minimumHeight()))
        assert note.height() >= hfw or content >= hfw, (
            note.height(), content, hfw)
        assert int(note.maximumHeight()) >= hfw
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')
