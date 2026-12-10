"""Lead rulings of 2026-09-26: margins, scales, zones, sections, type.

The numbers live in ``kenforma.drawing.layout.lead_rulings``. These
tests read that module. They do not copy the constants.
"""

from __future__ import annotations

from datetime import date

import pytest

from kenforma.drawing import Drawing, DrawingMetadata, Sheet
from kenforma.drawing.backend._styles import (
    LINE_WIDTH_CENTER,
    LINE_WIDTH_DIMENSION,
    LINE_WIDTH_HIDDEN_SHARP,
    LINE_WIDTH_HIDDEN_SMOOTH,
    LINE_WIDTH_VISIBLE_OUTLINE,
    LINE_WIDTH_VISIBLE_SHARP,
    LINE_WIDTH_VISIBLE_SMOOTH,
)
from kenforma.drawing.commands import check
from kenforma.drawing.layout.lead_rulings import (
    CAPTION_HEIGHT_MM,
    DIMENSION_MARGINS,
    ISO_5455_PREFERRED,
    METRIC_GENERAL_TOLERANCE,
    lettering_floor_mm,
    scale_choices,
    scale_string_for_ratio,
    zone_letters,
)
from kenforma.drawing.layout.sheet_format import (
    SheetFormat,
    _Ink,
    _classify_projection_symbol,
    _projection_symbol,
    _symbol_is_third_angle,
    format_for,
    layout_projection,
    projection_symbol_ink,
    projection_symbol_placement,
    sheet_format_geometry,
)
from kenforma.drawing.layout.title_block import (
    TITLE_BLOCK_LABELS,
    slots_for_drawing,
    title_block_text_width_mm,
)
from kenforma.drawing.view._hidden_line import HiddenLineData
from kenforma.drawing.view.orthographic import OrthographicView
from kenforma.drawing.view.section import SectionView, cutting_plane_geometry


class _Node:
    def __init__(self, kind, params):
        self.kind = kind
        self.params = params
        self.suppressed = False
        self.name = kind


class _RevolvePart:
    """A feature tree with one Z-axis revolve. No OCC shape."""

    def __init__(self):
        self.name = 'revolve'
        self.features = [_Node('revolve', {
            'axis_point': (0.0, 0.0, 0.0),
            'axis_dir': (0.0, 0.0, 1.0),
            'hollow': True,
        })]

    def named_faces(self):
        return []


def _drawing(**kwargs):
    sheet = kwargs.pop('sheet', None) or Sheet.B()
    meta = kwargs.pop('metadata', None) or DrawingMetadata(
        title='Ruling', drawing_number='RUL-1', author='test',
        date=date(2026, 9, 26),
    )
    return Drawing(sheet=sheet, metadata=meta)


class TestZoneLetters:
    def test_i_and_o_are_skipped_and_then_doubled(self):
        letters = zone_letters(30)
        assert 'I' not in letters
        assert 'O' not in letters
        assert 'II' not in letters
        assert 'OO' not in letters
        assert letters[0] == 'A'
        assert letters[23] == 'Z' or 'Z' in letters
        assert 'AA' in letters
        assert letters.index('AA') == 24

    def test_an_e_size_sheet_can_carry_them(self):
        sheet = Sheet.E(sheet_format=SheetFormat(zone_count_y=26))
        drawing = _drawing(sheet=sheet)
        ink, _fmt = sheet_format_geometry(drawing)
        shown = {text for _x, _y, text, _c, _a, _r in ink.texts}
        assert 'AA' in shown
        assert 'I' not in shown
        assert 'O' not in shown


