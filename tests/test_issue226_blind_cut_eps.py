"""Regression tests for Issue #226 (blind cut_extrude depth) & #225 (cut_revolve r=0 seam)."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.gpu.glsl_eval import compile_part_field
from kenforma.part import Material, Part
from kenforma.ui.gl._compiler_cut_helpers import (
    blind_cut_span,
    extend_cut_revolve_axis_pts,
)
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, degree, mm


def _sample(field, pt: tuple[float, float, float]) -> float:
    return float(field(np.asarray([pt], dtype=np.float64))[0])


def _new_part(name: str) -> Part:
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


def test_blind_cut_span_preserves_exact_floor_and_clears_entry():
    """One-sided blind cut extends only entry face; blind floor stays exact."""
    center, height = blind_cut_span(0.010, 0.004, -1.0, False)
    half = 0.5 * height
    assert center - half == pytest.approx(0.006, abs=1e-12)
    assert center + half > 0.010

    center_p, height_p = blind_cut_span(0.0, 0.004, +1.0, False)
    half_p = 0.5 * height_p
    assert center_p + half_p == pytest.approx(0.004, abs=1e-12)
    assert center_p - half_p < 0.0


def test_repro_blind_cut_overrun_exact_floor_depth():
    """Exact #226 repro: 20x20x10 mm block, dia 6 mm x 4 mm deep blind pocket.

    Floor is at z = 6.0 mm: points below the floor (5.9, 5.7, 5.5 mm) MUST be
    strictly inside solid (d < 0), while z = 6.1 mm inside the pocket MUST be
    strictly outside solid (d > 0).
    """
    part = _new_part('repro_blind_cut_overrun')
    z0 = 0.0 * mm

    @part.sketch(part.XY_plane, name='base')
    def base(sk):
        sk.polyline(
            [(z0, z0), (20.0 * mm, z0), (20.0 * mm, 20.0 * mm), (z0, 20.0 * mm)],
            name='rect',
        )
        return sk

    part.extrude(base, depth=10.0 * mm, name='Block')
    top = part.offset_plane(part.XY_plane, offset=10.0 * mm)

    @part.sketch(top, name='pocket')
    def pocket(sk):
        c = sk.point(10.0 * mm, 10.0 * mm, name='c')
        sk.circle(c, 3.0 * mm, name='hole')
        return sk

    part.cut_extrude(pocket, depth=4.0 * mm, direction='-Z', name='BlindPocket')

    compiler = GlslSdfCompiler()
    compiler.compile(part)
    assert compiler.last_undrawn == []

    field = compile_part_field(part)
    # Strictly inside solid right below the z = 6.0 mm blind floor:
    assert _sample(field, (0.010, 0.010, 0.0059)) < 0.0
    assert _sample(field, (0.010, 0.010, 0.0057)) < 0.0
    assert _sample(field, (0.010, 0.010, 0.0055)) < 0.0
    # Strictly inside the pocket above the z = 6.0 mm floor and at the entry face:
    assert _sample(field, (0.010, 0.010, 0.0061)) > 0.0
    assert _sample(field, (0.010, 0.010, 0.0100)) > 0.0


def test_cut_revolve_touching_r0_has_strictly_positive_bore_centerline():
    """#225 compiler fix: cut_revolve from r=0 has d > 0 along empty axis (0,0,z)."""
    padded = extend_cut_revolve_axis_pts(
        [(0.0, 0.002), (0.008, 0.002), (0.008, 0.018), (0.0, 0.018)],
    )
    assert any(r < 0.0 for r, _z in padded)

    part = _new_part('revolved_bore_centerline')

    @part.sketch(part.XZ_plane, name='outer_body')
    def outer_body(sk):
        sk.polyline(
            [
                (0.0 * mm, 0.0 * mm),
                (15.0 * mm, 0.0 * mm),
                (15.0 * mm, 20.0 * mm),
                (0.0 * mm, 20.0 * mm),
            ],
            name='body_prof',
        )
        return sk

    part.revolve(outer_body, axis='Z', angle=360.0 * degree, name='Body')

    @part.sketch(part.XZ_plane, name='inner_socket')
    def inner_socket(sk):
        sk.polyline(
            [
                (0.0 * mm, 4.0 * mm),
                (8.0 * mm, 4.0 * mm),
                (8.0 * mm, 21.0 * mm),
                (0.0 * mm, 21.0 * mm),
            ],
            name='bore_prof',
        )
        return sk

    part.cut_revolve(inner_socket, axis='Z', angle=360.0 * degree, name='Bore')

    compiler = GlslSdfCompiler()
    compiler.compile(part)
    assert compiler.last_undrawn == []

    field = compile_part_field(part)
    # Empty bore centerline (0, 0, z) for z in (4, 20) mm must be strictly > 0!
    for z_mm in (6.0, 10.0, 15.0, 19.0):
        assert _sample(field, (0.0, 0.0, z_mm * 1e-3)) > 1e-4
    # Solid floor below z = 4 mm along centerline must remain strictly < 0!
    assert _sample(field, (0.0, 0.0, 2.0e-3)) < -5e-4
