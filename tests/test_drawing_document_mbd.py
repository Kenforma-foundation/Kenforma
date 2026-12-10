"""
tests/test_drawing_document_mbd.py
==================================
D7 Document consume — the sheet reads ``Part.tolerances``.

STEP 4e already writes that table under ``export_step(..., pmi=True)``.
This is the drawing half of the same fact: a ``Drawing`` lists the
declarations, and a feature control frame that is not a *view* of one
is skipped rather than invented. The follow-on consume partitions
that table against the frames on the sheet (``shown_tolerances`` /
``unshown_tolerances`` / ``sheet_only_frames``) so the PMI inspector
can list coverage without growing a second table.

What this file is for, and what it is not
-----------------------------------------
It pins the consume, not the values. Anyone can change 0.05 to 0.08 on
the part and the sheet that draws ``FeatureControlFrame.of`` that face
still agrees; that is a design change. What must not happen is the
sheet drawing a different requirement than the part declares — D7 Q2,
the same argument that moved the frames off ``bracket_gdt.kendraw``.

The consume is the part table, not a second invented list. STEP
writes ``Part.dimensions`` on ``pmi=True`` beside GeomTolerance
(``test_step_dimensions``); this file stays the sheet half.
``presentation_placements`` is the first presentation-PMI consume
— annotation plane + text point. ``presentation_callouts`` is the
first 3D viewer consume of those placements.

Title-block 5.0 mm stays parked. This file does not touch
``layout/title_block.py``.

Pure Python: the plate is ``test_geometry_tolerance``'s, and the
render-time check is the same ``AnchorUnresolved`` skip
``_check_datums_declared`` already uses — no OCC, no view.
"""

from __future__ import annotations

import math
import tempfile
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing import View
from kenforma.drawing.annotation.angular import AngularDimension
from kenforma.drawing.annotation.ordinate import (
    BaselineDimension,
    OrdinateDimension,
)
from kenforma.drawing.annotation.dimension import (
    ChainDimension,
    DiameterDimension,
    LinearDimension,
    OriginDimension,
)
from kenforma.drawing.annotation.gdt import (
    Characteristic,
    CompositeFrame,
    DatumReference,
    FeatureControlFrame,
    ToleranceZone,
    _check_tolerance_declared,
    frame_is_view_of,
)
from kenforma.drawing.annotation.hole_callout import HoleCallout
from kenforma.drawing.annotation.radial import (
    DiametralDimension,
    RadialDimension,
    ThroughLineDimension,
)
from kenforma.drawing.backend._backend_base import AnchorUnresolved
from kenforma.drawing.document import Drawing, PartRef
from kenforma.drawing.sheet import Sheet
from kenforma.geometry.dimension import DimensionKind
from kenforma.geometry.presentation import (
    TEXT_OFFSET_MM,
    PresentationPlacement,
    placement_for_datum,
    placement_for_dimension,
    placement_for_tolerance,
)
from kenforma.geometry.presentation_view import (
    KIND_DATUM,
    KIND_DIMENSION,
    KIND_TOLERANCE,
    ROLE_EXTENSION,
    ROLE_FCF,
    PresentationCallout,
    extensions_from_callout,
    fcf_from_callout,
    offset_span_mm,
    world_extensions,
    world_fcf,
    world_offset_span,
    world_strokes,
)
from kenforma.geometry.tolerance import Tolerance
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


FLAT = (Characteristic.FLATNESS, ToleranceZone(0.05))


# ── Fixtures ─────────────────────────────────────────────────────────────────

def _plate(name='plate') -> Part:
    """``test_geometry_tolerance``'s plate, so a failure here reads
    against the same part the declaration tests use."""
    part = Part(name=name, units=UnitSystem('mm', 'degree'),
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


def _plate_with_flatness() -> Part:
    part = _plate()
    part.named_face('Boss1.top').tolerance(*FLAT)
    return part


def _drawing(part=None) -> Drawing:
    drawing = Drawing(sheet=Sheet.B())
    if part is not None:
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
    return drawing


def _out(name='sheet.svg') -> Path:
    return Path(tempfile.mkdtemp()) / name


@dataclass
class _View(View):
    """Minimum view — exists so a part can sit on a sheet without a
    ``PartRef``, the way ``_declared_datum_letters`` already answers."""
    part: object = None
    pos: tuple = (0.0, 0.0)
    scale: Optional[float] = None

    def endpoint(self, geom_ref, at: str = 'center'):
        return (geom_ref, at)


# ── The consume: Drawing reads Part.tolerances ───────────────────────────────

class TestTheDrawingReadsThePartTable:

    def test_a_drawing_with_no_parts_reads_nothing(self):
        # The overwhelmingly common case, and the one the consume must
        # cost nothing on — a sheet nobody has done MBD for.
        assert Drawing(sheet=Sheet.B()).declared_tolerances() == ()

    def test_a_ref_whose_part_never_loaded_is_skipped(self):
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma')))

        assert drawing.declared_tolerances() == ()

    def test_a_part_that_declares_nothing_reads_nothing(self):
        assert _drawing(_plate()).declared_tolerances() == ()

    def test_it_is_the_same_objects_the_part_declares(self):
        """STEP 4e writes ``part.tolerances``. The sheet reads that
        table, not a copy and not a restatement."""
        part = _plate_with_flatness()
        drawing = _drawing(part)

        assert drawing.declared_tolerances() == part.tolerances
        assert drawing.declared_tolerances()[0] is part.tolerances[0]

    def test_the_objects_are_geometry_tolerances_not_size_dimensions(self):
        """D7 Q3: do not invent a dimensions-only dataset.

        The consume returns the D7.1 ``Tolerance`` — face, characteristic,
        zone, datums — which is what ``_attach_pmi`` hangs on the CAF
        document. A plus/minus size dimension is a different type and
        is not on this path.
        """
        drawing = _drawing(_plate_with_flatness())

        (declared,) = drawing.declared_tolerances()
        assert type(declared) is Tolerance
        assert declared.face_id == 'Boss1.top'
        assert declared.characteristic is Characteristic.FLATNESS
        assert declared.zone.value == pytest.approx(0.05)
        assert not hasattr(declared, 'nominal')

    def test_two_calls_list_the_same_thing_in_the_same_order(self):
        part = _plate_with_flatness()
        part.named_face('Boss1.bottom').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.1))
        drawing = _drawing(part)

        assert drawing.declared_tolerances() == drawing.declared_tolerances()
        assert [t.face_id for t in drawing.declared_tolerances()] == [
            'Boss1.top', 'Boss1.bottom',
        ]

    def test_a_part_on_a_view_is_read_without_a_part_ref(self):
        """``_declared_datum_letters`` answers from the view's part.
        The tolerance consume has to, or a sheet that never called
        ``load_part`` would silently stand down."""
        part = _plate_with_flatness()
        drawing = Drawing(sheet=Sheet.B())
        drawing.views.append(_View(part=part))

        assert drawing.declared_tolerances() == part.tolerances

    def test_the_same_part_on_a_ref_and_a_view_is_listed_once(self):
        part = _plate_with_flatness()
        drawing = _drawing(part)
        drawing.views.append(_View(part=part))

        assert drawing.declared_tolerances() == part.tolerances
        assert len(drawing.declared_tolerances()) == 1


class TestTheSheetAndTheExporterShareTheTable:

    def test_step_4e_iterates_part_tolerances(self):
        """The writer path and the Document path are one table.

        Geometric tolerances still come from ``part.tolerances``.
        Dimensions are a second table on the same ``pmi=True``
        document, not a second exporter and not a restated frame.
        """
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'for tolerance in getattr(part, \'tolerances\', ())' in source
        assert "for dimension in getattr(part, 'dimensions', ())" in source


# ── FeatureControlFrame.of is still the authoring consume ────────────────────

class TestOfReadsTheSameTable:

    def test_of_draws_what_the_drawing_lists(self):
        part = _plate_with_flatness()
        drawing = _drawing(part)
        declared = drawing.declared_tolerances()[0]

        frame = FeatureControlFrame.of(part.named_face(declared.face_id))

        assert frame.characteristic is declared.characteristic
        assert frame.zone.value == pytest.approx(declared.zone.value)
        assert frame.datums == declared.datums

    def test_of_letters_authored_tangent_plane_in_the_fcf_cell(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            tangent_plane=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.zone.tangent_plane is True
        assert frame.as_text() == '|⏥|0.050 Ⓣ|'
        assert frame.as_text(ascii_only=True) == '|FLT|0.050(T)|'

    def test_a_frame_that_drops_tangent_plane_is_not_a_view(self):
        """Wave 186: a sheet frame that drops Ⓣ is not a view."""
        from kenforma.geometry.dimension import declared_fcf_tangent_plane_for

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            tangent_plane=True)
        drawing = _drawing(part)
        glyph_only = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        )
        drawing.annotate(glyph_only)
        assert drawing.sheet_only_frames() == (glyph_only,)
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == part.tolerances
        assert declared_fcf_tangent_plane_for(glyph_only, drawing) is False

    def test_of_consumes_declared_fcf_tangent_plane(self):
        from kenforma.geometry.dimension import declared_fcf_tangent_plane_for

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            tangent_plane=True)
        drawing = _drawing(part)
        frame = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(frame)
        assert declared_fcf_tangent_plane_for(frame, drawing) is True
        assert drawing.shown_tolerances() == part.tolerances
        assert drawing.sheet_only_frames() == ()

    def test_of_letters_t_on_a_profile_surface(self):
        """Y14.5 Ⓣ is the FCF tangent-plane furniture."""
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.PROFILE_SURFACE, ToleranceZone(0.05),
            datums=('A',), tangent_plane=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.characteristic is Characteristic.PROFILE_SURFACE
        assert frame.zone.tangent_plane is True
        assert frame.as_text() == '|⌓|0.050 Ⓣ|A|'
        assert frame.as_text(ascii_only=True) == '|PROFS|0.050(T)|A|'

    def test_a_plain_tolerance_does_not_invent_fcf_tangent_plane(self):
        from kenforma.geometry.dimension import declared_fcf_tangent_plane_for

        part = _plate_with_flatness()
        drawing = _drawing(part)
        frame = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(frame)
        assert frame.zone.tangent_plane is False
        assert declared_fcf_tangent_plane_for(frame, drawing) is False
        assert 'Ⓣ' not in frame.as_text()
        assert '(T)' not in frame.as_text(ascii_only=True)

    def test_svg_renders_tangent_plane_furniture_in_the_fcf_cell(self):
        """Wave 186: the shop sheet letters Ⓣ in the zone cell."""
        from kenforma.drawing.annotation._symbols import TANGENT_PLANE_SYMBOL

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            tangent_plane=True)
        drawing = _drawing(part)
        drawing.annotate(FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(240.0, 200.0)))
        svg = drawing.export(_out()).read_text(encoding='utf-8')
        assert '<desc>|FLT|0.050(T)|</desc>' in svg
        assert TANGENT_PLANE_SYMBOL['svg'] in svg
        assert 'class="feature-control-frame"' in svg

    def test_of_letters_authored_unequally_disposed_in_the_fcf_cell(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            unequally_disposed=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.zone.unequally_disposed is True
        assert frame.as_text() == '|⏥|0.050 Ⓤ|'
        assert frame.as_text(ascii_only=True) == '|FLT|0.050(U)|'

    def test_a_frame_that_drops_unequally_disposed_is_not_a_view(self):
        """Wave 183: a sheet frame that drops Ⓤ is not a view."""
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            unequally_disposed=True)
        drawing = _drawing(part)
        glyph_only = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        )
        drawing.annotate(glyph_only)
        assert drawing.sheet_only_frames() == (glyph_only,)
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == part.tolerances

    def test_of_letters_u_on_a_profile_surface(self):
        """Y14.5 Ⓤ is the unequally-disposed profile cell."""
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.PROFILE_SURFACE, ToleranceZone(0.05),
            datums=('A',), unequally_disposed=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.characteristic is Characteristic.PROFILE_SURFACE
        assert frame.zone.unequally_disposed is True
        assert frame.as_text() == '|⌓|0.050 Ⓤ|A|'
        assert frame.as_text(ascii_only=True) == '|PROFS|0.050(U)|A|'

    def test_of_letters_u_before_later_fcf_notes(self):
        """MMC / Ⓣ stay before Ⓤ; ▶ / Ⓓ stay after."""
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            tangent_plane=True, unequally_disposed=True,
            translation=True, derived=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.as_text() == '|⏥|0.050 Ⓣ Ⓤ ▶ Ⓓ|'
        assert frame.as_text(ascii_only=True) == '|FLT|0.050(T)(U)(>)(D)|'

    def test_of_letters_the_offset_after_u_in_the_fcf_cell(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            unequally_disposed_offset=0.1)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.zone.unequally_disposed is True
        assert frame.zone.unequally_disposed_offset == pytest.approx(0.1)
        assert frame.as_text() == '|⏥|0.050 Ⓤ 0.100|'
        assert frame.as_text(ascii_only=True) == '|FLT|0.050(U)0.100|'

    def test_a_frame_that_drops_the_offset_is_not_a_view(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            unequally_disposed_offset=0.1)
        drawing = _drawing(part)
        glyph_only = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05, unequally_disposed=True),
            pos=(100.0, 100.0),
        )
        drawing.annotate(glyph_only)
        assert drawing.sheet_only_frames() == (glyph_only,)
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == part.tolerances

    def test_a_frame_that_changes_the_offset_is_not_a_view(self):
        """Wave 184: a sheet frame that changes the amount is not a view."""
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            unequally_disposed_offset=0.1)
        drawing = _drawing(part)
        other_amount = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05, unequally_disposed_offset=0.2),
            pos=(100.0, 100.0),
        )
        drawing.annotate(other_amount)
        assert drawing.sheet_only_frames() == (other_amount,)
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == part.tolerances

    def test_of_letters_the_offset_on_a_profile_surface(self):
        """Y14.5 amount after Ⓤ is the unequally-disposed profile cell."""
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.PROFILE_SURFACE, ToleranceZone(0.05),
            datums=('A',), unequally_disposed_offset=0.1)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.characteristic is Characteristic.PROFILE_SURFACE
        assert frame.zone.unequally_disposed is True
        assert frame.zone.unequally_disposed_offset == pytest.approx(0.1)
        assert frame.as_text() == '|⌓|0.050 Ⓤ 0.100|A|'
        assert frame.as_text(ascii_only=True) == '|PROFS|0.050(U)0.100|A|'

    def test_of_letters_the_offset_before_later_fcf_notes(self):
        """MMC / Ⓣ stay before Ⓤ; the amount sits with Ⓤ; ▶ / Ⓓ stay after."""
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            tangent_plane=True, unequally_disposed_offset=0.1,
            translation=True, derived=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.as_text() == '|⏥|0.050 Ⓣ Ⓤ 0.100 ▶ Ⓓ|'
        assert frame.as_text(ascii_only=True) == '|FLT|0.050(T)(U)0.100(>)(D)|'

    def test_of_letters_authored_translation_in_the_fcf_cell(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            translation=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.zone.translation is True
        assert frame.as_text() == '|⏥|0.050 ▶|'
        assert frame.as_text(ascii_only=True) == '|FLT|0.050(>)|'

    def test_a_frame_that_drops_translation_is_not_a_view(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            translation=True)
        drawing = _drawing(part)
        glyph_only = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        )
        drawing.annotate(glyph_only)
        assert drawing.sheet_only_frames() == (glyph_only,)
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == part.tolerances

    def test_of_letters_authored_reference_in_the_fcf_cell(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            reference=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.zone.reference is True
        assert frame.as_text() == '|⏥|(0.050)|'
        assert frame.as_text(ascii_only=True) == '|FLT|(0.050)|'

    def test_a_frame_that_drops_reference_is_not_a_view(self):
        """Wave 190: a sheet frame that drops parentheses is not a view."""
        from kenforma.geometry.dimension import declared_fcf_reference_for

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            reference=True)
        drawing = _drawing(part)
        glyph_only = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        )
        drawing.annotate(glyph_only)
        assert drawing.sheet_only_frames() == (glyph_only,)
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == part.tolerances
        assert declared_fcf_reference_for(glyph_only, drawing) is False

    def test_of_consumes_declared_fcf_reference(self):
        from kenforma.geometry.dimension import declared_fcf_reference_for

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            reference=True)
        drawing = _drawing(part)
        frame = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(frame)
        assert declared_fcf_reference_for(frame, drawing) is True
        assert drawing.shown_tolerances() == part.tolerances
        assert drawing.sheet_only_frames() == ()

    def test_of_letters_reference_on_a_profile_surface(self):
        """Y14.5 §1.7.6 parentheses are the FCF reference furniture."""
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.PROFILE_SURFACE, ToleranceZone(0.05),
            datums=('A',), reference=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.characteristic is Characteristic.PROFILE_SURFACE
        assert frame.zone.reference is True
        assert frame.as_text() == '|⌓|(0.050)|A|'
        assert frame.as_text(ascii_only=True) == '|PROFS|(0.050)|A|'

    def test_a_plain_tolerance_does_not_invent_fcf_reference(self):
        from kenforma.geometry.dimension import declared_fcf_reference_for

        part = _plate_with_flatness()
        drawing = _drawing(part)
        frame = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(frame)
        assert frame.zone.reference is False
        assert declared_fcf_reference_for(frame, drawing) is False
        assert frame.as_text() == '|⏥|0.050|'
        assert frame.as_text(ascii_only=True) == '|FLT|0.050|'
        assert '(0.050)' not in frame.as_text()
        assert '(0.050)' not in frame.as_text(ascii_only=True)

    def test_svg_renders_reference_furniture_in_the_fcf_cell(self):
        """Wave 190: the shop sheet wraps the zone cell in parentheses."""
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            reference=True)
        drawing = _drawing(part)
        drawing.annotate(FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(240.0, 200.0)))
        svg = drawing.export(_out()).read_text(encoding='utf-8')
        assert '<desc>|FLT|(0.050)|</desc>' in svg
        assert '>(0.050)<' in svg
        assert 'class="feature-control-frame"' in svg

    def test_of_letters_authored_derived_in_the_fcf_cell(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            derived=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.zone.derived is True
        assert frame.as_text() == '|⏥|0.050 Ⓓ|'
        assert frame.as_text(ascii_only=True) == '|FLT|0.050(D)|'

    def test_a_frame_that_drops_derived_is_not_a_view(self):
        """Wave 187: a sheet frame that drops Ⓓ is not a view."""
        from kenforma.geometry.dimension import declared_fcf_derived_for

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            derived=True)
        drawing = _drawing(part)
        glyph_only = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        )
        drawing.annotate(glyph_only)
        assert drawing.sheet_only_frames() == (glyph_only,)
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == part.tolerances
        assert declared_fcf_derived_for(glyph_only, drawing) is False

    def test_of_consumes_declared_fcf_derived(self):
        from kenforma.geometry.dimension import declared_fcf_derived_for

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            derived=True)
        drawing = _drawing(part)
        frame = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(frame)
        assert declared_fcf_derived_for(frame, drawing) is True
        assert drawing.shown_tolerances() == part.tolerances
        assert drawing.sheet_only_frames() == ()

    def test_of_letters_d_on_a_profile_surface(self):
        """Y14.5 Ⓓ is the FCF derived furniture."""
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.PROFILE_SURFACE, ToleranceZone(0.05),
            datums=('A',), derived=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.characteristic is Characteristic.PROFILE_SURFACE
        assert frame.zone.derived is True
        assert frame.as_text() == '|⌓|0.050 Ⓓ|A|'
        assert frame.as_text(ascii_only=True) == '|PROFS|0.050(D)|A|'

    def test_a_plain_tolerance_does_not_invent_fcf_derived(self):
        from kenforma.geometry.dimension import declared_fcf_derived_for

        part = _plate_with_flatness()
        drawing = _drawing(part)
        frame = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(frame)
        assert frame.zone.derived is False
        assert declared_fcf_derived_for(frame, drawing) is False
        assert 'Ⓓ' not in frame.as_text()
        assert '(D)' not in frame.as_text(ascii_only=True)

    def test_svg_renders_derived_furniture_in_the_fcf_cell(self):
        """Wave 187: the shop sheet letters Ⓓ in the zone cell."""
        from kenforma.drawing.annotation._symbols import DERIVED_SYMBOL

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            derived=True)
        drawing = _drawing(part)
        drawing.annotate(FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(240.0, 200.0)))
        svg = drawing.export(_out()).read_text(encoding='utf-8')
        assert '<desc>|FLT|0.050(D)|</desc>' in svg
        assert DERIVED_SYMBOL['svg'] in svg
        assert 'class="feature-control-frame"' in svg

    def test_of_letters_authored_unit_basis_in_the_fcf_cell(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            unit_basis=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.zone.unit_basis is True
        assert frame.as_text() == '|⏥|0.050 UB|'
        assert frame.as_text(ascii_only=True) == '|FLT|0.050(UB)|'

    def test_a_frame_that_drops_unit_basis_is_not_a_view(self):
        """Wave 188: a sheet frame that drops UB is not a view."""
        from kenforma.geometry.dimension import declared_fcf_unit_basis_for

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            unit_basis=True)
        drawing = _drawing(part)
        glyph_only = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        )
        drawing.annotate(glyph_only)
        assert drawing.sheet_only_frames() == (glyph_only,)
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == part.tolerances
        assert declared_fcf_unit_basis_for(glyph_only, drawing) is False

    def test_of_consumes_declared_fcf_unit_basis(self):
        from kenforma.geometry.dimension import declared_fcf_unit_basis_for

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            unit_basis=True)
        drawing = _drawing(part)
        frame = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(frame)
        assert declared_fcf_unit_basis_for(frame, drawing) is True
        assert drawing.shown_tolerances() == part.tolerances
        assert drawing.sheet_only_frames() == ()

    def test_of_letters_ub_on_a_profile_surface(self):
        """Y14.5 UB is the FCF unit-basis furniture."""
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.PROFILE_SURFACE, ToleranceZone(0.05),
            datums=('A',), unit_basis=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.characteristic is Characteristic.PROFILE_SURFACE
        assert frame.zone.unit_basis is True
        assert frame.as_text() == '|⌓|0.050 UB|A|'
        assert frame.as_text(ascii_only=True) == '|PROFS|0.050(UB)|A|'

    def test_a_plain_tolerance_does_not_invent_fcf_unit_basis(self):
        from kenforma.geometry.dimension import declared_fcf_unit_basis_for

        part = _plate_with_flatness()
        drawing = _drawing(part)
        frame = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(frame)
        assert frame.zone.unit_basis is False
        assert declared_fcf_unit_basis_for(frame, drawing) is False
        assert 'UB' not in frame.as_text()
        assert '(UB)' not in frame.as_text(ascii_only=True)

    def test_svg_renders_unit_basis_furniture_in_the_fcf_cell(self):
        """Wave 188: the shop sheet letters UB in the zone cell."""
        from kenforma.drawing.annotation._symbols import UNIT_BASIS_SYMBOL

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            unit_basis=True)
        drawing = _drawing(part)
        drawing.annotate(FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(240.0, 200.0)))
        svg = drawing.export(_out()).read_text(encoding='utf-8')
        assert '<desc>|FLT|0.050(UB)|</desc>' in svg
        assert UNIT_BASIS_SYMBOL['svg'] in svg
        assert 'class="feature-control-frame"' in svg

    def test_of_letters_authored_average_in_the_fcf_cell(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            average=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.zone.average is True
        assert frame.as_text() == '|⏥|0.050 AVG|'
        assert frame.as_text(ascii_only=True) == '|FLT|0.050(AVG)|'

    def test_a_frame_that_drops_average_is_not_a_view(self):
        """Wave 189: a sheet frame that drops AVG is not a view."""
        from kenforma.geometry.dimension import declared_fcf_average_for

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            average=True)
        drawing = _drawing(part)
        glyph_only = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        )
        drawing.annotate(glyph_only)
        assert drawing.sheet_only_frames() == (glyph_only,)
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == part.tolerances
        assert declared_fcf_average_for(glyph_only, drawing) is False

    def test_of_consumes_declared_fcf_average(self):
        from kenforma.geometry.dimension import declared_fcf_average_for

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            average=True)
        drawing = _drawing(part)
        frame = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(frame)
        assert declared_fcf_average_for(frame, drawing) is True
        assert drawing.shown_tolerances() == part.tolerances
        assert drawing.sheet_only_frames() == ()

    def test_of_letters_avg_on_a_profile_surface(self):
        """Y14.5 AVG is the FCF average furniture."""
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.PROFILE_SURFACE, ToleranceZone(0.05),
            datums=('A',), average=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.characteristic is Characteristic.PROFILE_SURFACE
        assert frame.zone.average is True
        assert frame.as_text() == '|⌓|0.050 AVG|A|'
        assert frame.as_text(ascii_only=True) == '|PROFS|0.050(AVG)|A|'

    def test_a_plain_tolerance_does_not_invent_fcf_average(self):
        from kenforma.geometry.dimension import declared_fcf_average_for

        part = _plate_with_flatness()
        drawing = _drawing(part)
        frame = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(frame)
        assert frame.zone.average is False
        assert declared_fcf_average_for(frame, drawing) is False
        assert 'AVG' not in frame.as_text()
        assert '(AVG)' not in frame.as_text(ascii_only=True)

    def test_svg_renders_average_furniture_in_the_fcf_cell(self):
        """Wave 189: the shop sheet letters AVG in the zone cell."""
        from kenforma.drawing.annotation._symbols import AVERAGE_SYMBOL

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            average=True)
        drawing = _drawing(part)
        drawing.annotate(FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(240.0, 200.0)))
        svg = drawing.export(_out()).read_text(encoding='utf-8')
        assert '<desc>|FLT|0.050(AVG)|</desc>' in svg
        assert AVERAGE_SYMBOL['svg'] in svg
        assert 'class="feature-control-frame"' in svg

    def test_of_letters_authored_mmc_in_the_fcf_cell(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            mmc=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.zone.mmc is True
        assert frame.as_text() == '|⏥|0.050 Ⓜ|'
        assert frame.as_text(ascii_only=True) == '|FLT|0.050(M)|'

    def test_of_letters_authored_lmc_in_the_fcf_cell(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            lmc=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.zone.lmc is True
        assert frame.as_text() == '|⏥|0.050 Ⓛ|'
        assert frame.as_text(ascii_only=True) == '|FLT|0.050(L)|'

    def test_of_letters_authored_diametral_in_the_fcf_cell(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.STRAIGHTNESS, ToleranceZone(0.1),
            diametral=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.zone.diametral is True
        assert frame.as_text() == '|⏤|⌀0.100|'
        assert frame.as_text(ascii_only=True) == '|STR|D0.100|'

    def test_of_letters_authored_datum_mmc_in_the_fcf_cell(self):
        part = _plate()
        part.named_face('Boss1.bottom').tolerance(
            Characteristic.PERPENDICULARITY, ToleranceZone(0.05),
            datums=('A',), datum_mmc='A')
        frame = FeatureControlFrame.of(part.named_face('Boss1.bottom'))
        assert frame.datums[0].mmc is True
        assert frame.as_text() == '|⊥|0.050|AⓂ|'
        assert frame.as_text(ascii_only=True) == '|PERP|0.050|A(M)|'

    def test_of_letters_authored_datum_lmc_in_the_fcf_cell(self):
        part = _plate()
        part.named_face('Boss1.bottom').tolerance(
            Characteristic.PERPENDICULARITY, ToleranceZone(0.05),
            datums=('A',), datum_lmc='A')
        frame = FeatureControlFrame.of(part.named_face('Boss1.bottom'))
        assert frame.datums[0].lmc is True
        assert frame.as_text() == '|⊥|0.050|AⓁ|'
        assert frame.as_text(ascii_only=True) == '|PERP|0.050|A(L)|'

    def test_a_frame_that_drops_datum_mmc_is_not_a_view(self):
        part = _plate()
        part.named_face('Boss1.bottom').tolerance(
            Characteristic.PERPENDICULARITY, ToleranceZone(0.05),
            datums=('A',), datum_mmc='A')
        drawing = _drawing(part)
        glyph_only = FeatureControlFrame(
            characteristic=Characteristic.PERPENDICULARITY,
            zone=ToleranceZone(0.05),
            datums=(DatumReference('A'),),
            pos=(100.0, 100.0),
        )
        drawing.annotate(glyph_only)
        assert drawing.sheet_only_frames() == (glyph_only,)
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == part.tolerances

    def test_a_frame_that_drops_diametral_is_not_a_view(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.STRAIGHTNESS, ToleranceZone(0.1),
            diametral=True)
        drawing = _drawing(part)
        glyph_only = FeatureControlFrame(
            characteristic=Characteristic.STRAIGHTNESS,
            zone=ToleranceZone(0.1),
            pos=(100.0, 100.0),
        )
        drawing.annotate(glyph_only)
        assert drawing.sheet_only_frames() == (glyph_only,)
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == part.tolerances

    def test_a_frame_that_drops_mmc_is_not_a_view(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            mmc=True)
        drawing = _drawing(part)
        glyph_only = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        )
        drawing.annotate(glyph_only)
        assert drawing.sheet_only_frames() == (glyph_only,)
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == part.tolerances

    def test_of_letters_authored_basic_in_the_fcf_cell(self):
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            basic=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.zone.basic is True
        assert frame.as_text() == '|⏥|[0.050]|'
        assert frame.as_text(ascii_only=True) == '|FLT|[0.050]|'

    def test_a_frame_that_drops_basic_is_not_a_view(self):
        """Wave 191: a sheet frame that drops the TED box is not a view."""
        from kenforma.geometry.dimension import declared_fcf_basic_for

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            basic=True)
        drawing = _drawing(part)
        glyph_only = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        )
        drawing.annotate(glyph_only)
        assert drawing.sheet_only_frames() == (glyph_only,)
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == part.tolerances
        assert declared_fcf_basic_for(glyph_only, drawing) is False

    def test_of_consumes_declared_fcf_basic(self):
        from kenforma.geometry.dimension import declared_fcf_basic_for

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            basic=True)
        drawing = _drawing(part)
        frame = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(frame)
        assert declared_fcf_basic_for(frame, drawing) is True
        assert drawing.shown_tolerances() == part.tolerances
        assert drawing.sheet_only_frames() == ()

    def test_of_letters_basic_on_a_profile_surface(self):
        """Y14.5 §1.3.23 ``[`` ``]`` are the FCF basic furniture."""
        part = _plate()
        part.named_face('Boss1.bottom').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.PROFILE_SURFACE, ToleranceZone(0.05),
            datums=('A',), basic=True)
        frame = FeatureControlFrame.of(part.named_face('Boss1.top'))
        assert frame.characteristic is Characteristic.PROFILE_SURFACE
        assert frame.zone.basic is True
        assert frame.as_text() == '|⌓|[0.050]|A|'
        assert frame.as_text(ascii_only=True) == '|PROFS|[0.050]|A|'

    def test_a_plain_tolerance_does_not_invent_fcf_basic(self):
        from kenforma.geometry.dimension import declared_fcf_basic_for

        part = _plate_with_flatness()
        drawing = _drawing(part)
        frame = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(frame)
        assert frame.zone.basic is False
        assert declared_fcf_basic_for(frame, drawing) is False
        assert frame.as_text() == '|⏥|0.050|'
        assert frame.as_text(ascii_only=True) == '|FLT|0.050|'
        assert '[0.050]' not in frame.as_text()
        assert '[0.050]' not in frame.as_text(ascii_only=True)

    def test_svg_renders_basic_furniture_in_the_fcf_cell(self):
        """Wave 191: the shop sheet wraps the zone cell in a TED box."""
        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            basic=True)
        drawing = _drawing(part)
        drawing.annotate(FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(240.0, 200.0)))
        svg = drawing.export(_out()).read_text(encoding='utf-8')
        assert '<desc>|FLT|[0.050]|</desc>' in svg
        assert '>[0.050]<' in svg
        assert 'class="feature-control-frame"' in svg


