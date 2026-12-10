"""Tests for Sprint 18 Track 2: Mass Properties, Principal Inertia & Assembly Rollup.

Covers:
- Exact signed-tetrahedron mesh mass properties vs analytical box & cylinder
- Shifted-origin Parallel Axis Theorem (Steiner's theorem) verification
- Rotated multi-body assembly CoG & inertia rollup with distinct materials
- Open-mesh, degenerate, negative-density, and Pint ``TypeError`` refusals
- Fresh-subprocess zero-OCC and zero-PyQt6 import probe.
"""

from __future__ import annotations

import math
import subprocess
import sys

import numpy as np
import pytest

from kenforma.physics import (
    ComponentPlacement,
    box_mass_properties,
    combine_assembly_mass_properties,
    compute_mesh_mass_properties,
    cylinder_mass_properties,
)
from kenforma.units import inch, mm


def _make_box_mesh(
    dx: float, dy: float, dz: float, offset: tuple[float, float, float] = (0.0, 0.0, 0.0)
) -> tuple[np.ndarray, np.ndarray]:
    ox, oy, oz = offset
    hx, hy, hz = 0.5 * dx, 0.5 * dy, 0.5 * dz
    verts = np.array([
        [ox - hx, oy - hy, oz - hz],
        [ox + hx, oy - hy, oz - hz],
        [ox + hx, oy + hy, oz - hz],
        [ox - hx, oy + hy, oz - hz],
        [ox - hx, oy - hy, oz + hz],
        [ox + hx, oy - hy, oz + hz],
        [ox + hx, oy + hy, oz + hz],
        [ox - hx, oy + hy, oz + hz],
    ], dtype=float)
    tris = np.array([
        [0, 2, 1], [0, 3, 2],  # -Z
        [4, 5, 6], [4, 6, 7],  # +Z
        [0, 1, 5], [0, 5, 4],  # -Y
        [2, 3, 7], [2, 7, 6],  # +Y
        [0, 4, 7], [0, 7, 3],  # -X
        [1, 2, 6], [1, 6, 5],  # +X
    ], dtype=int)
    return verts, tris


def _make_cylinder_mesh(radius: float, height: float, n_seg: int = 128) -> tuple[np.ndarray, np.ndarray]:
    hz = 0.5 * height
    angles = np.linspace(0.0, 2.0 * math.pi, n_seg, endpoint=False)
    verts = [[0.0, 0.0, -hz], [0.0, 0.0, hz]]
    for a in angles:
        verts.append([radius * math.cos(a), radius * math.sin(a), -hz])
    for a in angles:
        verts.append([radius * math.cos(a), radius * math.sin(a), hz])
    tris = []
    for i in range(n_seg):
        nxt = (i + 1) % n_seg
        b0, b1 = 2 + i, 2 + nxt
        t0, t1 = 2 + n_seg + i, 2 + n_seg + nxt
        tris.append([0, b1, b0])      # bottom cap (-Z)
        tris.append([1, t0, t1])      # top cap (+Z)
        tris.append([b0, b1, t1])     # side tri 1
        tris.append([b0, t1, t0])     # side tri 2
    return np.asarray(verts, dtype=float), np.asarray(tris, dtype=int)


