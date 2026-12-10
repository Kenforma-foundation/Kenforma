"""
tests/test_pmi_model.py
=======================
Pure-Python tests for the D7 PMI inspector's model layer.

No PyQt6 import anywhere in this file — the row records, the
coverage join, and the ``FeatureControlFrame.of`` snippet live in
``kenforma.ui.pmi`` precisely so they can be tested on a machine
with no display. The widget shell is covered separately in
``tests/test_ui_pmi_panel.py`` (display tier).

This is the chrome half of the Document consume (#580): the same
``Part.tolerances`` table STEP 4e writes, joined to the frames on
the sheet. It does not invent a dimensions-only dataset.
"""

from __future__ import annotations

from pathlib import Path

from kenforma.color import ColorRegistry
from kenforma.drawing.annotation.gdt import (
    Characteristic,
    FeatureControlFrame,
    ToleranceZone,
)
from kenforma.drawing.document import Drawing, PartRef
from kenforma.drawing.sheet import Sheet
from kenforma.part import Material, Part
from kenforma.geometry.dimension import DimensionKind
from kenforma.ui.pmi import (
    COLUMNS,
    COVERAGE_BOTH,
    COVERAGE_PART,
    COVERAGE_SHEET,
    PmiModel,
    PmiRow,
    of_snippet,
    rows_from_drawing,
    rows_from_part,
    rows_from_run,
)
from kenforma.units import UnitSystem, mm


FLAT = (Characteristic.FLATNESS, ToleranceZone(0.05))


def _plate(name='plate') -> Part:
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


class TestTheSnippet:

    def test_it_names_the_face_and_the_characteristic(self):
        text = of_snippet('Boss1.top', 'FLATNESS')
        assert 'named_face(\'Boss1.top\')' in text
        assert 'Characteristic.FLATNESS' in text
        assert text.startswith('FeatureControlFrame.of(')

    def test_a_missing_face_is_not_a_snippet(self):
        assert of_snippet('', 'FLATNESS') == ''


class TestRowsFromThePart:

    def test_no_part_is_empty(self):
        assert rows_from_part(None) == []

    def test_a_part_that_declares_nothing_is_empty(self):
        assert rows_from_part(_plate()) == []

    def test_a_declaration_is_coverage_part(self):
        rows = rows_from_part(_plate_with_flatness())
        assert len(rows) == 1
        row = rows[0]
        assert row.face_id == 'Boss1.top'
        assert row.characteristic == 'FLATNESS'
        assert row.coverage == COVERAGE_PART
        assert '0.050' in row.zone
        assert 'Characteristic.FLATNESS' in row.snippet

    def test_it_does_not_invent_a_size_dimension_from_geometry(self):
        """A part that declared no dimensions is not given ones."""
        rows = rows_from_part(_plate_with_flatness())
        assert all(row.characteristic == 'FLATNESS' for row in rows)
        assert all(row.row_kind == 'tolerance' for row in rows)


class TestRowsFromTheDrawing:

    def test_no_drawing_is_empty(self):
        assert rows_from_drawing(None) == []

    def test_a_view_of_the_declaration_is_both(self):
        part = _plate_with_flatness()
        drawing = _drawing(part)
        drawing.annotate(FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0)))

        (row,) = rows_from_drawing(drawing)
        assert row.coverage == COVERAGE_BOTH
        assert row.face_id == 'Boss1.top'

    def test_an_unshown_declaration_stays_part(self):
        drawing = _drawing(_plate_with_flatness())
        (row,) = rows_from_drawing(drawing)
        assert row.coverage == COVERAGE_PART

    def test_an_inline_frame_on_a_blank_part_is_sheet(self):
        """Sheet-declared consume: the chrome sees the frame without
        writing it onto the part."""
        drawing = _drawing(_plate())
        drawing.annotate(FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        ))

        (row,) = rows_from_drawing(drawing)
        assert row.coverage == COVERAGE_SHEET
        assert row.characteristic == 'FLATNESS'
        assert row.snippet.startswith('|')

    def test_an_invented_frame_is_listed_beside_the_declaration(self):
        drawing = _drawing(_plate_with_flatness())
        drawing.annotate(FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.08),
            pos=(100.0, 100.0),
        ))

        coverages = {row.coverage for row in rows_from_drawing(drawing)}
        assert coverages == {COVERAGE_PART, COVERAGE_SHEET}