# ── Render-time: a disagreeing frame is a skip ───────────────────────────────

class TestADisagreeingFrameIsSkipped:

    def test_a_part_with_no_mbd_still_accepts_an_inline_frame(self):
        """Backwards compatibility, D7 §2: constructing the frame
        directly is not deprecated. The check stands down."""
        drawing = _drawing(_plate())
        frame = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        )

        _check_tolerance_declared(frame, drawing)

    def test_a_view_of_the_declaration_is_accepted(self):
        part = _plate_with_flatness()
        drawing = _drawing(part)
        frame = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))

        _check_tolerance_declared(frame, drawing)

    def test_an_inline_frame_that_restates_the_declaration_is_accepted(self):
        drawing = _drawing(_plate_with_flatness())
        frame = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        )

        _check_tolerance_declared(frame, drawing)

    def test_a_different_zone_is_refused(self):
        drawing = _drawing(_plate_with_flatness())
        frame = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.08),
            pos=(100.0, 100.0),
        )

        with pytest.raises(AnchorUnresolved, match='does not declare'):
            _check_tolerance_declared(frame, drawing)

    def test_an_undeclared_characteristic_is_refused(self):
        drawing = _drawing(_plate_with_flatness())
        frame = FeatureControlFrame(
            characteristic=Characteristic.CYLINDRICITY,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        )

        with pytest.raises(AnchorUnresolved, match='CYLINDRICITY'):
            _check_tolerance_declared(frame, drawing)

    def test_the_message_names_what_the_part_does_declare(self):
        drawing = _drawing(_plate_with_flatness())
        frame = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.08),
            pos=(100.0, 100.0),
        )

        with pytest.raises(AnchorUnresolved, match='Boss1.top'):
            _check_tolerance_declared(frame, drawing)

    def test_export_skips_the_invented_frame_and_keeps_the_view(self):
        """The skip is per-annotation, like an undeclared datum letter.
        A draft still writes; the invented requirement is in
        ``last_export_skips`` rather than on the sheet."""
        part = _plate_with_flatness()
        drawing = _drawing(part)
        good = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(240.0, 200.0))
        bad = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.08),
            pos=(240.0, 160.0),
        )
        drawing.annotate(good)
        drawing.annotate(bad)

        out = drawing.export(_out(), backend='svg')

        assert out.is_file()
        assert len(drawing.last_export_skips) == 1
        assert drawing.last_export_skips[0].annotation_type == (
            'FeatureControlFrame')
        svg = out.read_text(encoding='utf-8')
        assert '<desc>|FLT|0.050|</desc>' in svg
        assert '<!-- skipped FeatureControlFrame' in svg
        assert '0.080' in drawing.last_export_skips[0].reason


# ── Sheet-declared consume: which frames show which declarations ─────────────

class TestTheSheetListsItsOwnFrames:

    def test_a_drawing_with_no_frames_lists_none(self):
        assert _drawing(_plate()).sheet_declared_frames() == ()

    def test_an_inline_frame_is_listed_when_the_part_declares_nothing(self):
        """Sheet-declared PMI: the consume sees the frame without
        writing a second part table."""
        drawing = _drawing(_plate())
        frame = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        )
        drawing.annotate(frame)

        assert drawing.sheet_declared_frames() == (frame,)
        assert drawing.sheet_only_frames() == (frame,)
        assert drawing.declared_tolerances() == ()
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == ()

    def test_a_view_of_the_declaration_is_shown_not_sheet_only(self):
        part = _plate_with_flatness()
        drawing = _drawing(part)
        frame = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(frame)

        assert drawing.sheet_declared_frames() == (frame,)
        assert drawing.shown_tolerances() == part.tolerances
        assert drawing.unshown_tolerances() == ()
        assert drawing.sheet_only_frames() == ()

    def test_an_inline_restatement_still_counts_as_shown(self):
        """#580 already accepts a restated semantic three. Coverage
        uses that same match, not ``FeatureControlFrame.of`` identity."""
        drawing = _drawing(_plate_with_flatness())
        frame = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        )
        drawing.annotate(frame)

        assert drawing.shown_tolerances() == drawing.declared_tolerances()
        assert drawing.sheet_only_frames() == ()

    def test_a_declaration_with_no_frame_is_unshown(self):
        drawing = _drawing(_plate_with_flatness())

        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == drawing.declared_tolerances()
        assert drawing.sheet_declared_frames() == ()

    def test_an_invented_frame_is_sheet_only_once_the_part_has_mbd(self):
        """The disagreeing zone #580 skips is visible as sheet-only,
        not silently dropped from the consume."""
        drawing = _drawing(_plate_with_flatness())
        invented = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.08),
            pos=(100.0, 100.0),
        )
        drawing.annotate(invented)

        assert drawing.sheet_only_frames() == (invented,)
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == drawing.declared_tolerances()

    def test_two_declarations_split_across_shown_and_unshown(self):
        part = _plate_with_flatness()
        part.named_face('Boss1.bottom').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.1))
        drawing = _drawing(part)
        drawing.annotate(FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0)))

        assert [t.face_id for t in drawing.shown_tolerances()] == ['Boss1.top']
        assert [t.face_id for t in drawing.unshown_tolerances()] == [
            'Boss1.bottom',
        ]

    def test_shown_plus_unshown_is_the_declared_table(self):
        """No second copy, no dimensions list — the two halves are
        the #580 table partitioned by the sheet's frames."""
        part = _plate_with_flatness()
        part.named_face('Boss1.bottom').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.1))
        drawing = _drawing(part)
        drawing.annotate(FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0)))

        assert (
            drawing.shown_tolerances() + drawing.unshown_tolerances()
            == drawing.declared_tolerances()
        )


class TestUncoveredAcrossSheets:
    """Y14.5 §1.4(f): a leftover on this sheet is covered on a sibling."""

    def test_no_siblings_is_unshown(self):
        drawing = _drawing(_plate_with_flatness())

        assert drawing.uncovered_tolerances() == drawing.unshown_tolerances()
        assert drawing.uncovered_tolerances() == drawing.declared_tolerances()

    def test_a_sibling_frame_covers_the_declaration(self):
        part = _plate_with_flatness()
        part.named_face('Boss1.bottom').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.1))
        sheet_1 = _drawing(part)
        sheet_1.annotate(FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0)))
        sheet_2 = _drawing(part)
        sheet_2.annotate(FeatureControlFrame.of(
            part.named_face('Boss1.bottom'), pos=(120.0, 80.0)))

        assert sheet_1.unshown_tolerances()  # still unshown here
        assert sheet_1.uncovered_tolerances(sheet_2) == ()
        assert sheet_1.uncovered_declarations(sheet_2) == ()


# ── Dimensions-only dataset + denser sheet consume ───────────────────────────

def _plate_with_thickness() -> Part:
    part = _plate()
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
    return part


def _linear(drawing, part, from_id, to_id):
    """A LinearDimension on a dummy view — consume only, no OCC."""
    view = _View(part=part)
    drawing.views.append(view)

    class _Face:
        def __init__(self, identifier):
            self.identifier = identifier

    class _Point:
        def __init__(self, identifier):
            self.view = view
            self.geom_ref = _Face(identifier)
            self.at = 'center'

    return LinearDimension(
        from_=_Point(from_id), to_=_Point(to_id), pos=(100.0, 80.0))


def _diameter(drawing, part, from_id, to_id):
    """A DiameterDimension on a dummy view — consume only, no OCC."""
    view = _View(part=part)
    drawing.views.append(view)

    class _Face:
        def __init__(self, identifier):
            self.identifier = identifier

    class _Point:
        def __init__(self, identifier):
            self.view = view
            self.geom_ref = _Face(identifier)
            self.at = 'center'

    return DiameterDimension(
        from_=_Point(from_id), to_=_Point(to_id), pos=(100.0, 80.0))


def _origin(drawing, part, from_id, to_id):
    """An OriginDimension on a dummy view — consume only, no OCC."""
    view = _View(part=part)
    drawing.views.append(view)

    class _Face:
        def __init__(self, identifier):
            self.identifier = identifier

    class _Point:
        def __init__(self, identifier):
            self.view = view
            self.geom_ref = _Face(identifier)
            self.at = 'center'

    return OriginDimension(
        from_=_Point(from_id), to_=_Point(to_id), pos=(100.0, 80.0))


def _chain(drawing, part, from_id, to_id):
    """A ChainDimension on a dummy view — consume only, no OCC."""
    view = _View(part=part)
    drawing.views.append(view)

    class _Face:
        def __init__(self, identifier):
            self.identifier = identifier

    class _Point:
        def __init__(self, identifier):
            self.view = view
            self.geom_ref = _Face(identifier)
            self.at = 'center'

    return ChainDimension(
        from_=_Point(from_id), to_=_Point(to_id), pos=(100.0, 80.0))


def _through_line(drawing, part, face_id):
    """A ThroughLineDimension on a dummy view — consume only."""
    return _circular(drawing, part, face_id, ThroughLineDimension)


def _angular(drawing, part, from_id, to_id):
    """An AngularDimension on a dummy view — consume only, no OCC."""
    view = _View(part=part)
    drawing.views.append(view)

    class _Face:
        def __init__(self, identifier):
            self.identifier = identifier

    class _Point:
        def __init__(self, identifier):
            self.view = view
            self.geom_ref = _Face(identifier)
            self.at = 'center'

    return AngularDimension(
        vertex=_Point(from_id),
        from_=_Point(from_id),
        to_=_Point(to_id),
        pos=(100.0, 80.0))


def _ordinate(drawing, part, from_id, to_id):
    """An OrdinateDimension on a dummy view — consume only, no OCC."""
    view = _View(part=part)
    drawing.views.append(view)

    class _Face:
        def __init__(self, identifier):
            self.identifier = identifier

    class _Point:
        def __init__(self, identifier):
            self.view = view
            self.geom_ref = _Face(identifier)
            self.at = 'center'

    return OrdinateDimension(
        origin=_Point(from_id),
        feature=_Point(to_id),
        axis='x',
        pos=(100.0, 80.0))


def _baseline(drawing, part, from_id, to_id):
    """A BaselineDimension on a dummy view — consume only, no OCC."""
    view = _View(part=part)
    drawing.views.append(view)

    class _Face:
        def __init__(self, identifier):
            self.identifier = identifier

    class _Point:
        def __init__(self, identifier):
            self.view = view
            self.geom_ref = _Face(identifier)
            self.at = 'center'

    return BaselineDimension(
        origin=_Point(from_id),
        feature=_Point(to_id),
        axis='x')


def _hole(drawing, part, face_id):
    """A HoleCallout on a dummy view — consume only."""
    view = _View(part=part)
    drawing.views.append(view)

    class _Face:
        identifier = face_id

    circle = SimpleNamespace(view=view, geom_ref=_Face())
    return HoleCallout(
        circle=circle,
        pos=(100.0, 80.0),
        feature={
            'hole_kind': 'simple',
            'hole_diameter_si': 0.009,
            'hole_through': True,
        },
    )


def _circular(drawing, part, face_id, cls):
    """A leader circular dim on a dummy view — consume only."""
    view = _View(part=part)
    drawing.views.append(view)

    class _Face:
        identifier = face_id

    circle = SimpleNamespace(view=view, geom_ref=_Face())
    return cls(circle=circle, pos=(100.0, 80.0))


def _resolve_circular(dim, drawing, radius_mm=4.5):
    """Format a stub circular dim — consume only, no OCC."""
    view = dim.circle.view
    view.hidden_line_data = lambda: SimpleNamespace(
        bbox=(-10.0, -10.0, 10.0, 10.0))
    view.to_sheet = lambda point: point
    dim.circle.resolve = lambda: ((0.0, 0.0), radius_mm)

    class _Backend:
        name = 'svg'

    return dim._resolve(_Backend(), drawing)


class TestTheDrawingReadsTheDimensionTable:

    def test_a_drawing_with_no_parts_reads_nothing(self):
        assert Drawing(sheet=Sheet.B()).declared_dimensions() == ()

    def test_a_part_that_declares_nothing_reads_nothing(self):
        assert _drawing(_plate()).declared_dimensions() == ()

    def test_it_is_the_same_objects_the_part_declares(self):
        part = _plate_with_thickness()
        drawing = _drawing(part)

        assert drawing.declared_dimensions() == part.dimensions
        assert drawing.declared_dimensions()[0] is part.dimensions[0]

    def test_the_objects_are_size_dimensions_not_feature_control_frames(self):
        drawing = _drawing(_plate_with_thickness())

        (declared,) = drawing.declared_dimensions()
        assert declared.kind is DimensionKind.LINEAR
        assert declared.nominal == pytest.approx(5.0)
        assert not hasattr(declared, 'characteristic')


