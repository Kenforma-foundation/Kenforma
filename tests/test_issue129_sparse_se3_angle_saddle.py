"""Regression tests for Issue #129: sparse_se3 mate_angle & mate_limit_angle 0°/180° saddle escape."""

from __future__ import annotations

import math
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, degree, mm

_BLOCK = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline([(0.0 * mm, 0.0 * mm), (10.0 * mm, 0.0 * mm), (10.0 * mm, 10.0 * mm), (0.0 * mm, 10.0 * mm)])
    return sk
part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""


def _write_block(tmp_path: Path) -> None:
    (tmp_path / 'block.kenforma').write_text(_BLOCK, encoding='utf-8')


def _axis_angle_deg(inst_a, inst_b, axis: str = 'X') -> float:
    ax_map = {'X': np.array([1.0, 0.0, 0.0]), 'Y': np.array([0.0, 1.0, 0.0]), 'Z': np.array([0.0, 0.0, 1.0])}
    v = ax_map[axis]
    na = inst_a.transform[:3, :3] @ v
    nb = inst_b.transform[:3, :3] @ v
    dot = max(-1.0, min(1.0, float(np.dot(na, nb))))
    return math.degrees(math.acos(dot))


@pytest.mark.parametrize('target_deg', [0.0, 30.0, 60.0, 90.0, 120.0, 135.0])
def test_sparse_se3_mate_angle_from_exact_zero_saddle_drives_gear_and_screw(tmp_path: Path, target_deg: float):
    """Starting at exact phi=0° (n_a == n_b), mate_angle converges and drives 2:1 gear + screw."""
    _write_block(tmp_path)

    def _run(backend: str):
        asm = Assembly(name='saddle_drive', units=UnitSystem(length=mm, angle=degree), base_path=tmp_path)
        frame = asm.insert('block.kenforma', name='Frame')
        pinion = asm.insert('block.kenforma', name='Pinion')
        gear = asm.insert('block.kenforma', name='Gear')
        nut = asm.insert('block.kenforma', name='Nut')

        frame.fixed()
        asm.mate_fixed(frame)

        # Pinion concentric on Frame Z, starting at exact 0° (n_a == n_b == +X)
        asm.mate_concentric(frame.axis('Z'), pinion.axis('Z'), name='PinionConc')
        asm.mate_coincident(frame.face('+Z'), pinion.face('+Z'), name='PinionZ')
        asm.mate_angle(frame.axis('X'), pinion.axis('X'), target_deg * degree, name='DriveAngle')

        # 2:1 driven gear (20T -> 40T) spinning freely on a fixed shaft at X=50 mm
        gear_shaft = asm.insert('block.kenforma', name='GearShaft')
        gear_shaft.translate(50.0 * mm, 0.0 * mm, 0.0 * mm)
        gear_shaft.fixed()
        asm.mate_fixed(gear_shaft)
        gear.translate(50.0 * mm, 0.0 * mm, 0.0 * mm)
        asm.mate_concentric(gear_shaft.axis('Z'), gear.axis('Z'), name='GearConc')
        asm.mate_coincident(gear_shaft.face('+Z'), gear.face('+Z'), name='GearZ')
        asm.mate_gear(pinion.axis('Z'), gear.axis('Z'), teeth_a=20, teeth_b=40, name='Gear2to1')

        # Screw nut starting at Z=220 mm, coupled to Pinion with 20 mm pitch (left-hand so +turn -> -Z)
        # Rotation locked to Frame so relative turn = -pinion_turn -> 220 - (20/360)*theta
        nut.translate(0.0 * mm, 0.0 * mm, 220.0 * mm)
        asm.mate_aligned(frame.axis('X'), nut.axis('X'), name='NutNoSpin')
        asm.mate_screw(pinion.axis('Z'), nut.axis('Z'), pitch=20.0 * mm, reverse=False, name='LeadScrew')

        res = asm.solve(backend=backend, tol=1e-7, max_iter=150)
        return (
            res,
            _axis_angle_deg(frame, pinion, 'X'),
            _axis_angle_deg(frame, gear, 'X'),
            float(nut.transform[2, 3]) * 1000.0,
        )

    res_se3, pin_deg, gear_deg, nut_z_mm = _run('sparse_se3')
    assert res_se3.converged is True
    assert res_se3.residual < 1e-6
    assert pin_deg == pytest.approx(target_deg, abs=1e-3)
    assert gear_deg == pytest.approx(0.5 * target_deg, abs=1e-3)
    # 220 - (20/360) * target_deg -> 220.0, 218.333, 216.667, 215.0, 212.5, 210.0 mm
    expected_z_mm = 220.0 - (20.0 / 360.0) * target_deg
    assert nut_z_mm == pytest.approx(expected_z_mm, abs=0.05)

    # Verify parity with backend='auto' on interior sweep angles
    if target_deg in (0.0, 30.0, 60.0, 90.0):
        res_auto, pin_auto, gear_auto, _nut_auto = _run('auto')
        assert res_auto.converged is True
        assert pin_deg == pytest.approx(pin_auto, abs=0.1)
        assert gear_deg == pytest.approx(gear_auto, abs=0.1)


