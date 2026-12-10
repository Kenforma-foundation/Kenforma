"""Suggest Dimensions header: ``.kendraw`` goes whole, never cut.

At 26 px in a 320 px dock the header showed ``bracket.k… · 1 suggestion``:
the whole name was right-elided, so it ended in a cut extension. Now the
stem is shown (right-elided if it does not fit) and ``.kendraw`` is
dropped whole until the whole name fits (L39 #246, one stem-first policy
since L39 #257); the tooltip keeps the full name.
"""
from __future__ import annotations

import re

import pytest

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QFont, QFontMetrics  # noqa: E402

from kenforma.ui.suggest_dimensions_panel import (  # noqa: E402
    _HEADER_PREFIX, _elided_header_text,
    _header_tip_markup,
)

from .test_ui_l39_suggest_dims_plain import (  # noqa: E402,F401
    _load_result, _official_chrome, _path_header_markup, _path_header_tooltip,
    panel, qapp,
)

SUFFIX = ' · 1 suggestion'
NAMES = ('bracket.kendraw', 'mounting_plate_rev_c.kendraw', 'a.kendraw')
CUT_EXT = re.compile(r'\.(k|ke|ken|kend|kendr|kendra)?…')


def _name_part(shown: str) -> str:
    assert shown.endswith(SUFFIX), shown
    return shown[:-len(SUFFIX)]


@pytest.mark.parametrize('family', ('JetBrains Mono', 'DejaVu Sans'))
@pytest.mark.parametrize('px', (10, 15, 20))
@pytest.mark.parametrize('name', NAMES)
def test_no_width_shows_a_cut_extension(qapp, family, px, name):
    font = QFont(family)
    font.setPixelSize(px)
    metrics = QFontMetrics(font)
    parts = (_HEADER_PREFIX, name, SUFFIX)
    full = ''.join(parts)
    suffix_w = metrics.horizontalAdvance(SUFFIX)
    stem = name[:-len('.kendraw')]
    checked = 0
    for width in range(suffix_w, metrics.horizontalAdvance(full) + 2):
        shown = _elided_header_text(full, metrics, width, parts=parts)
        assert metrics.horizontalAdvance(shown) <= width, (width, shown)
        assert not CUT_EXT.search(shown), (width, shown)
        if shown.startswith(_HEADER_PREFIX) or not shown.endswith(SUFFIX):
            continue
        shown_name = _name_part(shown)
        if not shown_name or shown_name == name:
            continue
        checked += 1
        # Short of the whole name: the stem only, whole when it fits.
        assert '.kendraw' not in shown_name, (width, shown)
        if metrics.horizontalAdvance(stem) <= width - suffix_w:
            assert shown_name == stem, (width, shown)
        elif shown_name != stem:
            # (Qt's elidedText may keep a stem whose rounded advance is
            # 1 px over the budget; that is still the stem alone.)
            assert shown_name.endswith('…'), (width, shown)
            assert stem.startswith(shown_name[:-1]), (width, shown)
    assert checked, 'the sweep never reached a cut name'


@pytest.mark.parametrize('spec', ('14pt', '26px'))
def test_a_stem_that_fits_below_the_floor_is_shown_whole(
        panel, tmp_path, qapp, spec):
    with _official_chrome(qapp, spec):
        path = _load_result(panel, tmp_path, 'bracket.kendraw', qapp, 320)
        header = panel._header
        offset = panel.width() - header.contentsRect().width()
        metrics = panel._header_font_metrics()
        # Room for 'bracket.' (stem plus a dot): below the floor on any
        # font, and the width that used to show 'bracket.k…'.
        target = (metrics.horizontalAdvance('bracket.')
                  + metrics.horizontalAdvance(SUFFIX))
        panel.setMinimumWidth(0)
        panel.resize(target + offset, 600)
        qapp.processEvents()
        assert header.contentsRect().width() == target
        assert header.text() == 'bracket' + SUFFIX, header.text()
        assert header.toolTip() == _path_header_markup(
            panel, _path_header_tooltip(panel, path, '1 suggestion'))


def test_the_26px_dock_header_drops_the_extension_whole(
        panel, tmp_path, qapp):
    with _official_chrome(qapp, '26px'):
        _load_result(panel, tmp_path, 'bracket.kendraw', qapp, 320)
        shown = panel._header.text()
        assert not CUT_EXT.search(shown), shown
        assert shown.endswith(SUFFIX), shown
        name = _name_part(shown)
        assert name in ('bracket.kendraw', 'bracket') or (
            name.endswith('…') and 'bracket'.startswith(name[:-1])), shown


def test_a_bare_extension_name_still_right_elides(qapp):
    font = QFont('JetBrains Mono')
    font.setPixelSize(20)
    metrics = QFontMetrics(font)
    parts = (_HEADER_PREFIX, '.kendraw', SUFFIX)
    width = metrics.horizontalAdvance('.ken…' + SUFFIX)
    shown = _elided_header_text(''.join(parts), metrics, width, parts=parts)
    assert shown == metrics.elidedText(
        '.kendraw', Qt.TextElideMode.ElideRight, width - metrics.horizontalAdvance(SUFFIX)) + SUFFIX