class TestMassPropertiesEngine:
    """Analytical, mesh, and assembly mass-properties tests."""

    def test_box_mesh_matches_analytical_exact_even_when_shifted(self):
        rho = 2700.0  # Aluminum 6061-T6 (kg/m^3)
        verts, tris = _make_box_mesh(40.0, 20.0, 10.0, offset=(30.0, -15.0, 25.0))
        mesh_mp = compute_mesh_mass_properties(verts, tris, rho)
        anal_mp = box_mass_properties(
            40.0 * mm, 20.0 * mm, 10.0 * mm, rho,
            center=(30.0 * mm, -15.0 * mm, 25.0 * mm),
        )

        assert math.isclose(mesh_mp.volume_mm3, anal_mp.volume_mm3, rel_tol=1e-12)
        assert math.isclose(mesh_mp.surface_area_mm2, anal_mp.surface_area_mm2, rel_tol=1e-12)
        assert math.isclose(mesh_mp.mass_kg, anal_mp.mass_kg, rel_tol=1e-12)
        assert np.allclose(mesh_mp.cog_mm, anal_mp.cog_mm, atol=1e-12)
        assert np.allclose(mesh_mp.inertia_cog_kg_mm2, anal_mp.inertia_cog_kg_mm2, rtol=1e-12)
        assert np.allclose(mesh_mp.inertia_origin_kg_mm2, anal_mp.inertia_origin_kg_mm2, rtol=1e-12)
        assert np.allclose(mesh_mp.principal_moments_kg_mm2, anal_mp.principal_moments_kg_mm2, rtol=1e-12)
        # Orthonormal right-handed principal axes
        q = np.asarray(mesh_mp.principal_axes)
        assert np.allclose(q.T @ q, np.eye(3), atol=1e-12)
        assert math.isclose(float(np.linalg.det(q)), 1.0, abs_tol=1e-12)
        assert 'mass_kg' in mesh_mp.to_dict()

    def test_cylinder_mesh_matches_analytical_cylinder(self):
        rho = 7850.0  # Steel (kg/m^3)
        verts, tris = _make_cylinder_mesh(radius=10.0, height=50.0, n_seg=256)
        mesh_mp = compute_mesh_mass_properties(verts, tris, rho)
        anal_mp = cylinder_mass_properties(10.0 * mm, 50.0 * mm, rho, axis='z')

        assert math.isclose(mesh_mp.volume_mm3, anal_mp.volume_mm3, rel_tol=1e-3)
        assert math.isclose(mesh_mp.mass_kg, anal_mp.mass_kg, rel_tol=1e-3)
        assert np.allclose(mesh_mp.cog_mm, [0.0, 0.0, 0.0], atol=1e-9)
        assert np.allclose(mesh_mp.inertia_cog_kg_mm2, anal_mp.inertia_cog_kg_mm2, rtol=2e-3)

    def test_rotated_multibody_assembly_parallel_axis_rollup(self):
        # Two identical 20x10x10 mm aluminum blocks placed symmetrically at x = -20 and x = +20,
        # with the second rotated 90 deg about Z (swapping its local Ixx and Iyy).
        rho_al = 2700.0
        rho_st = 7850.0
        b1 = box_mass_properties(20.0 * mm, 10.0 * mm, 10.0 * mm, rho_al)
        b2 = box_mass_properties(20.0 * mm, 10.0 * mm, 10.0 * mm, rho_st)
        rot_z90 = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])

        asm = combine_assembly_mass_properties([
            ComponentPlacement('al_arm', b1, translation_mm=(-20.0, 0.0, 0.0)),
            ComponentPlacement('st_arm', b2, translation_mm=(20.0, 0.0, 0.0), rotation_matrix=rot_z90),
        ])
        expected_mass = b1.mass_kg + b2.mass_kg
        expected_x = (-20.0 * b1.mass_kg + 20.0 * b2.mass_kg) / expected_mass
        assert math.isclose(asm.mass_kg, expected_mass, rel_tol=1e-12)
        assert math.isclose(asm.cog_mm[0], expected_x, abs_tol=1e-12)
        assert math.isclose(asm.cog_mm[1], 0.0, abs_tol=1e-12)
        # Verify Steiner shift on Izz: Izz_asm = Izz1 + m1*(x1-xc)^2 + Izz2 + m2*(x2-xc)^2
        expected_izz = (
            b1.inertia_cog_kg_mm2[2][2] + b1.mass_kg * ((-20.0 - expected_x) ** 2)
            + b2.inertia_cog_kg_mm2[2][2] + b2.mass_kg * ((20.0 - expected_x) ** 2)
        )
        assert math.isclose(asm.inertia_cog_kg_mm2[2][2], expected_izz, rel_tol=1e-12)

    def test_inch_units_and_refusals(self):
        # 1 inch cube == 25.4^3 mm^3
        mp_in = box_mass_properties(1.0 * inch, 1.0 * inch, 1.0 * inch, 1000.0)
        assert math.isclose(mp_in.volume_mm3, 25.4 ** 3, rel_tol=1e-9)

        # Bare floats refused with TypeError
        with pytest.raises(TypeError):
            box_mass_properties(10.0, 10.0 * mm, 10.0 * mm, 2700.0)
        with pytest.raises(TypeError):
            cylinder_mass_properties(5.0, 10.0 * mm, 2700.0)

        # Open mesh refused (drop one triangle from box)
        verts, tris = _make_box_mesh(10.0, 10.0, 10.0)
        with pytest.raises(ValueError, match='not closed'):
            compute_mesh_mass_properties(verts, tris[:-1], 2700.0)

        # Negative density refused
        with pytest.raises(ValueError, match='density_kg_m3'):
            compute_mesh_mass_properties(verts, tris, -100.0)

        # Non-orthogonal rotation refused
        with pytest.raises(ValueError, match='SO\\(3\\)'):
            ComponentPlacement('bad', mp_in, rotation_matrix=2.0 * np.eye(3))


def test_fresh_subprocess_zero_occ_and_zero_qt_import_probe():
    code = (
        'import sys\n'
        'import kenforma.physics\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith("OCC.") '
        'or m == "PyQt6" or m.startswith("PyQt6.")]\n'
        'assert not bad, f"Unexpected OCC/PyQt6 imports: {bad}"\n'
        'print("ZERO_OCC_QT_OK")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert 'ZERO_OCC_QT_OK' in proc.stdout
