"""#4428 QA2 FU-1 MED (Linked Curves half): a live font change lands at a fresh open's height.

Opened at 26 px and re-zoomed live to 13 px, Linked Curves kept its
26 px height (228x238 vs a fresh 228x170): the note and its scroll held
the old font's height, and QScrollArea's hint is the label's current
size. The fit now drops a too-tall frame to the layout minimum, which
is where a fresh open sits. Pins: live == fresh (width and height) on
26->13->26->13, the note still reaches its heightForWidth, OK/Cancel
stay clear of the body, and Conic opened at 13 px round-trips to
fresh sizes (guard).

Conic opened at 26 px then live 13 px (420x327 vs 420x265) is not fixed
here: the width oscillates 262<->420 inside ClearDialogBase's resize
path, which is on open PR #4011; it is staged as a follow-up.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtWidgets import QDialogButtonBox  # noqa: E402

from tests import test_ui_l39_clear_dialog_font as F  # noqa: E402
from tests.test_ui_l39_conic import qapp, window  # noqa: E402,F401
from tests.test_ui_l39_mate_dialogs_user_width import (  # noqa: E402,F401
    _close, _open, _settle, avail, official)


def _size(d):
    return (int(d.width()), int(d.height()))


def _fresh(name, spec, window, qapp, monkeypatch):
    d = _open(name, spec, window, qapp, monkeypatch)
    try:
        return _size(d)
    finally:
        _close(d, qapp)


def _note_reaches_hfw(d):
    note = d._note
    if not note.text():
        return
    need = note.heightForWidth(max(note.width(), 1))
    assert need <= 0 or note.height() >= need, (note.height(), need)


def _buttons_clear_body(d):
    box = d.findChild(QDialogButtonBox)
    assert box is not None and box.isVisible()
    scroll = d._note_scroll
    top = scroll.mapTo(d, scroll.rect().bottomLeft()).y()
    assert box.geometry().top() > top, (box.geometry().top(), top)
    assert d.rect().contains(box.geometry()), (d.rect(), box.geometry())


def _live(qapp, spec):
    F._apply_app_typography(qapp, spec)
    _settle(qapp, 20)


# (name, open at, live steps): each step must equal a fresh open at that font.
CASES = (
    ('Linked Curves', '26px', ('13px', '26px', '13px')),
    ('Conic', '13px', ('26px', '13px')),
)


@pytest.mark.parametrize('name, start, steps', CASES)
def test_live_font_change_matches_a_fresh_open(
        name, start, steps, window, official, avail, monkeypatch):
    qapp = official
    fresh = {spec: _fresh(name, spec, window, qapp, monkeypatch)
             for spec in {start, *steps}}
    F._apply_app_typography(qapp, '13px')
    _settle(qapp)
    d = _open(name, start, window, qapp, monkeypatch)
    try:
        assert _size(d) == fresh[start]
        for spec in steps:
            _live(qapp, spec)
            assert _size(d) == fresh[spec], (spec, _size(d), fresh[spec])
            _note_reaches_hfw(d)
            _buttons_clear_body(d)
    finally:
        _close(d, qapp)


def test_linked_curves_live_26px_height_is_its_layout_height(
        window, official, avail, monkeypatch):
    # 13 -> 26 live lands 1 px narrower than a fresh 26 px open (the
    # ElidedComboBox hint reads its laid-out frame pad; staged as a
    # product_clear_dialog_base follow-up). Its height is still the
    # layout's own height at that width, never a stale taller one, and
    # the return to 13 px is a fresh 13 px open.
    qapp = official
    fresh13 = _fresh('Linked Curves', '13px', window, qapp, monkeypatch)
    d = _open('Linked Curves', '13px', window, qapp, monkeypatch)
    try:
        _live(qapp, '26px')
        d.layout().activate()
        assert int(d.height()) == int(d.minimumSizeHint().height())
        _note_reaches_hfw(d)
        _buttons_clear_body(d)
        _live(qapp, '13px')
        assert _size(d) == fresh13
        _note_reaches_hfw(d)
        _buttons_clear_body(d)
    finally:
        _close(d, qapp)

