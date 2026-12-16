"""Tests for Issue #89: mate_fixed pose preservation, sparse_se3 angle/limit/gear, signed limit_angle, Pint AxisRef/FaceRef, and DXF BEND layer."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly, AxisRef, FaceRef
from kenforma.sheet_metal import MasterHull, PanelSpec
from kenforma.units import UnitSystem, degree, mm

_BLOCK = 'examples/filleted_block.kenforma'


def test_mate_fixed_preserves_set_pose_and_supports_at_origin() -> None:
    asm = Assembly(name='FixedPoseTest', units=UnitSystem('mm', 'degree'))
    chassis = asm.insert(_BLOCK, name='chassis')
    chassis.set_pose(tx=500.0 * mm, ty=-120.0 * mm, tz=350.0 * mm, rz=15.0 * degree)
    expected = chassis.transform.copy()

    # Default mate_fixed preserves current pose (does NOT wipe set_pose)
    asm.mate_fixed(chassis, name='ground_chassis')
    np.testing.assert_allclose(chassis.transform, expected, atol=1e-9)

    # Explicit at_origin=True resets to identity
    pin = asm.insert(_BLOCK, name='pin')
    pin.set_pose(tx=100.0 * mm, ty=200.0 * mm, tz=300.0 * mm)
    asm.mate_fixed(pin, name='ground_origin', at_origin=True)
    np.testing.assert_allclose(pin.transform, np.eye(4), atol=1e-9)


def test_axis_ref_and_face_ref_accept_pint_quantity_tuples_and_si_floats() -> None:
    asm = Assembly(name='RefUnitsTest', units=UnitSystem('mm', 'degree'))
    inst = asm.insert(_BLOCK, name='link')

    ax_q = AxisRef(inst, 'kingpin', direction_local=np.array([0.0, 0.0, 1.0]), point_local=(100.0 * mm, -50.0 * mm, 25.0 * mm))
    np.testing.assert_allclose(ax_q.point_local, np.array([0.1, -0.05, 0.025]), atol=1e-12)

    f_q = FaceRef(inst, 'mount', normal_local=np.array([0.0, 0.0, 1.0]), point_local=(200.0 * mm, 0.0 * mm, 50.0 * mm))
    np.testing.assert_allclose(f_q.point_local, np.array([0.2, 0.0, 0.05]), atol=1e-12)

    # Raw SI float meters remain 100% backwards-compatible
    ax_f = AxisRef(inst, 'raw_ax', direction_local=np.array([1.0, 0.0, 0.0]), point_local=np.array([0.1, 0.2, 0.3]))
    np.testing.assert_allclose(ax_f.point_local, np.array([0.1, 0.2, 0.3]), atol=1e-12)


def test_mate_limit_angle_allows_signed_symmetric_ranges() -> None:
    asm = Assembly(name='SteeringLimit', units=UnitSystem('mm', 'degree'))
    chassis = asm.insert(_BLOCK, name='chassis')
    knuckle = asm.insert(_BLOCK, name='knuckle')
    asm.mate_fixed(chassis, name='ground')

    lim = asm.mate_limit_angle(
        chassis.axis('X'),
        knuckle.axis('X'),
        minimum=-36.0 * degree,
        maximum=36.0 * degree,
        name='steer_lock',
    )
    assert math.isclose(math.degrees(lim.mech.lo), -36.0, abs_tol=1e-6)
    assert math.isclose(math.degrees(lim.mech.hi), 36.0, abs_tol=1e-6)

    with pytest.raises(ValueError):
        asm.mate_limit_angle(chassis.axis('X'), knuckle.axis('X'), minimum=-185.0 * degree, maximum=30.0 * degree)


def test_sparse_se3_solves_angle_limit_angle_and_gear_mates() -> None:
    asm = Assembly(name='SteeringSparseSE3', units=UnitSystem('mm', 'degree'))
    frame = asm.insert(_BLOCK, name='frame')
    frame.set_pose(tx=100.0 * mm, ty=0.0 * mm, tz=50.0 * mm)
    asm.mate_fixed(frame, name='ground_frame')

    arm = asm.insert(_BLOCK, name='arm')
    arm.set_pose(tx=100.0 * mm, ty=0.0 * mm, tz=50.0 * mm, rz=20.0 * degree)

    gear_b = asm.insert(_BLOCK, name='gear_b')
    gear_b.set_pose(tx=150.0 * mm, ty=0.0 * mm, tz=50.0 * mm, rz=10.0 * degree)

    asm.mate_concentric(frame.axis('Z'), arm.axis('Z'), name='hinge')
    asm.mate_angle(frame.axis('X'), arm.axis('X'), 30.0 * degree, name='camber_angle')
    asm.mate_limit_angle(frame.axis('X'), arm.axis('X'), -45.0 * degree, 45.0 * degree, name='steer_limit')
    asm.mate_gear(arm.axis('Z'), gear_b.axis('Z'), teeth_a=20, teeth_b=10, name='rack_pinion')

    res = asm.solve_mates(backend='sparse_se3', tol=1e-6, max_iter=80)
    assert res.gradient_backend == 'sparse-se3'
    assert res.converged is True
    # Grounded frame kept its set_pose (100, 0, 50) mm
    np.testing.assert_allclose(frame.transform[:3, 3], np.array([0.1, 0.0, 0.05]), atol=1e-5)
    # Arm X-axis reached 30 deg from frame X-axis
    cos_ang = float(np.dot(frame.axis('X').direction_world, arm.axis('X').direction_world))
    assert math.isclose(math.degrees(math.acos(max(-1.0, min(1.0, cos_ang)))), 30.0, abs_tol=1.0)


def test_master_hull_dxf_pack_emits_bend_layer_for_slip_roll_panels(tmp_path: Path) -> None:
    xs = np.linspace(0.0, 1000.0, 15)
    ys = np.linspace(-300.0, 300.0, 15)
    verts = np.asarray(
        [(float(x), float(y), math.sqrt(max(800.0 ** 2 - y * y, 1.0))) for x in xs for y in ys],
        dtype=np.float64,
    )
    faces = []
    nx, ny = len(xs), len(ys)
    for i in range(nx - 1):
        for j in range(ny - 1):
            a = i * ny + j
            b = (i + 1) * ny + j
            c = (i + 1) * ny + (j + 1)
            d = i * ny + (j + 1)
            faces.append((a, b, c))
            faces.append((a, c, d))

    hull = MasterHull.from_mesh((verts, np.asarray(faces, dtype=np.int32)))
    panels = hull.split_panels(
        cut_curves=[PanelSpec(name='curved_roof', bounds_x=(100.0, 900.0))],
        shutline_gap=3.0 * mm,
        hem_return=8.0 * mm,
    )
    report = panels.fit_manufacturable(thickness=1.2 * mm, max_deviation_mm=1.5)
    assert report.panels[0].process_class == 'slip_roll'
    assert report.panels[0].bend_count >= 1

    dxf_map = panels.export_dxf_pack(tmp_path / 'dxf')
    assert 'curved_roof' in dxf_map
    dxf_text = dxf_map['curved_roof'].read_text(encoding='utf-8')
    assert '\n8\nOUTLINE\n' in dxf_text
    assert '\n8\nBEND\n' in dxf_text
