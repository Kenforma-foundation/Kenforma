"""Suggest Dimensions header: every other ``<=`` boundary at its exact pixel.

#4272 (L39 #259) pins the two thresholds #4271 UXC named: where
``.kendraw`` and the prefix come back. #4272 UI FU-1 lists the rest of
the ``<=`` checks in the same path as unpinned: the stem budget in
``_stem_first_name``, the shown-text and summary ``fits`` in
``_elided_header_text``, the empty-state sentence (``parts`` is None),
the ``width <= 0`` guard, and the ``budget <= 0`` early return. Each pin here sits at the exact pixel
where ``<=`` and ``<`` disagree.

The pins use a fixed-advance stand-in for ``QFontMetrics`` so the
boundary pixels do not depend on the box's fonts, then repeat the stem
and empty-state pins with real fonts.

The ``suffix_w <= width`` step-2 guard has no pin: at ``width ==
suffix_w`` the name budget is 0, step 2 shows the summary alone, and
that is exactly what step 3 shows, so ``<`` there is an equivalent
mutant.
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
SUMMARY = '1 suggestion'
EMPTY = 'Suggest dimensions · open a .kendraw drawing'
NAMES = ('bracket.kendraw', 'mounting_plate_rev_c.kendraw', 'a.kendraw')
ELL = '…'


class _Fixed:
    """Every character is ``adv`` px; right-elide keeps whole characters."""

    def __init__(self, adv: int = 7):
        self.adv = adv

    def horizontalAdvance(self, text: str) -> int:
        return self.adv * len(text)

    def elidedText(self, text, mode, width):  # noqa: ARG002 - right only
        if self.horizontalAdvance(text) <= width:
            return text
        keep = (width - self.adv) // self.adv
        return text[:keep] + ELL if keep > 0 else ''


class _EqualityElides(_Fixed):
    """Like ``_Fixed`` but elides at equality (#4278 QA2 FU-1).

    Qt under DejaVu, and ``_Fixed``, return the text whole at exactly its
    advance, so a product ``<=`` -> ``<`` that falls through to
    ``elidedText`` still shows it whole. With this stand-in only the
    product's own ``<=`` check can show the text whole at that width,
    so the stem and empty-state pins do not depend on the box's fonts.
    """

    def elidedText(self, text, mode, width):  # noqa: ARG002 - right only
        if self.horizontalAdvance(text) < width:
            return text
        keep = (width - self.adv) // self.adv
        return text[:keep] + ELL if keep > 0 else ''


#: Both stand-ins: the faithful one and the one that elides at equality.
METRICS = (_Fixed, _EqualityElides)


def _stem(name: str) -> str:
    return name[:-len('.kendraw')]


def _parts(name: str) -> tuple:
    return (_HEADER_PREFIX, name, SUFFIX)


@pytest.mark.parametrize('metrics', METRICS)
@pytest.mark.parametrize('name', NAMES)
def test_the_stem_shows_at_exactly_its_own_advance(name, metrics):
    m = metrics()
    stem = _stem(name)
    at = m.horizontalAdvance(stem)
    assert _stem_first_name(name, m, at) == stem
    assert _stem_first_name(name, m, at - 1) != stem


@pytest.mark.parametrize('name', NAMES)
def test_name_and_summary_show_when_they_fill_the_width_exactly(name):
    # Width = stem + suffix: step 2's shown text fills the width to the
    # pixel, so the ``fits(shown)`` check must accept equality.
    m = _Fixed()
    stem = _stem(name)
    parts = _parts(name)
    width = m.horizontalAdvance(stem + SUFFIX)
    shown = _elided_header_text(''.join(parts), m, width, parts=parts)
    assert shown == stem + SUFFIX, (width, shown)


def test_the_summary_shows_whole_at_exactly_its_own_advance():
    # Between the summary's advance and the suffix's (the summary has no
    # leading ' · '), only step 3 applies, and ``fits(summary)`` decides.
    m = _Fixed()
    parts = _parts('bracket.kendraw')
    full = ''.join(parts)
    at = m.horizontalAdvance(SUMMARY)
    assert at < m.horizontalAdvance(SUFFIX)
    assert _elided_header_text(full, m, at, parts=parts) == SUMMARY
    one_short = _elided_header_text(full, m, at - 1, parts=parts)
    assert one_short != SUMMARY and one_short.endswith(ELL), one_short


@pytest.mark.parametrize('metrics', METRICS)
def test_the_empty_state_sentence_shows_whole_at_exactly_its_advance(metrics):
    m = metrics()
    at = m.horizontalAdvance(EMPTY)
    assert _elided_header_text(EMPTY, m, at) == EMPTY
    one_short = _elided_header_text(EMPTY, m, at - 1)
    assert one_short != EMPTY and one_short.endswith(ELL), one_short


@pytest.mark.parametrize('full', (EMPTY, ''.join(_parts('bracket.kendraw'))))
def test_a_zero_width_header_keeps_the_full_text(full):
    # The panel never elides into a 0 px header; it sets the full text.
    assert _elided_header_text(full, _Fixed(), 0) == full
    assert _stem_first_name('bracket.kendraw', _Fixed(), 0) == ''


FAMILIES = ('JetBrains Mono', 'DejaVu Sans')
PXS = (10, 13, 20, 26)
#: Qt never elides a one-character text, so 'a' stays 'a' one pixel
#: short; the one-letter stem is pinned with the fixed metrics above.
REAL_NAMES = NAMES[:2]


def _metrics(family: str, px: int) -> QFontMetrics:
    font = QFont(family)
    font.setPixelSize(px)
    return QFontMetrics(font)


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('px', PXS)
@pytest.mark.parametrize('name', REAL_NAMES)
def test_real_fonts_stem_and_shown_text_boundaries(qapp, family, px, name):
    m = _metrics(family, px)
    stem = _stem(name)
    at = m.horizontalAdvance(stem)
    assert _stem_first_name(name, m, at) == stem
    assert _stem_first_name(name, m, at - 1) != stem
    parts = _parts(name)
    width = m.horizontalAdvance(SUFFIX) + at
    if m.horizontalAdvance(stem + SUFFIX) <= width:
        shown = _elided_header_text(''.join(parts), m, width, parts=parts)
        assert shown == stem + SUFFIX, (width, shown)


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('px', PXS)
def test_real_fonts_empty_state_boundary(qapp, family, px):
    m = _metrics(family, px)
    at = m.horizontalAdvance(EMPTY)
    assert _elided_header_text(EMPTY, m, at) == EMPTY
    assert _elided_header_text(EMPTY, m, at - 1) != EMPTY


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('px', PXS)
def test_real_fonts_a_zero_budget_shows_no_name(qapp, family, px):
    # Qt keeps a one-character text whole at any width, so without the
    # ``budget <= 0`` early return a zero budget would still paint 'a'
    # past the header's edge.
    m = _metrics(family, px)
    assert _stem_first_name('a.kendraw', m, 0) == ''
    assert _stem_first_name('a.kendraw', m, 1) != 'a.kendraw'