class TestDimensionMarginsAndScales:
    def test_the_margins_are_the_ruling(self):
        assert DIMENSION_MARGINS.first_line_mm == 10.0
        assert DIMENSION_MARGINS.stack_mm == 6.0
        assert DIMENSION_MARGINS.extension_gap_mm == 1.5
        assert DIMENSION_MARGINS.extension_overshoot_mm == 3.0
        assert DIMENSION_MARGINS.text_clearance_mm == 1.5
        assert DIMENSION_MARGINS.tolerance_mm == pytest.approx(0.1)

    def test_auto_scale_uses_the_preferred_list(self):
        ratios = [n / d for n, d in scale_choices(Sheet.A4())]
        assert ratios[0] == pytest.approx(1.0)
        assert all(ratio <= 1.0 + 1e-12 for ratio in ratios)
        assert (1, 2) in scale_choices(Sheet.A4())
        assert (1, 4) not in scale_choices(Sheet.A4())
        assert (1, 4) in scale_choices(Sheet.B())
        assert (1, 8) in scale_choices(Sheet.B())
        assert (50, 1) in ISO_5455_PREFERRED
        assert (1, 3) not in ISO_5455_PREFERRED

    def test_an_unlisted_ratio_keeps_its_own_label(self):
        assert scale_string_for_ratio(1 / 3, Sheet.A4()) == '1:3'
        with pytest.raises(ValueError):
            scale_string_for_ratio(0.0, Sheet.A4())


