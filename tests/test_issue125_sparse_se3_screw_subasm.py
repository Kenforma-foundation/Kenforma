"""Regression tests for Issue #125: sparse_se3 support for MateType.SCREW & SubassemblyInstance."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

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

_SLIDER = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm

assembly = Assembly(name='slider', units=UnitSystem('mm', 'degree'))
base = assembly.insert('block.kenforma', name='base')
slider = assembly.insert('block.kenforma', name='slider')
base.fixed()
assembly.mate_fixed(base)
slider.translate(25.0 * mm, 0.0 * mm, 0.0 * mm)
assembly.mate_aligned(base.axis('X'), slider.axis('X'), name='slide_x')
assembly.mate_aligned(base.axis('Y'), slider.axis('Y'), name='slide_y')
assembly.mate_aligned(base.axis('Z'), slider.axis('Z'), name='slide_z')
assembly.mate_coincident(base.face('+Y'), slider.face('+Y'), name='lock_y')
assembly.mate_coincident(base.face('+Z'), slider.face('+Z'), name='lock_z')
"""


def _write_slider(tmp_path: Path) -> None:
    (tmp_path / 'block.kenforma').write_text(_BLOCK, encoding='utf-8')
    (tmp_path / 'slider.kenforma').write_text(_SLIDER, encoding='utf-8')


@pytest.mark.parametrize('reverse', [False, True])
def test_sparse_se3_mate_screw_matches_auto_backend(tmp_path: Path, reverse: bool):
    """Coupled axial translation + rotation ds = sign * (pitch / 2*pi) * dtheta."""
    _write_slider(tmp_path)
    pitch_mm = 8.0

    def _run(backend: str):
        asm = Assembly(name='screw_asm', units=UnitSystem(length=mm, angle=degree), base_path=tmp_path)
        screw = asm.insert('block.kenforma', name='Screw')
        nut = asm.insert('block.kenforma', name='Nut')
        screw.fixed()
        asm.mate_fixed(screw)
        screw_mate = asm.mate_screw(
            screw.axis('Z'), nut.axis('Z'), pitch=pitch_mm * mm, reverse=reverse, name='LeadScrew'
        )
        # Rotate nut by +90 deg around Z -> axial travel should be +/- pitch/4
        asm.mate_angle(screw.axis('X'), nut.axis('X'), 90.0 * degree, name='Turn90')
        nut.set_pose(0.0 * mm, 0.0 * mm, 0.0 * mm, rz=85.0 * degree)
        res = asm.solve(backend=backend, tol=1e-7, max_iter=100)
        return res, nut.transform[:3, 3].copy(), screw_mate.residual()

    res_se3, t_se3, r_se3 = _run('sparse_se3')
    res_auto, t_auto, r_auto = _run('auto')
    assert res_se3.converged is True
    assert res_auto.converged is True
    expected_z_m = (-1.0 if reverse else 1.0) * (pitch_mm * 0.25) * 1e-3
    assert t_se3[2] == pytest.approx(expected_z_m, abs=1e-5)
    assert t_se3 == pytest.approx(t_auto, abs=1e-5)
    assert r_se3 < 1e-5
    assert r_auto < 1e-5


