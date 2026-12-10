"""
tests/test_measure.py
=====================
The measure API's answers that do not need a solid.

Unknown names, a short face name, and the document-unit readout. The
geometry — a 40×20×10 block, a bore — is ``tests/test_measure_occ.py``.
"""

from __future__ import annotations

import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.measure import (
    MeasureError, _angle_deg, area, distance, length,
)
from kenforma.part import Material, Part
from kenforma.ui.measure_tool import (
    ALREADY_PICKED, HINT, MeasureLine, ONE_OR_TWO, PartMeasurer, RUN_THE_PART,
    UNNAMED_PICK, format_readout,
)
from kenforma.units import UnitSystem, mm


def make_block(width=40.0, depth=20.0, height=10.0, name='Block') -> Part:
    """A rectangular block on the XY plane, growing in +Z. Millimetres."""
    part = Part(
        name='block',
        units=UnitSystem('mm', 'degree'),
        material=Material.steel(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def base(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (width * mm, 0 * mm),
            (width * mm, depth * mm),
            (0 * mm, depth * mm),
        ], name='outline')
        return sk

    part.extrude(base, depth=height * mm, name=name)
    return part


def _two_tops() -> Part:
    part = make_block()

    @part.sketch(part.XY_plane)
    def other(sk):
        sk.polyline([
            (50 * mm, 0 * mm),
            (60 * mm, 0 * mm),
            (60 * mm, 10 * mm),
            (50 * mm, 10 * mm),
        ], name='outline')
        return sk

    part.extrude(other, depth=5 * mm, name='Boss')
    return part


class TestNames:

    def test_an_unknown_name_is_unknown_entity(self):
        part = make_block()
        with pytest.raises(MeasureError) as caught:
            distance(part, 'top', 'no-such-face')
        assert caught.value.code == 'unknown_entity'

    def test_a_missing_face_is_unknown_entity(self):
        part = make_block()
        with pytest.raises(MeasureError) as caught:
            area(part, 'missing')
        assert caught.value.code == 'unknown_entity'

    def test_a_missing_edge_is_unknown_entity(self):
        part = make_block()
        with pytest.raises(MeasureError) as caught:
            length(part, 'nope.edge_0')
        assert caught.value.code == 'unknown_entity'

    def test_a_short_face_name_resolves(self):
        part = make_block()
        with pytest.raises(MeasureError) as caught:
            length(part, 'top')
        assert caught.value.code == 'not_an_edge'

    def test_a_short_name_that_hits_two_faces_is_ambiguous(self):
        part = _two_tops()
        with pytest.raises(MeasureError) as caught:
            distance(part, 'top', 'Block.bottom')
        assert caught.value.code == 'ambiguous_entity'


class TestSmallAngle:

    def test_a_tiny_misalignment_is_not_parallel(self):
        # acos(|dot|) reads 1e-8 rad as 0. atan2 keeps it.
        along = (1.0, 0.0, 0.0)
        for theta in (1e-6, 1e-8):
            tilted = (math.cos(theta), math.sin(theta), 0.0)
            got = _angle_deg(along, tilted)
            assert got == pytest.approx(math.degrees(theta), abs=1e-12)
        assert _angle_deg(along, (0.0, 1.0, 0.0)) == pytest.approx(90.0)
        assert _angle_deg(along, (-1.0, 0.0, 0.0)) == pytest.approx(0.0)


class TestReadout:

    def test_distance_and_angle_use_document_units(self):
        text = format_readout(
            [
                MeasureLine('Distance', 12.0, 'length'),
                MeasureLine('Angle', 90.0, 'angle'),
            ],
            UnitSystem('mm', 'degree'),
        )
        assert text == 'Distance: 12.000 mm\nAngle: 90.000 deg'

    def test_three_decimals_in_inches(self):
        text = format_readout(
            [
                MeasureLine('Length', 40.0, 'length'),
                MeasureLine('Distance', 12.0, 'length'),
            ],
            UnitSystem('inch', 'degree'),
        )
        assert text == 'Length: 1.575 in\nDistance: 0.472 in'

    def test_area_is_square_millimetres(self):
        text = format_readout(
            [MeasureLine('Area', 800.0, 'area')],
            UnitSystem('mm', 'degree'),
        )
        assert text == 'Area: 800.000 mm²'

    def test_small_values_in_metres_do_not_print_as_zero(self):
        # Part() defaults to metres. 12 mm is 0.012 m (three significant
        # figures: 0.0120). A 10×10 mm face is 0.0001 m². 1000 mm³ is
        # 0.000001 m³. Three decimals would print the face and the
        # volume as 0.000.
        text = format_readout(
            [
                MeasureLine('Length', 12.0, 'length'),
                MeasureLine('Area', 100.0, 'area'),
                MeasureLine('Volume', 1000.0, 'volume'),
            ],
            UnitSystem(),
        )
        assert text == (
            'Length: 0.0120 m\n'
            'Area: 0.000100 m²\n'
            'Volume: 0.00000100 m³'
        )

    def test_a_thirty_by_forty_face_keeps_three_figures(self):
        # 30×40 mm is 1200 mm², which is 0.0012 m². Three decimals
        # print 0.001, and that is 17% low.
        text = format_readout(
            [MeasureLine('Area', 1200.0, 'area')],
            UnitSystem(),
        )
        assert text == 'Area: 0.00120 m²'

    def test_centre_of_mass_noise_snaps_and_a_real_small_length_does_not(self):
        # 1e-17 mm is numerical noise. 0.0004 mm is a real length and
        # stays at three significant figures. A negative noise does
        # not print as -0.000.
        units = UnitSystem('mm', 'degree')
        noise = format_readout(
            [MeasureLine(
                'Centre of mass', 0.0, 'point',
                (2.498e-17, -2.054e-17, 5.0),
            )],
            units,
        )
        assert noise == 'Centre of mass: 0.000, 0.000, 5.000 mm'
        small = format_readout(
            [MeasureLine('Length', 0.0004, 'length')],
            units,
        )
        assert small == 'Length: 0.000400 mm'

    def test_three_decimals_start_at_one_tenth(self):
        from kenforma.ui.measure_tool import _format_magnitude

        assert _format_magnitude(0.1) == '0.100'
        assert _format_magnitude(0.0999) == '0.0999'
        assert _format_magnitude(0.0005) == '0.000500'
        units = UnitSystem('mm', 'degree')
        assert format_readout(
            [MeasureLine('Length', 0.1, 'length')], units,
        ) == 'Length: 0.100 mm'
        assert format_readout(
            [MeasureLine('Length', 0.0999, 'length')], units,
        ) == 'Length: 0.0999 mm'
        assert format_readout(
            [MeasureLine('Length', 0.0005, 'length')], units,
        ) == 'Length: 0.000500 mm'

    def test_small_values_in_inches_do_not_print_as_zero(self):
        text = format_readout(
            [
                MeasureLine('Length', 0.01, 'length'),
                MeasureLine('Area', 0.1, 'area'),
                MeasureLine('Volume', 1.0, 'volume'),
            ],
            UnitSystem('inch', 'degree'),
        )
        assert text == (
            'Length: 0.000394 in\n'
            'Area: 0.000155 in²\n'
            'Volume: 0.0000610 in³'
        )


class TestDecision5:

    def test_the_status_and_hint_strings_are_pinned(self):
        assert HINT == (
            'Pick a face or an edge. A second pick adds distance and angle. '
            'Esc clears.'
        )
        assert RUN_THE_PART == 'Run the part before measuring.'
        assert ONE_OR_TWO == 'Measure one entity, or two.'
        assert UNNAMED_PICK == 'That pick did not name an entity.'
        assert ALREADY_PICKED == 'That entity is already picked.'

    def test_zero_or_three_names_say_one_or_two(self):
        measurer = PartMeasurer(object())
        for names in ((), ('a', 'b', 'c')):
            with pytest.raises(MeasureError) as caught:
                measurer.measure(names)
            assert str(caught.value) == 'Measure one entity, or two.'
            assert caught.value.code == 'pick_count'

    def test_needs_run_says_run_the_part(self):
        from kenforma.ui.measure_tool import NeedsRun

        with pytest.raises(MeasureError) as caught:
            NeedsRun().measure(('top',))
        assert str(caught.value) == 'Run the part before measuring.'
        assert caught.value.code == 'no_part'
