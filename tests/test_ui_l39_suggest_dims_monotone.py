"""Suggest Dimensions header: one stem-first elide, monotone in width.

#4258 UXC F1: the header was not monotone. Growing the dock by 1 px
could swap a long stem (``mounting_plate_… · 1 suggestion``) for a
middle-elided name (``mou…v_c.kendraw · 1 suggestion``), and the whole
name (``mounting_plate_rev_c.kendraw · 1 suggestion``) for the prefix
plus a middle-elided name. Now (L39 #257) the name is cut stem first,
``.kendraw`` comes back only with the whole stem, and the prefix only
with the whole name, so what is shown never shrinks as the width grows.
"""
from __future__ import annotations

import re

import pytest

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtGui import QFont, QFontMetrics  # noqa: E402

from kenforma.ui.suggest_dimensions_panel import (  # noqa: E402
    _HEADER_PREFIX, _elided_header_text,
    _header_tip_markup,
)

from .test_ui_l39_suggest_dims_plain import (  # noqa: E402,F401
    _load_result, _official_chrome, _path_header_markup, _path_header_tooltip,
    panel, qapp,
)

pytestmark = pytest.mark.xdist_group('app_chrome')

SUFFIX = ' · 1 suggestion'
EXT = '.kendraw'
NAMES = ('bracket.kendraw', 'mounting_plate_rev_c.kendraw',
         'N' * 40 + '.kendraw', 'a.kendraw')
CUT_EXT = re.compile(r'\.(k|ke|ken|kend|kendr|kendra)?…')


def _info(shown: str, name: str) -> tuple:
    """(count shown, leading stem letters, .kendraw shown, prefix shown)."""
    stem = name[:-len(EXT)]
    prefix = shown.startswith(_HEADER_PREFIX)
    body = shown[len(_HEADER_PREFIX):] if prefix else shown
    count = body.endswith('1 suggestion')
    shown_name = body[:-len(SUFFIX)] if body.endswith(SUFFIX) else ''
    lead = 0
    for a, b in zip(shown_name, stem):
        if a != b:
            break
        lead += 1
    return count, lead, shown_name.endswith(EXT), prefix


def _check_sweep(texts, name):
    """``texts`` is [(width, shown)] by ascending width."""
    stem = name[:-len(EXT)]
    full = _HEADER_PREFIX + name + SUFFIX
    prev = None
    for width, shown in texts:
        assert not CUT_EXT.search(shown), (width, shown)
        info = _info(shown, name)
        if info[2]:
            assert info[1] == len(stem), ('.kendraw without the whole stem',
                                          width, shown)
        if info[3]:
            assert shown == full, ('prefix without the whole name',
                                   width, shown)
        if prev is not None:
            assert all(b >= a for a, b in zip(prev[1], info)), (
                'wider shows less', prev[0], prev[2], width, shown)
        prev = (width, info, shown)


@pytest.mark.parametrize('family', ('JetBrains Mono', 'DejaVu Sans'))
@pytest.mark.parametrize('px', (10, 15, 20))
@pytest.mark.parametrize('name', NAMES)
def test_the_header_never_shows_less_on_a_wider_width(qapp, family, px, name):
    font = QFont(family)
    font.setPixelSize(px)
    metrics = QFontMetrics(font)
    parts = (_HEADER_PREFIX, name, SUFFIX)
    full = ''.join(parts)
    texts = []
    for width in range(1, metrics.horizontalAdvance(full) + 3):
        shown = _elided_header_text(full, metrics, width, parts=parts)
        assert metrics.horizontalAdvance(shown) <= width or shown == '', (
            width, shown)
        texts.append((width, shown))
    _check_sweep(texts, name)
    assert texts[-1][1] == full


def test_the_reviewed_dejavu_15px_step_keeps_the_long_stem(qapp):
    """The #4258 UXC F1 example: 252 -> 253 px no longer swaps
    'mounting_plate_…' for 'mou…v_c.kendraw'."""
    font = QFont('DejaVu Sans')
    font.setPixelSize(15)
    metrics = QFontMetrics(font)
    name = 'mounting_plate_rev_c.kendraw'
    parts = (_HEADER_PREFIX, name, SUFFIX)
    full = ''.join(parts)
    narrow = _elided_header_text(full, metrics, 252, parts=parts)
    wide = _elided_header_text(full, metrics, 253, parts=parts)
    assert _info(wide, name)[1] >= _info(narrow, name)[1], (narrow, wide)
    assert not wide.endswith('v_c.kendraw' + SUFFIX), wide


@pytest.mark.parametrize('spec', ('13px', '14pt', '26px'))
def test_a_live_panel_sweep_is_monotone_with_a_full_tooltip(
        panel, tmp_path, qapp, spec):
    name = 'mounting_plate_rev_c.kendraw'
    full = _HEADER_PREFIX + name + SUFFIX
    with _official_chrome(qapp, spec):
        path = _load_result(panel, tmp_path, name, qapp, 320)
        tip = _path_header_markup(
            panel, _path_header_tooltip(panel, path, '1 suggestion'))
        panel.setMinimumWidth(0)
        header = panel._header
        offset = panel.width() - header.contentsRect().width()
        top = header.fontMetrics().horizontalAdvance(full) + 4
        texts = []
        for contents in range(60, top, 3):
            panel.resize(contents + offset, 600)
            qapp.processEvents()
            shown = header.text()
            texts.append((header.contentsRect().width(), shown))
            # #4271 UXC FU: the folder path, elided or not.
            assert header.toolTip() == tip, (
                contents, shown, header.toolTip())
        _check_sweep(texts, name)
        assert texts[-1][1] == full, texts[-3:]