class TestSectionCaption:
    def test_a_mismatch_is_a_finding(self):
        drawing = _drawing()
        view = SectionView(part=object(), projection='front', label='A')
        view.show_caption = True
        view.show_cutting_plane = False
        view._axial_full = False
        drawing.view(view)
        items = [
            finding.item for finding in check(drawing)
            if finding.kind == 'section_caption_mismatch'
        ]
        assert 'caption A' in items

    def test_a_single_axial_section_omits_both(self):
        drawing = _drawing()
        view = SectionView(part=object(), projection='front')
        view._axial_full = True
        drawing.view(view)
        assert view.caption() == ''
        assert view.plane_letter() is None
        assert view.label is None
        kinds = [finding.kind for finding in check(drawing)]
        assert 'section_caption_mismatch' not in kinds

    def test_axis_detection_omits_a_single_full_section(self):
        # The plane contains the revolve axis. Nothing sets _axial_full.
        part = _RevolvePart()
        drawing = _drawing()
        view = drawing.view(SectionView(
            part=part,
            projection='front',
            cutting_plane_point=(0.0, 0.0, 0.0),
            cutting_plane_normal=(0.0, 1.0, 0.0),
        ))
        assert '_axial_full' not in view.__dict__
        assert view.caption() == ''
        assert view.plane_letter() is None
        kinds = [finding.kind for finding in check(drawing)]
        assert 'section_caption_mismatch' not in kinds

    def test_a_second_partial_section_brings_the_caption_back(self):
        part = _RevolvePart()
        drawing = _drawing()
        parent = drawing.view(OrthographicView(
            part=part, projection='top', pos=(200.0, 150.0), scale=1.0,
        ))
        parent._hidden_line_data = HiddenLineData(
            bbox=(-40.0, -20.0, 40.0, 20.0),
        )
        first = drawing.view(SectionView(
            part=part,
            projection='front',
            cutting_plane_point=(0.0, 0.0, 0.0),
            cutting_plane_normal=(0.0, 1.0, 0.0),
        ))
        assert first.caption() == ''
        drawing.view(SectionView(
            part=part,
            projection='front',
            cutting_plane_point=(10.0, 0.0, 0.0),
            cutting_plane_normal=(0.0, 1.0, 0.0),
            partial=True,
            label='B',
        ))
        assert first.caption() == 'SECTION A-A'
        assert first.plane_letter() == 'A'
        assert cutting_plane_geometry(first) is not None

    def test_an_offset_section_brings_back_the_line_and_the_caption(self):
        part = _RevolvePart()
        drawing = _drawing()
        parent = drawing.view(OrthographicView(
            part=part, projection='top', pos=(200.0, 150.0), scale=2.0,
        ))
        parent._hidden_line_data = HiddenLineData(
            bbox=(-40.0, -20.0, 40.0, 20.0),
        )
        view = drawing.view(SectionView(
            part=part,
            projection='front',
            cutting_plane_point=(0.0, 0.0, 0.0),
            cutting_plane_normal=(0.0, 1.0, 0.0),
            offset=True,
            label='A',
        ))
        assert view.caption() == 'SECTION A-A'
        assert view.plane_letter() == 'A'
        geom = cutting_plane_geometry(view)
        assert geom is not None
        assert geom['letter'] == 'A'
        (start, end) = geom['segments'][0]
        # Top view, scale 2, bbox x ±40. The line is the plane seen
        # edge-on: horizontal through the projected point, 3 mm past
        # the outline on each side.
        assert start[1] == pytest.approx(150.0)
        assert end[1] == pytest.approx(150.0)
        assert min(start[0], end[0]) == pytest.approx(117.0)
        assert max(start[0], end[0]) == pytest.approx(283.0)
        outline_left = 200.0 + (-40.0) * 2.0
        outline_right = 200.0 + 40.0 * 2.0
        assert min(start[0], end[0]) < outline_left
        assert max(start[0], end[0]) > outline_right
        # Arrows leave the line in the viewing direction (+sheet Y).
        shafts = geom['segments'][1:7:3]
        assert len(shafts) == 2
        for (a, b) in shafts:
            assert b[1] > a[1] + 1.0
            assert abs(b[0] - a[0]) < 1e-6
        assert {text for _x, _y, text in geom['texts']} == {'A'}
        kinds = [finding.kind for finding in check(drawing)]
        assert 'section_caption_mismatch' not in kinds

    def test_a_plane_that_cannot_be_placed_is_a_finding(self):
        drawing = _drawing()
        view = drawing.view(SectionView(
            part=object(), projection='front', offset=True, label='B',
        ))
        assert view.caption() == 'SECTION B-B'
        assert cutting_plane_geometry(view) is None
        items = [
            finding.item for finding in check(drawing)
            if finding.kind == 'section_caption_mismatch'
        ]
        assert 'caption B' in items

    def _offset_on(self, sheet):
        part = _RevolvePart()
        drawing = _drawing(sheet=sheet)
        parent = drawing.view(OrthographicView(
            part=part, projection='top', pos=(200.0, 150.0), scale=2.0,
        ))
        parent._hidden_line_data = HiddenLineData(
            bbox=(-40.0, -20.0, 40.0, 20.0),
        )
        view = drawing.view(SectionView(
            part=part,
            projection='front',
            cutting_plane_point=(0.0, 0.0, 0.0),
            cutting_plane_normal=(0.0, 1.0, 0.0),
            offset=True,
            label='A',
        ))
        return view

    def test_a_metric_sheet_draws_the_iso_128_chain(self):
        import math

        from kenforma.drawing.layout.lead_rulings import ISO_128_CUTTING_PLANE
        from kenforma.drawing.view.section import _chain_strokes

        view = self._offset_on(Sheet.B())
        geom = cutting_plane_geometry(view)
        assert geom is not None
        assert geom['style'] == ISO_128_CUTTING_PLANE
        (start, end) = geom['segments'][0]
        length = math.hypot(end[0] - start[0], end[1] - start[1])
        # Outline plus 3 mm past each end. Not a fixed 44 mm chain.
        assert length == pytest.approx(166.0)
        strokes = _chain_strokes(geom['segments'][0], geom['style'])
        assert [stroke[1] for stroke in strokes] == [0.6, 0.3, 0.6]
        assert strokes[1][2] == ISO_128_CUTTING_PLANE.dash
        assert strokes[0][2] is None and strokes[2][2] is None

    def test_an_inch_sheet_draws_the_asme_y14_2_chain(self):
        from kenforma.drawing.layout.lead_rulings import ASME_Y14_2_CUTTING_PLANE
        from kenforma.drawing.view.section import _chain_strokes

        sheet = Sheet.B(sheet_format=SheetFormat(linear_unit='IN'))
        view = self._offset_on(sheet)
        geom = cutting_plane_geometry(view)
        assert geom['style'] == ASME_Y14_2_CUTTING_PLANE
        strokes = _chain_strokes(geom['segments'][0], geom['style'])
        assert len(strokes) == 1
        assert strokes[0][1] == pytest.approx(0.6)
        assert strokes[0][2] == ASME_Y14_2_CUTTING_PLANE.dash


