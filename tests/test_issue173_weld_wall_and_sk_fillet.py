"""Regression tests for Issue #173: weld_distortion local wall thickness & sk.fillet divide warning."""

from __future__ import annotations

import subprocess
import sys
import warnings

import pytest

from kenforma.fem.coupled_weld_distortion_brep import (
    STEEL_A36,
    analyze_brep_weld_distortion,
    coaxial_cylinder_wall_samples,
    weighted_median_thickness,
)
from kenforma.runner import KenformaRunner


def test_coaxial_cylinder_wall_samples_and_weighted_median_plain():
    """Coaxial inner/outer cylinders contribute local tube/cup wall thickness."""
    # Two coaxial DOM tubes (R_out=14, R_in=10 -> 4 mm wall) + 40 mm tall cup (R_out=22, R_in=16 -> 6 mm wall)
    # Plus an unrelated solid pin (no coaxial inner bore) that must be ignored.
    cylinders = [
        ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 22.0, 0.0, 40.0, False, 5529.0),
        ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 16.0, 0.0, 40.0, True, 4021.0),
        ((20.0, -20.0, 20.0), (1.0, 0.0, 0.0), 14.0, 20.0, 260.0, False, 21111.0),
        ((20.0, -20.0, 20.0), (1.0, 0.0, 0.0), 10.0, 20.0, 260.0, True, 15080.0),
        ((100.0, 80.0, 0.0), (0.0, 0.0, 1.0), 8.0, 0.0, 30.0, False, 1508.0),
    ]
    cyl_samples = coaxial_cylinder_wall_samples(cylinders)
    assert len(cyl_samples) == 4
    wall_vals = sorted(round(t, 3) for t, _ in cyl_samples)
    assert wall_vals == [4.0, 4.0, 6.0, 6.0]

    # Combine with 40 mm cup end-cap planar separation (small annular area)
    all_samples = [(40.0, 716.0), (40.0, 716.0), *cyl_samples]
    rep_t = weighted_median_thickness(all_samples)
    assert rep_t is not None
    assert 3.5 <= rep_t <= 6.5


def test_sk_fillet_emits_zero_runtime_warnings_slot_and_polygon():
    """sk.fillet on slot-consuming walls and multi-corner polygons emits zero RuntimeWarnings."""
    slot_src = (
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='slot_fillet', units=UnitSystem('mm', 'degree'), "
        "material=Material.steel(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def prof(sk):\n"
        "    p0 = sk.point(0*mm, 0*mm)\n"
        "    p1 = sk.point(20*mm, 0*mm)\n"
        "    p2 = sk.point(20*mm, 20*mm)\n"
        "    p3 = sk.point(0*mm, 20*mm)\n"
        "    l1 = sk.line(p0, p1)\n"
        "    l2 = sk.line(p1, p2)\n"
        "    l3 = sk.line(p2, p3)\n"
        "    l4 = sk.line(p3, p0)\n"
        "    sk.fillet(l1, l2, 10*mm)\n"
        "    sk.fillet(l2, l3, 10*mm)\n"
        "    return sk\n"
        "part.extrude(prof, depth=10*mm, name='Body')\n"
    )
    poly_src = (
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='poly_fillet', units=UnitSystem('mm', 'degree'), "
        "material=Material.steel(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def prof(sk):\n"
        "    pts = [\n"
        "        sk.point(0*mm, 0*mm), sk.point(80*mm, 0*mm),\n"
        "        sk.point(100*mm, 30*mm), sk.point(90*mm, 70*mm),\n"
        "        sk.point(20*mm, 80*mm), sk.point(-10*mm, 40*mm),\n"
        "    ]\n"
        "    lines = [sk.line(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]\n"
        "    for i in range(len(lines)):\n"
        "        sk.fillet(lines[i], lines[(i + 1) % len(lines)], 8*mm)\n"
        "    return sk\n"
        "part.extrude(prof, depth=10*mm, name='Body')\n"
    )
    runner = KenformaRunner()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always', RuntimeWarning)
        res_slot = runner.run_source(slot_src)
        res_poly = runner.run_source(poly_src)

    runtime_warnings = [w for w in caught if issubclass(w.category, RuntimeWarning)]
    assert runtime_warnings == [], [str(w.message) for w in runtime_warnings]
    assert res_slot.success is True
    assert res_slot.errors == []
    assert res_poly.success is True
    assert res_poly.errors == []


def test_zero_occ_import_hygiene_issue173():
    """Importing weld distortion and solver modules must not pull in OCC/Qt/GL."""
    code = (
        "import sys, kenforma.fem.coupled_weld_distortion_brep, "
        "kenforma.solver.constraints, kenforma.solver.solver; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden eager imports: {bad}'"
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_occ_tubular_weldment_plate_thickness_uses_local_wall_not_cup_height():
    """Tubular weldment with 4 mm DOM tubes + 40 mm cup infers local wall, not 40 mm height."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    # 40 mm tall outer ball-joint cup (OD=44 mm, ID=32 mm -> 6 mm wall)
    cup_out = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 22.0, 40.0).Shape()
    cup_in = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, -1.0), gp_Dir(0.0, 0.0, 1.0)), 16.0, 42.0).Shape()
    cup = BRepAlgoAPI_Cut(cup_out, cup_in).Shape()

    # Two 4 mm wall DOM tubes (OD=28 mm, ID=20 mm, L=240 mm)
    t1_out = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(18.0, -20.0, 20.0), gp_Dir(1.0, 0.0, 0.0)), 14.0, 240.0).Shape()
    t1_in = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(17.0, -20.0, 20.0), gp_Dir(1.0, 0.0, 0.0)), 10.0, 242.0).Shape()
    tube1 = BRepAlgoAPI_Cut(t1_out, t1_in).Shape()

    t2_out = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(18.0, 20.0, 20.0), gp_Dir(1.0, 0.0, 0.0)), 14.0, 240.0).Shape()
    t2_in = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(17.0, 20.0, 20.0), gp_Dir(1.0, 0.0, 0.0)), 10.0, 242.0).Shape()
    tube2 = BRepAlgoAPI_Cut(t2_out, t2_in).Shape()

    # 6 mm thick gusset joining the tubes
    gusset = BRepPrimAPI_MakeBox(gp_Pnt(30.0, -14.0, 17.0), 50.0, 28.0, 6.0).Shape()

    weldment = BRepAlgoAPI_Fuse(BRepAlgoAPI_Fuse(BRepAlgoAPI_Fuse(cup, tube1).Shape(), tube2).Shape(), gusset).Shape()
    rep = analyze_brep_weld_distortion(weldment, material=STEEL_A36)
    assert 3.5 <= rep.plate_thickness_mm <= 10.0
    assert rep.plate_thickness_mm < 20.0

    # Standalone 40 mm tall hollow cup also reports its 6 mm wall, not 40 mm height
    rep_cup = analyze_brep_weld_distortion(cup, material=STEEL_A36)
    assert rep_cup.plate_thickness_mm == pytest.approx(6.0, abs=0.2)
