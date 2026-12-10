"""
tests/test_gl_sweep_notice.py
=============================
Phase-2 viewport notice for an undrawn general sweep.

Shares T2's ``last_undrawn`` list. A sweep-only part is the empty
field, not the 100 mm box. Circle spines that the compiler already
draws do not append.
"""

from __future__ import annotations

from kenforma.geometry.sweep_path import EMPTY_FIELD, sweep_notice
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, degree, mm


def _part(name: str) -> Part:
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _helix_sweep(name: str = 'Coil') -> Part:
    part = _part('helix_view')
    path = part.helix(radius=20 * mm, pitch=15 * mm, turns=2.0, name='Helix')

    @part.sketch(part.XZ_plane, name='square')
    def square(sk):
        sk.polyline([
            (15 * mm, -5 * mm),
            (25 * mm, -5 * mm),
            (25 * mm, 5 * mm),
            (15 * mm, 5 * mm),
        ], name='outline')
        return sk

    part.sweep(square, path_feature=path, name=name)
    return part


def test_sweep_notice_label():
    assert sweep_notice('Coil') == (
        "Sweep 'Coil' built, but the 3D view can't draw it yet."
    )
    assert 'TJ-T6' not in sweep_notice('Coil')
    part = _helix_sweep('Coil')
    compiler = GlslSdfCompiler()
    compiler.compile(part)
    assert compiler.last_undrawn == [
        ('Coil', 'sweep', sweep_notice('Coil')),
    ]


def test_undrawn_sweep_is_empty_field():
    assert EMPTY_FIELD == 1e9
    part = _helix_sweep('Coil')
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    assert 'float d1 = 1e9;' in glsl
    assert 'sdf_box(p, vec3(0.05, 0.05, 0.05))' not in glsl
    from kenforma.gpu.glsl_eval import compile_part_field
    field = compile_part_field(part)
    sample = float(field([[0.0, 0.0, 0.0]])[0])
    assert sample >= EMPTY_FIELD * 0.5


def test_shares_last_undrawn():
    part = _helix_sweep('Coil')
    compiler = GlslSdfCompiler()
    compiler.compile(part)
    from kenforma.gpu.glsl_eval import compile_part_field
    field = compile_part_field(part)
    assert field.last_undrawn == compiler.last_undrawn
    assert field.last_undrawn == [
        ('Coil', 'sweep', sweep_notice('Coil')),
    ]


def test_circle_spine_does_not_append():
    part = _part('elbow')

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        o = sk.point(0 * mm, 0 * mm)
        sk.arc(o, radius=20 * mm, start_angle=0 * degree,
               sweep_angle=90 * degree, name='spine')
        return sk

    @part.sketch(part.XZ_plane, name='profile')
    def profile(sk):
        o = sk.point(20 * mm, 0 * mm)
        sk.circle(o, radius=5 * mm, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Elbow')
    compiler = GlslSdfCompiler()
    compiler.compile(part)
    assert compiler.last_undrawn == []
