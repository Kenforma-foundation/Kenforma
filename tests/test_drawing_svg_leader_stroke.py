"""
tests/test_drawing_svg_leader_stroke.py
========================================
Every leader line an SVG carries must actually be drawn.

The defect
----------
``_line_svg`` emits a bare ``<line>`` with no stroke of its own, so it
draws only by inheriting one from an enclosing ``<g>``. Four annotations
draw a leader through ``_emit_leader_svg``; two of them called it
**after** closing their group, where the inherited stroke is SVG's
default of ``none``. Those lines were in the file, correctly placed, and
invisible.

Their **arrowheads** still drew — a ``<polygon>`` carries its own
``fill`` — which is what made this survive: a weld symbol appeared as a
floating reference line with an arrowhead sitting on the joint and
nothing joining the two. That is not a fainter instruction than the
right one. AWS A2.4's arrow is what says *which joint* the symbol
applies to and which side is the arrow side, and the module that draws
it calls the side "the one thing a reader must not get wrong".

Measured on `main` at `ed78b50`, over the five shipped sheets:
``bracket`` 1 invisible line (its surface-finish leader),
``gusset_weldment`` 2 (both weld arrows), the other three 0.

Why nothing caught it
---------------------
Every existing test passed. The sheets rendered with zero skips, the
geometry was right — ``WeldGeometry.arrow`` held the correct endpoints
and ``tests/test_drawing_weld.py`` asserted them — and the emitted SVG
contained the element. Nothing asked whether the element *drew*, and the
other three backends were fine, so no parity test could have differed
either: PDF, LaTeX and DXF each pass an explicit width to their own line
helper, and only SVG inherits.

That is `docs/STATUS.md` §4 item 26's shape exactly — one backend
disagreeing with three, with no comparison in place to notice. The guard
below is therefore the *invariant* rather than a per-symbol coordinate:
no ``<line>`` anywhere in an emitted sheet may sit outside a group that
sets a stroke.
"""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

DRAWINGS = Path(__file__).parent.parent / 'drawings'

SHIPPED = ('bracket', 'bracket_gdt', 'coffee_mug', 'gusset_weldment',
           'starfighter_wing')

#: The four annotations that draw a leader through ``_emit_leader_svg``.
#: Two were broken; all four are checked, because "the ones that were
#: wrong" is the wrong set to guard — the next one added is the risk.
LEADER_GROUPS = ('datum-feature-symbol', 'balloon', 'weld-symbol',
                 'surface-finish')


def unstroked_lines(svg: str) -> int:
    """How many ``<line>`` elements would not be drawn.

    A line draws if it carries its own ``stroke`` or sits inside a group
    that sets one. Walks the element stream rather than parsing XML: the
    question is about the text a backend wrote, and a parser that
    normalised the document could answer a different one.
    """
    stack: list = []
    unstroked = 0
    for token in re.findall(r'<g\b[^>]*>|</g>|<line\b[^>]*/?>', svg):
        if token.startswith('</g'):
            if stack:
                stack.pop()
        elif token.startswith('<g'):
            stack.append('stroke=' in token)
        elif 'stroke' not in token and not any(stack):
            unstroked += 1
    return unstroked


def _render(name: str, tmp_path) -> str:
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from kenforma.drawing._runner import draw_kendraw_file

    result = draw_kendraw_file(DRAWINGS / f'{name}.kendraw',
                               out=tmp_path / f'{name}.svg', backend='svg')
    assert result.success, result.errors
    return (tmp_path / f'{name}.svg').read_text(encoding='utf-8')


# ── The invariant, on the sheets that ship ───────────────────────────────────

@pytest.mark.occ
@pytest.mark.parametrize('name', SHIPPED)
def test_no_shipped_sheet_carries_an_undrawn_line(name, tmp_path):
    svg = _render(name, tmp_path)

    assert unstroked_lines(svg) == 0


class _CollectingBackend:
    """Just the ``emit_line`` an SVG emitter uses. The emitters take no
    other backend surface, so the whole of what they write is here."""

    def __init__(self):
        self.lines: list = []

    def emit_line(self, text: str) -> None:
        self.lines.append(text)

    def svg(self) -> str:
        return '\n'.join(self.lines)