class TestProjectionSymbolMatchesTheLayout:
    def _pair(self, *, top_above: bool):
        drawing = _drawing()
        front_y, top_y = (100.0, 180.0) if top_above else (180.0, 100.0)
        drawing.view(OrthographicView(
            part=object(), projection='front', pos=(120.0, front_y),
        ))
        drawing.view(OrthographicView(
            part=object(), projection='top', pos=(120.0, top_y),
        ))
        return drawing

    def test_a_third_angle_layout_draws_the_third_angle_symbol(self):
        drawing = self._pair(top_above=True)
        assert layout_projection(drawing) == 'third_angle'
        assert _symbol_is_third_angle(drawing) is True
        assert _classify_projection_symbol(
            projection_symbol_ink(drawing)) == 'third_angle'
        kinds = [finding.kind for finding in check(drawing)]
        assert 'projection_symbol_mismatch' not in kinds

    def test_a_first_angle_layout_draws_the_first_angle_symbol(self):
        drawing = self._pair(top_above=False)
        assert layout_projection(drawing) == 'first_angle'
        assert _symbol_is_third_angle(drawing) is False
        assert _classify_projection_symbol(
            projection_symbol_ink(drawing)) == 'first_angle'
        kinds = [finding.kind for finding in check(drawing)]
        assert 'projection_symbol_mismatch' not in kinds

    def test_a_symbol_that_disagrees_with_the_layout_is_a_finding(
            self, monkeypatch):
        import kenforma.drawing.layout.sheet_format as sheet_format

        drawing = self._pair(top_above=True)
        monkeypatch.setattr(
            sheet_format, '_symbol_is_third_angle', lambda _drawing: False)
        items = [
            finding.item for finding in check(drawing)
            if finding.kind == 'projection_symbol_mismatch'
        ]
        assert items == ['first_angle vs third_angle']

    def test_the_symbol_meets_the_lettering_floor(self):
        """The cone fills the PROJECTION band and is at least the floor.

        The floor is the identifying height, or the caption height when
        that is larger. A figure of only a few millimetres is the one
        a sheet PNG could not read.
        """
        drawing = self._pair(top_above=True)
        floor = max(
            lettering_floor_mm(drawing.sheet, role='identifying'),
            CAPTION_HEIGHT_MM,
        )
        scale, _x, _y = projection_symbol_placement(drawing.sheet, True)
        assert scale * 8.0 + 1e-6 >= floor
        ink = projection_symbol_ink(drawing)
        ys = [point[1] for poly, _w, _c in ink.polys for point in poly]
        xs = [point[0] for poly, _w, _c in ink.polys for point in poly]
        assert max(ys) - min(ys) + 1e-6 >= floor
        from kenforma.drawing.layout.sheet_format import title_block_origin
        from kenforma.drawing.layout.lead_rulings import TITLE_BLOCK_PADDING
        from kenforma.drawing.layout.title_block import (
            TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM,
            TITLE_BLOCK_WIDTH_MM,
        )
        ox, oy = title_block_origin(drawing.sheet)
        # Inside the cell: above the title-row floor, short of the
        # block's right edge, and clear of the caption baseline.
        caption_y = next(
            y for _x, y, key, _size, _bold, literal in TITLE_BLOCK_LABELS
            if key is None and literal == 'PROJECTION')
        assert min(ys) + 1e-6 >= (
            oy + TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM
            + TITLE_BLOCK_PADDING.value_inset_mm)
        assert max(ys) <= oy + caption_y - 0.5
        assert max(xs) <= ox + TITLE_BLOCK_WIDTH_MM - 0.5
        assert 'THIRD ANGLE' not in '\n'.join(
            item[2] for item in sheet_format_geometry(drawing)[0].texts)
        assert 'FIRST ANGLE' not in '\n'.join(
            item[2] for item in sheet_format_geometry(drawing)[0].texts)

    def test_the_symbol_does_not_overlap_the_projection_value(self):
        """QA1: cone and 'Third Angle' stay inside the cell, apart."""
        from kenforma.drawing.layout.sheet_format import title_block_origin
        from kenforma.drawing.layout.title_block import (
            TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM,
            TITLE_BLOCK_TOP_ROW_DIVIDER_MM,
            TITLE_BLOCK_WIDTH_MM,
            title_block_text_extent,
        )

        drawing = self._pair(top_above=True)
        ox, oy = title_block_origin(drawing.sheet)
        ink = projection_symbol_ink(drawing)
        xs = [point[0] for poly, _w, _c in ink.polys for point in poly]
        ys = [point[1] for poly, _w, _c in ink.polys for point in poly]
        symbol = (min(xs), min(ys), max(xs), max(ys))
        value_x, value_y, value_size = next(
            (x, y, size)
            for x, y, key, size, _bold, _literal in TITLE_BLOCK_LABELS
            if key == 'projection'
        )
        text = title_block_text_extent(
            ox + value_x, oy + value_y, 'Third Angle', value_size,
            capital=True,
        )
        assert symbol[0] >= text[2] - 1e-6 or symbol[2] <= text[0] + 1e-6
        cell = (
            ox + 120.0,
            oy + TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM,
            ox + TITLE_BLOCK_WIDTH_MM,
            oy + TITLE_BLOCK_TOP_ROW_DIVIDER_MM,
        )
        for box in (symbol, text):
            assert box[0] + 1e-6 >= cell[0]
            assert box[1] + 1e-6 >= cell[1]
            assert box[2] <= cell[2] + 1e-6
            assert box[3] <= cell[3] + 1e-6


