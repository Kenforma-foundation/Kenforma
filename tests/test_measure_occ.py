"""
tests/test_measure_occ.py
=========================
Measure a built solid. OpenCASCADE only.

A 40×20×10 mm block: top to bottom is 10, top to a side is 90°, a
40 mm edge is 40, the top is 800 mm², the volume is 8000 mm³, and the
centre of mass is the centre of the block. A 10 mm hole through that
block has a bore area of π·10·10. A 10×10 mm face on a ``Part()``
(document unit metres) reads ``Area: 0.000100 m²``. Skew edges, edges
that meet, an obtuse corner, and a cylinder-to-plane gap are here too.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.measure import (
    MeasureError, angle, area, distance, length, mass_properties,
)
from kenforma.part import Material, Part
from kenforma.ui.measure_tool import PartMeasurer, format_readout
from kenforma.units import UnitSystem, meter, mm

sys.path.insert(0, str(Path(__file__).parent))
from test_measure import make_block  # noqa: E402

def _occ_ready() -> bool:
    try:
        import OCC.Core.BRepGProp  # noqa: F401
    except ImportError:
        return False
    return True


pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_ready(),
        reason='pythonocc-core is not installed',
    ),
]


def _holed_block():
    """The 40×20×10 block with a 10 mm through hole."""
    part = make_block()
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=10 * mm),
        center=(20 * mm, 10 * mm),
        kind='simple',
        size=10 * mm,
        through=True,
        name='Hole',
    )
    return part


def _forty_edge(part) -> str:
    best = None
    best_length = -1.0
    for index in range(4):
        name = f'top.edge_{index}'
        span = length(part, name)
        if span > best_length:
            best = name
            best_length = span
    return best


class TestBlock:

    def test_top_to_bottom_is_the_thickness(self):
        part = make_block()
        got = distance(part, 'top', 'bottom')
        assert got.value == pytest.approx(10.0, abs=1e-6)
        gap = math.dist(got.point_a, got.point_b)
        assert gap == pytest.approx(got.value, abs=1e-6)

    def test_top_to_side_is_a_right_angle(self):
        part = make_block()
        assert angle(part, 'top', 'side_0') == pytest.approx(90.0, abs=1e-6)

    def test_parallel_caps_have_no_angle(self):
        part = make_block()
        assert angle(part, 'top', 'bottom') == pytest.approx(0.0, abs=1e-6)

    def test_a_forty_millimetre_edge_is_forty(self):
        part = make_block()
        assert length(part, _forty_edge(part)) == pytest.approx(40.0, abs=1e-6)

    def test_top_area_is_the_footprint(self):
        part = make_block()
        assert area(part, 'top') == pytest.approx(800.0, abs=1e-4)

    def test_volume_and_centre_of_mass(self):
        part = make_block()
        props = mass_properties(part)
        assert props.volume == pytest.approx(8000.0, abs=1e-3)
        assert props.surface_area == pytest.approx(2800.0, abs=1e-2)
        assert props.centre_of_mass == pytest.approx((20.0, 10.0, 5.0), abs=1e-4)
        assert props.mass is None

    def test_mass_needs_a_density(self):
        part = make_block()
        props = mass_properties(part, density=7850.0)
        assert props.mass == pytest.approx(8000.0 * 1e-9 * 7850.0, rel=1e-6)

    def test_the_readout_on_the_block(self):
        part = make_block()
        measurer = PartMeasurer(part)
        # Adjacent faces meet, so the minimum distance is zero and the
        # angle is the corner. Parallel caps are the thickness.
        corner = format_readout(measurer.measure(('top', 'side_0')), part.units)
        assert corner == 'Distance: 0.000 mm\nAngle: 90.000 deg'
        caps = format_readout(measurer.measure(('top', 'bottom')), part.units)
        assert caps == 'Distance: 10.000 mm\nAngle: 0.000 deg'
        cap = format_readout(measurer.measure(('top',)), part.units)
        assert cap == 'Area: 800.000 mm²'
        edge = format_readout(
            measurer.measure((_forty_edge(part),)), part.units)
        assert edge == 'Length: 40.000 mm'


def _metre_plate() -> Part:
    """A 10×10×1 mm plate. ``Part()`` defaults to metres."""
    part = Part(
        name='plate',
        material=Material.steel(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def base(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (10 * mm, 0 * mm),
            (10 * mm, 10 * mm),
            (0 * mm, 10 * mm),
        ], name='outline')
        return sk

    part.extrude(base, depth=1 * mm, name='Plate')
    return part


def _centred_block() -> Part:
    """A 40×20×10 mm block whose footprint is centred on the origin.

    The centre of mass is (0, 0, 5) mm. OpenCASCADE reports the zeros
    as a few times 1e-17 mm.
    """
    part = Part(
        name='block',
        units=UnitSystem('mm', 'degree'),
        material=Material.steel(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def base(sk):
        sk.polyline([
            (-20 * mm, -10 * mm),
            (20 * mm, -10 * mm),
            (20 * mm, 10 * mm),
            (-20 * mm, 10 * mm),
        ], name='outline')
        return sk

    part.extrude(base, depth=10 * mm, name='Block')
    return part


class TestCentredBlock:

    def test_the_centre_of_mass_reads_zero_not_noise(self):
        part = _centred_block()
        text = format_readout(PartMeasurer(part).part_lines(), part.units)
        centre = next(
            line for line in text.splitlines()
            if line.startswith('Centre of mass:')
        )
        assert centre == 'Centre of mass: 0.000, 0.000, 5.000 mm'


class TestMetrePart:

    def test_a_ten_by_ten_millimetre_face_does_not_read_as_zero(self):
        part = _metre_plate()
        assert part.units.length == meter
        assert area(part, 'top') == pytest.approx(100.0, abs=1e-4)
        text = format_readout(PartMeasurer(part).measure(('top',)), part.units)
        assert text == 'Area: 0.000100 m²'


def _long_edges(part, feature: str, span: float):
    """One identifier per straight edge of ``feature`` whose length is ``span``."""
    seen = {}
    prefix = feature + '.'
    for face in part.named_faces():
        if not str(face.identifier).startswith(prefix):
            continue
        for edge in face.edges:
            if abs(edge.length - span) > 1e-3:
                continue
            ends = tuple(sorted(
                (
                    tuple(round(c, 3) for c in edge.start),
                    tuple(round(c, 3) for c in edge.end),
                )
            ))
            seen.setdefault(ends, edge.identifier)
    return list(seen.values())


def _skew_rails() -> Part:
    """Two 20 mm rails, one along X at z=0 and one along Y at z=12.

    Their nearest long edges are skew: perpendicular, 10 mm apart,
    closest points in the middle of each edge.
    """
    part = Part(
        name='rails',
        units=UnitSystem('mm', 'degree'),
        material=Material.steel(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def rail_a(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (20 * mm, 0 * mm),
            (20 * mm, 2 * mm),
            (0 * mm, 2 * mm),
        ], name='outline')
        return sk

    part.extrude(rail_a, depth=2 * mm, name='RailA')

    @part.sketch(part.offset_plane(part.XY_plane, offset=12 * mm))
    def rail_b(sk):
        sk.polyline([
            (8 * mm, -4 * mm),
            (10 * mm, -4 * mm),
            (10 * mm, 16 * mm),
            (8 * mm, 16 * mm),
        ], name='outline')
        return sk

    part.extrude(rail_b, depth=2 * mm, name='RailB')
    return part


def _obtuse_prism() -> Part:
    """A prism whose plan has a 120° corner. The smaller angle is 60°."""
    rise = 10.0 * math.sqrt(3.0)
    part = Part(
        name='wedge',
        units=UnitSystem('mm', 'degree'),
        material=Material.steel(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def base(sk):
        sk.polyline([
            (20 * mm, 0 * mm),
            (40 * mm, 0 * mm),
            (10 * mm, rise * mm),
        ], name='outline')
        return sk

    part.extrude(base, depth=10 * mm, name='Wedge')
    return part


class TestPairs:

    def test_edges_that_meet_are_touching(self):
        part = make_block()
        edges = part.named_face('Block.top').edges

        def ends(edge):
            return {
                tuple(round(c, 3) for c in edge.start),
                tuple(round(c, 3) for c in edge.end),
            }

        pair = None
        for index, first in enumerate(edges):
            for second in edges[index + 1:]:
                if ends(first) & ends(second):
                    pair = (first.identifier, second.identifier)
                    break
            if pair is not None:
                break
        assert pair is not None
        assert distance(part, pair[0], pair[1]).value == pytest.approx(0.0, abs=1e-6)

    def test_skew_edges_stay_ten_millimetres_apart(self):
        part = _skew_rails()
        along_x = _long_edges(part, 'RailA', 20.0)
        along_y = _long_edges(part, 'RailB', 20.0)
        assert along_x and along_y
        best = min(
            distance(part, left, right).value
            for left in along_x
            for right in along_y
        )
        assert best == pytest.approx(10.0, abs=1e-4)
        nearest = None
        for left in along_x:
            for right in along_y:
                span = distance(part, left, right).value
                if nearest is None or span < nearest[0]:
                    nearest = (span, left, right)
        assert angle(part, nearest[1], nearest[2]) == pytest.approx(90.0, abs=1e-6)

    def test_an_obtuse_corner_reports_the_smaller_angle(self):
        part = _obtuse_prism()
        meeting = []
        for edge in part.named_face('Wedge.top').edges:
            points = (edge.start, edge.end)
            if any(
                abs(point[0] - 20.0) < 1e-3 and abs(point[1]) < 1e-3
                for point in points
            ):
                meeting.append(edge)
        assert len(meeting) == 2
        assert angle(
            part, meeting[0].identifier, meeting[1].identifier,
        ) == pytest.approx(60.0, abs=1e-4)
        sides = [
            face for face in part.named_faces()
            if face.identifier.endswith(('.side_0', '.side_1', '.side_2'))
            and any(
                abs(point[0] - 20.0) < 1e-3 and abs(point[1]) < 1e-3
                for edge in face.edges
                for point in (edge.start, edge.end)
            )
        ]
        assert len(sides) == 2
        assert angle(
            part, sides[0].identifier, sides[1].identifier,
        ) == pytest.approx(60.0, abs=1e-4)


class TestHole:

    def test_bore_area_is_the_cylinder_wall(self):
        part = _holed_block()
        got = area(part, 'bore')
        assert got == pytest.approx(math.pi * 10.0 * 10.0, rel=1e-6)

    def test_a_bore_is_not_a_plane(self):
        part = _holed_block()
        with pytest.raises(MeasureError) as caught:
            angle(part, 'top', 'bore')
        assert caught.value.code == 'not_planar'

    def test_the_bore_clears_the_near_side_by_five(self):
        part = _holed_block()
        spans = [
            distance(part, 'bore', f'side_{index}').value
            for index in range(4)
        ]
        assert min(spans) == pytest.approx(5.0, abs=1e-4)