class TestTheSheetListsItsOwnDimensions:

    def test_a_drawing_with_no_dimensions_lists_none(self):
        assert _drawing(_plate()).sheet_declared_dimensions() == ()

    def test_a_sheet_linear_is_listed_when_the_part_declares_nothing(self):
        part = _plate()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert drawing.sheet_declared_dimensions() == (dim,)
        assert drawing.sheet_only_dimensions() == (dim,)
        assert drawing.declared_dimensions() == ()
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == ()

    def test_a_view_of_the_declaration_is_shown_not_sheet_only(self):
        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert drawing.shown_dimensions() == part.dimensions
        assert drawing.unshown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == ()

    def test_a_declaration_with_no_annotation_is_unshown(self):
        drawing = _drawing(_plate_with_thickness())

        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == drawing.declared_dimensions()
        assert drawing.sheet_declared_dimensions() == ()

    def test_a_mismatched_kind_is_sheet_only(self):
        """A diametral leader is not a view of a LINEAR declaration."""
        part = _plate_with_thickness()
        drawing = _drawing(part)
        view = _View(part=part)
        drawing.views.append(view)

        class _Face:
            identifier = 'Boss1.top'

        circle = SimpleNamespace(view=view, geom_ref=_Face())
        leader = DiametralDimension(circle=circle, pos=(100.0, 80.0))
        drawing.annotate(leader)

        assert drawing.sheet_only_dimensions() == (leader,)
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == drawing.declared_dimensions()

    def test_shown_plus_unshown_is_the_declared_table(self):
        part = _plate_with_thickness()
        part.named_face('Boss1.top').dimension(DimensionKind.DIAMETRAL, 10.0)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert (
            drawing.shown_dimensions() + drawing.unshown_dimensions()
            == drawing.declared_dimensions()
        )
        assert [d.kind for d in drawing.shown_dimensions()] == [
            DimensionKind.LINEAR]
        assert [d.kind for d in drawing.unshown_dimensions()] == [
            DimensionKind.DIAMETRAL]

    def test_a_view_inherits_the_part_plus_minus(self):
        from kenforma.geometry.dimension import (
            PlusMinus,
            declared_plus_minus_for,
            effective_dimension_tolerance,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        band = declared_plus_minus_for(dim, drawing)
        assert isinstance(band, PlusMinus)
        assert band.plus == pytest.approx(0.1)
        inherited = effective_dimension_tolerance(dim, drawing)
        assert inherited is band
        assert inherited.render_suffix(5.0) == '±0.100'
        assert dim not in drawing.annotations_using_default_tolerance()
        assert drawing.tightest_tolerance_band() == pytest.approx(0.1)

    def test_an_explicit_sheet_tolerance_still_wins(self):
        from kenforma.drawing.annotation.tolerance import BilateralTol
        from kenforma.geometry.dimension import effective_dimension_tolerance

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        dim.tolerance = BilateralTol(0.025)
        drawing.annotate(dim)

        assert effective_dimension_tolerance(dim, drawing) is dim.tolerance
        assert drawing.tightest_tolerance_band() == pytest.approx(0.025)

    def test_a_frame_is_not_a_sheet_dimension(self):
        """Denser consume, not a second copy of #693."""
        drawing = _drawing(_plate())
        drawing.annotate(FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        ))

        assert drawing.sheet_declared_frames()
        assert drawing.sheet_declared_dimensions() == ()

    def test_a_linear_consumes_declared_tangent_plane(self):
        from kenforma.geometry.dimension import declared_tangent_plane_for
        from kenforma.geometry.presentation_view import TANGENT_PLANE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            tangent_plane=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_tangent_plane_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TANGENT_PLANE_NOTE)
        assert '5.000' in printed

    def test_a_plain_linear_does_not_invent_tangent_plane(self):
        from kenforma.geometry.dimension import declared_tangent_plane_for
        from kenforma.geometry.presentation_view import TANGENT_PLANE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_tangent_plane_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert TANGENT_PLANE_NOTE not in printed

    def test_a_linear_consumes_declared_unequally_disposed(self):
        from kenforma.geometry.dimension import declared_unequally_disposed_for
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            unequally_disposed=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(UNEQUALLY_DISPOSED_NOTE)
        assert '5.000' in printed

    def test_a_plain_linear_does_not_invent_unequally_disposed(self):
        from kenforma.geometry.dimension import declared_unequally_disposed_for
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert UNEQUALLY_DISPOSED_NOTE not in printed

    def test_a_linear_consumes_the_offset_after_u(self):
        from kenforma.geometry.dimension import (
            declared_unequally_disposed_for,
            declared_unequally_disposed_offset_for,
        )
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            unequally_disposed_offset=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is True
        assert declared_unequally_disposed_offset_for(
            dim, drawing) == pytest.approx(0.1)
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(f'{UNEQUALLY_DISPOSED_NOTE} 0.100')
        assert '5.000' in printed

    def test_a_glyph_only_linear_does_not_invent_an_offset(self):
        from kenforma.geometry.dimension import (
            declared_unequally_disposed_offset_for,
        )
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            unequally_disposed=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_offset_for(dim, drawing) is None
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(UNEQUALLY_DISPOSED_NOTE)
        assert not printed.endswith('0.100')

    def test_a_linear_consumes_declared_translation(self):
        from kenforma.geometry.dimension import declared_translation_for
        from kenforma.geometry.presentation_view import TRANSLATION_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            translation=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_translation_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TRANSLATION_NOTE)
        assert '5.000' in printed

    def test_a_plain_linear_does_not_invent_translation(self):
        from kenforma.geometry.dimension import declared_translation_for
        from kenforma.geometry.presentation_view import TRANSLATION_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_translation_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert TRANSLATION_NOTE not in printed

    def test_a_linear_consumes_declared_reference(self):
        from kenforma.geometry.dimension import declared_reference_for
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert '5.000' in printed

    def test_a_plain_linear_does_not_invent_reference_parentheses(self):
        from kenforma.geometry.dimension import declared_reference_for
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_reference_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert not printed.startswith('(')

    def test_one_shared_face_does_not_inherit_a_two_face_reference(self):
        """A span on one wall is not the two-face reference.

        The coffee-mug height anchors both ends on the rim wall.
        The wall thickness is a reference between that wall and the
        bore. Sharing the rim must not wrap the height in parentheses.
        """
        from kenforma.geometry.dimension import declared_reference_for
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.top')
        drawing.annotate(dim)

        assert declared_reference_for(dim, drawing) is False
        printed = dim._format_value(101.6, BilateralTol(0.1), drawing=drawing)
        assert not printed.startswith('(')

    def test_a_linear_consumes_declared_derived(self):
        from kenforma.geometry.dimension import declared_derived_for
        from kenforma.geometry.presentation_view import DERIVED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, derived=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_derived_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(DERIVED_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_derived_keeps_notes_after(self):
        from kenforma.geometry.dimension import declared_derived_for
        from kenforma.geometry.presentation_view import (
            DERIVED_NOTE, UNIT_BASIS_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, derived=True, unit_basis=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_derived_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('5.000')
        assert DERIVED_NOTE in printed
        assert printed.endswith(UNIT_BASIS_NOTE)
        assert printed.index(DERIVED_NOTE) < printed.index(UNIT_BASIS_NOTE)

    def test_a_plain_linear_does_not_invent_derived(self):
        from kenforma.geometry.dimension import declared_derived_for
        from kenforma.geometry.presentation_view import DERIVED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_derived_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert DERIVED_NOTE not in printed

    def test_a_plus_minus_without_derived_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_derived_for
        from kenforma.geometry.presentation_view import DERIVED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_derived_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert DERIVED_NOTE not in printed

    def test_linear_dimension_gained_no_derived_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'derived' not in names

    def test_a_linear_consumes_declared_maximum(self):
        from kenforma.geometry.dimension import declared_maximum_for
        from kenforma.geometry.presentation_view import MAXIMUM_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            maximum=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_maximum_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(MAXIMUM_NOTE)
        assert '5.000' in printed
        assert '±' not in printed

    def test_a_linear_consumes_declared_minimum(self):
        from kenforma.geometry.dimension import declared_minimum_for
        from kenforma.geometry.presentation_view import MINIMUM_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            minimum=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_minimum_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(MINIMUM_NOTE)
        assert '5.000' in printed
        assert '±' not in printed

    def test_a_linear_maximum_keeps_notes_after(self):
        from kenforma.geometry.dimension import declared_maximum_for
        from kenforma.geometry.presentation_view import (
            DERIVED_NOTE, MAXIMUM_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            maximum=True, derived=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_maximum_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('5.000')
        assert MAXIMUM_NOTE in printed
        assert printed.endswith(DERIVED_NOTE)
        assert printed.index(MAXIMUM_NOTE) < printed.index(DERIVED_NOTE)
        assert '±' not in printed

    def test_a_plain_linear_does_not_invent_maximum(self):
        from kenforma.geometry.dimension import declared_maximum_for
        from kenforma.geometry.presentation_view import MAXIMUM_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_maximum_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert MAXIMUM_NOTE not in printed

    def test_a_plain_linear_does_not_invent_minimum(self):
        from kenforma.geometry.dimension import declared_minimum_for
        from kenforma.geometry.presentation_view import MINIMUM_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_minimum_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert MINIMUM_NOTE not in printed

    def test_a_plus_minus_without_maximum_keeps_the_glyph(self):
        from kenforma.geometry.dimension import (
            declared_maximum_for, declared_minimum_for,
        )
        from kenforma.geometry.presentation_view import (
            MAXIMUM_NOTE, MINIMUM_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_maximum_for(dim, drawing) is False
        assert declared_minimum_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert MAXIMUM_NOTE not in printed
        assert MINIMUM_NOTE not in printed

    def test_linear_dimension_gained_no_maximum_or_minimum_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'maximum' not in names
        assert 'minimum' not in names

    def test_a_linear_consumes_declared_places(self):
        from kenforma.geometry.dimension import declared_places_for
        from kenforma.geometry.presentation_view import REPETITIVE_TIMES
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_places_for(dim, drawing) == 4
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert '5.000 ±0.100' in printed

    def test_a_linear_places_keeps_notes_after(self):
        from kenforma.geometry.dimension import declared_places_for
        from kenforma.geometry.presentation_view import (
            DERIVED_NOTE, REPETITIVE_TIMES,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, derived=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_places_for(dim, drawing) == 4
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        prefix = f'4{REPETITIVE_TIMES} '
        assert printed.startswith(prefix)
        assert DERIVED_NOTE in printed
        assert printed.endswith(DERIVED_NOTE)
        assert printed.index(prefix) < printed.index(DERIVED_NOTE)
        assert '±0.100' in printed

    def test_a_plain_linear_does_not_invent_places(self):
        from kenforma.geometry.dimension import declared_places_for
        from kenforma.geometry.presentation_view import REPETITIVE_TIMES
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_places_for(dim, drawing) is None
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert f'{REPETITIVE_TIMES} ' not in printed

    def test_a_plus_minus_without_places_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_places_for
        from kenforma.geometry.presentation_view import REPETITIVE_TIMES
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_places_for(dim, drawing) is None
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert f'{REPETITIVE_TIMES} ' not in printed

    def test_linear_dimension_gained_no_places_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'places' not in names

    def test_a_linear_consumes_declared_statistical(self):
        from kenforma.geometry.dimension import declared_statistical_for
        from kenforma.geometry.presentation_view import STATISTICAL_SUFFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_statistical_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(STATISTICAL_SUFFIX)
        assert '5.000 ±0.100' in printed

    def test_a_linear_statistical_keeps_notes_after(self):
        from kenforma.geometry.dimension import declared_statistical_for
        from kenforma.geometry.presentation_view import (
            DERIVED_NOTE, STATISTICAL_SUFFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True, derived=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_statistical_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('5.000')
        assert DERIVED_NOTE in printed
        assert printed.endswith(STATISTICAL_SUFFIX)
        assert printed.index(DERIVED_NOTE) < printed.index(STATISTICAL_SUFFIX)
        assert '±0.100' in printed

    def test_a_plain_linear_does_not_invent_statistical(self):
        from kenforma.geometry.dimension import declared_statistical_for
        from kenforma.geometry.presentation_view import STATISTICAL_SUFFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_statistical_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert STATISTICAL_SUFFIX not in printed

    def test_a_plus_minus_without_statistical_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_statistical_for
        from kenforma.geometry.presentation_view import STATISTICAL_SUFFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_statistical_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert STATISTICAL_SUFFIX not in printed

    def test_linear_dimension_gained_no_statistical_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'statistical' not in names

    def test_a_linear_consumes_declared_arc_length(self):
        from kenforma.geometry.dimension import declared_arc_length_for
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, arc_length=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_arc_length_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # Overlay #888 / Y14.5 §1.8.11: letters stay the kind's value.
        assert printed == '5.000 ±0.100'
        assert '5.000 ±0.100' in printed

    def test_a_linear_arc_length_keeps_notes_after(self):
        from kenforma.geometry.dimension import declared_arc_length_for
        from kenforma.geometry.presentation_view import DERIVED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, arc_length=True, derived=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_arc_length_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('5.000')
        assert DERIVED_NOTE in printed
        assert printed.endswith(DERIVED_NOTE)
        assert '±0.100' in printed

    def test_a_plain_linear_does_not_invent_arc_length(self):
        from kenforma.geometry.dimension import declared_arc_length_for
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_arc_length_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed

    def test_a_plus_minus_without_arc_length_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_arc_length_for
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_arc_length_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed

    def test_linear_dimension_gained_no_arc_length_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'arc_length' not in names

    def test_a_diameter_consumes_declared_spherical(self):
        from kenforma.geometry.dimension import declared_spherical_for
        from kenforma.geometry.presentation_view import (
            SPHERICAL_DIAMETER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm,
            plus_minus=0.1 * mm, spherical=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_spherical_for(dim, drawing) is True
        printed = dim._format_value(9.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(SPHERICAL_DIAMETER_PREFIX)
        assert printed.count(SPHERICAL_DIAMETER_PREFIX) == 1
        assert '9.000 ±0.100' in printed

    def test_a_diameter_spherical_keeps_notes_after(self):
        from kenforma.geometry.dimension import declared_spherical_for
        from kenforma.geometry.presentation_view import (
            DERIVED_NOTE, SPHERICAL_DIAMETER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm,
            plus_minus=0.1 * mm, spherical=True, derived=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_spherical_for(dim, drawing) is True
        printed = dim._format_value(9.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(SPHERICAL_DIAMETER_PREFIX)
        assert DERIVED_NOTE in printed
        assert printed.endswith(DERIVED_NOTE)
        assert printed.index(SPHERICAL_DIAMETER_PREFIX) < printed.index(
            DERIVED_NOTE)
        assert '±0.100' in printed

    def test_a_radial_consumes_declared_spherical(self):
        from kenforma.geometry.dimension import (
            declared_spherical_for,
            dimension_kind_of,
            sheet_spherical_prefix,
        )
        from kenforma.geometry.presentation_view import (
            SPHERICAL_RADIUS_PREFIX,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, spherical=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_spherical_for(dim, drawing) is True
        assert sheet_spherical_prefix(
            dimension_kind_of(dim)) == SPHERICAL_RADIUS_PREFIX

    def test_a_diametral_consumes_declared_spherical(self):
        from kenforma.geometry.dimension import (
            declared_spherical_for,
            dimension_kind_of,
            sheet_spherical_prefix,
        )
        from kenforma.geometry.presentation_view import (
            SPHERICAL_DIAMETER_PREFIX,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm, spherical=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        drawing.annotate(dim)

        assert declared_spherical_for(dim, drawing) is True
        assert sheet_spherical_prefix(
            dimension_kind_of(dim)) == SPHERICAL_DIAMETER_PREFIX

    def test_a_plain_linear_does_not_invent_spherical(self):
        from kenforma.geometry.dimension import declared_spherical_for
        from kenforma.geometry.presentation_view import (
            SPHERICAL_DIAMETER_PREFIX,
            SPHERICAL_RADIUS_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_spherical_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert SPHERICAL_DIAMETER_PREFIX not in printed
        assert SPHERICAL_RADIUS_PREFIX not in printed

    def test_a_plus_minus_without_spherical_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_spherical_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX,
            SPHERICAL_DIAMETER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm, plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_spherical_for(dim, drawing) is False
        printed = dim._format_value(9.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert SPHERICAL_DIAMETER_PREFIX not in printed

    def test_linear_dimension_gained_no_spherical_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'spherical' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'spherical' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'spherical' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'spherical' not in names

    def test_a_radial_consumes_declared_controlled_radius(self):
        from kenforma.geometry.dimension import (
            declared_controlled_radius_for,
            sheet_controlled_radius_prefix,
        )
        from kenforma.geometry.presentation_view import (
            CONTROLLED_RADIUS_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm,
            plus_minus=0.1 * mm, controlled_radius=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_controlled_radius_for(dim, drawing) is True
        assert sheet_controlled_radius_prefix() == CONTROLLED_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CONTROLLED_RADIUS_PREFIX)
        assert printed.count(CONTROLLED_RADIUS_PREFIX) == 1
        assert '4.500 ±0.100' in printed

    def test_a_radial_controlled_radius_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_controlled_radius_for,
            declared_places_for,
            sheet_controlled_radius_prefix,
        )
        from kenforma.geometry.presentation_view import (
            CONTROLLED_RADIUS_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm,
            plus_minus=0.1 * mm, places=4, controlled_radius=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        dim.tolerance = BilateralTol(0.1)
        dim.count = 4
        drawing.annotate(dim)

        assert declared_controlled_radius_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_controlled_radius_prefix() == CONTROLLED_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        # nX stays outside the CR letters (overlay #899).
        assert printed.index('4') < printed.index(CONTROLLED_RADIUS_PREFIX)
        assert printed.startswith('4')
        assert CONTROLLED_RADIUS_PREFIX in printed
        assert '±0.100' in printed

    def test_a_diametral_does_not_invent_controlled_radius(self):
        from kenforma.geometry.dimension import (
            declared_controlled_radius_for,
        )
        from kenforma.geometry.presentation_view import (
            CONTROLLED_RADIUS_PREFIX,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        drawing.annotate(dim)

        assert declared_controlled_radius_for(dim, drawing) is False
        assert CONTROLLED_RADIUS_PREFIX != dim._prefix('svg')

    def test_a_plain_linear_does_not_invent_controlled_radius(self):
        from kenforma.geometry.dimension import (
            declared_controlled_radius_for,
        )
        from kenforma.geometry.presentation_view import (
            CONTROLLED_RADIUS_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_controlled_radius_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert CONTROLLED_RADIUS_PREFIX not in printed
        assert '5.000 ±0.100' in printed

    def test_a_radial_without_controlled_radius_stays_plain(self):
        from kenforma.geometry.dimension import (
            declared_controlled_radius_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX,
            CONTROLLED_RADIUS_PREFIX,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_controlled_radius_for(dim, drawing) is False
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        assert dim._prefix('svg') != CONTROLLED_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert CONTROLLED_RADIUS_PREFIX not in printed

    def test_linear_dimension_gained_no_controlled_radius_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'controlled_radius' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'controlled_radius' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'controlled_radius' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'controlled_radius' not in names

    def test_a_linear_consumes_declared_square(self):
        from kenforma.geometry.dimension import (
            declared_square_for,
            sheet_square_prefix,
        )
        from kenforma.geometry.presentation_view import SQUARE_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, square=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_square_for(dim, drawing) is True
        assert sheet_square_prefix() == SQUARE_PREFIX
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(SQUARE_PREFIX)
        assert printed.count(SQUARE_PREFIX) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_square_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_square_for,
            sheet_square_prefix,
        )
        from kenforma.geometry.presentation_view import (
            REPETITIVE_TIMES, SQUARE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, square=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_square_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_square_prefix() == SQUARE_PREFIX
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the □ letters (overlay #907).
        assert printed.index('4') < printed.index(SQUARE_PREFIX)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert SQUARE_PREFIX in printed
        assert '±0.100' in printed

    def test_a_diameter_does_not_invent_square(self):
        from kenforma.geometry.dimension import declared_square_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, SQUARE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm, plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_square_for(dim, drawing) is False
        printed = dim._format_value(9.0, BilateralTol(0.1), drawing=drawing)
        assert SQUARE_PREFIX not in printed
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)

    def test_a_plain_linear_does_not_invent_square(self):
        from kenforma.geometry.dimension import declared_square_for
        from kenforma.geometry.presentation_view import SQUARE_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_square_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert SQUARE_PREFIX not in printed
        assert '5.000 ±0.100' in printed

    def test_a_plus_minus_without_square_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_square_for
        from kenforma.geometry.presentation_view import SQUARE_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_square_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert SQUARE_PREFIX not in printed

    def test_a_radial_does_not_invent_square(self):
        from kenforma.geometry.dimension import declared_square_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, SQUARE_PREFIX,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_square_for(dim, drawing) is False
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert SQUARE_PREFIX not in printed

    def test_linear_dimension_gained_no_square_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'square' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'square' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'square' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'square' not in names

    def test_a_linear_consumes_declared_depth(self):
        from kenforma.geometry.dimension import (
            declared_depth_for,
            sheet_depth_prefix,
        )
        from kenforma.geometry.presentation_view import DEPTH_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, depth=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_depth_for(dim, drawing) is True
        assert sheet_depth_prefix() == DEPTH_PREFIX
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(DEPTH_PREFIX)
        assert printed.count(DEPTH_PREFIX) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_depth_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_depth_for,
            sheet_depth_prefix,
        )
        from kenforma.geometry.presentation_view import (
            REPETITIVE_TIMES, DEPTH_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, depth=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_depth_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_depth_prefix() == DEPTH_PREFIX
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the ↧ letters (overlay #911).
        assert printed.index('4') < printed.index(DEPTH_PREFIX)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert DEPTH_PREFIX in printed
        assert '±0.100' in printed

    def test_a_linear_depth_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_depth_for,
        )
        from kenforma.geometry.presentation_view import DEPTH_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, depth=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_depth_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(f'[{DEPTH_PREFIX}')
        assert printed.endswith(']')
        assert printed.count(DEPTH_PREFIX) == 1

    def test_a_linear_depth_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_depth_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import DEPTH_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, depth=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_depth_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(f'({DEPTH_PREFIX}')
        assert printed.endswith(')')
        assert printed.count(DEPTH_PREFIX) == 1

    def test_a_diameter_does_not_invent_depth(self):
        from kenforma.geometry.dimension import declared_depth_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, DEPTH_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm, plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_depth_for(dim, drawing) is False
        printed = dim._format_value(9.0, BilateralTol(0.1), drawing=drawing)
        assert DEPTH_PREFIX not in printed
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)

    def test_a_plain_linear_does_not_invent_depth(self):
        from kenforma.geometry.dimension import declared_depth_for
        from kenforma.geometry.presentation_view import DEPTH_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_depth_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert DEPTH_PREFIX not in printed
        assert '5.000 ±0.100' in printed

    def test_a_plus_minus_without_depth_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_depth_for
        from kenforma.geometry.presentation_view import DEPTH_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_depth_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert DEPTH_PREFIX not in printed

    def test_a_radial_does_not_invent_depth(self):
        from kenforma.geometry.dimension import declared_depth_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, DEPTH_PREFIX,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_depth_for(dim, drawing) is False
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert DEPTH_PREFIX not in printed

    def test_linear_dimension_gained_no_depth_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'depth' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'depth' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'depth' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'depth' not in names

    def test_a_diameter_consumes_declared_counterbore(self):
        from kenforma.geometry.dimension import (
            declared_counterbore_for,
            sheet_counterbore_prefix,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, COUNTERBORE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm,
            plus_minus=0.1 * mm, counterbore=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_counterbore_for(dim, drawing) is True
        assert sheet_counterbore_prefix() == COUNTERBORE_PREFIX
        printed = dim._format_value(14.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(COUNTERBORE_PREFIX + CIRCULAR_DIAMETER_PREFIX)
        assert printed.count(COUNTERBORE_PREFIX) == 1
        assert '14.000 ±0.100' in printed

    def test_a_diameter_counterbore_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_counterbore_for,
            sheet_counterbore_prefix,
        )
        from kenforma.geometry.presentation_view import (
            REPETITIVE_TIMES, COUNTERBORE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm,
            plus_minus=0.1 * mm, places=4, counterbore=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_counterbore_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_counterbore_prefix() == COUNTERBORE_PREFIX
        printed = dim._format_value(14.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the ⌴ letters (overlay #918).
        assert printed.index('4') < printed.index(COUNTERBORE_PREFIX)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert COUNTERBORE_PREFIX in printed
        assert '±0.100' in printed

    def test_a_diameter_counterbore_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_counterbore_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, COUNTERBORE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm,
            basic=True, counterbore=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_counterbore_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(14.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(
            f'[{COUNTERBORE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}')
        assert printed.endswith(']')
        assert printed.count(COUNTERBORE_PREFIX) == 1

    def test_a_diameter_counterbore_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_counterbore_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, COUNTERBORE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm,
            reference=True, counterbore=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_counterbore_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(14.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(
            f'({COUNTERBORE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}')
        assert printed.endswith(')')
        assert printed.count(COUNTERBORE_PREFIX) == 1

    def test_a_diametral_consumes_declared_counterbore(self):
        from kenforma.geometry.dimension import (
            declared_counterbore_for,
            sheet_counterbore_prefix,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, COUNTERBORE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm,
            plus_minus=0.1 * mm, counterbore=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_counterbore_for(dim, drawing) is True
        assert sheet_counterbore_prefix() == COUNTERBORE_PREFIX
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=7.0)
        assert printed.startswith(COUNTERBORE_PREFIX + CIRCULAR_DIAMETER_PREFIX)
        assert printed.count(COUNTERBORE_PREFIX) == 1
        assert '14.000 ±0.100' in printed

    def test_a_linear_does_not_invent_counterbore(self):
        from kenforma.geometry.dimension import declared_counterbore_for
        from kenforma.geometry.presentation_view import COUNTERBORE_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_counterbore_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert COUNTERBORE_PREFIX not in printed
        assert '5.000 ±0.100' in printed

    def test_a_plus_minus_without_counterbore_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_counterbore_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, COUNTERBORE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm, plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_counterbore_for(dim, drawing) is False
        printed = dim._format_value(14.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert COUNTERBORE_PREFIX not in printed

    def test_a_radial_does_not_invent_counterbore(self):
        from kenforma.geometry.dimension import declared_counterbore_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, COUNTERBORE_PREFIX,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_counterbore_for(dim, drawing) is False
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert COUNTERBORE_PREFIX not in printed

    def test_linear_dimension_gained_no_counterbore_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'counterbore' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'counterbore' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'counterbore' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'counterbore' not in names

    def test_a_diameter_consumes_declared_countersink(self):
        from kenforma.geometry.dimension import (
            declared_countersink_for,
            sheet_countersink_prefix,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, COUNTERSINK_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm,
            plus_minus=0.1 * mm, countersink=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_countersink_for(dim, drawing) is True
        assert sheet_countersink_prefix() == COUNTERSINK_PREFIX
        printed = dim._format_value(16.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(COUNTERSINK_PREFIX + CIRCULAR_DIAMETER_PREFIX)
        assert printed.count(COUNTERSINK_PREFIX) == 1
        assert '16.000 ±0.100' in printed

    def test_a_diameter_countersink_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_countersink_for,
            sheet_countersink_prefix,
        )
        from kenforma.geometry.presentation_view import (
            REPETITIVE_TIMES, COUNTERSINK_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm,
            plus_minus=0.1 * mm, places=4, countersink=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_countersink_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_countersink_prefix() == COUNTERSINK_PREFIX
        printed = dim._format_value(16.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the ⌵ letters (overlay #920).
        assert printed.index('4') < printed.index(COUNTERSINK_PREFIX)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert COUNTERSINK_PREFIX in printed
        assert '±0.100' in printed

    def test_a_diameter_countersink_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_countersink_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, COUNTERSINK_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm,
            basic=True, countersink=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_countersink_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(16.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(
            f'[{COUNTERSINK_PREFIX}{CIRCULAR_DIAMETER_PREFIX}')
        assert printed.endswith(']')
        assert printed.count(COUNTERSINK_PREFIX) == 1

    def test_a_diameter_countersink_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_countersink_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, COUNTERSINK_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm,
            reference=True, countersink=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_countersink_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(16.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(
            f'({COUNTERSINK_PREFIX}{CIRCULAR_DIAMETER_PREFIX}')
        assert printed.endswith(')')
        assert printed.count(COUNTERSINK_PREFIX) == 1

    def test_a_diametral_consumes_declared_countersink(self):
        from kenforma.geometry.dimension import (
            declared_countersink_for,
            sheet_countersink_prefix,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, COUNTERSINK_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm,
            plus_minus=0.1 * mm, countersink=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_countersink_for(dim, drawing) is True
        assert sheet_countersink_prefix() == COUNTERSINK_PREFIX
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=8.0)
        assert printed.startswith(COUNTERSINK_PREFIX + CIRCULAR_DIAMETER_PREFIX)
        assert printed.count(COUNTERSINK_PREFIX) == 1
        assert '16.000 ±0.100' in printed

    def test_a_linear_does_not_invent_countersink(self):
        from kenforma.geometry.dimension import declared_countersink_for
        from kenforma.geometry.presentation_view import COUNTERSINK_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_countersink_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert COUNTERSINK_PREFIX not in printed
        assert '5.000 ±0.100' in printed

    def test_a_plus_minus_without_countersink_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_countersink_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, COUNTERSINK_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm, plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_countersink_for(dim, drawing) is False
        printed = dim._format_value(16.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert COUNTERSINK_PREFIX not in printed

    def test_a_radial_does_not_invent_countersink(self):
        from kenforma.geometry.dimension import declared_countersink_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, COUNTERSINK_PREFIX,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_countersink_for(dim, drawing) is False
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert COUNTERSINK_PREFIX not in printed

    def test_linear_dimension_gained_no_countersink_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'countersink' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'countersink' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'countersink' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'countersink' not in names

    def test_a_diameter_consumes_declared_spotface(self):
        from kenforma.geometry.dimension import (
            declared_spotface_for,
            sheet_spotface_prefix,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, SPOTFACE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm,
            plus_minus=0.1 * mm, spotface=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_spotface_for(dim, drawing) is True
        assert sheet_spotface_prefix() == SPOTFACE_PREFIX
        printed = dim._format_value(14.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(SPOTFACE_PREFIX + CIRCULAR_DIAMETER_PREFIX)
        assert printed.count(SPOTFACE_PREFIX) == 1
        assert '14.000 ±0.100' in printed

    def test_a_diameter_spotface_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_spotface_for,
            sheet_spotface_prefix,
        )
        from kenforma.geometry.presentation_view import (
            REPETITIVE_TIMES, SPOTFACE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm,
            plus_minus=0.1 * mm, places=4, spotface=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_spotface_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_spotface_prefix() == SPOTFACE_PREFIX
        printed = dim._format_value(14.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the SF letters (overlay #932).
        assert printed.index('4') < printed.index(SPOTFACE_PREFIX)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert SPOTFACE_PREFIX in printed
        assert '±0.100' in printed

    def test_a_diameter_spotface_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_spotface_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, SPOTFACE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm,
            basic=True, spotface=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_spotface_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(14.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(
            f'[{SPOTFACE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}')
        assert printed.endswith(']')
        assert printed.count(SPOTFACE_PREFIX) == 1

    def test_a_diameter_spotface_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_spotface_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, SPOTFACE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm,
            reference=True, spotface=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_spotface_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(14.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(
            f'({SPOTFACE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}')
        assert printed.endswith(')')
        assert printed.count(SPOTFACE_PREFIX) == 1

    def test_a_diametral_consumes_declared_spotface(self):
        from kenforma.geometry.dimension import (
            declared_spotface_for,
            sheet_spotface_prefix,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, SPOTFACE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm,
            plus_minus=0.1 * mm, spotface=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_spotface_for(dim, drawing) is True
        assert sheet_spotface_prefix() == SPOTFACE_PREFIX
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=7.0)
        assert printed.startswith(SPOTFACE_PREFIX + CIRCULAR_DIAMETER_PREFIX)
        assert printed.count(SPOTFACE_PREFIX) == 1
        assert '14.000 ±0.100' in printed

    def test_a_linear_does_not_invent_spotface(self):
        from kenforma.geometry.dimension import declared_spotface_for
        from kenforma.geometry.presentation_view import SPOTFACE_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_spotface_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert SPOTFACE_PREFIX not in printed
        assert '5.000 ±0.100' in printed

    def test_a_plus_minus_without_spotface_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_spotface_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, SPOTFACE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm, plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_spotface_for(dim, drawing) is False
        printed = dim._format_value(14.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert SPOTFACE_PREFIX not in printed

    def test_a_radial_does_not_invent_spotface(self):
        from kenforma.geometry.dimension import declared_spotface_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, SPOTFACE_PREFIX,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_spotface_for(dim, drawing) is False
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert SPOTFACE_PREFIX not in printed

    def test_linear_dimension_gained_no_spotface_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'spotface' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'spotface' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'spotface' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'spotface' not in names

    def test_a_diameter_consumes_declared_taper(self):
        from kenforma.geometry.dimension import (
            declared_taper_for,
            sheet_taper_prefix,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, TAPER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm,
            plus_minus=0.1 * mm, taper=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_taper_for(dim, drawing) is True
        assert sheet_taper_prefix() == TAPER_PREFIX
        printed = dim._format_value(16.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(TAPER_PREFIX + CIRCULAR_DIAMETER_PREFIX)
        assert printed.count(TAPER_PREFIX) == 1
        assert '16.000 ±0.100' in printed

    def test_a_diameter_taper_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_taper_for,
            sheet_taper_prefix,
        )
        from kenforma.geometry.presentation_view import (
            REPETITIVE_TIMES, TAPER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm,
            plus_minus=0.1 * mm, places=4, taper=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_taper_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_taper_prefix() == TAPER_PREFIX
        printed = dim._format_value(16.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the ⌲ letters (overlay #937).
        assert printed.index('4') < printed.index(TAPER_PREFIX)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert TAPER_PREFIX in printed
        assert '±0.100' in printed

    def test_a_diameter_taper_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_taper_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, TAPER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm,
            basic=True, taper=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_taper_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(16.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(
            f'[{TAPER_PREFIX}{CIRCULAR_DIAMETER_PREFIX}')
        assert printed.endswith(']')
        assert printed.count(TAPER_PREFIX) == 1

    def test_a_diameter_taper_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_taper_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, TAPER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm,
            reference=True, taper=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_taper_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(16.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(
            f'({TAPER_PREFIX}{CIRCULAR_DIAMETER_PREFIX}')
        assert printed.endswith(')')
        assert printed.count(TAPER_PREFIX) == 1

    def test_a_diametral_consumes_declared_taper(self):
        from kenforma.geometry.dimension import (
            declared_taper_for,
            sheet_taper_prefix,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, TAPER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm,
            plus_minus=0.1 * mm, taper=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_taper_for(dim, drawing) is True
        assert sheet_taper_prefix() == TAPER_PREFIX
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=8.0)
        assert printed.startswith(TAPER_PREFIX + CIRCULAR_DIAMETER_PREFIX)
        assert printed.count(TAPER_PREFIX) == 1
        assert '16.000 ±0.100' in printed

    def test_a_linear_does_not_invent_taper(self):
        from kenforma.geometry.dimension import declared_taper_for
        from kenforma.geometry.presentation_view import TAPER_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_taper_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert TAPER_PREFIX not in printed
        assert '5.000 ±0.100' in printed

    def test_a_plus_minus_without_taper_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_taper_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, TAPER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm, plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_taper_for(dim, drawing) is False
        printed = dim._format_value(16.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert TAPER_PREFIX not in printed

    def test_a_radial_does_not_invent_taper(self):
        from kenforma.geometry.dimension import declared_taper_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, TAPER_PREFIX,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_taper_for(dim, drawing) is False
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert TAPER_PREFIX not in printed

    def test_linear_dimension_gained_no_taper_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'taper' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'taper' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'taper' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'taper' not in names

    def test_a_linear_consumes_declared_slope(self):
        from kenforma.geometry.dimension import (
            declared_slope_for,
            sheet_slope_prefix,
        )
        from kenforma.geometry.presentation_view import SLOPE_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, slope=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_slope_for(dim, drawing) is True
        assert sheet_slope_prefix() == SLOPE_PREFIX
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(SLOPE_PREFIX)
        assert printed.count(SLOPE_PREFIX) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_slope_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_slope_for,
            sheet_slope_prefix,
        )
        from kenforma.geometry.presentation_view import (
            REPETITIVE_TIMES, SLOPE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, slope=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_slope_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_slope_prefix() == SLOPE_PREFIX
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the ⌓ letters (overlay #942).
        assert printed.index('4') < printed.index(SLOPE_PREFIX)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert SLOPE_PREFIX in printed
        assert '±0.100' in printed

    def test_a_linear_slope_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_slope_for,
        )
        from kenforma.geometry.presentation_view import SLOPE_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, slope=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_slope_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(f'[{SLOPE_PREFIX}')
        assert printed.endswith(']')
        assert printed.count(SLOPE_PREFIX) == 1

    def test_a_linear_slope_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_slope_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import SLOPE_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, slope=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_slope_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(f'({SLOPE_PREFIX}')
        assert printed.endswith(')')
        assert printed.count(SLOPE_PREFIX) == 1

    def test_a_diameter_does_not_invent_slope(self):
        from kenforma.geometry.dimension import declared_slope_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, SLOPE_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm, plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_slope_for(dim, drawing) is False
        printed = dim._format_value(9.0, BilateralTol(0.1), drawing=drawing)
        assert SLOPE_PREFIX not in printed
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)

    def test_a_plain_linear_does_not_invent_slope(self):
        from kenforma.geometry.dimension import declared_slope_for
        from kenforma.geometry.presentation_view import SLOPE_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_slope_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert SLOPE_PREFIX not in printed
        assert '5.000 ±0.100' in printed

    def test_a_plus_minus_without_slope_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_slope_for
        from kenforma.geometry.presentation_view import SLOPE_PREFIX
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_slope_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert SLOPE_PREFIX not in printed

    def test_a_radial_does_not_invent_slope(self):
        from kenforma.geometry.dimension import declared_slope_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, SLOPE_PREFIX,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_slope_for(dim, drawing) is False
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert SLOPE_PREFIX not in printed

    def test_linear_dimension_gained_no_slope_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'slope' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'slope' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'slope' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'slope' not in names

    def test_a_linear_consumes_declared_chamfer(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            sheet_chamfer_note,
        )
        from kenforma.geometry.presentation_view import CHAMFER_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_chamfer_for(dim, drawing) is True
        assert sheet_chamfer_note() == CHAMFER_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(CHAMFER_NOTE)
        assert printed.count(CHAMFER_NOTE) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_chamfer_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_chamfer_for,
            sheet_chamfer_note,
        )
        from kenforma.geometry.presentation_view import (
            REPETITIVE_TIMES, CHAMFER_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, chamfer=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_chamfer_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_chamfer_note() == CHAMFER_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the × 45° letters (overlay #950).
        assert printed.index('4') < printed.index(CHAMFER_NOTE)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(CHAMFER_NOTE)
        assert '±0.100' in printed

    def test_a_linear_chamfer_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_chamfer_for,
        )
        from kenforma.geometry.presentation_view import CHAMFER_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, chamfer=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_chamfer_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert CHAMFER_NOTE in printed
        assert printed.count(CHAMFER_NOTE) == 1

    def test_a_linear_chamfer_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import CHAMFER_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, chamfer=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_chamfer_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert CHAMFER_NOTE in printed
        assert printed.count(CHAMFER_NOTE) == 1

    def test_a_diameter_does_not_invent_chamfer(self):
        from kenforma.geometry.dimension import declared_chamfer_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, CHAMFER_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm, plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_chamfer_for(dim, drawing) is False
        printed = dim._format_value(9.0, BilateralTol(0.1), drawing=drawing)
        assert CHAMFER_NOTE not in printed
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)

    def test_a_plain_linear_does_not_invent_chamfer(self):
        from kenforma.geometry.dimension import declared_chamfer_for
        from kenforma.geometry.presentation_view import CHAMFER_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_chamfer_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert CHAMFER_NOTE not in printed
        assert '5.000 ±0.100' in printed

    def test_a_plus_minus_without_chamfer_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_chamfer_for
        from kenforma.geometry.presentation_view import CHAMFER_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_chamfer_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert CHAMFER_NOTE not in printed

    def test_a_radial_does_not_invent_chamfer(self):
        from kenforma.geometry.dimension import declared_chamfer_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, CHAMFER_NOTE,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_chamfer_for(dim, drawing) is False
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert CHAMFER_NOTE not in printed

    def test_linear_dimension_gained_no_chamfer_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'chamfer' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'chamfer' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'chamfer' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'chamfer' not in names

    def test_a_diameter_consumes_declared_thru(self):
        from kenforma.geometry.dimension import (
            declared_thru_for,
            sheet_thru_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, THRU_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_thru_for(dim, drawing) is True
        assert sheet_thru_note() == THRU_NOTE
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(THRU_NOTE)
        assert printed.count(THRU_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diameter_thru_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_thru_for,
            sheet_thru_note,
        )
        from kenforma.geometry.presentation_view import (
            REPETITIVE_TIMES, THRU_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, places=4, thru=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_thru_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_thru_note() == THRU_NOTE
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the THRU letters (overlay #955).
        assert printed.index('4') < printed.index(THRU_NOTE)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(THRU_NOTE)
        assert '±0.100' in printed

    def test_a_diameter_thru_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_thru_for,
        )
        from kenforma.geometry.presentation_view import THRU_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            basic=True, thru=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_thru_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert THRU_NOTE in printed
        assert printed.count(THRU_NOTE) == 1

    def test_a_diameter_thru_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_thru_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import THRU_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            reference=True, thru=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_thru_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert THRU_NOTE in printed
        assert printed.count(THRU_NOTE) == 1

    def test_a_diametral_consumes_declared_thru(self):
        from kenforma.geometry.dimension import (
            declared_thru_for,
            sheet_thru_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, THRU_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_thru_for(dim, drawing) is True
        assert sheet_thru_note() == THRU_NOTE
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=4.0)
        assert printed.endswith(THRU_NOTE)
        assert printed.count(THRU_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_linear_does_not_invent_thru(self):
        from kenforma.geometry.dimension import declared_thru_for
        from kenforma.geometry.presentation_view import THRU_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_thru_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert THRU_NOTE not in printed
        assert '5.000 ±0.100' in printed

    def test_a_plus_minus_without_thru_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_thru_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, THRU_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm, plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_thru_for(dim, drawing) is False
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert THRU_NOTE not in printed

    def test_a_radial_does_not_invent_thru(self):
        from kenforma.geometry.dimension import declared_thru_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, THRU_NOTE,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_thru_for(dim, drawing) is False
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert THRU_NOTE not in printed

    def test_linear_dimension_gained_no_thru_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'thru' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'thru' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'thru' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'thru' not in names

    def test_a_linear_consumes_declared_typical(self):
        from kenforma.geometry.dimension import (
            declared_typical_for,
            sheet_typical_note,
        )
        from kenforma.geometry.presentation_view import TYPICAL_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_typical_for(dim, drawing) is True
        assert sheet_typical_note() == TYPICAL_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert printed.count(TYPICAL_NOTE) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_typical_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_typical_for,
            sheet_typical_note,
        )
        from kenforma.geometry.presentation_view import (
            REPETITIVE_TIMES, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_typical_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_typical_note() == TYPICAL_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the TYP letters (overlay #961).
        assert printed.index('4') < printed.index(TYPICAL_NOTE)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(TYPICAL_NOTE)
        assert '±0.100' in printed

    def test_a_linear_typical_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_typical_for,
        )
        from kenforma.geometry.presentation_view import TYPICAL_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_typical_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert TYPICAL_NOTE in printed
        assert printed.count(TYPICAL_NOTE) == 1

    def test_a_linear_typical_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_typical_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import TYPICAL_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_typical_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert TYPICAL_NOTE in printed
        assert printed.count(TYPICAL_NOTE) == 1

    def test_a_linear_typical_composes_with_chamfer(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            declared_typical_for,
        )
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_typical_for(dim, drawing) is True
        assert declared_chamfer_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert CHAMFER_NOTE in printed
        assert printed.index(CHAMFER_NOTE) < printed.index(TYPICAL_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_diameter_consumes_declared_typical(self):
        from kenforma.geometry.dimension import (
            declared_typical_for,
            sheet_typical_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, typical=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_typical_for(dim, drawing) is True
        assert sheet_typical_note() == TYPICAL_NOTE
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert printed.count(TYPICAL_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diameter_typical_composes_with_thru(self):
        from kenforma.geometry.dimension import (
            declared_thru_for,
            declared_typical_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, THRU_NOTE, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, typical=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_typical_for(dim, drawing) is True
        assert declared_thru_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert THRU_NOTE in printed
        assert printed.index(THRU_NOTE) < printed.index(TYPICAL_NOTE)
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diametral_consumes_declared_typical(self):
        from kenforma.geometry.dimension import (
            declared_typical_for,
            sheet_typical_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, typical=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_typical_for(dim, drawing) is True
        assert sheet_typical_note() == TYPICAL_NOTE
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=4.0)
        assert printed.endswith(TYPICAL_NOTE)
        assert printed.count(TYPICAL_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_radial_consumes_declared_typical(self):
        from kenforma.geometry.dimension import (
            declared_typical_for,
            sheet_typical_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, TYPICAL_NOTE,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, typical=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_typical_for(dim, drawing) is True
        assert sheet_typical_note() == TYPICAL_NOTE
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert printed.endswith(TYPICAL_NOTE)
        assert printed.count(TYPICAL_NOTE) == 1

    def test_a_plus_minus_without_typical_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_typical_for
        from kenforma.geometry.presentation_view import TYPICAL_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_typical_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert TYPICAL_NOTE not in printed

    def test_linear_dimension_gained_no_typical_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'typical' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'typical' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'typical' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'typical' not in names

    def test_a_linear_consumes_declared_equally_spaced(self):
        from kenforma.geometry.dimension import (
            declared_equally_spaced_for,
            sheet_equally_spaced_note,
        )
        from kenforma.geometry.presentation_view import EQUALLY_SPACED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, equally_spaced=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_equally_spaced_for(dim, drawing) is True
        assert sheet_equally_spaced_note() == EQUALLY_SPACED_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(EQUALLY_SPACED_NOTE)
        assert printed.count(EQUALLY_SPACED_NOTE) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_equally_spaced_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_equally_spaced_for,
            sheet_equally_spaced_note,
        )
        from kenforma.geometry.presentation_view import (
            EQUALLY_SPACED_NOTE, REPETITIVE_TIMES,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, equally_spaced=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_equally_spaced_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_equally_spaced_note() == EQUALLY_SPACED_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the EQ SP letters (overlay #968).
        assert printed.index('4') < printed.index(EQUALLY_SPACED_NOTE)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(EQUALLY_SPACED_NOTE)
        assert '±0.100' in printed

    def test_a_linear_equally_spaced_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_equally_spaced_for,
        )
        from kenforma.geometry.presentation_view import EQUALLY_SPACED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, equally_spaced=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_equally_spaced_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert EQUALLY_SPACED_NOTE in printed
        assert printed.count(EQUALLY_SPACED_NOTE) == 1

    def test_a_linear_equally_spaced_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_equally_spaced_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import EQUALLY_SPACED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, equally_spaced=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_equally_spaced_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert EQUALLY_SPACED_NOTE in printed
        assert printed.count(EQUALLY_SPACED_NOTE) == 1

    def test_a_linear_equally_spaced_composes_with_chamfer(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            declared_equally_spaced_for,
        )
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, EQUALLY_SPACED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, equally_spaced=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_equally_spaced_for(dim, drawing) is True
        assert declared_chamfer_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(EQUALLY_SPACED_NOTE)
        assert CHAMFER_NOTE in printed
        assert printed.index(CHAMFER_NOTE) < printed.index(EQUALLY_SPACED_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_equally_spaced_composes_with_typical(self):
        from kenforma.geometry.dimension import (
            declared_equally_spaced_for,
            declared_typical_for,
        )
        from kenforma.geometry.presentation_view import (
            EQUALLY_SPACED_NOTE, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, equally_spaced=True, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_equally_spaced_for(dim, drawing) is True
        assert declared_typical_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert EQUALLY_SPACED_NOTE in printed
        assert printed.index(EQUALLY_SPACED_NOTE) < printed.index(TYPICAL_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_diameter_consumes_declared_equally_spaced(self):
        from kenforma.geometry.dimension import (
            declared_equally_spaced_for,
            sheet_equally_spaced_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, EQUALLY_SPACED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, equally_spaced=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_equally_spaced_for(dim, drawing) is True
        assert sheet_equally_spaced_note() == EQUALLY_SPACED_NOTE
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(EQUALLY_SPACED_NOTE)
        assert printed.count(EQUALLY_SPACED_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diameter_equally_spaced_composes_with_thru(self):
        from kenforma.geometry.dimension import (
            declared_equally_spaced_for,
            declared_thru_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, EQUALLY_SPACED_NOTE, THRU_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, equally_spaced=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_equally_spaced_for(dim, drawing) is True
        assert declared_thru_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(EQUALLY_SPACED_NOTE)
        assert THRU_NOTE in printed
        assert printed.index(THRU_NOTE) < printed.index(EQUALLY_SPACED_NOTE)
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diametral_consumes_declared_equally_spaced(self):
        from kenforma.geometry.dimension import (
            declared_equally_spaced_for,
            sheet_equally_spaced_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, EQUALLY_SPACED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, equally_spaced=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_equally_spaced_for(dim, drawing) is True
        assert sheet_equally_spaced_note() == EQUALLY_SPACED_NOTE
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=4.0)
        assert printed.endswith(EQUALLY_SPACED_NOTE)
        assert printed.count(EQUALLY_SPACED_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_radial_consumes_declared_equally_spaced(self):
        from kenforma.geometry.dimension import (
            declared_equally_spaced_for,
            sheet_equally_spaced_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, EQUALLY_SPACED_NOTE,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, equally_spaced=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_equally_spaced_for(dim, drawing) is True
        assert sheet_equally_spaced_note() == EQUALLY_SPACED_NOTE
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert printed.endswith(EQUALLY_SPACED_NOTE)
        assert printed.count(EQUALLY_SPACED_NOTE) == 1

    def test_a_plus_minus_without_equally_spaced_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_equally_spaced_for
        from kenforma.geometry.presentation_view import EQUALLY_SPACED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_equally_spaced_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert EQUALLY_SPACED_NOTE not in printed

    def test_linear_dimension_gained_no_equally_spaced_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'equally_spaced' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'equally_spaced' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'equally_spaced' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'equally_spaced' not in names

    def test_a_linear_consumes_declared_continuous_feature(self):
        from kenforma.geometry.dimension import (
            declared_continuous_feature_for,
            sheet_continuous_feature_note,
        )
        from kenforma.geometry.presentation_view import CONTINUOUS_FEATURE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, continuous_feature=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_continuous_feature_for(dim, drawing) is True
        assert sheet_continuous_feature_note() == CONTINUOUS_FEATURE_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(CONTINUOUS_FEATURE_NOTE)
        assert printed.count(CONTINUOUS_FEATURE_NOTE) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_continuous_feature_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_continuous_feature_for,
            sheet_continuous_feature_note,
        )
        from kenforma.geometry.presentation_view import (
            CONTINUOUS_FEATURE_NOTE, REPETITIVE_TIMES,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, continuous_feature=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_continuous_feature_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_continuous_feature_note() == CONTINUOUS_FEATURE_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the CF letters (overlay #975).
        assert printed.index('4') < printed.index(CONTINUOUS_FEATURE_NOTE)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(CONTINUOUS_FEATURE_NOTE)
        assert '±0.100' in printed

    def test_a_linear_continuous_feature_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_continuous_feature_for,
        )
        from kenforma.geometry.presentation_view import CONTINUOUS_FEATURE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, continuous_feature=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_continuous_feature_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert CONTINUOUS_FEATURE_NOTE in printed
        assert printed.count(CONTINUOUS_FEATURE_NOTE) == 1

    def test_a_linear_continuous_feature_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_continuous_feature_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import CONTINUOUS_FEATURE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, continuous_feature=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_continuous_feature_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert CONTINUOUS_FEATURE_NOTE in printed
        assert printed.count(CONTINUOUS_FEATURE_NOTE) == 1

    def test_a_linear_continuous_feature_composes_with_chamfer(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            declared_continuous_feature_for,
        )
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, CONTINUOUS_FEATURE_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, continuous_feature=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_continuous_feature_for(dim, drawing) is True
        assert declared_chamfer_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(CONTINUOUS_FEATURE_NOTE)
        assert CHAMFER_NOTE in printed
        assert printed.index(CHAMFER_NOTE) < printed.index(CONTINUOUS_FEATURE_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_continuous_feature_composes_with_equally_spaced(self):
        from kenforma.geometry.dimension import (
            declared_continuous_feature_for,
            declared_equally_spaced_for,
        )
        from kenforma.geometry.presentation_view import (
            CONTINUOUS_FEATURE_NOTE, EQUALLY_SPACED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, equally_spaced=True, continuous_feature=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_continuous_feature_for(dim, drawing) is True
        assert declared_equally_spaced_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(CONTINUOUS_FEATURE_NOTE)
        assert EQUALLY_SPACED_NOTE in printed
        assert printed.index(EQUALLY_SPACED_NOTE) < printed.index(
            CONTINUOUS_FEATURE_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_continuous_feature_composes_with_typical(self):
        from kenforma.geometry.dimension import (
            declared_continuous_feature_for,
            declared_typical_for,
        )
        from kenforma.geometry.presentation_view import (
            CONTINUOUS_FEATURE_NOTE, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, continuous_feature=True, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_continuous_feature_for(dim, drawing) is True
        assert declared_typical_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert CONTINUOUS_FEATURE_NOTE in printed
        assert printed.index(CONTINUOUS_FEATURE_NOTE) < printed.index(TYPICAL_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_diameter_consumes_declared_continuous_feature(self):
        from kenforma.geometry.dimension import (
            declared_continuous_feature_for,
            sheet_continuous_feature_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, CONTINUOUS_FEATURE_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, continuous_feature=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_continuous_feature_for(dim, drawing) is True
        assert sheet_continuous_feature_note() == CONTINUOUS_FEATURE_NOTE
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(CONTINUOUS_FEATURE_NOTE)
        assert printed.count(CONTINUOUS_FEATURE_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diameter_continuous_feature_composes_with_thru(self):
        from kenforma.geometry.dimension import (
            declared_continuous_feature_for,
            declared_thru_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, CONTINUOUS_FEATURE_NOTE, THRU_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, continuous_feature=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_continuous_feature_for(dim, drawing) is True
        assert declared_thru_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(CONTINUOUS_FEATURE_NOTE)
        assert THRU_NOTE in printed
        assert printed.index(THRU_NOTE) < printed.index(CONTINUOUS_FEATURE_NOTE)
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diametral_consumes_declared_continuous_feature(self):
        from kenforma.geometry.dimension import (
            declared_continuous_feature_for,
            sheet_continuous_feature_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, CONTINUOUS_FEATURE_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, continuous_feature=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_continuous_feature_for(dim, drawing) is True
        assert sheet_continuous_feature_note() == CONTINUOUS_FEATURE_NOTE
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=4.0)
        assert printed.endswith(CONTINUOUS_FEATURE_NOTE)
        assert printed.count(CONTINUOUS_FEATURE_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_radial_consumes_declared_continuous_feature(self):
        from kenforma.geometry.dimension import (
            declared_continuous_feature_for,
            sheet_continuous_feature_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, CONTINUOUS_FEATURE_NOTE,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, continuous_feature=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_continuous_feature_for(dim, drawing) is True
        assert sheet_continuous_feature_note() == CONTINUOUS_FEATURE_NOTE
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert printed.endswith(CONTINUOUS_FEATURE_NOTE)
        assert printed.count(CONTINUOUS_FEATURE_NOTE) == 1

    def test_a_plus_minus_without_continuous_feature_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_continuous_feature_for
        from kenforma.geometry.presentation_view import CONTINUOUS_FEATURE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_continuous_feature_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert CONTINUOUS_FEATURE_NOTE not in printed

    def test_linear_dimension_gained_no_continuous_feature_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'continuous_feature' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'continuous_feature' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'continuous_feature' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'continuous_feature' not in names

    def test_a_linear_consumes_declared_between(self):
        from kenforma.geometry.dimension import (
            declared_between_for,
            sheet_between_note,
        )
        from kenforma.geometry.presentation_view import BETWEEN_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, between=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_for(dim, drawing) is True
        assert sheet_between_note() == BETWEEN_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(BETWEEN_NOTE)
        assert printed.count(BETWEEN_NOTE) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_between_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_between_for,
            sheet_between_note,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, REPETITIVE_TIMES,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, between=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_between_note() == BETWEEN_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the between glyph (overlay #980).
        assert printed.index('4') < printed.index(BETWEEN_NOTE)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(BETWEEN_NOTE)
        assert '±0.100' in printed

    def test_a_linear_between_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_between_for,
        )
        from kenforma.geometry.presentation_view import BETWEEN_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, between=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert BETWEEN_NOTE in printed
        assert printed.count(BETWEEN_NOTE) == 1

    def test_a_linear_between_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_between_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import BETWEEN_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, between=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert BETWEEN_NOTE in printed
        assert printed.count(BETWEEN_NOTE) == 1

    def test_a_linear_between_composes_with_chamfer(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            declared_between_for,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CHAMFER_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, between=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_for(dim, drawing) is True
        assert declared_chamfer_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(BETWEEN_NOTE)
        assert CHAMFER_NOTE in printed
        assert printed.index(CHAMFER_NOTE) < printed.index(BETWEEN_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_between_composes_with_continuous_feature(self):
        from kenforma.geometry.dimension import (
            declared_between_for,
            declared_continuous_feature_for,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CONTINUOUS_FEATURE_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, continuous_feature=True, between=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_for(dim, drawing) is True
        assert declared_continuous_feature_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(BETWEEN_NOTE)
        assert CONTINUOUS_FEATURE_NOTE in printed
        assert printed.index(CONTINUOUS_FEATURE_NOTE) < printed.index(
            BETWEEN_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_between_composes_with_typical(self):
        from kenforma.geometry.dimension import (
            declared_between_for,
            declared_typical_for,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, between=True, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_for(dim, drawing) is True
        assert declared_typical_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert BETWEEN_NOTE in printed
        assert printed.index(BETWEEN_NOTE) < printed.index(TYPICAL_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_diameter_consumes_declared_between(self):
        from kenforma.geometry.dimension import (
            declared_between_for,
            sheet_between_note,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CIRCULAR_DIAMETER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, between=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_for(dim, drawing) is True
        assert sheet_between_note() == BETWEEN_NOTE
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(BETWEEN_NOTE)
        assert printed.count(BETWEEN_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diameter_between_composes_with_thru(self):
        from kenforma.geometry.dimension import (
            declared_between_for,
            declared_thru_for,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CIRCULAR_DIAMETER_PREFIX, THRU_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, between=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_for(dim, drawing) is True
        assert declared_thru_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(BETWEEN_NOTE)
        assert THRU_NOTE in printed
        assert printed.index(THRU_NOTE) < printed.index(BETWEEN_NOTE)
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diametral_consumes_declared_between(self):
        from kenforma.geometry.dimension import (
            declared_between_for,
            sheet_between_note,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CIRCULAR_DIAMETER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, between=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_between_for(dim, drawing) is True
        assert sheet_between_note() == BETWEEN_NOTE
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=4.0)
        assert printed.endswith(BETWEEN_NOTE)
        assert printed.count(BETWEEN_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_radial_consumes_declared_between(self):
        from kenforma.geometry.dimension import (
            declared_between_for,
            sheet_between_note,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CIRCULAR_RADIUS_PREFIX,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, between=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_between_for(dim, drawing) is True
        assert sheet_between_note() == BETWEEN_NOTE
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert printed.endswith(BETWEEN_NOTE)
        assert printed.count(BETWEEN_NOTE) == 1

    def test_a_plus_minus_without_between_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_between_for
        from kenforma.geometry.presentation_view import BETWEEN_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert BETWEEN_NOTE not in printed

    def test_linear_dimension_gained_no_between_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'between' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'between' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'between' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'between' not in names

    def test_a_linear_consumes_declared_between_extremities(self):
        from kenforma.geometry.dimension import (
            declared_between_for,
            declared_between_extremities_for,
            sheet_between_extremities_note,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_EXTREMITY_SEP,
            BETWEEN_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, between_from='A', between_to='B')
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_for(dim, drawing) is True
        assert declared_between_extremities_for(dim, drawing) == ('A', 'B')
        named = sheet_between_extremities_note('A', 'B')
        assert named == f'{BETWEEN_NOTE} A{BETWEEN_EXTREMITY_SEP}B'
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(named)
        assert printed.count(BETWEEN_NOTE) == 1
        assert '5.000 ±0.100' in printed
        assert printed.count(BETWEEN_NOTE + ' A/B') == 1

    def test_a_linear_between_without_pair_stays_the_bare_glyph(self):
        from kenforma.geometry.dimension import (
            declared_between_for,
            declared_between_extremities_for,
            sheet_between_note,
        )
        from kenforma.geometry.presentation_view import BETWEEN_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, between=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_for(dim, drawing) is True
        assert declared_between_extremities_for(dim, drawing) is None
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(sheet_between_note())
        assert printed.endswith(BETWEEN_NOTE)
        assert 'A/B' not in printed

    def test_a_linear_between_extremities_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_between_extremities_for,
            sheet_between_extremities_note,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, REPETITIVE_TIMES,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4,
            between_from='A', between_to='B')
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_extremities_for(dim, drawing) == ('A', 'B')
        assert declared_places_for(dim, drawing) == 4
        named = sheet_between_extremities_note('A', 'B')
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.index('4') < printed.index(BETWEEN_NOTE)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(named)
        assert '±0.100' in printed

    def test_a_linear_between_extremities_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_between_extremities_for,
        )
        from kenforma.geometry.presentation_view import BETWEEN_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, between_from='A', between_to='B')
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_extremities_for(dim, drawing) == ('A', 'B')
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert f'{BETWEEN_NOTE} A/B' in printed
        assert printed.count(BETWEEN_NOTE) == 1

    def test_a_linear_between_extremities_sits_inside_reference_parentheses(
            self):
        from kenforma.geometry.dimension import (
            declared_between_extremities_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import BETWEEN_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, between_from='A', between_to='B')
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_extremities_for(dim, drawing) == ('A', 'B')
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert f'{BETWEEN_NOTE} A/B' in printed
        assert printed.count(BETWEEN_NOTE) == 1

    def test_a_linear_between_extremities_composes_with_chamfer(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            declared_between_extremities_for,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CHAMFER_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True,
            between_from='A', between_to='B')
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_extremities_for(dim, drawing) == ('A', 'B')
        assert declared_chamfer_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(f'{BETWEEN_NOTE} A/B')
        assert CHAMFER_NOTE in printed
        assert printed.index(CHAMFER_NOTE) < printed.index(BETWEEN_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_between_extremities_composes_with_continuous_feature(
            self):
        from kenforma.geometry.dimension import (
            declared_between_extremities_for,
            declared_continuous_feature_for,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CONTINUOUS_FEATURE_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, continuous_feature=True,
            between_from='A', between_to='B')
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_extremities_for(dim, drawing) == ('A', 'B')
        assert declared_continuous_feature_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(f'{BETWEEN_NOTE} A/B')
        assert CONTINUOUS_FEATURE_NOTE in printed
        assert printed.index(CONTINUOUS_FEATURE_NOTE) < printed.index(
            BETWEEN_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_between_extremities_composes_with_typical(self):
        from kenforma.geometry.dimension import (
            declared_between_extremities_for,
            declared_typical_for,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, typical=True,
            between_from='A', between_to='B')
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_extremities_for(dim, drawing) == ('A', 'B')
        assert declared_typical_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert f'{BETWEEN_NOTE} A/B' in printed
        assert printed.index(BETWEEN_NOTE) < printed.index(TYPICAL_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_diameter_consumes_declared_between_extremities(self):
        from kenforma.geometry.dimension import (
            declared_between_extremities_for,
            sheet_between_extremities_note,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CIRCULAR_DIAMETER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, between_from='A', between_to='B')
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_extremities_for(dim, drawing) == ('A', 'B')
        named = sheet_between_extremities_note('A', 'B')
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(named)
        assert printed.count(BETWEEN_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diameter_between_extremities_composes_with_thru(self):
        from kenforma.geometry.dimension import (
            declared_between_extremities_for,
            declared_thru_for,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CIRCULAR_DIAMETER_PREFIX, THRU_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True,
            between_from='A', between_to='B')
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_extremities_for(dim, drawing) == ('A', 'B')
        assert declared_thru_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(f'{BETWEEN_NOTE} A/B')
        assert THRU_NOTE in printed
        assert printed.index(THRU_NOTE) < printed.index(BETWEEN_NOTE)
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diametral_consumes_declared_between_extremities(self):
        from kenforma.geometry.dimension import (
            declared_between_extremities_for,
            sheet_between_extremities_note,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CIRCULAR_DIAMETER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, between_from='A', between_to='B')
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_between_extremities_for(dim, drawing) == ('A', 'B')
        named = sheet_between_extremities_note('A', 'B')
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=4.0)
        assert printed.endswith(named)
        assert printed.count(BETWEEN_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_radial_consumes_declared_between_extremities(self):
        from kenforma.geometry.dimension import (
            declared_between_extremities_for,
            sheet_between_extremities_note,
        )
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CIRCULAR_RADIUS_PREFIX,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm,
            between_from='C', between_to='D')
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_between_extremities_for(dim, drawing) == ('C', 'D')
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert printed.endswith(sheet_between_extremities_note('C', 'D'))
        assert printed.count(BETWEEN_NOTE) == 1

    def test_a_plus_minus_without_pair_keeps_the_glyph(self):
        from kenforma.geometry.dimension import (
            declared_between_extremities_for,
        )
        from kenforma.geometry.presentation_view import BETWEEN_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_between_extremities_for(dim, drawing) is None
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert BETWEEN_NOTE not in printed
        assert 'A/B' not in printed

    def test_linear_dimension_gained_no_between_extremities_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'between_from' not in names
        assert 'between_to' not in names
        assert 'between_extremities' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'between_from' not in names
        assert 'between_to' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'between_from' not in names
        assert 'between_to' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'between_from' not in names
        assert 'between_to' not in names

    def test_an_origin_dimension_consumes_declared_origin(self):
        from kenforma.geometry.dimension import (
            declared_origin_for,
            dimension_is_view_of,
            dimension_kind_of,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ORIGIN, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _origin(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert dimension_kind_of(dim) is DimensionKind.ORIGIN
        assert declared_origin_for(dim, drawing) is True
        assert drawing.shown_dimensions() == part.dimensions
        assert drawing.unshown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == ()
        assert dimension_is_view_of(dim, part.dimensions[0])

    def test_a_linear_is_not_a_view_of_declared_origin(self):
        from kenforma.geometry.dimension import declared_origin_for

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ORIGIN, 5.0 * mm, to='Boss1.bottom')
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_origin_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_an_origin_without_a_declaration_is_sheet_only(self):
        from kenforma.geometry.dimension import declared_origin_for

        part = _plate()
        drawing = _drawing(part)
        dim = _origin(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_origin_for(dim, drawing) is False
        assert drawing.declared_dimensions() == ()
        assert drawing.shown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_origin_dimension_gained_no_field(self):
        from dataclasses import fields

        linear = [item.name for item in fields(LinearDimension)]
        origin = [item.name for item in fields(OriginDimension)]
        assert origin == linear
        assert 'origin' not in origin

    def test_a_chain_dimension_consumes_declared_chain(self):
        from kenforma.geometry.dimension import (
            declared_chain_for,
            dimension_is_view_of,
            dimension_kind_of,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.CHAIN, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _chain(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert dimension_kind_of(dim) is DimensionKind.CHAIN
        assert declared_chain_for(dim, drawing) is True
        assert drawing.shown_dimensions() == part.dimensions
        assert drawing.unshown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == ()
        assert dimension_is_view_of(dim, part.dimensions[0])

    def test_a_linear_is_not_a_view_of_declared_chain(self):
        from kenforma.geometry.dimension import declared_chain_for

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.CHAIN, 5.0 * mm, to='Boss1.bottom')
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_chain_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_a_chain_without_a_declaration_is_sheet_only(self):
        from kenforma.geometry.dimension import declared_chain_for

        part = _plate()
        drawing = _drawing(part)
        dim = _chain(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_chain_for(dim, drawing) is False
        assert drawing.declared_dimensions() == ()
        assert drawing.shown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_chain_dimension_gained_no_field(self):
        from dataclasses import fields

        linear = [item.name for item in fields(LinearDimension)]
        chain = [item.name for item in fields(ChainDimension)]
        assert chain == linear
        assert 'chain' not in chain

    def test_a_through_line_consumes_declared_diameter(self):
        from kenforma.geometry.dimension import (
            declared_through_line_for,
            dimension_is_view_of,
            dimension_kind_of,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm, plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _through_line(drawing, part, 'Boss1.top')
        drawing.annotate(dim)

        assert dimension_kind_of(dim) is DimensionKind.DIAMETER
        assert declared_through_line_for(dim, drawing) is True
        assert drawing.shown_dimensions() == part.dimensions
        assert drawing.unshown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == ()
        assert dimension_is_view_of(dim, part.dimensions[0])

    def test_a_diametral_is_not_a_view_of_declared_diameter(self):
        from kenforma.geometry.dimension import declared_through_line_for

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        drawing.annotate(dim)

        assert declared_through_line_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_a_through_line_without_a_declaration_is_sheet_only(self):
        from kenforma.geometry.dimension import declared_through_line_for

        part = _plate()
        drawing = _drawing(part)
        dim = _through_line(drawing, part, 'Boss1.top')
        drawing.annotate(dim)

        assert declared_through_line_for(dim, drawing) is False
        assert drawing.declared_dimensions() == ()
        assert drawing.shown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_through_line_dimension_gained_no_field(self):
        from dataclasses import fields

        circular = [item.name for item in fields(DiametralDimension)]
        through = [item.name for item in fields(ThroughLineDimension)]
        assert through == circular
        assert 'through_line' not in through

    def test_a_diameter_span_is_still_a_view_of_declared_diameter(self):
        from kenforma.geometry.dimension import (
            declared_through_line_for,
            dimension_kind_of,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.top')
        drawing.annotate(dim)

        assert dimension_kind_of(dim) is DimensionKind.DIAMETER
        assert declared_through_line_for(dim, drawing) is True
        assert drawing.shown_dimensions() == part.dimensions

    def test_a_hole_callout_consumes_declared_hole(self):
        from kenforma.geometry.dimension import (
            declared_hole_for,
            dimension_is_view_of,
            dimension_kind_of,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.HOLE, 9.0 * mm)
        drawing = _drawing(part)
        dim = _hole(drawing, part, 'Boss1.top')
        drawing.annotate(dim)

        assert dimension_kind_of(dim) is DimensionKind.HOLE
        assert declared_hole_for(dim, drawing) is True
        assert drawing.shown_dimensions() == part.dimensions
        assert drawing.unshown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == ()
        assert dimension_is_view_of(dim, part.dimensions[0])

    def test_a_diametral_is_not_a_view_of_declared_hole(self):
        from kenforma.geometry.dimension import declared_hole_for

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.HOLE, 9.0 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        drawing.annotate(dim)

        assert declared_hole_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_a_hole_callout_without_a_declaration_is_sheet_only(self):
        from kenforma.geometry.dimension import declared_hole_for

        part = _plate()
        drawing = _drawing(part)
        dim = _hole(drawing, part, 'Boss1.top')
        drawing.annotate(dim)

        assert declared_hole_for(dim, drawing) is False
        assert drawing.declared_dimensions() == ()
        assert drawing.shown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_hole_callout_gained_no_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(HoleCallout)]
        assert 'hole' not in names

    def test_an_angular_dimension_consumes_declared_angular(self):
        from kenforma.geometry.dimension import (
            declared_angular_for,
            dimension_is_view_of,
            dimension_kind_of,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.bottom')
        drawing = _drawing(part)
        dim = _angular(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert dimension_kind_of(dim) is DimensionKind.ANGULAR
        assert declared_angular_for(dim, drawing) is True
        assert drawing.shown_dimensions() == part.dimensions
        assert drawing.unshown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == ()
        assert dimension_is_view_of(dim, part.dimensions[0])

    def test_a_linear_is_not_a_view_of_declared_angular(self):
        from kenforma.geometry.dimension import declared_angular_for

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.bottom')
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_angular_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_an_angular_without_a_declaration_is_sheet_only(self):
        from kenforma.geometry.dimension import declared_angular_for

        part = _plate()
        drawing = _drawing(part)
        dim = _angular(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_angular_for(dim, drawing) is False
        assert drawing.declared_dimensions() == ()
        assert drawing.shown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_angular_dimension_gained_no_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(AngularDimension)]
        assert 'angular' not in names

    def test_an_ordinate_dimension_consumes_declared_ordinate(self):
        from kenforma.geometry.dimension import (
            declared_ordinate_for,
            dimension_is_view_of,
            dimension_kind_of,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom')
        drawing = _drawing(part)
        dim = _ordinate(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert dimension_kind_of(dim) is DimensionKind.ORDINATE
        assert declared_ordinate_for(dim, drawing) is True
        assert drawing.shown_dimensions() == part.dimensions
        assert drawing.unshown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == ()
        assert dimension_is_view_of(dim, part.dimensions[0])

    def test_a_linear_is_not_a_view_of_declared_ordinate(self):
        from kenforma.geometry.dimension import declared_ordinate_for

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom')
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_ordinate_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_an_ordinate_without_a_declaration_is_sheet_only(self):
        from kenforma.geometry.dimension import declared_ordinate_for

        part = _plate()
        drawing = _drawing(part)
        dim = _ordinate(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_ordinate_for(dim, drawing) is False
        assert drawing.declared_dimensions() == ()
        assert drawing.shown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_ordinate_dimension_gained_no_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(OrdinateDimension)]
        assert 'ordinate' not in names

    def test_a_baseline_dimension_consumes_declared_baseline(self):
        from kenforma.geometry.dimension import (
            declared_baseline_for,
            dimension_is_view_of,
            dimension_kind_of,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.BASELINE, 5.0 * mm, to='Boss1.bottom')
        drawing = _drawing(part)
        dim = _baseline(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert dimension_kind_of(dim) is DimensionKind.BASELINE
        assert declared_baseline_for(dim, drawing) is True
        assert drawing.shown_dimensions() == part.dimensions
        assert drawing.unshown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == ()
        assert dimension_is_view_of(dim, part.dimensions[0])

    def test_a_linear_is_not_a_view_of_declared_baseline(self):
        from kenforma.geometry.dimension import declared_baseline_for

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.BASELINE, 5.0 * mm, to='Boss1.bottom')
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_baseline_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_a_baseline_without_a_declaration_is_sheet_only(self):
        from kenforma.geometry.dimension import declared_baseline_for

        part = _plate()
        drawing = _drawing(part)
        dim = _baseline(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_baseline_for(dim, drawing) is False
        assert drawing.declared_dimensions() == ()
        assert drawing.shown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_baseline_dimension_gained_no_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(BaselineDimension)]
        assert 'baseline' not in names

    def test_a_radial_dimension_consumes_declared_radial(self):
        from kenforma.geometry.dimension import (
            declared_radial_for,
            dimension_is_view_of,
            dimension_kind_of,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert dimension_kind_of(dim) is DimensionKind.RADIAL
        assert declared_radial_for(dim, drawing) is True
        assert drawing.shown_dimensions() == part.dimensions
        assert drawing.unshown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == ()
        assert dimension_is_view_of(dim, part.dimensions[0])

    def test_a_linear_is_not_a_view_of_declared_radial(self):
        from kenforma.geometry.dimension import declared_radial_for

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_radial_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_a_diametral_is_not_a_view_of_declared_radial(self):
        from kenforma.geometry.dimension import declared_radial_for

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        drawing.annotate(dim)

        assert declared_radial_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_a_radial_without_a_declaration_is_sheet_only(self):
        from kenforma.geometry.dimension import declared_radial_for

        part = _plate()
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_radial_for(dim, drawing) is False
        assert drawing.declared_dimensions() == ()
        assert drawing.shown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_radial_dimension_gained_no_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(RadialDimension)]
        assert 'radial' not in names

    def test_a_diametral_dimension_consumes_declared_diametral(self):
        from kenforma.geometry.dimension import (
            declared_diametral_dimension_for,
            dimension_is_view_of,
            dimension_kind_of,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        drawing.annotate(dim)

        assert dimension_kind_of(dim) is DimensionKind.DIAMETRAL
        assert declared_diametral_dimension_for(dim, drawing) is True
        assert drawing.shown_dimensions() == part.dimensions
        assert drawing.unshown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == ()
        assert dimension_is_view_of(dim, part.dimensions[0])

    def test_a_linear_is_not_a_view_of_declared_diametral(self):
        from kenforma.geometry.dimension import (
            declared_diametral_dimension_for,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_diametral_dimension_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_a_radial_is_not_a_view_of_declared_diametral(self):
        from kenforma.geometry.dimension import (
            declared_diametral_dimension_for,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_diametral_dimension_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_a_through_line_is_not_a_view_of_declared_diametral(self):
        from kenforma.geometry.dimension import (
            declared_diametral_dimension_for,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm)
        drawing = _drawing(part)
        dim = _through_line(drawing, part, 'Boss1.top')
        drawing.annotate(dim)

        assert declared_diametral_dimension_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_a_diametral_without_a_declaration_is_sheet_only(self):
        from kenforma.geometry.dimension import (
            declared_diametral_dimension_for,
        )

        part = _plate()
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        drawing.annotate(dim)

        assert declared_diametral_dimension_for(dim, drawing) is False
        assert drawing.declared_dimensions() == ()
        assert drawing.shown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_diametral_dimension_gained_no_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(DiametralDimension)]
        assert 'diametral' not in names

    def test_a_diameter_dimension_consumes_declared_diameter(self):
        from kenforma.geometry.dimension import (
            declared_diameter_dimension_for,
            dimension_is_view_of,
            dimension_kind_of,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert dimension_kind_of(dim) is DimensionKind.DIAMETER
        assert declared_diameter_dimension_for(dim, drawing) is True
        assert drawing.shown_dimensions() == part.dimensions
        assert drawing.unshown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == ()
        assert dimension_is_view_of(dim, part.dimensions[0])

    def test_a_linear_is_not_a_view_of_declared_diameter(self):
        from kenforma.geometry.dimension import (
            declared_diameter_dimension_for,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_diameter_dimension_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_a_diametral_is_not_a_view_of_declared_diameter(self):
        from kenforma.geometry.dimension import (
            declared_diameter_dimension_for,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        drawing.annotate(dim)

        assert declared_diameter_dimension_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_a_through_line_is_not_this_diameter_consume(self):
        from kenforma.geometry.dimension import (
            declared_diameter_dimension_for,
            declared_through_line_for,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        drawing = _drawing(part)
        dim = _through_line(drawing, part, 'Boss1.top')
        drawing.annotate(dim)

        assert declared_diameter_dimension_for(dim, drawing) is False
        assert declared_through_line_for(dim, drawing) is True
        assert drawing.shown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == ()

    def test_a_diameter_without_a_declaration_is_sheet_only(self):
        from kenforma.geometry.dimension import (
            declared_diameter_dimension_for,
        )

        part = _plate()
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_diameter_dimension_for(dim, drawing) is False
        assert drawing.declared_dimensions() == ()
        assert drawing.shown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_diameter_dimension_gained_no_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(DiameterDimension)]
        assert 'diameter' not in names

    def test_a_linear_consumes_declared_linear(self):
        from kenforma.geometry.dimension import (
            declared_linear_dimension_for,
            dimension_is_view_of,
            dimension_kind_of,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert dimension_kind_of(dim) is DimensionKind.LINEAR
        assert declared_linear_dimension_for(dim, drawing) is True
        assert drawing.shown_dimensions() == part.dimensions
        assert drawing.unshown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == ()
        assert dimension_is_view_of(dim, part.dimensions[0])

    def test_a_diameter_is_not_a_view_of_declared_linear(self):
        from kenforma.geometry.dimension import (
            declared_linear_dimension_for,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_linear_dimension_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_a_diametral_is_not_a_view_of_declared_linear(self):
        from kenforma.geometry.dimension import (
            declared_linear_dimension_for,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        drawing.annotate(dim)

        assert declared_linear_dimension_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.unshown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_a_through_line_is_not_this_linear_consume(self):
        from kenforma.geometry.dimension import (
            declared_linear_dimension_for,
            declared_through_line_for,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        drawing = _drawing(part)
        dim = _through_line(drawing, part, 'Boss1.top')
        drawing.annotate(dim)

        assert declared_linear_dimension_for(dim, drawing) is False
        assert declared_through_line_for(dim, drawing) is False
        assert drawing.shown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_a_linear_without_a_declaration_is_sheet_only(self):
        from kenforma.geometry.dimension import (
            declared_linear_dimension_for,
        )

        part = _plate()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_linear_dimension_for(dim, drawing) is False
        assert drawing.declared_dimensions() == ()
        assert drawing.shown_dimensions() == ()
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_linear_dimension_gained_no_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'linear' not in names

    def test_dimension_kind_members_are_the_ten_shop_sheet_kinds(self):
        from kenforma.geometry.dimension import (
            DimensionKind,
        )

        assert set(DimensionKind) == {
            DimensionKind.LINEAR,
            DimensionKind.DIAMETER,
            DimensionKind.DIAMETRAL,
            DimensionKind.RADIAL,
            DimensionKind.ANGULAR,
            DimensionKind.ORDINATE,
            DimensionKind.BASELINE,
            DimensionKind.CHAIN,
            DimensionKind.ORIGIN,
            DimensionKind.HOLE,
        }

    def test_every_declared_kind_has_a_shop_sheet_consume(self):
        from kenforma.geometry.dimension import (
            DimensionKind,
            declared_angular_for,
            declared_baseline_for,
            declared_chain_for,
            declared_diameter_dimension_for,
            declared_diametral_dimension_for,
            declared_hole_for,
            declared_linear_dimension_for,
            declared_ordinate_for,
            declared_origin_for,
            declared_radial_for,
        )

        consume = {
            DimensionKind.LINEAR: declared_linear_dimension_for,
            DimensionKind.DIAMETER: declared_diameter_dimension_for,
            DimensionKind.DIAMETRAL: declared_diametral_dimension_for,
            DimensionKind.RADIAL: declared_radial_for,
            DimensionKind.ANGULAR: declared_angular_for,
            DimensionKind.ORDINATE: declared_ordinate_for,
            DimensionKind.BASELINE: declared_baseline_for,
            DimensionKind.CHAIN: declared_chain_for,
            DimensionKind.ORIGIN: declared_origin_for,
            DimensionKind.HOLE: declared_hole_for,
        }
        assert set(consume) == set(DimensionKind)

    def test_declared_diameter_dimension_for_is_true_on_an_annotated_diameter(self):
        from kenforma.geometry.dimension import (
            declared_diameter_dimension_for,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_diameter_dimension_for(dim, drawing) is True

    def test_declared_through_line_for_is_true_on_an_annotated_through_line(self):
        from kenforma.geometry.dimension import (
            declared_through_line_for,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        drawing = _drawing(part)
        dim = _through_line(drawing, part, 'Boss1.top')
        drawing.annotate(dim)

        assert declared_through_line_for(dim, drawing) is True


    def test_pairing_chrome_does_not_consume_declared_linear(self):
        from kenforma.geometry.dimension import (
            declared_linear_dimension_for,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_linear_dimension_for(dim, drawing) is True
        assert drawing.shown_dimensions() == part.dimensions
        assert drawing.sheet_only_dimensions() == ()

    def test_pairing_chrome_does_not_consume_all_around_letters(self):
        from kenforma.geometry.dimension import (
            declared_all_around_for,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, all_around=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_around_for(dim, drawing) is True

    def test_pairing_chrome_does_not_consume_continuous_feature_letters(self):
        from kenforma.geometry.dimension import (
            declared_continuous_feature_for,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, continuous_feature=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_continuous_feature_for(dim, drawing) is True

    def test_pairing_chrome_does_not_consume_statistical_letters(self):
        from kenforma.geometry.dimension import (
            declared_statistical_for,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_statistical_for(dim, drawing) is True

    def test_pairing_chrome_without_a_declaration_is_empty(self):

        part = _plate()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert drawing.declared_dimensions() == ()
        assert drawing.sheet_only_dimensions() == (dim,)

    def test_linear_dimension_gained_no_pairing_chrome_field(self):
        from dataclasses import fields

        # Pairing chrome is the overlay token ``pairing-chrome``
        # (leader-elbow / CF hexagon / ST hexagon). Dimension
        # fields use snake_case (``continuous_feature``,
        # ``statistical``). None of these gained a
        # ``pairing_chrome`` field.
        for cls in (
            LinearDimension,
            DiameterDimension,
            DiametralDimension,
            RadialDimension,
        ):
            names = {item.name for item in fields(cls)}
            assert 'pairing_chrome' not in names, cls
            assert not hasattr(cls, 'pairing_chrome')






















    def test_a_linear_consumes_declared_all_around(self):
        from kenforma.geometry.dimension import (
            declared_all_around_for,
            sheet_all_around_note,
        )
        from kenforma.geometry.presentation_view import ALL_AROUND_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, all_around=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_around_for(dim, drawing) is True
        assert sheet_all_around_note() == ALL_AROUND_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(ALL_AROUND_NOTE)
        assert printed.count(ALL_AROUND_NOTE) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_all_around_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_all_around_for,
            sheet_all_around_note,
        )
        from kenforma.geometry.presentation_view import (
            ALL_AROUND_NOTE, REPETITIVE_TIMES,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, all_around=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_around_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_all_around_note() == ALL_AROUND_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the all-around glyph (overlay #985).
        assert printed.index('4') < printed.index(ALL_AROUND_NOTE)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(ALL_AROUND_NOTE)
        assert '±0.100' in printed

    def test_a_linear_all_around_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_all_around_for,
        )
        from kenforma.geometry.presentation_view import ALL_AROUND_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, all_around=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_around_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert ALL_AROUND_NOTE in printed
        assert printed.count(ALL_AROUND_NOTE) == 1

    def test_a_linear_all_around_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_all_around_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import ALL_AROUND_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, all_around=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_around_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert ALL_AROUND_NOTE in printed
        assert printed.count(ALL_AROUND_NOTE) == 1

    def test_a_linear_all_around_composes_with_chamfer(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            declared_all_around_for,
        )
        from kenforma.geometry.presentation_view import (
            ALL_AROUND_NOTE, CHAMFER_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, all_around=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_around_for(dim, drawing) is True
        assert declared_chamfer_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(ALL_AROUND_NOTE)
        assert CHAMFER_NOTE in printed
        assert printed.index(CHAMFER_NOTE) < printed.index(ALL_AROUND_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_all_around_composes_with_between(self):
        from kenforma.geometry.dimension import (
            declared_all_around_for,
            declared_between_for,
        )
        from kenforma.geometry.presentation_view import (
            ALL_AROUND_NOTE, BETWEEN_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, between=True, all_around=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_around_for(dim, drawing) is True
        assert declared_between_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(ALL_AROUND_NOTE)
        assert BETWEEN_NOTE in printed
        assert printed.index(BETWEEN_NOTE) < printed.index(ALL_AROUND_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_all_around_composes_with_typical(self):
        from kenforma.geometry.dimension import (
            declared_all_around_for,
            declared_typical_for,
        )
        from kenforma.geometry.presentation_view import (
            ALL_AROUND_NOTE, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, all_around=True, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_around_for(dim, drawing) is True
        assert declared_typical_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert ALL_AROUND_NOTE in printed
        assert printed.index(ALL_AROUND_NOTE) < printed.index(TYPICAL_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_diameter_consumes_declared_all_around(self):
        from kenforma.geometry.dimension import (
            declared_all_around_for,
            sheet_all_around_note,
        )
        from kenforma.geometry.presentation_view import (
            ALL_AROUND_NOTE, CIRCULAR_DIAMETER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, all_around=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_around_for(dim, drawing) is True
        assert sheet_all_around_note() == ALL_AROUND_NOTE
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(ALL_AROUND_NOTE)
        assert printed.count(ALL_AROUND_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diameter_all_around_composes_with_thru(self):
        from kenforma.geometry.dimension import (
            declared_all_around_for,
            declared_thru_for,
        )
        from kenforma.geometry.presentation_view import (
            ALL_AROUND_NOTE, CIRCULAR_DIAMETER_PREFIX, THRU_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, all_around=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_around_for(dim, drawing) is True
        assert declared_thru_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(ALL_AROUND_NOTE)
        assert THRU_NOTE in printed
        assert printed.index(THRU_NOTE) < printed.index(ALL_AROUND_NOTE)
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diametral_consumes_declared_all_around(self):
        from kenforma.geometry.dimension import (
            declared_all_around_for,
            sheet_all_around_note,
        )
        from kenforma.geometry.presentation_view import (
            ALL_AROUND_NOTE, CIRCULAR_DIAMETER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, all_around=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_all_around_for(dim, drawing) is True
        assert sheet_all_around_note() == ALL_AROUND_NOTE
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=4.0)
        assert printed.endswith(ALL_AROUND_NOTE)
        assert printed.count(ALL_AROUND_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_radial_consumes_declared_all_around(self):
        from kenforma.geometry.dimension import (
            declared_all_around_for,
            sheet_all_around_note,
        )
        from kenforma.geometry.presentation_view import (
            ALL_AROUND_NOTE, CIRCULAR_RADIUS_PREFIX,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, all_around=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_all_around_for(dim, drawing) is True
        assert sheet_all_around_note() == ALL_AROUND_NOTE
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert printed.endswith(ALL_AROUND_NOTE)
        assert printed.count(ALL_AROUND_NOTE) == 1

    def test_a_plus_minus_without_all_around_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_all_around_for
        from kenforma.geometry.presentation_view import ALL_AROUND_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_around_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert ALL_AROUND_NOTE not in printed

    def test_linear_dimension_gained_no_all_around_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'all_around' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'all_around' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'all_around' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'all_around' not in names

    def test_a_linear_consumes_declared_all_over(self):
        from kenforma.geometry.dimension import (
            declared_all_over_for,
            sheet_all_over_note,
        )
        from kenforma.geometry.presentation_view import ALL_OVER_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, all_over=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_over_for(dim, drawing) is True
        assert sheet_all_over_note() == ALL_OVER_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(ALL_OVER_NOTE)
        assert printed.count(ALL_OVER_NOTE) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_all_over_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_all_over_for,
            sheet_all_over_note,
        )
        from kenforma.geometry.presentation_view import (
            ALL_OVER_NOTE, REPETITIVE_TIMES,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, all_over=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_over_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_all_over_note() == ALL_OVER_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the all-over glyph (overlay #991).
        assert printed.index('4') < printed.index(ALL_OVER_NOTE)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(ALL_OVER_NOTE)
        assert '±0.100' in printed

    def test_a_linear_all_over_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_all_over_for,
        )
        from kenforma.geometry.presentation_view import ALL_OVER_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, all_over=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_over_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert ALL_OVER_NOTE in printed
        assert printed.count(ALL_OVER_NOTE) == 1

    def test_a_linear_all_over_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_all_over_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import ALL_OVER_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, all_over=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_over_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert ALL_OVER_NOTE in printed
        assert printed.count(ALL_OVER_NOTE) == 1

    def test_a_linear_all_over_composes_with_chamfer(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            declared_all_over_for,
        )
        from kenforma.geometry.presentation_view import (
            ALL_OVER_NOTE, CHAMFER_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, all_over=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_over_for(dim, drawing) is True
        assert declared_chamfer_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(ALL_OVER_NOTE)
        assert CHAMFER_NOTE in printed
        assert printed.index(CHAMFER_NOTE) < printed.index(ALL_OVER_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_all_over_composes_with_all_around(self):
        from kenforma.geometry.dimension import (
            declared_all_around_for,
            declared_all_over_for,
        )
        from kenforma.geometry.presentation_view import (
            ALL_AROUND_NOTE, ALL_OVER_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, all_around=True, all_over=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_over_for(dim, drawing) is True
        assert declared_all_around_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(ALL_OVER_NOTE)
        assert ALL_AROUND_NOTE in printed
        assert printed.index(ALL_AROUND_NOTE) < printed.index(ALL_OVER_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_all_over_composes_with_typical(self):
        from kenforma.geometry.dimension import (
            declared_all_over_for,
            declared_typical_for,
        )
        from kenforma.geometry.presentation_view import (
            ALL_OVER_NOTE, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, all_over=True, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_over_for(dim, drawing) is True
        assert declared_typical_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert ALL_OVER_NOTE in printed
        assert printed.index(ALL_OVER_NOTE) < printed.index(TYPICAL_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_diameter_consumes_declared_all_over(self):
        from kenforma.geometry.dimension import (
            declared_all_over_for,
            sheet_all_over_note,
        )
        from kenforma.geometry.presentation_view import (
            ALL_OVER_NOTE, CIRCULAR_DIAMETER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, all_over=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_over_for(dim, drawing) is True
        assert sheet_all_over_note() == ALL_OVER_NOTE
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(ALL_OVER_NOTE)
        assert printed.count(ALL_OVER_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diameter_all_over_composes_with_thru(self):
        from kenforma.geometry.dimension import (
            declared_all_over_for,
            declared_thru_for,
        )
        from kenforma.geometry.presentation_view import (
            ALL_OVER_NOTE, CIRCULAR_DIAMETER_PREFIX, THRU_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, all_over=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_over_for(dim, drawing) is True
        assert declared_thru_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(ALL_OVER_NOTE)
        assert THRU_NOTE in printed
        assert printed.index(THRU_NOTE) < printed.index(ALL_OVER_NOTE)
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diametral_consumes_declared_all_over(self):
        from kenforma.geometry.dimension import (
            declared_all_over_for,
            sheet_all_over_note,
        )
        from kenforma.geometry.presentation_view import (
            ALL_OVER_NOTE, CIRCULAR_DIAMETER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, all_over=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_all_over_for(dim, drawing) is True
        assert sheet_all_over_note() == ALL_OVER_NOTE
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=4.0)
        assert printed.endswith(ALL_OVER_NOTE)
        assert printed.count(ALL_OVER_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_radial_consumes_declared_all_over(self):
        from kenforma.geometry.dimension import (
            declared_all_over_for,
            sheet_all_over_note,
        )
        from kenforma.geometry.presentation_view import (
            ALL_OVER_NOTE, CIRCULAR_RADIUS_PREFIX,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, all_over=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_all_over_for(dim, drawing) is True
        assert sheet_all_over_note() == ALL_OVER_NOTE
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert printed.endswith(ALL_OVER_NOTE)
        assert printed.count(ALL_OVER_NOTE) == 1

    def test_a_plus_minus_without_all_over_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_all_over_for
        from kenforma.geometry.presentation_view import ALL_OVER_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_all_over_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert ALL_OVER_NOTE not in printed

    def test_linear_dimension_gained_no_all_over_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'all_over' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'all_over' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'all_over' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'all_over' not in names

    def test_a_linear_consumes_declared_envelope(self):
        from kenforma.geometry.dimension import (
            declared_envelope_for,
            sheet_envelope_note,
        )
        from kenforma.geometry.presentation_view import ENVELOPE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, envelope=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_envelope_for(dim, drawing) is True
        assert sheet_envelope_note() == ENVELOPE_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(ENVELOPE_NOTE)
        assert printed.count(ENVELOPE_NOTE) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_envelope_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_envelope_for,
            sheet_envelope_note,
        )
        from kenforma.geometry.presentation_view import (
            ENVELOPE_NOTE, REPETITIVE_TIMES,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, envelope=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_envelope_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_envelope_note() == ENVELOPE_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the envelope glyph (overlay #1038).
        assert printed.index('4') < printed.index(ENVELOPE_NOTE)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(ENVELOPE_NOTE)
        assert '±0.100' in printed

    def test_a_linear_envelope_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_envelope_for,
        )
        from kenforma.geometry.presentation_view import ENVELOPE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, envelope=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_envelope_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert ENVELOPE_NOTE in printed
        assert printed.count(ENVELOPE_NOTE) == 1

    def test_a_linear_envelope_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_envelope_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import ENVELOPE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, envelope=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_envelope_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert ENVELOPE_NOTE in printed
        assert printed.count(ENVELOPE_NOTE) == 1

    def test_a_linear_envelope_composes_with_chamfer(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            declared_envelope_for,
        )
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, ENVELOPE_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, envelope=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_envelope_for(dim, drawing) is True
        assert declared_chamfer_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(ENVELOPE_NOTE)
        assert CHAMFER_NOTE in printed
        assert printed.index(CHAMFER_NOTE) < printed.index(ENVELOPE_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_envelope_composes_with_all_over(self):
        from kenforma.geometry.dimension import (
            declared_all_over_for,
            declared_envelope_for,
        )
        from kenforma.geometry.presentation_view import (
            ALL_OVER_NOTE, ENVELOPE_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, envelope=True, all_over=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_envelope_for(dim, drawing) is True
        assert declared_all_over_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(ALL_OVER_NOTE)
        assert ENVELOPE_NOTE in printed
        assert printed.index(ENVELOPE_NOTE) < printed.index(ALL_OVER_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_envelope_composes_with_typical(self):
        from kenforma.geometry.dimension import (
            declared_envelope_for,
            declared_typical_for,
        )
        from kenforma.geometry.presentation_view import (
            ENVELOPE_NOTE, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, envelope=True, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_envelope_for(dim, drawing) is True
        assert declared_typical_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert ENVELOPE_NOTE in printed
        assert printed.index(ENVELOPE_NOTE) < printed.index(TYPICAL_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_diameter_consumes_declared_envelope(self):
        from kenforma.geometry.dimension import (
            declared_envelope_for,
            sheet_envelope_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, ENVELOPE_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, envelope=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_envelope_for(dim, drawing) is True
        assert sheet_envelope_note() == ENVELOPE_NOTE
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(ENVELOPE_NOTE)
        assert printed.count(ENVELOPE_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diameter_envelope_composes_with_thru(self):
        from kenforma.geometry.dimension import (
            declared_envelope_for,
            declared_thru_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, ENVELOPE_NOTE, THRU_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, envelope=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_envelope_for(dim, drawing) is True
        assert declared_thru_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(ENVELOPE_NOTE)
        assert THRU_NOTE in printed
        assert printed.index(THRU_NOTE) < printed.index(ENVELOPE_NOTE)
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diametral_consumes_declared_envelope(self):
        from kenforma.geometry.dimension import (
            declared_envelope_for,
            sheet_envelope_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, ENVELOPE_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, envelope=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_envelope_for(dim, drawing) is True
        assert sheet_envelope_note() == ENVELOPE_NOTE
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=4.0)
        assert printed.endswith(ENVELOPE_NOTE)
        assert printed.count(ENVELOPE_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_radial_consumes_declared_envelope(self):
        from kenforma.geometry.dimension import (
            declared_envelope_for,
            sheet_envelope_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, ENVELOPE_NOTE,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, envelope=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_envelope_for(dim, drawing) is True
        assert sheet_envelope_note() == ENVELOPE_NOTE
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert printed.endswith(ENVELOPE_NOTE)
        assert printed.count(ENVELOPE_NOTE) == 1

    def test_a_plus_minus_without_envelope_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_envelope_for
        from kenforma.geometry.presentation_view import ENVELOPE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_envelope_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert ENVELOPE_NOTE not in printed

    def test_linear_dimension_gained_no_envelope_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'envelope' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'envelope' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'envelope' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'envelope' not in names

    def test_a_linear_consumes_declared_free_state(self):
        from kenforma.geometry.dimension import (
            declared_free_state_for,
            sheet_free_state_note,
        )
        from kenforma.geometry.presentation_view import FREE_STATE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, free_state=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_free_state_for(dim, drawing) is True
        assert sheet_free_state_note() == FREE_STATE_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(FREE_STATE_NOTE)
        assert printed.count(FREE_STATE_NOTE) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_free_state_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_free_state_for,
            sheet_free_state_note,
        )
        from kenforma.geometry.presentation_view import (
            FREE_STATE_NOTE, REPETITIVE_TIMES,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, free_state=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_free_state_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_free_state_note() == FREE_STATE_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the free-state glyph (overlay #1046).
        assert printed.index('4') < printed.index(FREE_STATE_NOTE)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(FREE_STATE_NOTE)
        assert '±0.100' in printed

    def test_a_linear_free_state_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_free_state_for,
        )
        from kenforma.geometry.presentation_view import FREE_STATE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, free_state=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_free_state_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert FREE_STATE_NOTE in printed
        assert printed.count(FREE_STATE_NOTE) == 1

    def test_a_linear_free_state_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_free_state_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import FREE_STATE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, free_state=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_free_state_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert FREE_STATE_NOTE in printed
        assert printed.count(FREE_STATE_NOTE) == 1

    def test_a_linear_free_state_composes_with_chamfer(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            declared_free_state_for,
        )
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, FREE_STATE_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, free_state=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_free_state_for(dim, drawing) is True
        assert declared_chamfer_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(FREE_STATE_NOTE)
        assert CHAMFER_NOTE in printed
        assert printed.index(CHAMFER_NOTE) < printed.index(FREE_STATE_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_free_state_composes_with_envelope(self):
        from kenforma.geometry.dimension import (
            declared_envelope_for,
            declared_free_state_for,
        )
        from kenforma.geometry.presentation_view import (
            ENVELOPE_NOTE, FREE_STATE_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, envelope=True, free_state=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_free_state_for(dim, drawing) is True
        assert declared_envelope_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(FREE_STATE_NOTE)
        assert ENVELOPE_NOTE in printed
        assert printed.index(ENVELOPE_NOTE) < printed.index(FREE_STATE_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_free_state_composes_with_typical(self):
        from kenforma.geometry.dimension import (
            declared_free_state_for,
            declared_typical_for,
        )
        from kenforma.geometry.presentation_view import (
            FREE_STATE_NOTE, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, free_state=True, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_free_state_for(dim, drawing) is True
        assert declared_typical_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert FREE_STATE_NOTE in printed
        assert printed.index(FREE_STATE_NOTE) < printed.index(TYPICAL_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_diameter_consumes_declared_free_state(self):
        from kenforma.geometry.dimension import (
            declared_free_state_for,
            sheet_free_state_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, FREE_STATE_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, free_state=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_free_state_for(dim, drawing) is True
        assert sheet_free_state_note() == FREE_STATE_NOTE
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(FREE_STATE_NOTE)
        assert printed.count(FREE_STATE_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diameter_free_state_composes_with_thru(self):
        from kenforma.geometry.dimension import (
            declared_free_state_for,
            declared_thru_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, FREE_STATE_NOTE, THRU_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, free_state=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_free_state_for(dim, drawing) is True
        assert declared_thru_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(FREE_STATE_NOTE)
        assert THRU_NOTE in printed
        assert printed.index(THRU_NOTE) < printed.index(FREE_STATE_NOTE)
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diametral_consumes_declared_free_state(self):
        from kenforma.geometry.dimension import (
            declared_free_state_for,
            sheet_free_state_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, FREE_STATE_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, free_state=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_free_state_for(dim, drawing) is True
        assert sheet_free_state_note() == FREE_STATE_NOTE
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=4.0)
        assert printed.endswith(FREE_STATE_NOTE)
        assert printed.count(FREE_STATE_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_radial_consumes_declared_free_state(self):
        from kenforma.geometry.dimension import (
            declared_free_state_for,
            sheet_free_state_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, FREE_STATE_NOTE,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, free_state=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_free_state_for(dim, drawing) is True
        assert sheet_free_state_note() == FREE_STATE_NOTE
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert printed.endswith(FREE_STATE_NOTE)
        assert printed.count(FREE_STATE_NOTE) == 1

    def test_a_plus_minus_without_free_state_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_free_state_for
        from kenforma.geometry.presentation_view import FREE_STATE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_free_state_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert FREE_STATE_NOTE not in printed

    def test_linear_dimension_gained_no_free_state_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'free_state' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'free_state' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'free_state' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'free_state' not in names

    def test_a_linear_consumes_declared_projected(self):
        from kenforma.geometry.dimension import (
            declared_projected_for,
            sheet_projected_note,
        )
        from kenforma.geometry.presentation_view import PROJECTED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, projected=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_projected_for(dim, drawing) is True
        assert sheet_projected_note() == PROJECTED_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(PROJECTED_NOTE)
        assert printed.count(PROJECTED_NOTE) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_projected_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_projected_for,
            sheet_projected_note,
        )
        from kenforma.geometry.presentation_view import (
            PROJECTED_NOTE, REPETITIVE_TIMES,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, projected=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_projected_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_projected_note() == PROJECTED_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the projected glyph (overlay #1052).
        assert printed.index('4') < printed.index(PROJECTED_NOTE)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(PROJECTED_NOTE)
        assert '±0.100' in printed

    def test_a_linear_projected_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_projected_for,
        )
        from kenforma.geometry.presentation_view import PROJECTED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, projected=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_projected_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert PROJECTED_NOTE in printed
        assert printed.count(PROJECTED_NOTE) == 1

    def test_a_linear_projected_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_projected_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import PROJECTED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, projected=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_projected_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert PROJECTED_NOTE in printed
        assert printed.count(PROJECTED_NOTE) == 1

    def test_a_linear_projected_composes_with_chamfer(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            declared_projected_for,
        )
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, PROJECTED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, projected=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_projected_for(dim, drawing) is True
        assert declared_chamfer_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(PROJECTED_NOTE)
        assert CHAMFER_NOTE in printed
        assert printed.index(CHAMFER_NOTE) < printed.index(PROJECTED_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_projected_composes_with_free_state(self):
        from kenforma.geometry.dimension import (
            declared_free_state_for,
            declared_projected_for,
        )
        from kenforma.geometry.presentation_view import (
            FREE_STATE_NOTE, PROJECTED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, free_state=True, projected=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_projected_for(dim, drawing) is True
        assert declared_free_state_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(PROJECTED_NOTE)
        assert FREE_STATE_NOTE in printed
        assert printed.index(FREE_STATE_NOTE) < printed.index(PROJECTED_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_projected_composes_with_typical(self):
        from kenforma.geometry.dimension import (
            declared_projected_for,
            declared_typical_for,
        )
        from kenforma.geometry.presentation_view import (
            PROJECTED_NOTE, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, projected=True, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_projected_for(dim, drawing) is True
        assert declared_typical_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert PROJECTED_NOTE in printed
        assert printed.index(PROJECTED_NOTE) < printed.index(TYPICAL_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_diameter_consumes_declared_projected(self):
        from kenforma.geometry.dimension import (
            declared_projected_for,
            sheet_projected_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, PROJECTED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, projected=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_projected_for(dim, drawing) is True
        assert sheet_projected_note() == PROJECTED_NOTE
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(PROJECTED_NOTE)
        assert printed.count(PROJECTED_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diameter_projected_composes_with_thru(self):
        from kenforma.geometry.dimension import (
            declared_projected_for,
            declared_thru_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, PROJECTED_NOTE, THRU_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, projected=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_projected_for(dim, drawing) is True
        assert declared_thru_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(PROJECTED_NOTE)
        assert THRU_NOTE in printed
        assert printed.index(THRU_NOTE) < printed.index(PROJECTED_NOTE)
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diametral_consumes_declared_projected(self):
        from kenforma.geometry.dimension import (
            declared_projected_for,
            sheet_projected_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, PROJECTED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, projected=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_projected_for(dim, drawing) is True
        assert sheet_projected_note() == PROJECTED_NOTE
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=4.0)
        assert printed.endswith(PROJECTED_NOTE)
        assert printed.count(PROJECTED_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_radial_consumes_declared_projected(self):
        from kenforma.geometry.dimension import (
            declared_projected_for,
            sheet_projected_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, PROJECTED_NOTE,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, projected=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_projected_for(dim, drawing) is True
        assert sheet_projected_note() == PROJECTED_NOTE
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert printed.endswith(PROJECTED_NOTE)
        assert printed.count(PROJECTED_NOTE) == 1

    def test_a_plus_minus_without_projected_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_projected_for
        from kenforma.geometry.presentation_view import PROJECTED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_projected_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert PROJECTED_NOTE not in printed

    def test_linear_dimension_gained_no_projected_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'projected' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'projected' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'projected' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'projected' not in names

    def test_a_linear_consumes_declared_independency(self):
        from kenforma.geometry.dimension import (
            declared_independency_for,
            sheet_independency_note,
        )
        from kenforma.geometry.presentation_view import INDEPENDENCY_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, independency=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_independency_for(dim, drawing) is True
        assert sheet_independency_note() == INDEPENDENCY_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(INDEPENDENCY_NOTE)
        assert printed.count(INDEPENDENCY_NOTE) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_independency_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_independency_for,
            sheet_independency_note,
        )
        from kenforma.geometry.presentation_view import (
            INDEPENDENCY_NOTE, REPETITIVE_TIMES,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, independency=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_independency_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_independency_note() == INDEPENDENCY_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the independency glyph (overlay #1057).
        assert printed.index('4') < printed.index(INDEPENDENCY_NOTE)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(INDEPENDENCY_NOTE)
        assert '±0.100' in printed

    def test_a_linear_independency_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_independency_for,
        )
        from kenforma.geometry.presentation_view import INDEPENDENCY_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, independency=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_independency_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert INDEPENDENCY_NOTE in printed
        assert printed.count(INDEPENDENCY_NOTE) == 1

    def test_a_linear_independency_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_independency_for,
            declared_reference_for,
        )
        from kenforma.geometry.presentation_view import INDEPENDENCY_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, independency=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_independency_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert INDEPENDENCY_NOTE in printed
        assert printed.count(INDEPENDENCY_NOTE) == 1

    def test_a_linear_independency_composes_with_chamfer(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            declared_independency_for,
        )
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, INDEPENDENCY_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, independency=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_independency_for(dim, drawing) is True
        assert declared_chamfer_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(INDEPENDENCY_NOTE)
        assert CHAMFER_NOTE in printed
        assert printed.index(CHAMFER_NOTE) < printed.index(INDEPENDENCY_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_independency_composes_with_projected(self):
        from kenforma.geometry.dimension import (
            declared_independency_for,
            declared_projected_for,
        )
        from kenforma.geometry.presentation_view import (
            INDEPENDENCY_NOTE, PROJECTED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, projected=True, independency=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_independency_for(dim, drawing) is True
        assert declared_projected_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(INDEPENDENCY_NOTE)
        assert PROJECTED_NOTE in printed
        assert printed.index(PROJECTED_NOTE) < printed.index(INDEPENDENCY_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_independency_composes_with_typical(self):
        from kenforma.geometry.dimension import (
            declared_independency_for,
            declared_typical_for,
        )
        from kenforma.geometry.presentation_view import (
            INDEPENDENCY_NOTE, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, independency=True, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_independency_for(dim, drawing) is True
        assert declared_typical_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert INDEPENDENCY_NOTE in printed
        assert printed.index(INDEPENDENCY_NOTE) < printed.index(TYPICAL_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_diameter_consumes_declared_independency(self):
        from kenforma.geometry.dimension import (
            declared_independency_for,
            sheet_independency_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, INDEPENDENCY_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, independency=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_independency_for(dim, drawing) is True
        assert sheet_independency_note() == INDEPENDENCY_NOTE
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(INDEPENDENCY_NOTE)
        assert printed.count(INDEPENDENCY_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diameter_independency_composes_with_thru(self):
        from kenforma.geometry.dimension import (
            declared_independency_for,
            declared_thru_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, INDEPENDENCY_NOTE, THRU_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, independency=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_independency_for(dim, drawing) is True
        assert declared_thru_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(INDEPENDENCY_NOTE)
        assert THRU_NOTE in printed
        assert printed.index(THRU_NOTE) < printed.index(INDEPENDENCY_NOTE)
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diametral_consumes_declared_independency(self):
        from kenforma.geometry.dimension import (
            declared_independency_for,
            sheet_independency_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, INDEPENDENCY_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, independency=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_independency_for(dim, drawing) is True
        assert sheet_independency_note() == INDEPENDENCY_NOTE
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=4.0)
        assert printed.endswith(INDEPENDENCY_NOTE)
        assert printed.count(INDEPENDENCY_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_radial_consumes_declared_independency(self):
        from kenforma.geometry.dimension import (
            declared_independency_for,
            sheet_independency_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, INDEPENDENCY_NOTE,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, independency=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_independency_for(dim, drawing) is True
        assert sheet_independency_note() == INDEPENDENCY_NOTE
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert printed.endswith(INDEPENDENCY_NOTE)
        assert printed.count(INDEPENDENCY_NOTE) == 1

    def test_a_plus_minus_without_independency_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_independency_for
        from kenforma.geometry.presentation_view import INDEPENDENCY_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_independency_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert INDEPENDENCY_NOTE not in printed

    def test_linear_dimension_gained_no_independency_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'independency' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'independency' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'independency' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'independency' not in names

    def test_a_linear_consumes_declared_unequally_disposed_sheet_note(self):
        from kenforma.geometry.dimension import (
            declared_unequally_disposed_for,
            sheet_unequally_disposed_note,
        )
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is True
        assert sheet_unequally_disposed_note() == UNEQUALLY_DISPOSED_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(UNEQUALLY_DISPOSED_NOTE)
        assert printed.count(UNEQUALLY_DISPOSED_NOTE) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_unequally_disposed_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_unequally_disposed_for,
            sheet_unequally_disposed_note,
        )
        from kenforma.geometry.presentation_view import (
            REPETITIVE_TIMES, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, unequally_disposed=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_unequally_disposed_note() == UNEQUALLY_DISPOSED_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        # nX stays outside the unequally-disposed glyph (overlay #1076).
        assert printed.index('4') < printed.index(UNEQUALLY_DISPOSED_NOTE)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(UNEQUALLY_DISPOSED_NOTE)
        assert '±0.100' in printed

    def test_a_linear_unequally_disposed_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_unequally_disposed_for,
        )
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, unequally_disposed=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert UNEQUALLY_DISPOSED_NOTE in printed
        assert printed.count(UNEQUALLY_DISPOSED_NOTE) == 1

    def test_a_linear_unequally_disposed_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_reference_for,
            declared_unequally_disposed_for,
        )
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, unequally_disposed=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert UNEQUALLY_DISPOSED_NOTE in printed
        assert printed.count(UNEQUALLY_DISPOSED_NOTE) == 1

    def test_a_linear_unequally_disposed_composes_with_chamfer(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            declared_unequally_disposed_for,
        )
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, unequally_disposed=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is True
        assert declared_chamfer_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(UNEQUALLY_DISPOSED_NOTE)
        assert CHAMFER_NOTE in printed
        assert printed.index(CHAMFER_NOTE) < printed.index(
            UNEQUALLY_DISPOSED_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_unequally_disposed_composes_with_independency(self):
        from kenforma.geometry.dimension import (
            declared_independency_for,
            declared_unequally_disposed_for,
        )
        from kenforma.geometry.presentation_view import (
            INDEPENDENCY_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, independency=True, unequally_disposed=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is True
        assert declared_independency_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(UNEQUALLY_DISPOSED_NOTE)
        assert INDEPENDENCY_NOTE in printed
        assert printed.index(INDEPENDENCY_NOTE) < printed.index(
            UNEQUALLY_DISPOSED_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_unequally_disposed_composes_with_typical(self):
        from kenforma.geometry.dimension import (
            declared_typical_for,
            declared_unequally_disposed_for,
        )
        from kenforma.geometry.presentation_view import (
            TYPICAL_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed=True, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is True
        assert declared_typical_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert UNEQUALLY_DISPOSED_NOTE in printed
        assert printed.index(UNEQUALLY_DISPOSED_NOTE) < printed.index(
            TYPICAL_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_diameter_consumes_declared_unequally_disposed(self):
        from kenforma.geometry.dimension import (
            declared_unequally_disposed_for,
            sheet_unequally_disposed_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, unequally_disposed=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is True
        assert sheet_unequally_disposed_note() == UNEQUALLY_DISPOSED_NOTE
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(UNEQUALLY_DISPOSED_NOTE)
        assert printed.count(UNEQUALLY_DISPOSED_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diameter_unequally_disposed_composes_with_thru(self):
        from kenforma.geometry.dimension import (
            declared_thru_for,
            declared_unequally_disposed_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, THRU_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, unequally_disposed=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is True
        assert declared_thru_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(UNEQUALLY_DISPOSED_NOTE)
        assert THRU_NOTE in printed
        assert printed.index(THRU_NOTE) < printed.index(
            UNEQUALLY_DISPOSED_NOTE)
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diametral_consumes_declared_unequally_disposed(self):
        from kenforma.geometry.dimension import (
            declared_unequally_disposed_for,
            sheet_unequally_disposed_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, unequally_disposed=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is True
        assert sheet_unequally_disposed_note() == UNEQUALLY_DISPOSED_NOTE
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=4.0)
        assert printed.endswith(UNEQUALLY_DISPOSED_NOTE)
        assert printed.count(UNEQUALLY_DISPOSED_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_radial_consumes_declared_unequally_disposed(self):
        from kenforma.geometry.dimension import (
            declared_unequally_disposed_for,
            sheet_unequally_disposed_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, UNEQUALLY_DISPOSED_NOTE,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, unequally_disposed=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is True
        assert sheet_unequally_disposed_note() == UNEQUALLY_DISPOSED_NOTE
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert printed.endswith(UNEQUALLY_DISPOSED_NOTE)
        assert printed.count(UNEQUALLY_DISPOSED_NOTE) == 1

    def test_a_plus_minus_without_unequally_disposed_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_unequally_disposed_for
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert UNEQUALLY_DISPOSED_NOTE not in printed

    def test_linear_dimension_gained_no_unequally_disposed_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'unequally_disposed' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'unequally_disposed' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'unequally_disposed' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'unequally_disposed' not in names

    def test_a_linear_consumes_declared_unequally_disposed_offset_sheet_note(
            self):
        from kenforma.geometry.dimension import (
            declared_unequally_disposed_for,
            declared_unequally_disposed_offset_for,
            sheet_unequally_disposed_note,
            sheet_unequally_disposed_offset_note,
        )
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed_offset=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_for(dim, drawing) is True
        assert declared_unequally_disposed_offset_for(
            dim, drawing) == pytest.approx(0.1)
        assert sheet_unequally_disposed_note() == UNEQUALLY_DISPOSED_NOTE
        assert sheet_unequally_disposed_offset_note(0.1) == ' 0.100'
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(f'{UNEQUALLY_DISPOSED_NOTE} 0.100')
        assert printed.count(UNEQUALLY_DISPOSED_NOTE) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_offset_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_unequally_disposed_offset_for,
            sheet_unequally_disposed_offset_note,
        )
        from kenforma.geometry.presentation_view import (
            REPETITIVE_TIMES, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4,
            unequally_disposed_offset=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_offset_for(
            dim, drawing) == pytest.approx(0.1)
        assert declared_places_for(dim, drawing) == 4
        assert sheet_unequally_disposed_offset_note(0.1) == ' 0.100'
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        amount = f'{UNEQUALLY_DISPOSED_NOTE} 0.100'
        assert printed.index('4') < printed.index(amount)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(amount)
        assert '±0.100' in printed

    def test_a_linear_offset_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_unequally_disposed_offset_for,
        )
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, unequally_disposed_offset=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_offset_for(
            dim, drawing) == pytest.approx(0.1)
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert f'{UNEQUALLY_DISPOSED_NOTE} 0.100' in printed
        assert printed.count(UNEQUALLY_DISPOSED_NOTE) == 1

    def test_a_linear_offset_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_reference_for,
            declared_unequally_disposed_offset_for,
        )
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, unequally_disposed_offset=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_offset_for(
            dim, drawing) == pytest.approx(0.1)
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert f'{UNEQUALLY_DISPOSED_NOTE} 0.100' in printed
        assert printed.count(UNEQUALLY_DISPOSED_NOTE) == 1

    def test_a_linear_offset_composes_with_chamfer(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            declared_unequally_disposed_offset_for,
        )
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True,
            unequally_disposed_offset=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_offset_for(
            dim, drawing) == pytest.approx(0.1)
        assert declared_chamfer_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        amount = f'{UNEQUALLY_DISPOSED_NOTE} 0.100'
        assert printed.endswith(amount)
        assert CHAMFER_NOTE in printed
        assert printed.index(CHAMFER_NOTE) < printed.index(amount)
        assert '5.000 ±0.100' in printed

    def test_a_linear_offset_composes_with_independency(self):
        from kenforma.geometry.dimension import (
            declared_independency_for,
            declared_unequally_disposed_offset_for,
        )
        from kenforma.geometry.presentation_view import (
            INDEPENDENCY_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, independency=True,
            unequally_disposed_offset=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_offset_for(
            dim, drawing) == pytest.approx(0.1)
        assert declared_independency_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        amount = f'{UNEQUALLY_DISPOSED_NOTE} 0.100'
        assert printed.endswith(amount)
        assert INDEPENDENCY_NOTE in printed
        assert printed.index(INDEPENDENCY_NOTE) < printed.index(amount)
        assert '5.000 ±0.100' in printed

    def test_a_linear_offset_composes_with_typical(self):
        from kenforma.geometry.dimension import (
            declared_typical_for,
            declared_unequally_disposed_offset_for,
        )
        from kenforma.geometry.presentation_view import (
            TYPICAL_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed_offset=0.1 * mm,
            typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_offset_for(
            dim, drawing) == pytest.approx(0.1)
        assert declared_typical_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        amount = f'{UNEQUALLY_DISPOSED_NOTE} 0.100'
        assert printed.endswith(TYPICAL_NOTE)
        assert amount in printed
        assert printed.index(amount) < printed.index(TYPICAL_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_offset_composes_with_translation(self):
        from kenforma.geometry.dimension import (
            declared_translation_for,
            declared_unequally_disposed_offset_for,
        )
        from kenforma.geometry.presentation_view import (
            TRANSLATION_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed_offset=0.1 * mm,
            translation=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_offset_for(
            dim, drawing) == pytest.approx(0.1)
        assert declared_translation_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        amount = f'{UNEQUALLY_DISPOSED_NOTE} 0.100'
        assert printed.endswith(TRANSLATION_NOTE)
        assert amount in printed
        assert printed.index(amount) < printed.index(TRANSLATION_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_diameter_consumes_declared_unequally_disposed_offset(self):
        from kenforma.geometry.dimension import (
            declared_unequally_disposed_offset_for,
            sheet_unequally_disposed_offset_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, unequally_disposed_offset=0.1 * mm)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_offset_for(
            dim, drawing) == pytest.approx(0.1)
        assert sheet_unequally_disposed_offset_note(0.1) == ' 0.100'
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(f'{UNEQUALLY_DISPOSED_NOTE} 0.100')
        assert printed.count(UNEQUALLY_DISPOSED_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diameter_offset_composes_with_thru(self):
        from kenforma.geometry.dimension import (
            declared_thru_for,
            declared_unequally_disposed_offset_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, THRU_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True,
            unequally_disposed_offset=0.1 * mm)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_offset_for(
            dim, drawing) == pytest.approx(0.1)
        assert declared_thru_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        amount = f'{UNEQUALLY_DISPOSED_NOTE} 0.100'
        assert printed.endswith(amount)
        assert THRU_NOTE in printed
        assert printed.index(THRU_NOTE) < printed.index(amount)
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diametral_consumes_declared_unequally_disposed_offset(self):
        from kenforma.geometry.dimension import (
            declared_unequally_disposed_offset_for,
            sheet_unequally_disposed_offset_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, unequally_disposed_offset=0.1 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_unequally_disposed_offset_for(
            dim, drawing) == pytest.approx(0.1)
        assert sheet_unequally_disposed_offset_note(0.1) == ' 0.100'
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=4.0)
        assert printed.endswith(f'{UNEQUALLY_DISPOSED_NOTE} 0.100')
        assert printed.count(UNEQUALLY_DISPOSED_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_radial_consumes_declared_unequally_disposed_offset(self):
        from kenforma.geometry.dimension import (
            declared_unequally_disposed_offset_for,
            sheet_unequally_disposed_offset_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, UNEQUALLY_DISPOSED_NOTE,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm,
            unequally_disposed_offset=0.1 * mm)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_unequally_disposed_offset_for(
            dim, drawing) == pytest.approx(0.1)
        assert sheet_unequally_disposed_offset_note(0.1) == ' 0.100'
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert printed.endswith(f'{UNEQUALLY_DISPOSED_NOTE} 0.100')
        assert printed.count(UNEQUALLY_DISPOSED_NOTE) == 1

    def test_a_zero_offset_letters_unilateral_inside(self):
        from kenforma.geometry.dimension import (
            declared_unequally_disposed_offset_for,
            sheet_unequally_disposed_offset_note,
        )
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed_offset=0.0)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_offset_for(
            dim, drawing) == pytest.approx(0.0)
        assert sheet_unequally_disposed_offset_note(0.0) == ' 0.000'
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(f'{UNEQUALLY_DISPOSED_NOTE} 0.000')

    def test_a_plus_minus_without_offset_keeps_the_glyph_only(self):
        from kenforma.geometry.dimension import (
            declared_unequally_disposed_offset_for,
        )
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unequally_disposed_offset_for(dim, drawing) is None
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(UNEQUALLY_DISPOSED_NOTE)
        assert f'{UNEQUALLY_DISPOSED_NOTE} 0.100' not in printed

    def test_linear_dimension_gained_no_unequally_disposed_offset_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'unequally_disposed_offset' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'unequally_disposed_offset' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'unequally_disposed_offset' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'unequally_disposed_offset' not in names

    def test_a_linear_consumes_declared_translation_sheet_note(self):
        from kenforma.geometry.dimension import (
            declared_translation_for,
            sheet_translation_note,
        )
        from kenforma.geometry.presentation_view import TRANSLATION_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, translation=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_translation_for(dim, drawing) is True
        assert sheet_translation_note() == TRANSLATION_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TRANSLATION_NOTE)
        assert printed.count(TRANSLATION_NOTE) == 1
        assert '5.000 ±0.100' in printed

    def test_a_linear_translation_keeps_notes_after(self):
        from kenforma.geometry.dimension import (
            declared_places_for,
            declared_translation_for,
            sheet_translation_note,
        )
        from kenforma.geometry.presentation_view import (
            REPETITIVE_TIMES, TRANSLATION_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, translation=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_translation_for(dim, drawing) is True
        assert declared_places_for(dim, drawing) == 4
        assert sheet_translation_note() == TRANSLATION_NOTE
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.index('4') < printed.index(TRANSLATION_NOTE)
        assert printed.startswith(f'4{REPETITIVE_TIMES} ')
        assert printed.endswith(TRANSLATION_NOTE)
        assert '±0.100' in printed

    def test_a_linear_translation_sits_inside_basic_box(self):
        from kenforma.geometry.dimension import (
            declared_basic_for,
            declared_translation_for,
        )
        from kenforma.geometry.presentation_view import TRANSLATION_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, translation=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_translation_for(dim, drawing) is True
        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert TRANSLATION_NOTE in printed
        assert printed.count(TRANSLATION_NOTE) == 1

    def test_a_linear_translation_sits_inside_reference_parentheses(self):
        from kenforma.geometry.dimension import (
            declared_reference_for,
            declared_translation_for,
        )
        from kenforma.geometry.presentation_view import TRANSLATION_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True, translation=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_translation_for(dim, drawing) is True
        assert declared_reference_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('(')
        assert printed.endswith(')')
        assert TRANSLATION_NOTE in printed
        assert printed.count(TRANSLATION_NOTE) == 1

    def test_a_linear_translation_composes_with_chamfer(self):
        from kenforma.geometry.dimension import (
            declared_chamfer_for,
            declared_translation_for,
        )
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, TRANSLATION_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, translation=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_translation_for(dim, drawing) is True
        assert declared_chamfer_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TRANSLATION_NOTE)
        assert CHAMFER_NOTE in printed
        assert printed.index(CHAMFER_NOTE) < printed.index(TRANSLATION_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_translation_composes_with_offset(self):
        from kenforma.geometry.dimension import (
            declared_translation_for,
            declared_unequally_disposed_offset_for,
        )
        from kenforma.geometry.presentation_view import (
            TRANSLATION_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed_offset=0.1 * mm,
            translation=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_translation_for(dim, drawing) is True
        assert declared_unequally_disposed_offset_for(
            dim, drawing) == pytest.approx(0.1)
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        amount = f'{UNEQUALLY_DISPOSED_NOTE} 0.100'
        assert printed.endswith(TRANSLATION_NOTE)
        assert amount in printed
        assert printed.index(amount) < printed.index(TRANSLATION_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_translation_composes_with_typical(self):
        from kenforma.geometry.dimension import (
            declared_translation_for,
            declared_typical_for,
        )
        from kenforma.geometry.presentation_view import (
            TRANSLATION_NOTE, TYPICAL_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, translation=True, typical=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_translation_for(dim, drawing) is True
        assert declared_typical_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TYPICAL_NOTE)
        assert TRANSLATION_NOTE in printed
        assert printed.index(TRANSLATION_NOTE) < printed.index(TYPICAL_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_diameter_consumes_declared_translation(self):
        from kenforma.geometry.dimension import (
            declared_translation_for,
            sheet_translation_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, TRANSLATION_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, translation=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_translation_for(dim, drawing) is True
        assert sheet_translation_note() == TRANSLATION_NOTE
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TRANSLATION_NOTE)
        assert printed.count(TRANSLATION_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diameter_translation_composes_with_thru(self):
        from kenforma.geometry.dimension import (
            declared_thru_for,
            declared_translation_for,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, THRU_NOTE, TRANSLATION_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, translation=True)
        drawing = _drawing(part)
        dim = _diameter(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_translation_for(dim, drawing) is True
        assert declared_thru_for(dim, drawing) is True
        printed = dim._format_value(8.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(TRANSLATION_NOTE)
        assert THRU_NOTE in printed
        assert printed.index(THRU_NOTE) < printed.index(TRANSLATION_NOTE)
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_diametral_consumes_declared_translation(self):
        from kenforma.geometry.dimension import (
            declared_translation_for,
            sheet_translation_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, TRANSLATION_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, translation=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', DiametralDimension)
        dim.tolerance = BilateralTol(0.1)
        drawing.annotate(dim)

        assert declared_translation_for(dim, drawing) is True
        assert sheet_translation_note() == TRANSLATION_NOTE
        _geom, printed = _resolve_circular(dim, drawing, radius_mm=4.0)
        assert printed.endswith(TRANSLATION_NOTE)
        assert printed.count(TRANSLATION_NOTE) == 1
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert '8.000 ±0.100' in printed

    def test_a_radial_consumes_declared_translation(self):
        from kenforma.geometry.dimension import (
            declared_translation_for,
            sheet_translation_note,
        )
        from kenforma.geometry.presentation_view import (
            CIRCULAR_RADIUS_PREFIX, TRANSLATION_NOTE,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, translation=True)
        drawing = _drawing(part)
        dim = _circular(drawing, part, 'Boss1.top', RadialDimension)
        drawing.annotate(dim)

        assert declared_translation_for(dim, drawing) is True
        assert sheet_translation_note() == TRANSLATION_NOTE
        assert dim._prefix('svg') == CIRCULAR_RADIUS_PREFIX
        _geom, printed = _resolve_circular(dim, drawing)
        assert printed.startswith(CIRCULAR_RADIUS_PREFIX)
        assert printed.endswith(TRANSLATION_NOTE)
        assert printed.count(TRANSLATION_NOTE) == 1

    def test_a_plus_minus_without_translation_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_translation_for
        from kenforma.geometry.presentation_view import TRANSLATION_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_translation_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert TRANSLATION_NOTE not in printed

    def test_linear_dimension_gained_no_translation_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'translation' not in names
        names = [item.name for item in fields(DiameterDimension)]
        assert 'translation' not in names
        names = [item.name for item in fields(DiametralDimension)]
        assert 'translation' not in names
        names = [item.name for item in fields(RadialDimension)]
        assert 'translation' not in names

    def test_a_linear_consumes_declared_unit_basis(self):
        from kenforma.geometry.dimension import declared_unit_basis_for
        from kenforma.geometry.presentation_view import UNIT_BASIS_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unit_basis=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unit_basis_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(UNIT_BASIS_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_unit_basis_keeps_notes_after(self):
        from kenforma.geometry.dimension import declared_unit_basis_for
        from kenforma.geometry.presentation_view import (
            AVERAGE_NOTE, UNIT_BASIS_NOTE,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unit_basis=True, average=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unit_basis_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('5.000')
        assert UNIT_BASIS_NOTE in printed
        assert printed.endswith(AVERAGE_NOTE)
        assert printed.index(UNIT_BASIS_NOTE) < printed.index(AVERAGE_NOTE)

    def test_a_plain_linear_does_not_invent_unit_basis(self):
        from kenforma.geometry.dimension import declared_unit_basis_for
        from kenforma.geometry.presentation_view import UNIT_BASIS_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unit_basis_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert UNIT_BASIS_NOTE not in printed

    def test_a_plus_minus_without_unit_basis_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_unit_basis_for
        from kenforma.geometry.presentation_view import UNIT_BASIS_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_unit_basis_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert UNIT_BASIS_NOTE not in printed

    def test_linear_dimension_gained_no_unit_basis_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'unit_basis' not in names

    def test_a_linear_consumes_declared_average(self):
        from kenforma.geometry.dimension import declared_average_for
        from kenforma.geometry.presentation_view import AVERAGE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, average=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_average_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(AVERAGE_NOTE)
        assert '5.000 ±0.100' in printed

    def test_a_linear_average_keeps_notes_after(self):
        from kenforma.geometry.dimension import declared_average_for
        from kenforma.geometry.presentation_view import AVERAGE_NOTE, MMC_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, average=True, mmc=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_average_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('5.000')
        assert AVERAGE_NOTE in printed
        assert printed.endswith(MMC_NOTE)
        assert printed.index(AVERAGE_NOTE) < printed.index(MMC_NOTE)

    def test_a_plain_linear_does_not_invent_average(self):
        from kenforma.geometry.dimension import declared_average_for
        from kenforma.geometry.presentation_view import AVERAGE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_average_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert AVERAGE_NOTE not in printed

    def test_a_plus_minus_without_average_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_average_for
        from kenforma.geometry.presentation_view import AVERAGE_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_average_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert AVERAGE_NOTE not in printed

    def test_linear_dimension_gained_no_average_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'average' not in names

    def test_a_linear_consumes_declared_mmc(self):
        from kenforma.geometry.dimension import declared_mmc_for
        from kenforma.geometry.presentation_view import MMC_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            mmc=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_mmc_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(MMC_NOTE)
        assert '5.000' in printed

    def test_a_linear_consumes_declared_lmc(self):
        from kenforma.geometry.dimension import declared_lmc_for
        from kenforma.geometry.presentation_view import LMC_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            lmc=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_lmc_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.endswith(LMC_NOTE)
        assert '5.000' in printed

    def test_a_plain_linear_does_not_invent_mmc(self):
        from kenforma.geometry.dimension import declared_mmc_for, declared_lmc_for
        from kenforma.geometry.presentation_view import MMC_NOTE, LMC_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_mmc_for(dim, drawing) is False
        assert declared_lmc_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert MMC_NOTE not in printed
        assert LMC_NOTE not in printed

    def test_a_linear_consumes_declared_diametral(self):
        from kenforma.geometry.dimension import declared_diametral_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            diametral=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_diametral_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert printed.count(CIRCULAR_DIAMETER_PREFIX) == 1
        assert '5.000' in printed

    def test_a_plain_linear_does_not_invent_diametral(self):
        from kenforma.geometry.dimension import declared_diametral_for
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX,
        )
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_diametral_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert CIRCULAR_DIAMETER_PREFIX not in printed

    def test_a_linear_consumes_declared_arrows_outside(self):
        from kenforma.geometry.dimension import declared_arrows_outside_for

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            arrows_outside=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_arrows_outside_for(dim, drawing) is True

    def test_a_plain_linear_does_not_invent_arrows_outside(self):
        from kenforma.geometry.dimension import declared_arrows_outside_for

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_arrows_outside_for(dim, drawing) is False

    def test_a_linear_consumes_declared_limit(self):
        from kenforma.geometry.dimension import declared_limit_for
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, limit=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_limit_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed == '5.100-4.900'
        assert '±' not in printed
        assert '5.000' not in printed

    def test_a_linear_limit_stack_keeps_notes_after(self):
        from kenforma.geometry.dimension import declared_limit_for
        from kenforma.geometry.presentation_view import MMC_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, limit=True, mmc=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_limit_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('5.100-4.900')
        assert printed.endswith(MMC_NOTE)
        assert '±' not in printed

    def test_a_plain_linear_does_not_invent_a_limit_stack(self):
        from kenforma.geometry.dimension import declared_limit_for
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_limit_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '5.100-4.900' not in printed
        assert '±' in printed

    def test_a_plus_minus_without_limit_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_limit_for
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_limit_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed
        assert '5.100-4.900' not in printed

    def test_linear_dimension_gained_no_limit_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'limit' not in names

    def test_a_linear_consumes_declared_not_to_scale(self):
        from kenforma.geometry.dimension import declared_not_to_scale_for
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, not_to_scale=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_not_to_scale_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '5.000 ±0.100' in printed
        assert '±' in printed

    def test_a_linear_not_to_scale_keeps_notes_after(self):
        from kenforma.geometry.dimension import declared_not_to_scale_for
        from kenforma.geometry.presentation_view import MMC_NOTE
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, not_to_scale=True, mmc=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_not_to_scale_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('5.000')
        assert printed.endswith(MMC_NOTE)
        assert '±0.100' in printed

    def test_a_plain_linear_does_not_invent_an_underline(self):
        from kenforma.geometry.dimension import declared_not_to_scale_for
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_not_to_scale_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±' in printed

    def test_a_plus_minus_without_not_to_scale_keeps_the_glyph(self):
        from kenforma.geometry.dimension import declared_not_to_scale_for
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_not_to_scale_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert '±0.100' in printed

    def test_linear_dimension_gained_no_not_to_scale_field(self):
        from dataclasses import fields

        names = [item.name for item in fields(LinearDimension)]
        assert 'not_to_scale' not in names

    def test_a_linear_consumes_declared_basic(self):
        from kenforma.geometry.dimension import declared_basic_for
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True)
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_basic_for(dim, drawing) is True
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith('[')
        assert printed.endswith(']')
        assert '5.000' in printed

    def test_a_plain_linear_does_not_invent_a_ted_box(self):
        from kenforma.geometry.dimension import declared_basic_for
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _plate_with_thickness()
        drawing = _drawing(part)
        dim = _linear(drawing, part, 'Boss1.top', 'Boss1.bottom')
        drawing.annotate(dim)

        assert declared_basic_for(dim, drawing) is False
        printed = dim._format_value(5.0, BilateralTol(0.1), drawing=drawing)
        assert not printed.startswith('[')


class TestPresentationPlacements:
    """First presentation-PMI placement consume."""

    def test_a_drawing_with_no_parts_lists_none(self):
        assert Drawing(sheet=Sheet.B()).presentation_placements() == ()

    def test_a_part_that_declares_nothing_lists_none(self):
        assert _drawing(_plate()).presentation_placements() == ()

    def test_a_height_dimension_is_the_derived_placement(self):
        part = _plate_with_thickness()
        drawing = _drawing(part)
        expected = placement_for_dimension(part, part.dimensions[0])

        ((record, placement),) = drawing.presentation_placements()
        assert record is part.dimensions[0]
        assert isinstance(placement, PresentationPlacement)
        assert placement == expected
        assert placement.origin[2] == pytest.approx(5.0)
        assert placement.text_point[1] == pytest.approx(
            placement.origin[1] + TEXT_OFFSET_MM)

    def test_tolerances_come_before_dimensions(self):
        part = _plate_with_thickness()
        part.named_face('Boss1.top').tolerance(*FLAT)
        drawing = _drawing(part)

        rows = drawing.presentation_placements()
        assert len(rows) == 2
        assert rows[0][0] is part.tolerances[0]
        assert rows[1][0] is part.dimensions[0]
        assert rows[0][1] == placement_for_tolerance(part, part.tolerances[0])

    def test_an_unpredictable_face_is_omitted_not_invented(self):
        part = _plate()
        drawing = _drawing(part)
        assert drawing.presentation_placements() == ()
        assert drawing.declared_dimensions() == ()

    def test_author_present_at_wins_on_the_sheet(self):
        part = _plate_with_thickness()
        part.named_face('Boss1.top').present_at((35.0, 10.0, 15.0))
        drawing = _drawing(part)
        expected = placement_for_dimension(part, part.dimensions[0])

        ((record, placement),) = drawing.presentation_placements()
        assert record is part.dimensions[0]
        assert placement == expected
        assert placement.text_point == pytest.approx((35.0, 10.0, 15.0))
        assert placement.origin[2] == pytest.approx(5.0)

    def test_a_declared_datum_is_first(self):
        part = _plate_with_thickness()
        part.named_face('Boss1.top').as_datum('A')
        drawing = _drawing(part)
        expected = placement_for_datum(part, part.datums['A'])

        rows = drawing.presentation_placements()
        assert rows[0][0] is part.datums['A']
        assert rows[0][1] == expected
        assert rows[1][0] is part.dimensions[0]


class TestPresentationCallouts:
    """First 3D presentation-viewer consume. Not full D7."""

    def test_a_drawing_with_no_parts_lists_none(self):
        assert Drawing(sheet=Sheet.B()).presentation_callouts() == ()

    def test_a_part_that_declares_nothing_lists_none(self):
        assert _drawing(_plate()).presentation_callouts() == ()

    def test_a_height_dimension_is_a_drawable_callout(self):
        part = _plate_with_thickness()
        drawing = _drawing(part)
        (callout,) = drawing.presentation_callouts()

        assert isinstance(callout, PresentationCallout)
        assert callout.kind == KIND_DIMENSION
        assert callout.origin[2] == pytest.approx(5.0)
        assert callout.text_point[1] == pytest.approx(
            callout.origin[1] + TEXT_OFFSET_MM)
        assert 'LINEAR' in callout.label
        assert callout.as_metres().origin[2] == pytest.approx(0.005)

    def test_tolerances_come_before_dimensions(self):
        part = _plate_with_thickness()
        part.named_face('Boss1.top').tolerance(*FLAT)
        kinds = [c.kind for c in _drawing(part).presentation_callouts()]
        assert kinds == [KIND_TOLERANCE, KIND_DIMENSION]

    def test_a_declared_datum_is_a_drawable_callout(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        (callout,) = _drawing(part).presentation_callouts()

        assert callout.kind == KIND_DATUM
        assert callout.label == 'A'
        assert callout.face_id == 'Boss1.top'
        assert callout.origin[2] == pytest.approx(5.0)
        assert fcf_from_callout(callout) == ()
        assert world_fcf(callout) == ()
        assert extensions_from_callout(callout) == ()
        assert world_extensions(callout) == ()

    def test_a_declared_tolerance_carries_fcf_furniture(self):
        """Overlay FCF box rides the same consume as the placement."""
        part = _plate()
        part.named_face('Boss1.top').tolerance(*FLAT)
        (callout,) = _drawing(part).presentation_callouts()

        strokes = fcf_from_callout(callout)
        drawn = world_fcf(callout)
        assert callout.kind == KIND_TOLERANCE
        assert callout.fcf is not None
        assert len(strokes) == 5
        assert {s.role for s in strokes} == {ROLE_FCF}
        assert len(drawn) == 5
        height = min(math.dist(s.start, s.end) for s in drawn[:4])
        assert height == pytest.approx(callout.fcf.height / 1000.0)
        assert height < 0.01
        assert extensions_from_callout(callout) == ()

    def test_a_height_carries_extension_furniture(self):
        """Overlay witnesses ride the same consume as the placement."""
        part = _plate_with_thickness()
        (callout,) = _drawing(part).presentation_callouts()

        strokes = extensions_from_callout(callout)
        drawn = world_extensions(callout)
        assert callout.kind == KIND_DIMENSION
        assert len(strokes) == 2
        assert {s.role for s in strokes} == {ROLE_EXTENSION}
        assert len(drawn) == 2
        length = math.dist(drawn[0].start, drawn[0].end)
        assert length == pytest.approx(
            math.dist(strokes[0].start, strokes[0].end) / 1000.0)
        assert length < 0.02

    def test_a_height_carries_the_offset_span(self):
        """Overlay dimension line sits off the features, same consume."""
        part = _plate_with_thickness()
        (callout,) = _drawing(part).presentation_callouts()

        drawn = offset_span_mm(callout)
        overlay = world_offset_span(callout)
        strokes = world_strokes(callout)
        leader = strokes[0]
        spans = [s for s in strokes if s.role == 'span']
        assert callout.kind == KIND_DIMENSION
        assert drawn is not None
        assert math.dist(drawn[0], drawn[1]) == pytest.approx(
            math.dist(callout.origin, callout.point2))
        assert drawn[0] != pytest.approx(callout.origin)
        assert len(overlay) == 1
        assert overlay[0].role == 'span'
        assert math.dist(overlay[0].start, overlay[0].end) == pytest.approx(
            math.dist(drawn[0], drawn[1]) / 1000.0)
        assert math.dist(overlay[0].start, overlay[0].end) < 0.01
        # 5.000 is wider than the 5 mm height — painted stubs, not
        # the full #776 tip line.
        assert leader.role == 'leader'
        assert len(spans) == 2
        tips = [spans[0].end, spans[1].start]
        assert any(tip == pytest.approx(overlay[0].start) for tip in tips)
        assert any(tip == pytest.approx(overlay[0].end) for tip in tips)


class TestTheExporterWritesDimensionsBesideTolerances:

    def test_attach_pmi_writes_dimensions_on_the_pmi_path(self):
        """Q3: no dimensions-only *export flag*; they ride on pmi=True."""
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert "for dimension in getattr(part, 'dimensions', ())" in source
        assert 'XCAFDoc_Dimension' in source
        assert 'dimensions: bool' not in source
        assert 'geom_tolerance_available()' in source
        assert 'plus_minus_available()' in source
        assert '_apply_plus_minus(' in source


class TestSheetDatumTargetConsume:
    """Wave 224 leftover: sheet consume of ``DeclaredDatumTarget``.

    Overlay divided circle stays #1023. Mark as datum target stays
    #1026. Wave 225 leftover consumes ``movable``. Overlay movable
    stays #1034. Not a redo of translation / unequally_disposed_offset
    / unequally_disposed / independency / projected / free_state /
    envelope / datum_target.
    """

    def _plate_with_target(self, *, area=None, movable=False):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').datum_target(1, area=area, movable=movable)
        return part

    def test_a_drawing_with_no_parts_reads_nothing(self):
        assert Drawing(sheet=Sheet.B()).declared_datum_targets() == ()

    def test_a_part_that_declares_nothing_reads_nothing(self):
        assert _drawing(_plate()).declared_datum_targets() == ()

    def test_it_is_the_same_objects_the_part_declares(self):
        part = self._plate_with_target(area=6.0)
        drawing = _drawing(part)
        assert drawing.declared_datum_targets() == part.datum_targets
        assert drawing.declared_datum_targets()[0] is part.datum_targets[0]

    def test_of_shows_the_declaration(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget
        from kenforma.geometry.datum import declared_datum_target_for

        part = self._plate_with_target(area=6.0)
        drawing = _drawing(part)
        target = DatumTarget.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(target)
        assert declared_datum_target_for(target, drawing) is True
        assert drawing.shown_datum_targets() == part.datum_targets
        assert drawing.unshown_datum_targets() == ()
        assert drawing.sheet_only_targets() == ()
        assert drawing.sheet_declared_targets() == (target,)

    def test_a_dropped_area_is_not_a_view(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget
        from kenforma.geometry.datum import declared_datum_target_for

        part = self._plate_with_target(area=6.0)
        drawing = _drawing(part)
        glyph_only = DatumTarget(datum='A', index=1, pos=(100.0, 100.0))
        drawing.annotate(glyph_only)
        assert declared_datum_target_for(glyph_only, drawing) is False
        assert drawing.shown_datum_targets() == ()
        assert drawing.unshown_datum_targets() == part.datum_targets
        assert drawing.sheet_only_targets() == (glyph_only,)

    def test_an_unshown_declaration_stays_on_the_part_table(self):
        part = self._plate_with_target()
        drawing = _drawing(part)
        assert drawing.shown_datum_targets() == ()
        assert drawing.unshown_datum_targets() == part.datum_targets
        assert drawing.sheet_declared_targets() == ()

    def test_inline_targets_stand_down_when_the_part_declares_nothing(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget

        drawing = _drawing(_plate())
        inline = DatumTarget(datum='A', index=1, pos=(100.0, 100.0))
        drawing.annotate(inline)
        assert drawing.declared_datum_targets() == ()
        assert drawing.sheet_only_targets() == (inline,)
        assert drawing.shown_datum_targets() == ()

    def test_an_invented_target_is_a_recorded_skip(self, tmp_path):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget
        from kenforma.drawing.backend import get_backend

        part = self._plate_with_target(area=6.0)
        # A floating invented target disagrees with the part table
        # (point vs area) and is a recorded skip — D7 Q2.
        drawing = _drawing(part)
        invented = DatumTarget(datum='A', index=1, pos=(100.0, 100.0))
        drawing.annotate(invented)
        backend = get_backend('svg')
        out = tmp_path / 'invented.svg'
        backend.render(drawing, out)
        assert len(backend.skipped) == 1
        assert backend.skipped[0].annotation_type == 'DatumTarget'

    def test_of_shows_a_movable_declaration(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget
        from kenforma.geometry.datum import declared_datum_target_for

        part = self._plate_with_target(movable=True)
        drawing = _drawing(part)
        target = DatumTarget.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(target)
        assert target.movable is True
        assert declared_datum_target_for(target, drawing) is True
        assert drawing.shown_datum_targets() == part.datum_targets
        assert drawing.unshown_datum_targets() == ()
        assert drawing.sheet_only_targets() == ()

    def test_a_dropped_movable_is_not_a_view(self):
        from kenforma.drawing.annotation.datum_symbol import DatumTarget
        from kenforma.geometry.datum import declared_datum_target_for

        part = self._plate_with_target(movable=True)
        drawing = _drawing(part)
        glyph_only = DatumTarget(datum='A', index=1, pos=(100.0, 100.0))
        drawing.annotate(glyph_only)
        assert glyph_only.movable is False
        assert declared_datum_target_for(glyph_only, drawing) is False
        assert drawing.shown_datum_targets() == ()
        assert drawing.unshown_datum_targets() == part.datum_targets
        assert drawing.sheet_only_targets() == (glyph_only,)


# ── Wave 227 leftover: CompositeFrame.of sheet consume ───────────────────────

def _plate_with_composite() -> Part:
    """Position + tighter lower segment on Boss1.top."""
    part = _plate()
    part.named_face('Boss1.bottom').as_datum('A')
    part.named_face('Boss1.side_3').as_datum('B')
    part.named_face('Boss1.side_0').as_datum('C')
    part.named_face('Boss1.top').tolerance(
        Characteristic.POSITION,
        ToleranceZone(0.5, diametral=True),
        datums=('A', 'B', 'C'),
        composite=ToleranceZone(0.1, diametral=True),
        composite_datums=('A',),
    )
    return part


class TestSheetCompositeConsume:
    """Wave 227 leftover: sheet consume of ``composite=``.

    Overlay stacked box stays #1029. Mark as composite FCF stays
    #1031. ``FeatureControlFrame.of`` stays the upper segment.
    Not a redo of movable / datum_target / translation /
    unequally_disposed_offset / #1497 rotate attrs.
    """

    def test_of_shows_the_declaration(self):
        part = _plate_with_composite()
        drawing = _drawing(part)
        frame = CompositeFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(frame)
        assert frame_is_view_of(frame, part.tolerances[0]) is True
        assert drawing.shown_tolerances() == part.tolerances
        assert drawing.unshown_tolerances() == ()
        assert drawing.sheet_only_frames() == ()
        assert drawing.sheet_declared_frames() == (frame,)

    def test_upper_only_of_is_still_a_view(self):
        """FeatureControlFrame.of stays the upper segment."""
        part = _plate_with_composite()
        drawing = _drawing(part)
        frame = FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        drawing.annotate(frame)
        assert frame_is_view_of(frame, part.tolerances[0]) is True
        assert drawing.shown_tolerances() == part.tolerances
        assert drawing.sheet_only_frames() == ()

    def test_a_dropped_lower_zone_is_not_a_view(self):
        part = _plate_with_composite()
        drawing = _drawing(part)
        dropped = CompositeFrame(
            upper=FeatureControlFrame(
                characteristic=Characteristic.POSITION,
                zone=ToleranceZone(0.5, diametral=True),
                datums=(DatumReference('A'), DatumReference('B'),
                        DatumReference('C')),
                pos=(100.0, 100.0),
            ),
            lower=FeatureControlFrame(
                characteristic=Characteristic.POSITION,
                zone=ToleranceZone(0.2, diametral=True),
                datums=(DatumReference('A'),),
            ),
        )
        drawing.annotate(dropped)
        assert frame_is_view_of(dropped, part.tolerances[0]) is False
        assert drawing.shown_tolerances() == ()
        assert drawing.unshown_tolerances() == part.tolerances
        assert drawing.sheet_only_frames() == (dropped,)

    def test_an_invented_stack_on_a_single_row_is_not_a_view(self):
        part = _plate_with_flatness()
        drawing = _drawing(part)
        invented = CompositeFrame(
            upper=FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
                pos=(100.0, 100.0),
            ),
            lower=FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.02),
            ),
        )
        drawing.annotate(invented)
        assert frame_is_view_of(invented, part.tolerances[0]) is False
        assert drawing.shown_tolerances() == ()
        assert drawing.sheet_only_frames() == (invented,)

    def test_a_view_of_the_composite_is_accepted(self):
        part = _plate_with_composite()
        drawing = _drawing(part)
        frame = CompositeFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0))
        _check_tolerance_declared(frame, drawing)

    def test_an_invented_stack_is_refused(self):
        drawing = _drawing(_plate_with_flatness())
        invented = CompositeFrame(
            upper=FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
                pos=(100.0, 100.0),
            ),
            lower=FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.02),
            ),
        )
        with pytest.raises(AnchorUnresolved, match='composite'):
            _check_tolerance_declared(invented, drawing)

    def test_inline_composite_stands_down_when_the_part_declares_nothing(self):
        drawing = _drawing(_plate())
        inline = CompositeFrame(
            upper=FeatureControlFrame(
                characteristic=Characteristic.POSITION,
                zone=ToleranceZone(0.5, diametral=True),
                datums=(DatumReference('A'),),
                pos=(100.0, 100.0),
            ),
            lower=FeatureControlFrame(
                characteristic=Characteristic.POSITION,
                zone=ToleranceZone(0.1, diametral=True),
                datums=(DatumReference('A'),),
            ),
        )
        _check_tolerance_declared(inline, drawing)
        drawing.annotate(inline)
        assert drawing.declared_tolerances() == ()
        assert drawing.sheet_only_frames() == (inline,)

    def test_of_letters_the_stacked_box_on_the_sheet(self, tmp_path):
        import re

        part = _plate_with_composite()
        drawing = _drawing(part)
        drawing.annotate(CompositeFrame.of(
            part.named_face('Boss1.top'), pos=(240.0, 200.0)))
        svg = drawing.export(tmp_path / 'composite.svg').read_text(
            encoding='utf-8')
        assert '<desc>|POS|D0.500|A|B|C| // |POS|D0.100|A|</desc>' in svg
        assert re.search(
            r'class="feature-control-frame[^"]*\bcomposite\b', svg)
        assert drawing.last_export_skips == ()

    def test_export_skips_an_invented_stack_and_keeps_the_view(self, tmp_path):
        part = _plate_with_composite()
        drawing = _drawing(part)
        good = CompositeFrame.of(
            part.named_face('Boss1.top'), pos=(240.0, 200.0))
        bad = CompositeFrame(
            upper=FeatureControlFrame(
                characteristic=Characteristic.POSITION,
                zone=ToleranceZone(0.5, diametral=True),
                datums=(DatumReference('A'), DatumReference('B'),
                        DatumReference('C')),
                pos=(240.0, 160.0),
            ),
            lower=FeatureControlFrame(
                characteristic=Characteristic.POSITION,
                zone=ToleranceZone(0.2, diametral=True),
                datums=(DatumReference('A'),),
            ),
        )
        drawing.annotate(good)
        drawing.annotate(bad)
        out = drawing.export(tmp_path / 'skip.svg', backend='svg')
        assert out.is_file()
        assert len(drawing.last_export_skips) == 1
        assert drawing.last_export_skips[0].annotation_type == 'CompositeFrame'
        svg = out.read_text(encoding='utf-8')
        assert '<desc>|POS|D0.500|A|B|C| // |POS|D0.100|A|</desc>' in svg
        assert '<!-- skipped CompositeFrame' in svg


















