class TestProjectionSymbolAndMarginNumber:
    def _centres(self, third: bool):
        ink = _Ink()
        _projection_symbol(ink, 0.0, 0.0, SheetFormat(), third, scale=1.0)
        centres = []
        for points, _width, _close in ink.polys:
            if len(points) < 12:
                continue
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            centres.append((
                sum(xs) / len(xs),
                sum(ys) / len(ys),
                (max(xs) - min(xs)) / 2.0,
            ))
        return centres

    def test_first_angle_moves_the_circles_and_keeps_the_radii(self):
        third = self._centres(True)
        first = self._centres(False)
        assert third and first
        assert min(c[0] for c in third) > max(c[0] for c in first)
        radii = sorted(round(c[2], 1) for c in third)
        assert radii == [2.0, 4.0]

    def test_the_margin_number_clears_half_the_margin(self):
        for factory in (
            Sheet.A, Sheet.B, Sheet.C, Sheet.D, Sheet.E,
            Sheet.A4, Sheet.A3, Sheet.A2, Sheet.A1, Sheet.A0,
        ):
            sheet = factory()
            drawing = _drawing(
                sheet=sheet,
                metadata=DrawingMetadata(
                    title='T', drawing_number='VAS-1', author='test',
                ),
            )
            ink, fmt = sheet_format_geometry(drawing)
            hits = [item for item in ink.texts if item[2] == 'VAS-1']
            assert hits, factory.__name__
            assert hits[0][0] == pytest.approx(
                sheet.width_mm - fmt.margin_mm / 2.0)


