"""
tests/test_drawing_band_release_gate.py
=======================================
The export/release asymmetry for a **sheet plus-minus that
disagrees with the part table** — the release-gate half of #745.

Why this file exists
--------------------
#745 lets an explicit ``LinearDimension.tolerance`` win at
*render* so a draft letters the band the author typed, even
when ``Part.dimensions`` already holds a ``PlusMinus``. Taken
alone that is a hole: a released drawing and the STEP
``pmi=True`` file can name two different holds for one
feature of size, and a vendor cannot tell which the part is
made to.

This is what closes it, and it is D6's shape rather than a
new one: the stale geometry pin warns in ``export`` and is
adjudicated in ``release``; the DXF gate lets a draft through
and refuses a release; a suspended annotation does the same.
So does this. **A draft renders, because a draft is the thing
you look at while deciding.** A release refuses, because a
controlled document is not the place to discover two numbers
for one feature.

What the gate is not
--------------------
It is not an unshown-declaration refuse. Y14.5 §1.4(f)
splits a size across sheets; ``bracket.kendraw`` documents
the same part as ``bracket_gdt`` without restating every
FCF. Omission is a coverage policy. Disagreement is a
manufacturing-document defect.

Kernel-level rather than sheet-level
------------------------------------
These build a ``Drawing`` with a ``PartRef``, a dummy view,
and a ``LinearDimension``. The gate reads the consume and
the annotation's explicit ``tolerance`` — not the geometry,
not the projection — so rendering a real sheet would test
the renderer, not the gate.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing.annotation.dimension import LinearDimension
from kenforma.drawing.annotation.tolerance import BilateralTol, LimitTol
from kenforma.drawing.document import Drawing, PartRef, ReleaseRefused, View
from kenforma.drawing.sheet import Sheet
from kenforma.geometry.dimension import (
    DimensionKind,
    PlusMinus,
    conflicting_declared_band,
    plus_minus_matches_tolerance,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


# ── Fixtures ─────────────────────────────────────────────────────────────────

def _plate() -> Part:
    part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane)
    def base(sk):
        A = sk.point(0.0 * mm,  0.0 * mm)
        B = sk.point(40.0 * mm, 0.0 * mm)
        C = sk.point(40.0 * mm, 40.0 * mm)
        D = sk.point(0.0 * mm,  40.0 * mm)
        L1, L2 = sk.line(A, B), sk.line(B, C)
        L3, L4 = sk.line(C, D), sk.line(D, A)
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1), sk.horizontal(L3),
            sk.vertical(L2),   sk.vertical(L4),
            sk.length(L1) == 40.0 * mm,
            sk.length(L2) == 40.0 * mm,
        )
        return sk

    part.extrude(base, depth=5.0 * mm, name='Boss1')
    return part


def _plate_with_band(*, plus_minus=0.1 * mm) -> Part:
    part = _plate()
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        plus_minus=plus_minus)
    return part


@dataclass
class _View(View):
    """Minimum view — consume + a renderable dummy, no OCC.

    ``to_sheet`` / ``effective_scale`` / ``hidden_line_data`` exist so
    a succeeding ``release(strict=True)`` can letter the dimension
    instead of dying on the dummy. The gate itself does not read them.
    """
    part: object = None
    pos: tuple = (0.0, 0.0)
    scale: Optional[float] = None
    projection: str = 'front'

    def endpoint(self, geom_ref, at: str = 'center'):
        return (geom_ref, at)

    def to_sheet(self, xy):
        return xy

    def hidden_line_data(self):
        from kenforma.drawing.view._hidden_line import HiddenLineData
        return HiddenLineData()


def _drawing(part) -> Drawing:
    drawing = Drawing(sheet=Sheet.B())
    drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
    return drawing


def _linear(drawing, part, from_id='Boss1.top', to_id='Boss1.bottom'):
    view = _View(part=part)
    drawing.views.append(view)

    class _Face:
        def __init__(self, identifier):
            self.identifier = identifier

    class _Point:
        def __init__(self, identifier, x, y):
            self.view = view
            self.geom_ref = _Face(identifier)
            self.at = 'center'
            self._xy = (x, y)

        def resolve(self):
            return self._xy

    dim = LinearDimension(
        from_=_Point(from_id, 0.0, 0.0),
        to_=_Point(to_id, 0.0, 5.0),
        pos=(20.0, 2.5),
    )
    drawing.annotate(dim)
    return dim


def _out(name='sheet.svg') -> Path:
    return Path(tempfile.mkdtemp()) / name


# ── The comparison itself ────────────────────────────────────────────────────

class TestPlusMinusMatchesTolerance:

    def test_a_bilateral_restatement_matches(self):
        band = PlusMinus(plus=0.1, minus=0.1)
        assert plus_minus_matches_tolerance(band, BilateralTol(0.1))

    def test_a_limit_form_of_the_same_magnitudes_matches(self):
        """Render glyph is not the hold. +0.100 / -0.050 is one band
        whether the sheet used LimitTol or PlusMinus."""
        band = PlusMinus(plus=0.1, minus=0.05)
        assert plus_minus_matches_tolerance(
            band, LimitTol(plus=0.1, minus=0.05))

    def test_a_different_magnitude_does_not(self):
        band = PlusMinus(plus=0.1, minus=0.1)
        assert not plus_minus_matches_tolerance(band, BilateralTol(0.025))

    def test_none_never_matches(self):
        """Inherit is not a restatement — the gate stands down."""
        band = PlusMinus(plus=0.1, minus=0.1)
        assert not plus_minus_matches_tolerance(band, None)
        assert not plus_minus_matches_tolerance(None, BilateralTol(0.1))


# ── What the drawing can see ─────────────────────────────────────────────────

class TestTheDrawingSeesTheDisagreement:

    def test_a_drawing_with_no_parts_reports_nothing(self):
        assert Drawing(sheet=Sheet.B()).conflicting_declared_bands() == ()

    def test_a_part_that_declares_nothing_reports_nothing(self):
        part = _plate()
        drawing = _drawing(part)
        dim = _linear(drawing, part)
        dim.tolerance = BilateralTol(0.025)

        assert drawing.conflicting_declared_bands() == ()
        assert conflicting_declared_band(dim, drawing) is None

    def test_an_inherited_view_is_not_a_conflict(self):
        part = _plate_with_band()
        drawing = _drawing(part)
        dim = _linear(drawing, part)

        assert dim.tolerance is None
        assert drawing.conflicting_declared_bands() == ()

    def test_a_matching_restatement_is_not_a_conflict(self):
        part = _plate_with_band()
        drawing = _drawing(part)
        dim = _linear(drawing, part)
        dim.tolerance = BilateralTol(0.1)

        assert drawing.conflicting_declared_bands() == ()

    def test_a_disagreeing_explicit_band_is_a_conflict(self):
        part = _plate_with_band()
        drawing = _drawing(part)
        dim = _linear(drawing, part)
        dim.tolerance = BilateralTol(0.025)

        (annotation, declared), = drawing.conflicting_declared_bands()
        assert annotation is dim
        assert declared is part.dimensions[0]
        assert conflicting_declared_band(dim, drawing) is declared

    def test_a_declaration_without_a_band_cannot_disagree(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        drawing = _drawing(part)
        dim = _linear(drawing, part)
        dim.tolerance = BilateralTol(0.025)

        assert drawing.conflicting_declared_bands() == ()


# ── A draft renders ──────────────────────────────────────────────────────────

class TestExportRenders:

    def test_it_writes_the_sheet(self):
        part = _plate_with_band()
        drawing = _drawing(part)
        dim = _linear(drawing, part)
        dim.tolerance = BilateralTol(0.025)
        out = _out()

        assert drawing.export(out, backend='svg') == out
        assert out.exists()

    def test_it_names_both_bands(self, caplog):
        part = _plate_with_band()
        drawing = _drawing(part)
        dim = _linear(drawing, part)
        dim.tolerance = BilateralTol(0.025)

        with caplog.at_level('WARNING'):
            drawing.export(_out(), backend='svg')

        logged = '\n'.join(r.getMessage() for r in caplog.records)
        assert '±0.025' in logged
        assert '±0.100' in logged
        assert 'Boss1.top' in logged
        assert 'release()' in logged


# ── A release refuses ────────────────────────────────────────────────────────

class TestReleaseRefuses:

    def test_it_refuses(self):
        part = _plate_with_band()
        drawing = _drawing(part)
        dim = _linear(drawing, part)
        dim.tolerance = BilateralTol(0.025)

        with pytest.raises(ReleaseRefused):
            drawing.release(_out('sheet.tex'), backend='latex')

    def test_the_refusal_names_both_bands_and_the_faces(self):
        part = _plate_with_band()
        drawing = _drawing(part)
        dim = _linear(drawing, part)
        dim.tolerance = BilateralTol(0.025)

        with pytest.raises(ReleaseRefused) as exc:
            drawing.release(_out('sheet.tex'), backend='latex')

        message = str(exc.value)
        assert '±0.025' in message
        assert '±0.100' in message
        assert 'Boss1.top' in message
        assert 'Boss1.bottom' in message

    def test_the_refusal_names_the_way_out(self):
        part = _plate_with_band()
        drawing = _drawing(part)
        dim = _linear(drawing, part)
        dim.tolerance = BilateralTol(0.025)

        with pytest.raises(ReleaseRefused, match='(?i)inherit'):
            drawing.release(_out('sheet.tex'), backend='latex')

    def test_a_refused_release_writes_nothing(self):
        part = _plate_with_band()
        drawing = _drawing(part)
        dim = _linear(drawing, part)
        dim.tolerance = BilateralTol(0.025)
        out = _out('sheet.tex')

        with pytest.raises(ReleaseRefused):
            drawing.release(out, backend='latex')

        assert not out.exists()

    def test_dropping_the_explicit_band_lets_the_release_through(self):
        part = _plate_with_band()
        drawing = _drawing(part)
        dim = _linear(drawing, part)
        dim.tolerance = BilateralTol(0.025)
        assert drawing.conflicting_declared_bands()
        dim.tolerance = None
        out = _out('sheet.tex')

        assert drawing.release(out, backend='latex') == out

    def test_restating_the_same_band_releases(self):
        part = _plate_with_band()
        drawing = _drawing(part)
        dim = _linear(drawing, part)
        dim.tolerance = BilateralTol(0.1)
        out = _out('sheet.tex')

        assert drawing.release(out, backend='latex') == out

    def test_a_part_that_declares_nothing_releases(self):
        part = _plate()
        drawing = _drawing(part)
        dim = _linear(drawing, part)
        dim.tolerance = BilateralTol(0.025)
        out = _out('sheet.tex')

        assert drawing.release(out, backend='latex') == out

    def test_inherit_still_releases(self):
        part = _plate_with_band()
        drawing = _drawing(part)
        _linear(drawing, part)
        out = _out('sheet.tex')

        assert drawing.release(out, backend='latex') == out