def _weld_svg() -> str:
    from kenforma.drawing.annotation import WeldSide, WeldSymbol, WeldType
    from kenforma.drawing.annotation.weld import (
        _emit_weld_svg, compute_weld_geometry,
    )

    # ``applies_to`` takes an annotation with a ``pos``, so the arrow
    # exists without a part or a view — this is the emitter under test,
    # not the projection.
    symbol = WeldSymbol(weld=WeldType.FILLET, side=WeldSide.ARROW, size='6',
                        applies_to=SimpleNamespace(pos=(100.0, 100.0)),
                        pos=(150.0, 150.0))
    drawing = SimpleNamespace(views=[], annotations=[])
    backend = _CollectingBackend()
    _emit_weld_svg(backend, compute_weld_geometry(symbol, drawing))
    return backend.svg()


def _surface_finish_svg() -> str:
    from kenforma.drawing.annotation.surface_finish import (
        SurfaceFinish, SurfaceKind, _emit_surface_finish_svg,
        compute_surface_finish_geometry,
    )

    symbol = SurfaceFinish(kind=SurfaceKind.REMOVE, roughness='1.6',
                           applies_to=SimpleNamespace(pos=(100.0, 100.0)),
                           pos=(150.0, 150.0))
    drawing = SimpleNamespace(views=[], annotations=[])
    backend = _CollectingBackend()
    _emit_surface_finish_svg(backend,
                             compute_surface_finish_geometry(symbol, drawing))
    return backend.svg()


EMITTERS = {'weld-symbol': _weld_svg, 'surface-finish': _surface_finish_svg}


@pytest.mark.parametrize('name', sorted(EMITTERS))
def test_each_emitter_draws_its_own_leader(name):
    """One annotation, straight through its emitter — no part, no view,
    no sheet. Both of these emitted their leader after ``</g>``; the two
    that did not (the datum symbol and the balloon) are covered by the
    shipped-sheet sweep above, which is where they actually appear.

    Kernel-free on purpose: the defect is in five lines of formatting,
    and a test that needed OCC to reach them would not run in the tier
    most likely to catch the next one.
    """
    assert unstroked_lines(EMITTERS[name]()) == 0


def test_the_leader_is_actually_in_there():
    """Guarding the two above: if the fixture stopped producing a leader
    at all, they would pass while checking nothing."""
    assert '<line' in _weld_svg()
    assert '<line' in _surface_finish_svg()


# ── The rule itself ──────────────────────────────────────────────────────────

class TestTheDetector:
    """The checker is the load-bearing part, so it is checked too — a
    detector that reported zero for everything would have made the
    tests above pass on the broken tree."""

    def test_a_bare_line_outside_any_group_is_undrawn(self):
        assert unstroked_lines('<line x1="0" y1="0" x2="1" y2="1"/>') == 1

    def test_a_bare_line_inside_a_stroked_group_is_drawn(self):
        svg = '<g stroke="black"><line x1="0" y1="0" x2="1" y2="1"/></g>'

        assert unstroked_lines(svg) == 0

    def test_a_bare_line_inside_an_unstroked_group_is_undrawn(self):
        svg = '<g class="x"><line x1="0" y1="0" x2="1" y2="1"/></g>'

        assert unstroked_lines(svg) == 1

    def test_a_line_after_the_group_closes_is_undrawn(self):
        """The shape of the real defect."""
        svg = ('<g stroke="black"><rect/></g>'
               '<line x1="0" y1="0" x2="1" y2="1"/>')

        assert unstroked_lines(svg) == 1

    def test_a_line_with_its_own_stroke_is_drawn_anywhere(self):
        assert unstroked_lines('<line stroke="black" x1="0" y1="0"/>') == 0

    def test_a_nested_group_inherits_the_outer_stroke(self):
        svg = ('<g stroke="black"><g class="inner">'
               '<line x1="0" y1="0" x2="1" y2="1"/></g></g>')

        assert unstroked_lines(svg) == 0