class TestLineWeights:
    def test_exactly_two_and_tangent_edges_are_thin(self):
        weights = {
            LINE_WIDTH_VISIBLE_SHARP,
            LINE_WIDTH_VISIBLE_OUTLINE,
            LINE_WIDTH_VISIBLE_SMOOTH,
            LINE_WIDTH_HIDDEN_SHARP,
            LINE_WIDTH_HIDDEN_SMOOTH,
            LINE_WIDTH_DIMENSION,
            LINE_WIDTH_CENTER,
        }
        assert weights == {0.6, 0.3}
        assert LINE_WIDTH_VISIBLE_SMOOTH == pytest.approx(0.3)
        assert LINE_WIDTH_VISIBLE_OUTLINE == pytest.approx(0.6)


class TestToleranceBlock:
    def test_metric_cites_iso_2768_m(self):
        drawing = _drawing()
        ink, _fmt = sheet_format_geometry(drawing)
        blob = '\n'.join(item[2] for item in ink.texts)
        assert METRIC_GENERAL_TOLERANCE in blob
        assert 'UNLESS OTHERWISE SPECIFIED' not in blob
        assert '.X' not in blob

    def test_an_inch_sheet_with_blank_fields_is_info(self):
        sheet = Sheet.A(sheet_format=SheetFormat(linear_unit='IN'))
        drawing = _drawing(sheet=sheet)
        kinds = [
            (finding.kind, finding.item) for finding in check(drawing)
        ]
        assert ('general_tolerance_blank', 'INFO') in kinds
        ink, _fmt = sheet_format_geometry(drawing)
        blob = '\n'.join(item[2] for item in ink.texts)
        assert 'UNLESS OTHERWISE SPECIFIED:' in blob
        assert format_for(sheet).linear_unit == 'IN'


class TestRevisionValueHeight:
    def test_c_d_and_e_are_at_least_3_mm(self):
        from kenforma.drawing.annotation.revision_block import (
            _revision_value_height,
        )
        assert _revision_value_height(Sheet.A()) == pytest.approx(2.5)
        assert _revision_value_height(Sheet.B()) == pytest.approx(2.5)
        for factory in (Sheet.C, Sheet.D, Sheet.E):
            assert _revision_value_height(factory()) >= 3.0

    def test_an_iso_date_and_the_initials_are_not_elided_on_c_d_and_e(self):
        """A character count of the 24 mm DATE column cut every ISO date.

        DejaVu ink for ``2026-09-26`` at 3 mm is about 23.85 mm. DATE is
        28 mm (25 mm usable) and DESCRIPTION is 54 mm, still 120 mm.
        """
        from kenforma.drawing.annotation.revision_block import (
            REVISION_COLUMNS,
            REVISION_PADDING_MM,
            RevisionBlock,
            compute_revision_block_geometry,
        )

        widths = {name: width for name, width, _field in REVISION_COLUMNS}
        assert widths['DATE'] == pytest.approx(28.0)
        assert widths['DESCRIPTION'] == pytest.approx(54.0)
        assert sum(widths.values()) == pytest.approx(120.0)
        usable = widths['DATE'] - 2.0 * REVISION_PADDING_MM
        assert title_block_text_width_mm(
            '2026-09-26', 3.0, capital=True) <= usable + 1e-6

        for factory in (Sheet.C, Sheet.D, Sheet.E):
            sheet = factory()
            drawing = _drawing(sheet=sheet)
            drawing.revise(
                'A', 'Initial release',
                date=date(2026, 9, 26), author='AD',
            )
            block = RevisionBlock(
                revisions=drawing.revisions, pos=(0.0, 20.0))
            placed = [
                text for _x, _y, text, _h, _b
                in compute_revision_block_geometry(block, sheet).texts
            ]
            assert '2026-09-26' in placed, factory.__name__
            assert 'AD' in placed, factory.__name__
            assert '2026-...' not in placed, factory.__name__

    def test_the_header_matches_the_value_height_on_c_d_and_e(self):
        """The header row is at least 3 mm wherever the values are."""
        from kenforma.drawing.annotation.revision_block import (
            REVISION_COLUMNS,
            REVISION_PADDING_MM,
            RevisionBlock,
            _revision_header_height,
            _revision_value_height,
            compute_revision_block_geometry,
        )

        headings = {name for name, _width, _field in REVISION_COLUMNS}
        widths = {name: width for name, width, _field in REVISION_COLUMNS}
        # Bold REV at 3 mm is 9.14 mm. A 12 mm column leaves 9 mm usable,
        # so REV is 13 mm and BY gives up that millimetre.
        assert widths['REV'] == pytest.approx(13.0)
        assert widths['BY'] == pytest.approx(25.0)
        for word, width in widths.items():
            assert title_block_text_width_mm(
                word, 3.0, capital=True, bold=True) <= (
                width - 2.0 * REVISION_PADDING_MM + 1e-6), word

        for factory in (Sheet.A, Sheet.B):
            sheet = factory()
            assert _revision_header_height(sheet) == pytest.approx(
                _revision_value_height(sheet))
            assert _revision_header_height(sheet) == pytest.approx(2.5)

        for factory in (Sheet.C, Sheet.D, Sheet.E):
            sheet = factory()
            assert _revision_header_height(sheet) == pytest.approx(
                _revision_value_height(sheet))
            assert _revision_header_height(sheet) >= 3.0
            drawing = _drawing(sheet=sheet)
            drawing.revise(
                'A', 'Initial release',
                date=date(2026, 9, 26), author='AD',
            )
            block = RevisionBlock(
                revisions=drawing.revisions, pos=(0.0, 20.0))
            texts = compute_revision_block_geometry(block, sheet).texts
            headers = [item for item in texts if item[2] in headings and item[4]]
            values = [item for item in texts if item[2] == '2026-09-26']
            assert [item[2] for item in headers] == [
                'REV', 'DESCRIPTION', 'DATE', 'BY']
            assert headers[0][3] == pytest.approx(values[0][3])
            assert headers[0][3] >= 3.0


