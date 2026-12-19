"""Regression tests for Issue #196: GLSL SDF assembly parts solved to identity."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from kenforma.assembly import Assembly
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, mm


def _translation(tx: float, ty: float, tz: float) -> np.ndarray:
    mat = np.eye(4, dtype=np.float64)
    mat[:3, 3] = (tx, ty, tz)
    return mat


def test_effective_world_transform_preserves_solved_identity():
    """Solved identity transform must not revert to stale _initial_transform."""
    init_t = _translation(0.015, 0.010, 0.005)
    inst_solved_eye = SimpleNamespace(
        transform=np.eye(4, dtype=np.float64),
        _initial_transform=init_t,
        _pose_solved=True,
        part=None,
    )
    np.testing.assert_allclose(
        GlslSdfCompiler._effective_world_transform(inst_solved_eye),
        np.eye(4, dtype=np.float64),
        atol=1e-12,
    )

    # Unsolved instance with transform == I still falls back to _initial_transform
    inst_unsolved_eye = SimpleNamespace(
        transform=np.eye(4, dtype=np.float64),
        _initial_transform=init_t,
        part=None,
    )
    np.testing.assert_allclose(
        GlslSdfCompiler._effective_world_transform(inst_unsolved_eye),
        init_t,
        atol=1e-12,
    )

    # Nested subassembly leaf _world_leaf_transform takes top priority
    leaf_t = _translation(-0.025, 0.040, 0.010)
    inst_nested = SimpleNamespace(
        transform=np.eye(4, dtype=np.float64),
        _initial_transform=init_t,
        _world_leaf_transform=leaf_t,
        part=None,
    )
    np.testing.assert_allclose(
        GlslSdfCompiler._effective_world_transform(inst_nested),
        leaf_t,
        atol=1e-12,
    )

    # Falls back to _initial_transform only when transform is None
    inst_unsolved = SimpleNamespace(
        transform=None,
        _initial_transform=init_t,
        part=None,
    )
    np.testing.assert_allclose(
        GlslSdfCompiler._effective_world_transform(inst_unsolved),
        init_t,
        atol=1e-12,
    )


def test_glsl_sdf_assembly_solved_to_identity_uses_solved_transform(tmp_path):
    """Exact #196 repro: offset set_pose + 3 coincident mates solving B to identity."""
    box_path = tmp_path / 'box.kenforma'
    box_path.write_text(
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='Box', units=UnitSystem('mm', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def box_sk(sk):\n"
        "    sk.polyline([(-10*mm, -10*mm), (10*mm, -10*mm), (10*mm, 10*mm), (-10*mm, 10*mm)], name='rect')\n"
        "    return sk\n"
        "part.extrude(box_sk, depth=20*mm, name='Box')\n",
        encoding='utf-8',
    )

    asm = Assembly(name='issue196_repro', units=UnitSystem('mm', 'degree'))
    inst_a = asm.insert(str(box_path), name='A')
    inst_b = asm.insert(str(box_path), name='B')
    inst_a.fixed = True

    # Deliberately offset start pose stored in _initial_transform
    inst_b.set_pose(15 * mm, 10 * mm, 5 * mm)
    for face_name in ('bottom', 'side_0', 'side_1'):
        asm.mate_coincident(inst_b.face('Box.' + face_name), inst_a.face('Box.' + face_name))

    solved = asm.solve()
    assert solved.converged

    # Confirm B solved to identity while _initial_transform still holds (15, 10, 5) mm
    np.testing.assert_allclose(inst_b.transform[:3, 3], np.zeros(3), atol=1e-5)
    np.testing.assert_allclose(inst_b._initial_transform[:3, 3], [0.015, 0.010, 0.005], atol=1e-9)

    compiler = GlslSdfCompiler()
    compiler.compile_assembly(asm)
    assert compiler.last_undrawn == []

    eff_t = GlslSdfCompiler._effective_world_transform(inst_b)
    np.testing.assert_allclose(eff_t[:3, 3], np.zeros(3), atol=1e-5)
    # Uploaded inverse translation for B must also be ~0, not (-15, -10, -5) mm
    uploaded_inv_t = compiler.last_instance_transforms[1][1]
    np.testing.assert_allclose(uploaded_inv_t, np.zeros(3), atol=1e-5)