def test_sparse_se3_rigid_and_flexible_subassembly(tmp_path: Path):
    """Both rigid (flexible=False) and flexible (flexible=True) SubassemblyInstance solve on sparse_se3."""
    _write_slider(tmp_path)

    # 1. Rigid subassembly moved by parent distance mate -> all children propagate rigidly
    asm_rigid = Assembly(name='parent_rigid', units=UnitSystem(length=mm, angle=degree), base_path=tmp_path)
    anchor = asm_rigid.insert('block.kenforma', name='anchor')
    anchor.fixed()
    asm_rigid.mate_fixed(anchor)
    sub_r = asm_rigid.insert_assembly('slider.kenforma', name='rigid_sub', flexible=False)
    asm_rigid.mate_aligned(anchor.axis('X'), sub_r.axis('base', 'X'))
    asm_rigid.mate_aligned(anchor.axis('Y'), sub_r.axis('base', 'Y'))
    asm_rigid.mate_aligned(anchor.axis('Z'), sub_r.axis('base', 'Z'))
    asm_rigid.mate_distance(anchor.face('+X'), sub_r.face('base', '+X'), 40.0 * mm)
    asm_rigid.mate_coincident(anchor.face('+Y'), sub_r.face('base', '+Y'))
    asm_rigid.mate_coincident(anchor.face('+Z'), sub_r.face('base', '+Z'))

    res_r = asm_rigid.solve(backend='sparse_se3', tol=1e-7, max_iter=100)
    assert res_r.converged is True
    base_pos = sub_r.instance('base').transform[:3, 3]
    slider_pos = sub_r.instance('slider').transform[:3, 3]
    assert base_pos[0] == pytest.approx(0.040, abs=1e-5)
    assert (slider_pos[0] - base_pos[0]) == pytest.approx(0.025, abs=1e-5)

    # 2. Flexible subassembly driven by parent distance mate -> slider moves relative to fixed base
    asm_flex = Assembly(name='parent_flex', units=UnitSystem(length=mm, angle=degree), base_path=tmp_path)
    sub_f = asm_flex.insert_assembly('slider.kenforma', name='flex_sub', flexible=True)
    asm_flex.mate_distance(sub_f.face('base', '+X'), sub_f.face('slider', '+X'), 35.0 * mm)
    res_f = asm_flex.solve(backend='sparse_se3', tol=1e-7, max_iter=100)
    assert res_f.converged is True
    f_base = sub_f.instance('base').transform[:3, 3]
    f_slider = sub_f.instance('slider').transform[:3, 3]
    assert f_base[0] == pytest.approx(0.0, abs=1e-5)
    assert f_slider[0] == pytest.approx(0.035, abs=1e-5)