class TestTrueScale:
    """The title block prints the scale the views are drawn at."""

    def test_title_block_scale_matches_every_non_detail_view(self):
        from kenforma.drawing.view.detail import DetailView
        from tests.test_drawing_sheet_collisions import (
            _sheet_paths,
            load_drawing,
        )

        for path in _sheet_paths():
            drawing = load_drawing(path)
            slots = slots_for_drawing(drawing)
            assert slots['scale'] == drawing.sheet.scale, path.name
            for view in drawing.views:
                if isinstance(view, DetailView):
                    continue
                assert view.effective_scale == pytest.approx(
                    drawing.sheet.scale_ratio), path.name

    def test_a_known_span_draws_at_the_scale_cell(self):
        import math

        from kenforma.drawing import HiddenLineData, OrthographicView
        from kenforma.drawing.annotation.dimension import (
            _compute_geometry,
            _view_point_to_sheet,
        )
        from kenforma.drawing.sheet import parse_scale_ratio

        class _Face:
            identifier = 'span'

        face = _Face()
        view = OrthographicView(
            part=type('P', (), {'name': 'span'})(),
            projection='front', pos=(80.0, 80.0), scale=0.5,
        )
        data = HiddenLineData()
        data.face_to_polylines[face] = [[(0.0, 0.0), (100.0, 0.0)]]
        data.visible_sharp.append([(0.0, 0.0), (100.0, 0.0)])
        data.recompute_bbox()
        view._hidden_line_data = data

        drawing = _drawing(sheet=Sheet.B(scale='1:2'))
        drawing.view(view)
        start = view.endpoint(face, at='corner_0')
        end = view.endpoint(face, at='corner_1')
        ax, ay = _view_point_to_sheet(start)
        bx, by = _view_point_to_sheet(end)
        drawn = math.hypot(bx - ax, by - ay)
        ratio = parse_scale_ratio(slots_for_drawing(drawing)['scale'])
        assert ratio == pytest.approx(0.5)
        assert drawn == pytest.approx(100.0 * ratio, abs=0.1)
        geom = _compute_geometry((ax, ay), (bx, by), (80.0, 100.0))
        line = math.hypot(
            geom.dim_b[0] - geom.dim_a[0], geom.dim_b[1] - geom.dim_a[1])
        assert line == pytest.approx(100.0 * ratio, abs=0.1)