class TestDimensionRows:

    def test_a_declared_dimension_is_coverage_part(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')

        rows = rows_from_part(part)
        assert len(rows) == 1
        row = rows[0]
        assert row.row_kind == 'dimension'
        assert row.characteristic == 'LINEAR'
        assert row.coverage == COVERAGE_PART
        assert '5' in row.zone
        assert '±' not in row.zone and '+/-' not in row.zone
        assert 'named_face(\'Boss1.top\')' in row.snippet
        assert 'DimensionKind.LINEAR' in row.snippet

    def test_a_plus_minus_band_rides_the_zone(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)

        (row,) = rows_from_part(part)
        assert row.row_kind == 'dimension'
        assert '5.000' in row.zone
        assert '+/-0.100' in row.zone
        assert 'plus_minus=0.1' in row.snippet

    def test_tolerances_stay_ahead_of_dimensions(self):
        part = _plate_with_flatness()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')

        rows = rows_from_part(part)
        assert [r.row_kind for r in rows] == ['tolerance', 'dimension']

    def test_a_sheet_view_of_the_declaration_is_both(self):
        from kenforma.drawing.annotation.dimension import LinearDimension

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        drawing = _drawing(part)

        class _Face:
            def __init__(self, identifier):
                self.identifier = identifier

        class _Point:
            def __init__(self, identifier):
                self.geom_ref = _Face(identifier)

        drawing.annotate(LinearDimension(
            from_=_Point('Boss1.top'), to_=_Point('Boss1.bottom'),
            pos=(100.0, 80.0)))

        (row,) = rows_from_drawing(drawing)
        assert row.row_kind == 'dimension'
        assert row.coverage == COVERAGE_BOTH

    def test_an_inline_dimension_on_a_blank_part_is_sheet(self):
        from kenforma.drawing.annotation.dimension import LinearDimension

        drawing = _drawing(_plate())

        class _Face:
            def __init__(self, identifier):
                self.identifier = identifier

        class _Point:
            def __init__(self, identifier):
                self.geom_ref = _Face(identifier)

        drawing.annotate(LinearDimension(
            from_=_Point('Boss1.top'), to_=_Point('Boss1.bottom'),
            pos=(100.0, 80.0)))

        (row,) = rows_from_drawing(drawing)
        assert row.row_kind == 'dimension'
        assert row.coverage == COVERAGE_SHEET
        assert row.characteristic == 'LINEAR'


class TestRowsFromARun:

    def test_a_drawing_wins_over_the_part(self):
        """A .kendraw already joined the table; do not list twice."""
        part = _plate_with_flatness()
        drawing = _drawing(part)
        drawing.annotate(FeatureControlFrame.of(
            part.named_face('Boss1.top'), pos=(100.0, 100.0)))

        rows = rows_from_run(part=part, drawing=drawing)
        assert len(rows) == 1
        assert rows[0].coverage == COVERAGE_BOTH

    def test_a_part_run_with_no_drawing_lists_the_table(self):
        rows = rows_from_run(part=_plate_with_flatness(), drawing=None)
        assert [r.coverage for r in rows] == [COVERAGE_PART]


class TestTheModel:

    def test_filter_narrows_by_characteristic(self):
        model = PmiModel()
        model.set_rows([
            PmiRow('Boss1.top', 'FLATNESS', '0.050', '', COVERAGE_PART),
            PmiRow('Cut1.wall', 'POSITION', 'D0.100(M)', 'A', COVERAGE_PART),
        ])
        model.filter_text = 'pos'
        assert [r.face_id for r in model.visible_rows()] == ['Cut1.wall']

    def test_empty_filter_keeps_everything(self):
        model = PmiModel()
        model.set_rows([
            PmiRow('Boss1.top', 'FLATNESS', '0.050', '', COVERAGE_PART),
        ])
        model.filter_text = '   '
        assert len(model.visible_rows()) == 1

    def test_toggle_sort_flips_the_current_column(self):
        model = PmiModel()
        assert model.sort_column == 'face'
        assert model.descending is False
        model.toggle_sort('face')
        assert model.descending is True
        model.toggle_sort('characteristic')
        assert model.sort_column == 'characteristic'
        assert model.descending is False

    def test_unknown_column_is_ignored(self):
        model = PmiModel()
        model.toggle_sort('not-a-column')
        assert model.sort_column == 'face'

    def test_summary_counts_visible_of_total(self):
        model = PmiModel()
        assert model.summary() == 'no PMI'
        model.set_rows([
            PmiRow('Boss1.top', 'FLATNESS', '0.050', '', COVERAGE_PART),
            PmiRow('Cut1.wall', 'POSITION', 'D0.100(M)', 'A', COVERAGE_PART),
        ])
        assert model.summary() == '2 callouts'
        model.filter_text = 'flat'
        assert model.summary() == '1 of 2 callouts'

    def test_columns_are_the_five_the_panel_draws(self):
        assert COLUMNS == ('face', 'characteristic', 'zone', 'datums', 'on')

    def test_clear_drops_rows_and_keeps_the_filter(self):
        model = PmiModel()
        model.set_rows([
            PmiRow('Boss1.top', 'FLATNESS', '0.050', '', COVERAGE_PART),
        ])
        model.filter_text = 'flat'
        model.clear()
        assert len(model) == 0
        assert model.filter_text == 'flat'
        assert model.summary() == 'no PMI'