def test_sparse_se3_eight_part_mixed_mates_and_subassemblies(tmp_path: Path):
    """8+ part assembly with concentric, distance, angle, limit_angle, gear, screw, rigid & flexible subassemblies."""
    _write_slider(tmp_path)

    def _build_and_solve(backend: str):
        asm = Assembly(name='eight_part_mech', units=UnitSystem(length=mm, angle=degree), base_path=tmp_path)
        frame = asm.insert('block.kenforma', name='Frame')
        frame.fixed()
        asm.mate_fixed(frame)

        shaft = asm.insert('block.kenforma', name='Shaft')
        gear_b = asm.insert('block.kenforma', name='GearB')
        nut = asm.insert('block.kenforma', name='Nut')
        arm = asm.insert('block.kenforma', name='Arm')
        stop_arm = asm.insert('block.kenforma', name='StopArm')

        # Rigid subassembly (2 parts) + flexible subassembly (2 parts) -> 10 parts total (>= 8)
        rigid_sub = asm.insert_assembly('slider.kenforma', name='RigidSub', flexible=False)
        flex_sub = asm.insert_assembly('slider.kenforma', name='FlexSub', flexible=True)

        # 1. Concentric + distance on Shaft
        asm.mate_concentric(frame.axis('Z'), shaft.axis('Z'), name='ShaftConc')
        asm.mate_distance(frame.face('+Z'), shaft.face('+Z'), 15.0 * mm, name='ShaftDist')

        # 2. Gear coupling between Shaft and GearB
        gear_b.translate(30.0 * mm, 0.0 * mm, 0.0 * mm)
        asm.mate_aligned(frame.axis('Z'), gear_b.axis('Z'), name='GearAlign')
        asm.mate_distance(frame.face('+X'), gear_b.face('+X'), 30.0 * mm, name='GearX')
        asm.mate_coincident(frame.face('+Y'), gear_b.face('+Y'), name='GearY')
        asm.mate_coincident(frame.face('+Z'), gear_b.face('+Z'), name='GearZ')
        asm.mate_gear(shaft.axis('Z'), gear_b.axis('Z'), teeth_a=20, teeth_b=40, name='Gear2to1')

        # 3. Screw coupling between Frame and Nut
        asm.mate_screw(frame.axis('Z'), nut.axis('Z'), pitch=4.0 * mm, name='Screw4mm')
        asm.mate_angle(frame.axis('X'), nut.axis('X'), 45.0 * degree, name='NutAngle')
        nut.set_pose(0.0 * mm, 0.0 * mm, 0.0 * mm, rz=40.0 * degree)

        # 4. Angle + Limit-Angle on Arm / StopArm
        asm.mate_concentric(frame.axis('Z'), arm.axis('Z'), name='ArmConc')
        asm.mate_coincident(frame.face('+Z'), arm.face('+Z'), name='ArmZ')
        asm.mate_angle(frame.axis('X'), arm.axis('X'), 30.0 * degree, name='ArmAngle')

        asm.mate_concentric(frame.axis('Z'), stop_arm.axis('Z'), name='StopConc')
        asm.mate_coincident(frame.face('+Z'), stop_arm.face('+Z'), name='StopZ')
        asm.mate_limit_angle(frame.axis('X'), stop_arm.axis('X'), 0.0 * degree, 60.0 * degree, name='StopLimit')

        # 5. Rigid subassembly mated to Frame
        asm.mate_aligned(frame.axis('X'), rigid_sub.axis('base', 'X'), name='RSubAX')
        asm.mate_aligned(frame.axis('Y'), rigid_sub.axis('base', 'Y'), name='RSubAY')
        asm.mate_aligned(frame.axis('Z'), rigid_sub.axis('base', 'Z'), name='RSubAZ')
        asm.mate_distance(frame.face('+X'), rigid_sub.face('base', '+X'), 50.0 * mm, name='RSubDX')
        asm.mate_coincident(frame.face('+Y'), rigid_sub.face('base', '+Y'), name='RSubCY')
        asm.mate_coincident(frame.face('+Z'), rigid_sub.face('base', '+Z'), name='RSubCZ')

        # 6. Flexible subassembly internal slider driven by parent distance mate
        asm.mate_distance(flex_sub.face('base', '+X'), flex_sub.face('slider', '+X'), 30.0 * mm, name='FSubDX')

        res = asm.solve(backend=backend, tol=1e-6, max_iter=300)
        return (
            res,
            shaft.transform[:3, 3].copy(),
            nut.transform[:3, 3].copy(),
            rigid_sub.instance('slider').transform[:3, 3].copy(),
            flex_sub.instance('slider').transform[:3, 3].copy(),
        )

    res_se3, shaft_se3, nut_se3, rsub_se3, fsub_se3 = _build_and_solve('sparse_se3')
    res_auto, shaft_auto, nut_auto, rsub_auto, fsub_auto = _build_and_solve('auto')
    assert res_se3.converged is True
    assert res_auto.converged is True
    assert shaft_se3[2] == pytest.approx(0.015, abs=1e-4)
    assert shaft_se3[2] == pytest.approx(shaft_auto[2], abs=1e-4)
    assert nut_se3[2] == pytest.approx(0.004 * (45.0 / 360.0), abs=1e-4)
    # Periodic screw phase parity (exact up to whole pitch turns)
    dz_screw = float(nut_auto[2] - nut_se3[2])
    assert abs(dz_screw - round(dz_screw / 0.004) * 0.004) < 1e-4
    assert rsub_se3[0] == pytest.approx(0.075, abs=1e-4)
    assert rsub_se3[0] == pytest.approx(rsub_auto[0], abs=1e-4)
    assert fsub_se3[0] == pytest.approx(0.030, abs=1e-4)
    assert fsub_se3[0] == pytest.approx(fsub_auto[0], abs=1e-4)


def test_sparse_se3_unsupported_mate_error_names_exact_kind(tmp_path: Path):
    """Unsupported mate kinds raise ValueError naming the exact MateType."""
    _write_slider(tmp_path)
    asm = Assembly(name='unsupported_test', units=UnitSystem(length=mm, angle=degree), base_path=tmp_path)
    a = asm.insert('block.kenforma', name='A')
    b = asm.insert('block.kenforma', name='B')
    a.fixed()
    asm.mate_fixed(a)
    asm.mate_width(a.face('+X'), a.face('-X'), b.face('+X'), b.face('-X'), name='CenterB')
    with pytest.raises(ValueError, match=r"sparse_se3.*WIDTH"):
        asm.solve(backend='sparse_se3')


def test_zero_occ_import_hygiene_sparse_se3():
    code = (
        'import sys, kenforma.assembly.sparse_se3_solver; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