class TestEmbeddedGlyphs:
    """Every character the sheet draws is in the face the PDF embeds
    and the SVG names first, which is what the PNG rasteriser asks for.
    """

    def test_dejavu_covers_the_sheet_and_the_diameter_sign(self, tmp_path):
        import xml.etree.ElementTree as ET

        from fontTools.ttLib import TTFont

        from kenforma.drawing.backend._styles import SHEET_FONT_FAMILY
        from tests.test_drawing_sheet_collisions import (
            _sheet_paths,
            load_drawing,
            render_sheet_svg,
        )

        assert SHEET_FONT_FAMILY.startswith('DejaVu Sans')
        cmap = set()
        for name in ('DejaVuSans.ttf', 'DejaVuSans-Bold.ttf'):
            font = TTFont(f'/usr/share/fonts/truetype/dejavu/{name}')
            cmap.update(font.getBestCmap())
        assert 0x2300 in cmap

        # Feature-control frames keep their Y14.5 glyphs in SVG and
        # the ASCII fallback in PDF. That gap is
        # test_these_gdt_glyphs_are_missing. Everything else the sheet
        # draws, including the diameter sign, is in DejaVu.
        missing = []
        for path in _sheet_paths():
            drawing = load_drawing(path)
            svg_path = tmp_path / f'{path.stem}.svg'
            render_sheet_svg(drawing, svg_path)
            root = ET.parse(svg_path).getroot()
            parent = {child: element for element in root.iter()
                      for child in element}
            for element in root.iter():
                node = element
                framed = False
                while node is not None:
                    css = node.get('class') or ''
                    if 'feature-control-frame' in css:
                        framed = True
                        break
                    node = parent.get(node)
                if framed:
                    continue
                for chunk in (element.text, element.tail):
                    if not chunk:
                        continue
                    for char in chunk:
                        if char.isspace():
                            continue
                        if ord(char) not in cmap:
                            missing.append((path.stem, char))
        assert missing == []

    def test_a_diameter_survives_pdf_and_svg(self, tmp_path):
        pytest.importorskip('reportlab')
        pdfium = pytest.importorskip('pypdfium2')
        from kenforma.drawing import (
            BilateralTol,
            DiameterDimension,
            HiddenLineData,
            OrthographicView,
        )
        from kenforma.drawing.backend import get_backend

        class _Face:
            identifier = 'bore'

        face = _Face()
        view = OrthographicView(
            part=type('P', (), {'name': 'bore'})(),
            projection='front', pos=(100.0, 100.0),
        )
        data = HiddenLineData()
        data.face_to_polylines[face] = [[(0.0, 0.0), (40.0, 0.0)]]
        data.visible_sharp.append([(0.0, 0.0), (40.0, 0.0)])
        data.recompute_bbox()
        view._hidden_line_data = data
        drawing = _drawing()
        drawing.views.append(view)
        drawing.annotate(DiameterDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(100.0, 120.0),
            tolerance=BilateralTol(0.1),
        ))
        svg = get_backend('svg').render(drawing, tmp_path / 'bore.svg')
        assert '\u2300' in svg.read_text(encoding='utf-8')
        pdf_path = get_backend('pdf').render(drawing, tmp_path / 'bore.pdf')
        page = pdfium.PdfDocument(str(pdf_path))[0]
        text = page.get_textpage().get_text_bounded()
        assert '\u2300' in text
