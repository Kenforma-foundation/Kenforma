"""Suggest Dimensions header: the exact pixel where each part comes back.

The stem-first header (L39 #257) adds parts back in one order as the dock
grows: the stem, then ``.kendraw``, then the prefix. #4271 UXC left two
single-threshold off-by-ones unpinned: ``.kendraw`` must come back at the
budget that equals the whole name's advance, not one pixel later, and
the prefix must come back at the width that equals the composed text's
advance, not one pixel later. These pins fix both pixels.
"""
from __future__ import annotations

import pytest

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtGui import QFont, QFontMetrics  # noqa: E402

from kenforma.ui.suggest_dimensions_panel import (  # noqa: E402
    _HEADER_PREFIX, _compose_header, _elided_header_text, _stem_first_name,
)

SUFFIX = ' · 1 suggestion'
NAMES = ('bracket.kendraw', 'mounting_plate_rev_c.kendraw', 'a.kendraw')
FAMILIES = ('JetBrains Mono', 'DejaVu Sans')
PXS = (10, 13, 15, 20, 26)


def _metrics(family: str, px: int) -> QFontMetrics:
    font = QFont(family)
    font.setPixelSize(px)
    return QFontMetrics(font)


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('px', PXS)
@pytest.mark.parametrize('name', NAMES)
def test_kendraw_returns_at_the_whole_name_advance(qapp, family, px, name):
    metrics = _metrics(family, px)
    stem = name[:-len('.kendraw')]
    whole = metrics.horizontalAdvance(name)
    assert metrics.horizontalAdvance(stem) <= whole - 1, (name, whole)
    # At exactly the name's advance the whole name shows, .kendraw kept.
    assert _stem_first_name(name, metrics, whole) == name
    # One pixel short, .kendraw goes whole and the stem stays.
    assert _stem_first_name(name, metrics, whole - 1) == stem


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('px', PXS)
@pytest.mark.parametrize('name', NAMES)
def test_prefix_returns_at_the_composed_advance(qapp, family, px, name):
    metrics = _metrics(family, px)
    parts = (_HEADER_PREFIX, name, SUFFIX)
    full = ''.join(parts)
    composed = _compose_header(*parts)
    width = metrics.horizontalAdvance(composed)
    # At exactly the composed advance the prefix is back with the name.
    assert _elided_header_text(full, metrics, width, parts=parts) == composed
    # One pixel short, the prefix is dropped and the whole name stays.
    shown = _elided_header_text(full, metrics, width - 1, parts=parts)
    assert not shown.startswith(_HEADER_PREFIX), (width - 1, shown)
    assert shown == _compose_header('', name, SUFFIX), (width - 1, shown)
