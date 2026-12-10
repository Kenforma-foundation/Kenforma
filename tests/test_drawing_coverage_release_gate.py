"""
tests/test_drawing_coverage_release_gate.py
==========================================
The export/release asymmetry for an **unshown MBD declaration** —
the coverage-set half that #753's band gate explicitly is not.

Why this file exists
--------------------
``shown_tolerances`` / ``unshown_tolerances`` (and the dimension
twins) already partition the part table against one sheet. That
is an inspector listing. A *released* drawing that started
drawing the table and left a declaration off it is a half-drawn
dataset: the STEP ``pmi=True`` file carries every requirement,
the sheet would omit one.

Y14.5 §1.4(f) splits a feature of size across a multi-sheet
drawing, so a leftover on *this* sheet is not a defect when a
sibling draws it. ``coverage=`` names those siblings.
``coverage=()`` claims this sheet is the complete set.
``bracket.kendraw`` documents the same part as ``bracket_gdt``
without restating every FCF — a sheet that never consumed the
table stands down. Omission there is a coverage policy.

What the gate is not
--------------------
It is not the band-disagreement refuse. Two numbers for one
feature of size is still ``conflicting_declared_bands``. It is
not more 3D furniture. Narrow-span 3D form is a viewer
consume, not this gate. DualBrep / CADFS / Decision 9 /
binary DWG+ODA unchanged.

Kernel-level rather than sheet-level
------------------------------------
These build a ``Drawing`` with a ``PartRef``, a dummy view, and
a frame or linear dimension. The gate reads the consume — not
the geometry, not the projection — so rendering a real sheet
would test the renderer, not the gate.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing.annotation.dimension import LinearDimension
from kenforma.drawing.annotation.gdt import (
    Characteristic,
    FeatureControlFrame,
    ToleranceZone,
)
from kenforma.drawing.document import Drawing, PartRef, ReleaseRefused, View
from kenforma.drawing.sheet import Sheet
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


FLAT = (Characteristic.FLATNESS, ToleranceZone(0.05))
FLAT_BOTTOM = (Characteristic.FLATNESS, ToleranceZone(0.1))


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


def _plate_with_two_flats() -> Part:
    part = _plate()
    part.named_face('Boss1.top').tolerance(*FLAT)
    part.named_face('Boss1.bottom').tolerance(*FLAT_BOTTOM)
    return part


def _plate_with_two_sizes() -> Part:
    part = _plate()
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
    part.named_face('Boss1.top').dimension(DimensionKind.DIAMETRAL, 10.0)
    return part


@dataclass
class _View(View):
    """Minimum view — consume + a renderable dummy, no OCC."""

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


def _frame_of(part, face_id):
    return FeatureControlFrame.of(part.named_face(face_id), pos=(100.0, 100.0))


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


# ── The consume ──────────────────────────────────────────────────────────────

class TestUncoveredTolerances:

    def test_no_siblings_is_unshown(self):
        part = _plate_with_two_flats()
        drawing = _drawing(part)
        drawing.annotate(_frame_of(part, 'Boss1.top'))

        assert [t.face_id for t in drawing.unshown_tolerances()] == [
            'Boss1.bottom',
        ]
        assert drawing.uncovered_tolerances() == drawing.unshown_tolerances()

    def test_a_sibling_that_draws_the_leftover_covers_it(self):
        part = _plate_with_two_flats()
        sheet_1 = _drawing(part)
        sheet_1.annotate(_frame_of(part, 'Boss1.top'))
        sheet_2 = _drawing(part)
        sheet_2.annotate(_frame_of(part, 'Boss1.bottom'))

        assert sheet_1.uncovered_tolerances(sheet_2) == ()
        assert sheet_2.uncovered_tolerances(sheet_1) == ()
        assert sheet_1.unshown_tolerances()  # still unshown on *this* sheet

    def test_semantic_match_survives_a_second_part_instance(self):
        """Two .kendraw files load two Parts. Coverage cannot use id()."""
        sheet_1 = _drawing(_plate_with_two_flats())
        sheet_1.annotate(_frame_of(sheet_1.part_refs[0].part, 'Boss1.top'))
        sheet_2 = _drawing(_plate_with_two_flats())
        sheet_2.annotate(_frame_of(sheet_2.part_refs[0].part, 'Boss1.bottom'))

        assert sheet_1.uncovered_tolerances(sheet_2) == ()
        assert [t.face_id for t in sheet_1.unshown_tolerances()] == [
            'Boss1.bottom',
        ]

    def test_a_sibling_that_draws_nothing_covers_nothing(self):
        part = _plate_with_two_flats()
        sheet_1 = _drawing(part)
        sheet_1.annotate(_frame_of(part, 'Boss1.top'))
        sheet_2 = _drawing(part)

        assert [t.face_id for t in sheet_1.uncovered_tolerances(sheet_2)] == [
            'Boss1.bottom',
        ]

    def test_a_part_that_declares_nothing_is_empty(self):
        assert _drawing(_plate()).uncovered_tolerances() == ()
        assert Drawing(sheet=Sheet.B()).uncovered_declarations() == ()


class TestUncoveredDimensions:

    def test_no_siblings_is_unshown(self):
        part = _plate_with_two_sizes()
        drawing = _drawing(part)
        _linear(drawing, part)

        assert [d.kind for d in drawing.uncovered_dimensions()] == [
            DimensionKind.DIAMETRAL,
        ]
        assert drawing.uncovered_dimensions() == drawing.unshown_dimensions()

    def test_inspector_order_is_tolerances_then_dimensions(self):
        part = _plate_with_two_flats()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        drawing = _drawing(part)
        drawing.annotate(_frame_of(part, 'Boss1.top'))

        leftover = drawing.uncovered_declarations()
        assert [getattr(r, 'face_id', None) or r.kind
                for r in leftover] == ['Boss1.bottom', DimensionKind.LINEAR]


# ── A draft renders ──────────────────────────────────────────────────────────

class TestExportRenders:

    def test_it_writes_the_sheet(self):
        part = _plate_with_two_flats()
        drawing = _drawing(part)
        drawing.annotate(_frame_of(part, 'Boss1.top'))
        out = _out()

        assert drawing.export(out, backend='svg') == out
        assert out.exists()

    def test_it_names_the_leftover(self, caplog):
        part = _plate_with_two_flats()
        drawing = _drawing(part)
        drawing.annotate(_frame_of(part, 'Boss1.top'))

        with caplog.at_level('WARNING'):
            drawing.export(_out(), backend='svg')

        logged = '\n'.join(r.getMessage() for r in caplog.records)
        assert 'Boss1.bottom' in logged
        assert 'release()' in logged
        assert 'coverage=' in logged

    def test_a_sheet_that_never_consumed_the_table_is_quiet(self, caplog):
        """bracket.kendraw: the part has MBD, the sheet draws none of it."""
        drawing = _drawing(_plate_with_two_flats())

        with caplog.at_level('WARNING'):
            drawing.export(_out(), backend='svg')

        logged = '\n'.join(r.getMessage() for r in caplog.records)
        assert 'coverage=' not in logged


# ── A release refuses ────────────────────────────────────────────────────────

class TestReleaseRefuses:

    def test_a_started_sheet_with_a_leftover_refuses(self):
        part = _plate_with_two_flats()
        drawing = _drawing(part)
        drawing.annotate(_frame_of(part, 'Boss1.top'))

        with pytest.raises(ReleaseRefused):
            drawing.release(_out('sheet.tex'), backend='latex')

    def test_the_refusal_names_the_leftover_and_the_way_out(self):
        part = _plate_with_two_flats()
        drawing = _drawing(part)
        drawing.annotate(_frame_of(part, 'Boss1.top'))

        with pytest.raises(ReleaseRefused) as exc:
            drawing.release(_out('sheet.tex'), backend='latex')

        message = str(exc.value)
        assert 'Boss1.bottom' in message
        assert 'FLATNESS' in message
        assert 'coverage=' in message
        assert '§1.4(f)' in message or '1.4(f)' in message

    def test_a_refused_release_writes_nothing(self):
        part = _plate_with_two_flats()
        drawing = _drawing(part)
        drawing.annotate(_frame_of(part, 'Boss1.top'))
        out = _out('sheet.tex')

        with pytest.raises(ReleaseRefused):
            drawing.release(out, backend='latex')

        assert not out.exists()

    def test_a_sibling_that_covers_the_leftover_releases(self):
        part = _plate_with_two_flats()
        sheet_1 = _drawing(part)
        sheet_1.annotate(_frame_of(part, 'Boss1.top'))
        sheet_2 = _drawing(part)
        sheet_2.annotate(_frame_of(part, 'Boss1.bottom'))
        out = _out('sheet.tex')

        assert sheet_1.release(out, backend='latex', coverage=sheet_2) == out

    def test_coverage_accepts_a_sequence(self):
        part = _plate_with_two_flats()
        sheet_1 = _drawing(part)
        sheet_1.annotate(_frame_of(part, 'Boss1.top'))
        sheet_2 = _drawing(part)
        sheet_2.annotate(_frame_of(part, 'Boss1.bottom'))
        out = _out('sheet.tex')

        assert sheet_1.release(out, backend='latex', coverage=(sheet_2,)) == out

    def test_coverage_empty_claims_this_sheet_is_complete(self):
        """Even a sheet that drew nothing refuses when the author said so."""
        drawing = _drawing(_plate_with_two_flats())

        with pytest.raises(ReleaseRefused, match='Boss1.top'):
            drawing.release(_out('sheet.tex'), backend='latex', coverage=())

    def test_a_sheet_that_never_consumed_the_table_releases(self):
        """bracket.kendraw must not refuse bracket's FCFs on bracket_gdt."""
        drawing = _drawing(_plate_with_two_flats())
        out = _out('sheet.tex')

        assert drawing.release(out, backend='latex') == out

    def test_showing_every_declaration_releases(self):
        part = _plate_with_two_flats()
        drawing = _drawing(part)
        drawing.annotate(_frame_of(part, 'Boss1.top'))
        drawing.annotate(_frame_of(part, 'Boss1.bottom'))
        out = _out('sheet.tex')

        assert drawing.release(out, backend='latex') == out

    def test_a_part_that_declares_nothing_releases(self):
        drawing = _drawing(_plate())
        out = _out('sheet.tex')

        assert drawing.release(out, backend='latex') == out

    def test_coverage_empty_on_a_part_that_declares_nothing_releases(self):
        drawing = _drawing(_plate())
        out = _out('sheet.tex')

        assert drawing.release(out, backend='latex', coverage=()) == out

    def test_a_started_dimension_sheet_with_a_leftover_refuses(self):
        part = _plate_with_two_sizes()
        drawing = _drawing(part)
        _linear(drawing, part)

        with pytest.raises(ReleaseRefused, match='DIAMETRAL'):
            drawing.release(_out('sheet.tex'), backend='latex')
