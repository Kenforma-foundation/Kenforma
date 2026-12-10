"""The Conic / Parabola dialog's own grow-to-contents is not a user width.

#4479 UI FU MED: ``_grow_to_contents_body`` called ``resize()`` with no
internal-resize guard, so ClearDialogBase recorded the dialog's own grow
as ``_user_width``. A fresh 26 px Parabola then held the screen cap
(QT_FONT_DPI 120 offscreen: 636 wide) while a live 13->26 open fit to
426. Offscreen only; no display marker.
"""
from __future__ import annotations

import pytest

from tests.test_ui_l39_conic import (  # noqa: F401  (fixtures)
    _chrome, _open, _pick, _require_api, _settle, _sketch, _teardown, qapp,
    window,
)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
@pytest.mark.parametrize('spec', ('13px', '26px'))
def test_open_grow_is_not_a_user_width(window, qapp, kind, spec):
    _require_api()
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A')
    _chrome(qapp, spec)
    dialog = _open(window, qapp, kind)
    try:
        _settle(qapp, 8)
        assert not int(getattr(dialog, '_user_width', 0) or 0), (
            kind, spec, dialog._user_width, dialog.size())
        # Shrink under an internal guard so the grow below must resize.
        dialog._relayouting = True
        try:
            dialog.resize(dialog.width(), max(dialog.height() - 40, 1))
        finally:
            dialog._relayouting = False
        assert not int(getattr(dialog, '_user_width', 0) or 0)
        dialog._grow_to_contents()
        _settle(qapp, 4)
        assert not int(getattr(dialog, '_user_width', 0) or 0), (
            kind, spec, dialog._user_width, dialog.size())
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_a_real_resize_still_records_a_user_width(window, qapp, kind):
    _require_api()
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A')
    _chrome(qapp, '13px')
    dialog = _open(window, qapp, kind)
    try:
        _settle(qapp, 8)
        dialog.resize(500, dialog.height())
        _settle(qapp, 4)
        assert int(dialog._user_width or 0) == 500, dialog._user_width
    finally:
        _teardown(dialog)
