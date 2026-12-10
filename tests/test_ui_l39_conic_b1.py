"""l39_295: #4305 follow-ups (UI P2/P4, UXC FU-3, QA2 FU-7)."""
from __future__ import annotations

import html

import pytest

from tests.test_ui_l39_conic import (  # noqa: F401
    _chrome, _open, _painted_tooltip, _pick, _require_api, _settle, _sketch,
    _teardown, qapp, window,
)

try:
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QApplication, QToolTip
except ImportError:  # pragma: no cover
    QFont = QApplication = QToolTip = None


ODD = 'A<b>&c'


def _unlink(dialog, qapp):
    row = next(r for r in dialog._rows if r.clear.isVisible())
    row.clear.setFocus()
    _settle(qapp, 4)
    row.clear.click()
    _settle(qapp, 12)
    return row


class TestUnlinkFocusLandsOnX:
    """UXC #4305 FU-3: after Unlink the caret is in that row's X field."""

    @pytest.mark.parametrize('font_spec', ('13px', '26px'))
    @pytest.mark.parametrize('kind', ('conic', 'parabola'))
    def test_focus_on_x(self, window, qapp, kind, font_spec):
        _require_api()
        _chrome(qapp, font_spec)
        _sketch(window, qapp)
        _pick(window, qapp, 'C', 'A', 'B')
        dialog = _open(window, qapp, kind)
        try:
            dialog.activateWindow()
            _settle(qapp, 4)
            row = _unlink(dialog, qapp)
            assert row.picked is None
            got = dialog.focusWidget()
            assert got is row.x, (
                font_spec, kind, got and got.accessibleName())
        finally:
            _teardown(dialog)


class TestUnlinkTipEscapesName:
    """UI #4305 P4: the packed tip HTML-escapes the point name."""

    def test_markup_name_is_escaped(self, qapp):
        _require_api()
        from PyQt6.QtWidgets import QWidget

        from kenforma.ui.product_conic import SeedPoint
        from kenforma.ui.product_conic_dialog import _UNLINK_TIP, _PointRow

        host = QWidget()
        row = _PointRow('Start', 'mm', SeedPoint(
            name=ODD, uv=(0.0, 0.0), ref='p'), lambda: None)
        row.widget.setParent(host)
        host.show()
        _settle(qapp, 4)
        try:
            sentence = _UNLINK_TIP.format(name=ODD)
            tip = row.clear.toolTip()
            assert row.clear.accessibleName() == sentence
            assert html.escape(ODD, quote=False) in tip
            assert '<b>&c' not in tip
            assert ' '.join(_painted_tooltip(tip).split()) == sentence
        finally:
            host.close()
            host.deleteLater()
            _settle(qapp, 2)


class TestUnlinkTipRefitsOnFontChange:
    """UI #4305 P2: a live tooltip-font change re-packs the Unlink tip."""

    def test_refit_repacks_tip(self, window, qapp, monkeypatch):
        _require_api()
        from kenforma.ui import product_conic_dialog as pcd

        monkeypatch.setattr(pcd, '_unlink_tip_budget', lambda _w: 160)
        _sketch(window, qapp)
        _pick(window, qapp, 'C', 'A')
        old_font = QFont(QToolTip.font())
        dialog = _open(window, qapp)
        try:
            btn = dialog._rows[0].clear
            sentence = btn.accessibleName()
            before = btn.toolTip()
            assert before == pcd._packed_unlink_tip(sentence, btn)
            big = QFont(old_font)
            big.setPixelSize(26)
            QToolTip.setFont(big)
            fresh = pcd._packed_unlink_tip(sentence, btn)
            assert fresh != before, 'the 26 px font did not change packing'
            dialog._fit_to_font()
            _settle(qapp, 4)
            assert btn.toolTip() == fresh
        finally:
            QToolTip.setFont(old_font)
            _teardown(dialog)