@pytest.mark.parametrize(('start_deg', 'target_deg'), [(0.0, 180.0), (180.0, 0.0)])
def test_sparse_se3_mate_angle_escapes_0_and_180_degree_saddles(tmp_path: Path, start_deg: float, target_deg: float):
    """Exact 0° -> 180° and 180° -> 0° collinear saddles both escape and converge."""
    _write_block(tmp_path)
    asm = Assembly(name='saddle_180', units=UnitSystem(length=mm, angle=degree), base_path=tmp_path)
    base = asm.insert('block.kenforma', name='Base')
    arm = asm.insert('block.kenforma', name='Arm')
    base.fixed()
    asm.mate_fixed(base)
    if start_deg != 0.0:
        arm.set_pose(0.0 * mm, 0.0 * mm, 0.0 * mm, rz=start_deg * degree)
    asm.mate_concentric(base.axis('Z'), arm.axis('Z'), name='Hinge')
    asm.mate_coincident(base.face('+Z'), arm.face('+Z'), name='Flush')
    asm.mate_angle(base.axis('X'), arm.axis('X'), target_deg * degree, name='TargetAngle')

    res = asm.solve(backend='sparse_se3', tol=1e-7, max_iter=100)
    assert res.converged is True
    assert res.residual < 1e-6
    assert _axis_angle_deg(base, arm, 'X') == pytest.approx(target_deg, abs=1e-3)


def test_sparse_se3_limit_angle_escapes_zero_degree_saddle(tmp_path: Path):
    """Starting at exact phi=0° with min_angle=30°, mate_limit_angle escapes 0° saddle and hits 30°."""
    _write_block(tmp_path)
    asm = Assembly(name='limit_saddle', units=UnitSystem(length=mm, angle=degree), base_path=tmp_path)
    base = asm.insert('block.kenforma', name='Base')
    arm = asm.insert('block.kenforma', name='Arm')
    base.fixed()
    asm.mate_fixed(base)
    asm.mate_concentric(base.axis('Z'), arm.axis('Z'), name='Hinge')
    asm.mate_coincident(base.face('+Z'), arm.face('+Z'), name='Flush')
    asm.mate_limit_angle(base.axis('X'), arm.axis('X'), 30.0 * degree, 90.0 * degree, name='Min30')

    res = asm.solve(backend='sparse_se3', tol=1e-7, max_iter=100)
    assert res.converged is True
    assert res.residual < 1e-6
    assert _axis_angle_deg(base, arm, 'X') == pytest.approx(30.0, abs=1e-3)


def test_zero_occ_import_hygiene_sparse_se3_saddle():
    code = (
        'import sys, kenforma.assembly._sparse_se3_saddle, kenforma.assembly.sparse_se3_solver; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
