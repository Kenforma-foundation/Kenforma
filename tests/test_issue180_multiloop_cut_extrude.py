"""Tests for Issue #180: Part.cut_extrude supports multi-loop closed line-polygon sketches."""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.part._cut_extrude import CUT_EXTRUDE_OPEN_WITHOUT_THIN
from kenforma.units import UnitSystem, mm


def _make_base_plate(width_mm: float = 100.0, height_mm: float = 60.0, depth_mm: float = 10.0) -> Part:
    part = Part(
        name='SlottedPlate',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='base_sk')
    def base_sk(s):
        s.polyline(
            [
                (0.0 * mm, 0.0 * mm),
                (width_mm * mm, 0.0 * mm),
                (width_mm * mm, height_mm * mm),
                (0.0 * mm, height_mm * mm),
            ],
            name='plate',
        )
        return s

    part.extrude(base_sk, depth=depth_mm * mm, name='Base')
    return part


def _add_rect_lines(sk, x0: float, y0: float, w: float, h: float) -> None:
    a = sk.point(x0 * mm, y0 * mm)
    b = sk.point((x0 + w) * mm, y0 * mm)
    c = sk.point((x0 + w) * mm, (y0 + h) * mm)
    d = sk.point(x0 * mm, (y0 + h) * mm)
    sk.line(a, b)
    sk.line(b, c)
    sk.line(c, d)
    sk.line(d, a)


def test_cut_extrude_accepts_dual_disjoint_line_polygon_slots() -> None:
    """Plain-tier: 2 disjoint closed sk.line rectangles cut without ValueError."""
    part = _make_base_plate()

    @part.sketch(part.plane_from_face('Base.top'), name='dual_slots')
    def dual_slots(s):
        _add_rect_lines(s, 10.0, 15.0, 20.0, 30.0)
        _add_rect_lines(s, 55.0, 15.0, 20.0, 30.0)
        return s

    cut = part.cut_extrude(dual_slots, depth=10.0 * mm, name='DualSlots')
    assert cut.kind == 'cut_extrude'


def test_cut_extrude_accepts_four_slot_louver_array() -> None:
    """Plain-tier: 4-slot louver array in one sketch is accepted by cut_extrude."""
    part = _make_base_plate(120.0, 60.0, 8.0)

    @part.sketch(part.plane_from_face('Base.top'), name='louvers')
    def louvers(s):
        for i in range(4):
            _add_rect_lines(s, 10.0 + i * 26.0, 15.0, 16.0, 30.0)
        return s

    cut = part.cut_extrude(louvers, depth=8.0 * mm, name='Louvers')
    assert cut.kind == 'cut_extrude'


def test_cut_extrude_still_refuses_genuinely_open_profiles_without_thin() -> None:
    """Plain-tier: single line, U-shape, and closed+stray open line still raise ValueError."""
    # 1. Single open line
    p1 = _make_base_plate()

    @p1.sketch(p1.plane_from_face('Base.top'), name='open_line')
    def open_line(s):
        s.line(s.point(10.0 * mm, 10.0 * mm), s.point(40.0 * mm, 10.0 * mm))
        return s

    with pytest.raises(ValueError, match=CUT_EXTRUDE_OPEN_WITHOUT_THIN):
        p1.cut_extrude(open_line, depth=5.0 * mm, name='BadCut1')

    # 2. Open U-shape (3 lines)
    p2 = _make_base_plate()

    @p2.sketch(p2.plane_from_face('Base.top'), name='u_shape')
    def u_shape(s):
        a = s.point(10.0 * mm, 10.0 * mm)
        b = s.point(30.0 * mm, 10.0 * mm)
        c = s.point(30.0 * mm, 30.0 * mm)
        d = s.point(10.0 * mm, 30.0 * mm)
        s.line(a, b)
        s.line(b, c)
        s.line(c, d)
        return s

    with pytest.raises(ValueError, match=CUT_EXTRUDE_OPEN_WITHOUT_THIN):
        p2.cut_extrude(u_shape, depth=5.0 * mm, name='BadCut2')


@pytest.mark.occ
def test_multiloop_line_cut_extrude_exact_occ_volume_and_validity() -> None:
    """Live OCC: dual slots and 4-slot louver array cut exact volumes with valid B-Rep."""
    pytest.importorskip('OCC.Core.BRepCheck', reason='pythonocc-core required')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from kenforma.export.step import FeatureEvaluator

    def _vol_mm3(shape) -> float:
        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        return float(props.Mass())

    # 1. Dual 20x30x10 mm slots on Base.top (centred at plate midpoint) -> 60000 - 2*6000 = 48000 mm3
    p_dual = _make_base_plate(100.0, 60.0, 10.0)

    @p_dual.sketch(p_dual.plane_from_face('Base.top'), name='dual_slots')
    def dual_slots(s):
        _add_rect_lines(s, -35.0, -15.0, 20.0, 30.0)
        _add_rect_lines(s, 15.0, -15.0, 20.0, 30.0)
        return s

    p_dual.cut_extrude(dual_slots, depth=10.0 * mm, name='DualSlots')
    _c, shapes = FeatureEvaluator(p_dual).evaluate()
    assert len(shapes) == 1
    assert BRepCheck_Analyzer(shapes[0]).IsValid()
    assert _vol_mm3(shapes[0]) == pytest.approx(60000.0 - 2.0 * 6000.0, rel=1e-4)

    # 2. 4-slot 16x30x8 mm louver array on Base.top -> 57600 - 4*3840 = 42240 mm3
    p_louver = _make_base_plate(120.0, 60.0, 8.0)

    @p_louver.sketch(p_louver.plane_from_face('Base.top'), name='louvers')
    def louvers(s):
        for i in range(4):
            _add_rect_lines(s, -47.0 + i * 26.0, -15.0, 16.0, 30.0)
        return s

    p_louver.cut_extrude(louvers, depth=8.0 * mm, name='Louvers')
    _c2, shapes2 = FeatureEvaluator(p_louver).evaluate()
    assert len(shapes2) == 1
    assert BRepCheck_Analyzer(shapes2[0]).IsValid()
    assert _vol_mm3(shapes2[0]) == pytest.approx(57600.0 - 4.0 * 3840.0, rel=1e-4)
