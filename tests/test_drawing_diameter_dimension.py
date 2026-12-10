"""
tests/test_drawing_diameter_dimension.py
=========================================
``DiameterDimension`` — the ⌀ across a bore that a section cuts
lengthwise.

Why the annotation exists
-------------------------
``DiametralDimension`` takes a ``ViewCircle``, which refuses a face
whose axis is not parallel to the look direction — and in a section
taken *through* a bore's axis it never is, which is what "through the
axis" means. So the only annotation that could span the two walls was
``LinearDimension``, and a bare ``9.931`` between two parallel lines
reads as a width rather than a diameter. Every section of a bored
component has that problem.

What is actually asserted here
------------------------------
The value string, per backend, and nothing about placement: this
subclass changes one glyph and inherits every millimetre of
``LinearDimension``'s geometry, so a placement assertion here would
re-test the parent and pass whatever this class did.

**The four backends are four assertions, not one.** ⌀ is ``U+2300`` in
SVG and PDF, ``\\diameter`` in TikZ, and reaches a DXF file as the
``%%c`` control code — one string cannot be right in all four, which is
the whole argument for a per-backend hook over a stored prefix, so a
test that only checked SVG would not be testing the reason this class
is shaped the way it is.

Mutation-checked, against the two designs this one was chosen over —
because on this seat several tests written last session passed against
the bug they were written for:

- ``_prefix`` returning ``''``, which is the behaviour before this class
  existed: **6 of 19 fail.**
- ``_prefix`` returning a stored ``'⌀'`` that ignores its argument,
  which is the ``prefix``-field design: **2 of 19 fail**, and one of
  them is ``test_latex_does_not_get_the_unicode_character``. That test
  is the only assertion here that separates the two designs, so it is
  the one to keep if this file is ever trimmed.

The remaining cases guard the parent rather than the child, and pass
under both mutations by construction — that is what they are for.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from kenforma.drawing import (
    BilateralTol,
    DiameterDimension,
    Drawing,
    DrawingMetadata,
    HiddenLineData,
    LinearDimension,
    OrthographicView,
    Sheet,
)

#: Bore diameter of the SAE-08 tap drill on ``examples/sae_manifold``,
#: which is the feature that named this gap. The two endpoints below are
#: this far apart so the printed nominal is a number a reader of that
#: part would recognise rather than a round one that could come from
#: anywhere.
BORE_MM = 9.931


class _MockPart:
    name = 'mock'


@dataclass(frozen=True)
class _MockFace:
    identifier: str


def _walls_view():
    """A view holding one horizontal run ``BORE_MM`` long.

    Synthetic ``HiddenLineData`` rather than a real section: OCC is not
    needed to decide what a value string says, and this file runs in the
    cloud tier because of it.
    """
    face = _MockFace('bore')
    view = OrthographicView(part=_MockPart(), projection='front',
                            pos=(100.0, 100.0))
    data = HiddenLineData()
    run = [(0.0, 0.0), (BORE_MM, 0.0)]
    data.face_to_polylines[face] = [run]
    data.visible_sharp.append(run)
    data.recompute_bbox()
    view._hidden_line_data = data
    return view, face


def _dimension(cls):
    view, face = _walls_view()
    return cls(
        from_=view.endpoint(face, at='corner_0'),
        to_=view.endpoint(face, at='corner_1'),
        pos=(100.0, 118.0),
        tolerance=BilateralTol(0.130),
    )


def _value_text(cls, backend_name: str) -> str:
    """The string the annotation would print in ``backend_name``.

    Goes through ``_format_value`` — the one function all four render
    methods funnel their text through — rather than through a rendered
    file, so a backend whose optional dependency is missing still gets
    asserted on.
    """
    return _dimension(cls)._format_value(BORE_MM, BilateralTol(0.130),
                                         backend_name)


# ── The glyph, per backend ────────────────────────────────────────────────────

class TestTheDiameterGlyphIsRightInEveryBackend:
    """Four backends, four glyphs, and the DXF one is not a glyph."""

    @pytest.mark.parametrize('backend,expected', [
        ('svg',   '⌀'),
        ('pdf',   '⌀'),
        ('latex', r'\diameter'),
        ('dxf',   '⌀'),
    ])
    def test_the_prefix_is_the_registrys_glyph(self, backend, expected):
        text = _value_text(DiameterDimension, backend)
        assert text.startswith(expected), (
            f'{backend}: expected the value to start with {expected!r}, '
            f'got {text!r}'
        )

    def test_the_nominal_survives_the_prefix(self):
        """The prefix goes in front of the number, not over it."""
        for backend in ('svg', 'pdf', 'latex', 'dxf'):
            assert f'{BORE_MM:.3f}' in _value_text(DiameterDimension, backend)

    def test_latex_does_not_get_the_unicode_character(self):
        """``U+2300`` in a .tex is a compile failure, not a diameter.

        Asserted as its own case because it is the one backend where
        the *right* answer and the SVG answer differ, so a hook that
        quietly fell back to the registry's svg entry — which is what
        ``glyph_for`` does for an unlisted backend — would pass every
        other test in this class.
        """
        assert '⌀' not in _value_text(DiameterDimension, 'latex')

    def test_an_unknown_backend_falls_back_rather_than_raising(self):
        """A fifth backend gets ⌀ and a wrong-looking sheet, not a
        KeyError mid-export. ``glyph_for``'s documented behaviour;
        pinned here because this class is now a caller of it."""
        assert _value_text(DiameterDimension, 'plotter').startswith('⌀')


# ── The parent is untouched ───────────────────────────────────────────────────

class TestNoExistingDimensionMoves:
    """Every shipped sheet's linear dimensions go through the same
    ``_format_value``, which now takes an argument it did not have."""

    @pytest.mark.parametrize('backend', ['svg', 'pdf', 'latex', 'dxf'])
    def test_a_linear_dimension_still_prints_a_bare_number(self, backend):
        text = _value_text(LinearDimension, backend)
        assert text.startswith(f'{BORE_MM:.3f}'), text
        assert '⌀' not in text
        assert r'\diameter' not in text

    def test_the_backend_argument_defaults_to_svg(self):
        """Called with two arguments, as every caller outside this
        package still may, it answers exactly as it did before."""
        d = _dimension(LinearDimension)
        assert (d._format_value(BORE_MM, BilateralTol(0.130))
                == d._format_value(BORE_MM, BilateralTol(0.130), 'svg'))

    def test_diameter_is_a_linear_dimension(self):
        """Not a cosmetic detail: ``Drawing.export``'s audit, the
        autodim layout pass and the skip machinery all reach linear
        dimensions by type."""
        assert isinstance(_dimension(DiameterDimension), LinearDimension)

    def test_and_carries_no_extra_fields(self):
        """A stored prefix is the design this class was chosen over.
        If one ever appears as a field, this fails and says why."""
        import dataclasses as dc
        assert ([f.name for f in dc.fields(DiameterDimension)]
                == [f.name for f in dc.fields(LinearDimension)])


# ── End to end ────────────────────────────────────────────────────────────────

class TestASheetCarryingOneRenders:
    """The value string is checked above; this checks the annotation
    survives a real export in each backend rather than being skipped."""

    @pytest.mark.parametrize('backend,ext', [('svg', 'svg'), ('pdf', 'pdf'),
                                             ('latex', 'tex'), ('dxf', 'dxf')])
    def test_every_backend_draws_it_without_a_skip(self, backend, ext,
                                                   tmp_path):
        if backend == 'pdf':
            pytest.importorskip('reportlab')
        if backend == 'dxf':
            pytest.importorskip('ezdxf')
        from datetime import date

        from kenforma.drawing.backend import get_backend

        drawing = Drawing(
            sheet=Sheet.B(scale='1:1'),
            metadata=DrawingMetadata(
                title='Bore in section', drawing_number='TEST-0001',
                author='test', date=date(2026, 9, 9)),
        )
        view, face = _walls_view()
        drawing.views.append(view)
        drawing.annotate(DiameterDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(100.0, 118.0),
            tolerance=BilateralTol(0.130),
        ))

        renderer = get_backend(backend)
        out = renderer.render(drawing, tmp_path / f'bore.{ext}', strict=True)

        assert renderer.skipped == []
        assert out.stat().st_size > 0

    def test_the_svg_carries_the_glyph_itself(self, tmp_path):
        """The one backend whose output is text this test can read
        without a parser. ``render_sheets.py``'s own warning applies to
        the other three: do not hand-parse a format that has a
        renderer."""
        from datetime import date

        from kenforma.drawing.backend import get_backend

        drawing = Drawing(
            sheet=Sheet.B(scale='1:1'),
            metadata=DrawingMetadata(
                title='Bore in section', drawing_number='TEST-0001',
                author='test', date=date(2026, 9, 9)),
        )
        view, face = _walls_view()
        drawing.views.append(view)
        drawing.annotate(DiameterDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(100.0, 118.0),
            tolerance=BilateralTol(0.130),
        ))

        out = get_backend('svg').render(drawing, tmp_path / 'bore.svg',
                                        strict=True)
        assert '⌀' in out.read_text(encoding='utf-8')
