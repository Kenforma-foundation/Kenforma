"""Regression tests for Issue #188: OCC fallback meshes use solved inst.transform."""

from __future__ import annotations

import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.ui.gl._occ_mesh_fallback import _instance_world_xform
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.gl.imported_mesh import collect_assembly_imported_meshes
from kenforma.units import UnitSystem, mm


def _translation(tx: float, ty: float, tz: float) -> np.ndarray:
    mat = np.eye(4, dtype=np.float64)
    mat[:3, 3] = (tx, ty, tz)
    return mat


def test_instance_world_xform_prefers_solved_transform_over_initial():
    """Solved inst.transform wins over stale _initial_transform; nested _world_leaf_transform wins all."""
    init_t = _translation(0.015, 0.010, 0.0)
    solved_t = _translation(0.020, 0.0, 0.0)
    inst = SimpleNamespace(
        _initial_transform=init_t,
        transform=solved_t,
        part=None,
    )
    out = _instance_world_xform(inst)
    np.testing.assert_allclose(out, solved_t, atol=1e-12)

    # Nested subassembly leaf carries composed world matrix in _world_leaf_transform
    leaf_t = _translation(0.050, -0.020, 0.005)
    inst_nested = SimpleNamespace(
        _initial_transform=init_t,
        transform=solved_t,
        _world_leaf_transform=leaf_t,
        part=None,
    )
    np.testing.assert_allclose(_instance_world_xform(inst_nested), leaf_t, atol=1e-12)

    # Falls back to _initial_transform only when solved transform is None
    inst_unsolved = SimpleNamespace(
        _initial_transform=init_t,
        transform=None,
        part=None,
    )
    np.testing.assert_allclose(_instance_world_xform(inst_unsolved), init_t, atol=1e-12)


def test_zero_occ_import_hygiene_issue188():
    """Importing OCC fallback modules must not eagerly import OCC."""
    code = (
        "import sys, kenforma.ui.gl._occ_mesh_fallback, kenforma.ui.gl.imported_mesh; "
        "bad = [m for m in sys.modules if m.startswith('OCC')]; "
        "assert not bad, f'Forbidden eager OCC imports: {bad}'"
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_occ_assembly_fallback_mesh_uses_solved_transform_after_mate_solve(tmp_path):
    """YZ-circle fallback part given an offset set_pose renders at solved inst.transform."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')

    part_a_path = tmp_path / 'base_cube.kenforma'
    part_a_path.write_text(
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='BaseCube', units=UnitSystem('mm', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def cube_sk(sk):\n"
        "    sk.polyline([(-10*mm, -10*mm), (10*mm, -10*mm), (10*mm, 10*mm), (-10*mm, 10*mm)], name='rect')\n"
        "    return sk\n"
        "part.extrude(cube_sk, depth=20*mm, name='Cube')\n",
        encoding='utf-8',
    )

    part_b_path = tmp_path / 'yz_pin.kenforma'
    part_b_path.write_text(
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='YzPin', units=UnitSystem('mm', 'degree'), "
        "material=Material.steel(), registry=ColorRegistry())\n"
        "@part.sketch(part.YZ_plane)\n"
        "def pin_sk(sk):\n"
        "    c = sk.point(0*mm, 0*mm)\n"
        "    sk.circle(c, 6*mm, name='c')\n"
        "    sk.circle(c, 2*mm, name='id')\n"
        "    return sk\n"
        "part.extrude(pin_sk, depth=15*mm, name='Pin')\n",
        encoding='utf-8',
    )

    asm = Assembly(name='issue188_repro', units=UnitSystem('mm', 'degree'))
    inst_a = asm.insert(str(part_a_path), name='A')
    inst_b = asm.insert(str(part_b_path), name='B')
    inst_a.fixed = True

    # Deliberately offset pre-solve start pose (+45 mm X, +30 mm Y) stored in _initial_transform
    inst_b.set_pose(45 * mm, 30 * mm, 10 * mm)
    # Mate B's bottom face flush with A's +X side face and centered at (Y=0, Z=10 mm)
    asm.mate_coincident(inst_b.face('Pin.bottom'), inst_a.face('Cube.side_1'))
    asm.mate_distance(inst_b.face('Pin.bottom'), inst_a.face('Cube.bottom'), distance=10 * mm)
    solved = asm.solve()
    assert solved.converged

    # Verify solver actually moved inst_b away from its stale _initial_transform
    solved_t = np.asarray(inst_b.transform, dtype=np.float64)
    init_t = np.asarray(inst_b._initial_transform, dtype=np.float64)
    assert np.linalg.norm(solved_t[:3, 3] - init_t[:3, 3]) > 0.01

    compiler = GlslSdfCompiler(occ_fallback=False)
    compiler.compile_assembly(asm)
    mesh_set, _remaining = collect_assembly_imported_meshes(asm, undrawn=compiler.last_undrawn)
    assert not mesh_set.is_empty()

    pin_meshes = [m for m in mesh_set.meshes if 'B.' in m.feature_name or 'YzPin' in m.feature_name]
    assert len(pin_meshes) == 1
    bmin, bmax = pin_meshes[0].bbox_si
    center_w = np.array([0.5 * (bmin[i] + bmax[i]) for i in range(3)], dtype=np.float64)
    expected_center = (solved_t @ np.array([0.0075, 0.0, 0.0, 1.0]))[:3]
    stale_center = (init_t @ np.array([0.0075, 0.0, 0.0, 1.0]))[:3]

    np.testing.assert_allclose(center_w, expected_center, atol=5e-4)
    assert np.linalg.norm(center_w - stale_center) > 0.01
