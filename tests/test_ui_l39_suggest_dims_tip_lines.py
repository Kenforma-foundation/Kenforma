"""#4276 UI FU-2 / FU-1: the Suggest dimensions header tooltip paints
the fitted folder as one whole line.

A ``<qt>`` tooltip turns on QTipLabel word wrap at QLabel's
golden-ratio width (about 240 px at 13 px), so the folder that
``_fit_folder_to_width`` had fitted to the screen was broken into 3-5
pieces, even at 13 px / DPI 96. The folder now rides in a
``white-space:pre`` paragraph: the real QTipLabel is at least as wide
as the folder, stays on screen, and keeps the two-line height at 13 px.
Runs at whatever DPI the cell sets (no relaunch).
"""

from __future__ import annotations

import pytest

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtGui import QFontMetrics  # noqa: E402
from PyQt6.QtWidgets import QToolTip  # noqa: E402

from kenforma.ui.suggest_dimensions_panel import (  # noqa: E402
    _header_tip_budget, _header_tip_markup,
)

from .test_ui_l39_suggest_dims_path_tooltip import (  # noqa: E402
    _deep_rel, _tiplabel,
)
from .test_ui_l39_suggest_dims_plain import (  # noqa: E402,F401
    _load_result, _official_chrome, _painted_tooltip, panel, qapp,
)

NAMES = ('b.kendraw', 'N' * 16 + '.kendraw')


def _show_tip(panel, tmp_path, qapp, segments, name):
    rel = _deep_rel(segments) / name
    (tmp_path / rel).parent.mkdir(parents=True)
    _load_result(panel, tmp_path, str(rel), qapp, 320)
    header = panel._header
    panel.move(40, 80)
    panel.show()
    qapp.processEvents()
    QToolTip.showText(
        header.mapToGlobal(header.rect().center()), header.toolTip(), header)
    for _ in range(12):
        qapp.processEvents()
    tip = _tiplabel()
    assert tip is not None and tip.isVisible()
    return header, tip


def _hide(qapp):
    QToolTip.hideText()
    qapp.processEvents()


@pytest.mark.parametrize('segments', (1, 3, 24))
@pytest.mark.parametrize('name', NAMES)
@pytest.mark.parametrize('spec', ('13px', '26px'))
def test_the_folder_is_one_painted_line(
        panel, tmp_path, qapp, spec, name, segments):
    with _official_chrome(qapp, spec):
        header, tip = _show_tip(panel, tmp_path, qapp, segments, name)
        try:
            folder = _painted_tooltip(header.toolTip()).split('\n')[1]
            metrics = QFontMetrics(tip.font())
            assert tip.contentsRect().width() >= (
                metrics.horizontalAdvance(folder)), (
                tip.contentsRect().width(), folder)
            assert metrics.horizontalAdvance(folder) <= (
                _header_tip_budget(header))
        finally:
            _hide(qapp)


@pytest.mark.parametrize('segments', (1, 24))
@pytest.mark.parametrize('name', NAMES)
@pytest.mark.parametrize('spec', ('13px', '26px'))
def test_the_tip_label_stays_on_screen(
        panel, tmp_path, qapp, spec, name, segments):
    with _official_chrome(qapp, spec):
        header, tip = _show_tip(panel, tmp_path, qapp, segments, name)
        try:
            screen = header.screen() or qapp.primaryScreen()
            avail = screen.availableGeometry()
            geo = tip.frameGeometry()
            assert avail.contains(geo), (geo, avail)
        finally:
            _hide(qapp)


@pytest.mark.parametrize('name', ('b.kendraw', 'N' * 8 + '.kendraw'))
def test_a_13px_tip_is_two_lines_tall(panel, tmp_path, qapp, name):
    """Line 1 fits at 13 px, so the tip is two lines (no paragraph gap)."""
    with _official_chrome(qapp, '13px'):
        header, tip = _show_tip(panel, tmp_path, qapp, 3, name)
        try:
            line1 = _painted_tooltip(header.toolTip()).split('\n')[0]
            metrics = QFontMetrics(tip.font())
            assert metrics.horizontalAdvance(line1) <= (
                _header_tip_budget(header))
            # Count text rows only: QLabel.margin() pads both sides of the
            # contents rect, and lineSpacing rounds per font/DPI (DejaVu 15-16).
            text_h = tip.contentsRect().height() - 2 * tip.margin()
            rows = text_h / metrics.lineSpacing()
            assert rows < 2.5, rows
        finally:
            _hide(qapp)


def test_a_bracketed_name_and_folder_paint_literally(panel, tmp_path, qapp):
    """``<b>`` / ``&`` in the name or folder stay text in the no-wrap tip."""
    with _official_chrome(qapp, '13px'):
        rel = 'a<i>&b/Part<b>A1&.kendraw'
        (tmp_path / 'a<i>&b').mkdir()
        path = _load_result(panel, tmp_path, rel, qapp, 320)
        painted = _painted_tooltip(panel._header.toolTip()).split('\n')
        assert painted[0] == (
            'Suggest dimensions · Part<b>A1&.kendraw · 1 suggestion')
        assert painted[1].endswith('a<i>&b'), painted
        assert str(path.parent).endswith(painted[1].rsplit('…', 1)[-1])


def test_count_and_noun_are_joined_by_nbsp():
    """UXC r1: the count and noun wrap as one unit (U+00A0 in the markup)."""
    markup = _header_tip_markup(
        'Suggest dimensions · b.kendraw · 1 suggestion\n/tmp/foo')
    assert '1\u00a0suggestion' in markup
    assert '1 suggestion' not in markup
    assert '&amp;nbsp;' not in markup
