"""Unreadable extrude profiles are left undrawn, never drawn as a wrong box.

Plain tier: ``GlslSdfCompiler.compile`` and ``compile_part_field``. No
OpenGL render and no OpenCASCADE. The notice test is offscreen Qt and
skips when PyQt6 is missing.
"""

from __future__ import annotations

import os

import numpy as np
import pytest

from kenforma.gpu.glsl_eval import compile_part_field
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, degree, mm


def _part(name='probe'):
    return Part(name=name, units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum())


def _plane(part, name):
    return {'XY': part.XY_plane, 'XZ': part.XZ_plane, 'YZ': part.YZ_plane}[name]


def _square_lines(sk, size=40):
    pts = [sk.point(x * mm, y * mm)
           for x, y in ((0, 0), (size, 0), (size, size), (0, size))]
    for i in range(4):
        sk.line(pts[i], pts[(i + 1) % 4])


def _mixed(plane):
    part = _part()

    @part.sketch(_plane(part, plane), name='sk')
    def sk(s):
        _square_lines(s)
        c = s.point(12 * mm, 12 * mm, name='c')
        s.circle(c, 5 * mm, name='hole')
        return s

    part.extrude(sk, depth=10 * mm, name='Boss')
    return part, 'Boss'


def _centre(plane, depth=0.010, size=0.040):
    mid = size / 2.0
    half = depth / 2.0
    if plane == 'XZ':
        return (mid, half, mid)
    if plane == 'YZ':
        return (half, mid, mid)
    return (mid, mid, half)


def _compile(part):
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    field = compile_part_field(part)
    return compiler, glsl, field


def _sample(field, point):
    return float(field(np.array([point], dtype=np.float64))[0])


def _forced_none_glsl(part):
    import kenforma.ui.gl.compiler as compiler_mod

    real = compiler_mod.extrude_profile_unreadable

    def _none(_sk, _plane, _chain):
        return None

    compiler_mod.extrude_profile_unreadable = _none
    try:
        return GlslSdfCompiler().compile(part)
    finally:
        compiler_mod.extrude_profile_unreadable = real


@pytest.mark.parametrize('plane', ['XY', 'XZ', 'YZ'])
def test_mixed_lines_and_circles_is_undrawn_not_a_box(plane):
    part, name = _mixed(plane)
    compiler, glsl, field = _compile(part)
    assert len(compiler.last_undrawn) == 1
    got_name, kind, reason = compiler.last_undrawn[0]
    assert (got_name, kind) == (name, 'extrude')
    assert "sketch 'sk'" in reason
    assert 'lines mixed' in reason
    assert field.last_undrawn == compiler.last_undrawn
    assert 'sdf_box(' not in glsl
    assert _sample(field, _centre(plane)) > 0.0


def test_polyline_plus_circle_is_undrawn():
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        s.polyline([(0 * mm, 0 * mm), (30 * mm, 0 * mm),
                    (30 * mm, 20 * mm), (0 * mm, 20 * mm)])
        c = s.point(10 * mm, 8 * mm, name='c')
        s.circle(c, 3 * mm)
        return s

    part.extrude(sk, depth=5 * mm, name='Boss')
    compiler, glsl, _field = _compile(part)
    assert compiler.last_undrawn[0][0] == 'Boss'
    assert 'polyline plus' in compiler.last_undrawn[0][2]
    assert 'sdf_box(' not in glsl


def test_two_polylines_is_undrawn():
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        s.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                    (20 * mm, 10 * mm), (0 * mm, 10 * mm)], name='a')
        s.polyline([(2 * mm, 2 * mm), (8 * mm, 2 * mm),
                    (8 * mm, 6 * mm), (2 * mm, 6 * mm)], name='b')
        return s

    part.extrude(sk, depth=4 * mm, name='Boss')
    compiler, glsl, _field = _compile(part)
    assert '2 polylines' in compiler.last_undrawn[0][2]
    assert 'sdf_box(' not in glsl
    assert '_sdPolygonEdge' not in glsl


def test_concentric_ring_bore_is_the_radial_gap_not_the_cap():
    """#3272: inside the bore the field is the 2-D annulus, not |z|.

    Circles r=58 mm and r=32 mm on XY, extruded 4 mm. Subtracting two
    finite cylinders gave 0 on each cap plane across the hole and
    |z − nearest cap| at mid-height. The true distance is the radial
    gap (7 mm at r=25, 32 mm on the axis).
    """
    part = _part('ring_bore')

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        c = s.point(0 * mm, 0 * mm, name='c')
        s.circle(c, 58 * mm, name='outer')
        s.circle(c, 32 * mm, name='inner')
        return s

    part.extrude(sk, depth=4 * mm, name='Flange')
    compiler, glsl, field = _compile(part)
    assert compiler.last_undrawn == []
    assert 'sdf_subtract' not in glsl
    assert 'sdf_cylinder_z' not in glsl
    # OCC: slab half is depth/2 of the +4 mm throw (0.002 m).
    # A negative depth is out of scope (#2727).
    assert '- 0.002000' in glsl
    # Mid-height metal.
    assert _sample(field, (0.045, 0.0, 0.002)) < 0.0
    # #3272 repro rows. SI metres. |field − true| ≤ 2e-4.
    assert _sample(field, (0.025, 0.0, 0.004)) == pytest.approx(0.007, abs=2e-4)
    assert _sample(field, (0.025, 0.0, 0.0035)) == pytest.approx(0.007, abs=2e-4)
    assert _sample(field, (0.025, 0.0, 0.002)) == pytest.approx(0.007, abs=2e-4)
    assert _sample(field, (0.025, 0.0, 0.006)) == pytest.approx(0.0073, abs=2e-4)
    assert _sample(field, (0.010, 0.0, 0.004)) == pytest.approx(0.022, abs=2e-4)
    assert _sample(field, (0.0, 0.0, 0.0)) == pytest.approx(0.032, abs=2e-4)
    # Outside the outer circle the old field was already correct.
    assert _sample(field, (0.070, 0.0, 0.004)) == pytest.approx(0.012, abs=2e-4)
    assert _sample(field, (0.070, 0.0, 0.002)) == pytest.approx(0.012, abs=2e-4)
    # Over the cap, above metal: 2 mm past the +Z face of the 4 mm slab.
    assert _sample(field, (0.045, 0.0, 0.006)) == pytest.approx(0.002, abs=2e-4)
    # KR-A S1: the −Z side of the slab (2 mm below the profile plane).
    assert _sample(field, (0.045, 0.0, -0.002)) == pytest.approx(0.002, abs=2e-4)
    assert _sample(field, (0.025, 0.0, -0.002)) == pytest.approx(0.0073, abs=2e-4)
    # Interior depth at mid-height metal (2 mm to the nearer cap).
    assert _sample(field, (0.045, 0.0, 0.002)) == pytest.approx(-0.002, abs=2e-4)


def test_equal_radii_annulus_is_unreadable():
    """KR-A S3: ri == ro is a zero-thickness shell."""
    part = _part('equal_ring')

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        c = s.point(0 * mm, 0 * mm, name='c')
        s.circle(c, 20 * mm, name='outer')
        s.circle(c, 20 * mm, name='inner')
        return s

    part.extrude(sk, depth=4 * mm, name='Shell')
    compiler, glsl, field = _compile(part)
    assert 'inner and outer radii are equal' in compiler.last_undrawn[0][2]
    assert 'sdf_subtract' not in glsl
    assert _sample(field, (0.020, 0.0, 0.002)) > 0.0


def test_non_positive_inner_radius_annulus_is_unreadable():
    """KR-A S3: ri <= 0 has no interior along the axis."""
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        c = s.point(0 * mm, 0 * mm, name='c')
        s.circle(c, 20 * mm, name='outer')
        s.circle(c, 0 * mm, name='inner')
        return s

    part.extrude(sk, depth=4 * mm, name='Disk')
    compiler, glsl, field = _compile(part)
    assert 'inner radius is not positive' in compiler.last_undrawn[0][2]
    assert 'sdf_subtract' not in glsl
    assert _sample(field, (0.0, 0.0, 0.002)) > 0.0


@pytest.mark.parametrize('kind,inner_mm,phrase', [
    ('fillet', 20.0, 'inner and outer radii are equal'),
    ('chamfer', 20.0, 'inner and outer radii are equal'),
    ('fillet', 0.0, 'inner radius is not positive'),
    ('chamfer', 0.0, 'inner radius is not positive'),
])
def test_degenerate_annulus_rounding_is_unreadable(kind, inner_mm, phrase):
    """KR-A B1: a fillet or chamfer must not bypass the annulus refusals."""
    part = _part(f'degen_{kind}_{inner_mm:g}')

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        c = s.point(0 * mm, 0 * mm, name='c')
        s.circle(c, 20 * mm, name='outer')
        s.circle(c, inner_mm * mm, name='inner')
        return s

    part.extrude(sk, depth=4 * mm, name='Ring')
    if kind == 'fillet':
        part.fillet('Ring.top', radius=1 * mm, name='Rim')
    else:
        part.chamfer('Ring.top', distance=1 * mm, name='Bevel')
    compiler, glsl, field = _compile(part)
    reasons = [item[2] for item in compiler.last_undrawn]
    assert any(phrase in reason for reason in reasons), compiler.last_undrawn
    assert any(item[0] == 'Ring' for item in compiler.last_undrawn)
    assert 'abs(length(p.xy' not in glsl
    assert 'sdf_subtract' not in glsl
    assert 'sdf_cylinder_z' not in glsl
    if inner_mm == 0.0:
        assert _sample(field, (0.0, 0.0, 0.002)) > 0.0
    else:
        assert _sample(field, (0.020, 0.0, 0.002)) > 0.0


def test_non_concentric_two_circles_is_undrawn():
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        a = s.point(0 * mm, 0 * mm, name='a')
        b = s.point(8 * mm, 0 * mm, name='b')
        s.circle(a, 10 * mm, name='outer')
        s.circle(b, 3 * mm, name='inner')
        return s

    part.extrude(sk, depth=6 * mm, name='Boss')
    compiler, glsl, field = _compile(part)
    assert 'not concentric' in compiler.last_undrawn[0][2]
    assert 'sdf_cylinder' not in glsl
    assert _sample(field, (0.0, 0.0, 0.003)) > 0.0


def test_three_circles_is_undrawn():
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        for i, (x, y) in enumerate(((0, 0), (12, 0), (6, 10))):
            c = s.point(x * mm, y * mm, name=f'c{i}')
            s.circle(c, 2 * mm, name=f'k{i}')
        return s

    part.extrude(sk, depth=4 * mm, name='Boss')
    compiler, glsl, _field = _compile(part)
    assert '3 circles' in compiler.last_undrawn[0][2]
    assert 'sdf_cylinder' not in glsl


def test_ellipse_plus_circle_is_undrawn():
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        c = s.point(0 * mm, 0 * mm, name='c')
        s.ellipse(c, 12 * mm, 6 * mm, name='ell')
        h = s.point(3 * mm, 0 * mm, name='h')
        s.circle(h, 2 * mm, name='hole')
        return s

    part.extrude(sk, depth=5 * mm, name='Boss')
    compiler, glsl, _field = _compile(part)
    assert 'ellipse plus circles' in compiler.last_undrawn[0][2]
    assert 'sdf_ellipse' not in glsl


@pytest.mark.parametrize('plane', ['XZ', 'YZ'])
def test_circle_and_ring_on_xz_yz_are_undrawn(plane):
    def _one(kind):
        part = _part()

        @part.sketch(_plane(part, plane), name='sk')
        def sk(s):
            c = s.point(0 * mm, 0 * mm, name='c')
            s.circle(c, 10 * mm, name='outer')
            if kind == 'ring':
                s.circle(c, 4 * mm, name='inner')
            return s

        part.extrude(sk, depth=6 * mm, name='Boss')
        return part

    # Single circles on XZ/YZ are now drawn natively (#222); rings remain XY-only.
    compiler_c, _glsl_c, field_c = _compile(_one('circle'))
    assert compiler_c.last_undrawn == []
    inside_pt = (0.0, 0.003, 0.0) if plane == 'XZ' else (0.003, 0.0, 0.0)
    assert _sample(field_c, inside_pt) < 0.0

    compiler, glsl, field = _compile(_one('ring'))
    reason = compiler.last_undrawn[0][2]
    assert f'{plane} plane' in reason
    assert 'XY only' in reason
    assert 'sdf_cylinder' not in glsl
    assert _sample(field, (0.0, 0.0, 0.0)) > 0.0


def test_open_line_outline_is_undrawn():
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        a = s.point(0 * mm, 0 * mm, name='a')
        b = s.point(20 * mm, 0 * mm, name='b')
        c = s.point(20 * mm, 10 * mm, name='c')
        s.line(a, b)
        s.line(b, c)
        return s

    part.extrude(sk, depth=5 * mm, name='Boss')
    compiler, glsl, field = _compile(part)
    reason = compiler.last_undrawn[0][2]
    assert "sketch 'sk'" in reason
    assert 'open line outline' in reason
    assert 'sdf_box(' not in glsl
    assert _sample(field, (0.010, 0.005, 0.002)) > 0.0


def _notice(compiler):
    """The viewport's ``Not drawn:`` sentence, from ``last_undrawn``."""
    return '\n'.join(
        f'Not drawn: {name} ({kind}): {reason}'
        for name, kind, reason in (compiler.last_undrawn or [])
    )


def test_closed_profile_plus_touching_centerline_is_drawn():
    """#3162: a construction centerline must not produce ``Not drawn``."""
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        a = s.point(0 * mm, 0 * mm)
        b = s.point(40 * mm, 0 * mm)
        c = s.point(40 * mm, 40 * mm)
        d = s.point(0 * mm, 40 * mm)
        s.line(a, b)
        s.line(b, c)
        s.line(c, d)
        s.line(d, a)
        axis = s.line(s.point(0 * mm, 20 * mm),
                      s.point(40 * mm, 20 * mm), name='axis')
        s.construction(axis, name='CL')
        return s

    part.extrude(sk, depth=10 * mm, name='Pad')
    compiler, glsl, field = _compile(part)
    assert compiler.last_undrawn == []
    assert 'Not drawn' not in _notice(compiler)
    assert _sample(field, (0.020, 0.020, 0.005)) < 0.0
    assert 'sdf_box(' in glsl or '_sdPolygonEdge' in glsl


def _centerline_mirror_pad():
    """Half rectangle, construction centerline, mirrored half, pad."""
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        a = s.point(0 * mm, 0 * mm, name='A')
        d = s.point(0 * mm, 40 * mm, name='D')
        b = s.point(20 * mm, 0 * mm, name='B')
        c = s.point(20 * mm, 40 * mm, name='C')
        bp = s.point(-20 * mm, 0 * mm, name='Bp')
        cp = s.point(-20 * mm, 40 * mm, name='Cp')
        s.line(a, b)
        s.line(b, c)
        s.line(c, d)
        axis = s.line(a, d, name='axis')
        s.construction(axis, name='CL')
        s.line(a, bp)
        s.line(bp, cp)
        s.line(cp, d)
        return s

    part.extrude(sk, depth=10 * mm, name='Pad')
    return part


def _mirror_outline_twin():
    """Same six profile lines as the mirror fixture, no centerline."""
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        a = s.point(0 * mm, 0 * mm, name='A')
        d = s.point(0 * mm, 40 * mm, name='D')
        b = s.point(20 * mm, 0 * mm, name='B')
        c = s.point(20 * mm, 40 * mm, name='C')
        bp = s.point(-20 * mm, 0 * mm, name='Bp')
        cp = s.point(-20 * mm, 40 * mm, name='Cp')
        s.line(a, b)
        s.line(b, c)
        s.line(c, d)
        s.line(a, bp)
        s.line(bp, cp)
        s.line(cp, d)
        return s

    part.extrude(sk, depth=10 * mm, name='Pad')
    return part


def test_centerline_mirror_pad_is_drawn_and_matches_kernel_faces():
    """#3162 fixture: half + centerline + mirrored half, then pad."""
    from kenforma.ui.gl.compiler import closed_line_chain

    mirrored = _centerline_mirror_pad()
    twin = _mirror_outline_twin()
    compiler, glsl, field = _compile(mirrored)
    twin_compiler, _twin_glsl, twin_field = _compile(twin)
    assert compiler.last_undrawn == []
    assert 'Not drawn' not in _notice(compiler)
    assert twin_compiler.last_undrawn == []
    sk = next(f.params['sketch'] for f in mirrored.features
              if f.kind == 'sketch')
    pts, why = closed_line_chain(sk)
    assert why is None and len(pts) == 6
    # Caps + one lateral per profile edge — construction omitted.
    assert len(pts) + 2 == 8
    kernel_faces = {face.identifier for face in twin.named_faces()}
    # Viewport chain length matches the kernel twin's side count.
    side_ids = [ident for ident in kernel_faces if '.side_' in ident]
    assert len(side_ids) == len(pts)
    assert 'Pad.top' in {face.identifier for face in mirrored.named_faces()}
    assert _sample(field, (0.0, 0.020, 0.005)) < 0.0
    assert _sample(twin_field, (0.0, 0.020, 0.005)) < 0.0
    assert _sample(field, (0.030, 0.020, 0.005)) > 0.0
    assert 'sdf_box(' in glsl or '_sdPolygonEdge' in glsl


def test_polyline_plus_centerline_draws_its_profile():
    """C1: a construction line must not block a polyline profile."""
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        s.polyline([(0 * mm, 0 * mm), (40 * mm, 0 * mm),
                    (40 * mm, 40 * mm), (0 * mm, 40 * mm)])
        axis = s.line(s.point(0 * mm, 20 * mm),
                      s.point(40 * mm, 20 * mm), name='axis')
        s.construction(axis, name='CL')
        return s

    part.extrude(sk, depth=10 * mm, name='Pad')
    compiler, glsl, field = _compile(part)
    assert compiler.last_undrawn == []
    assert 'Not drawn' not in _notice(compiler)
    assert _sample(field, (0.020, 0.020, 0.005)) < 0.0
    assert '_sdPolygonEdge' in glsl or 'sdf_box(' in glsl


def test_circle_plus_construction_diameter_draws_its_profile():
    """C1: a construction diameter must not block a circle profile."""
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        c = s.point(0 * mm, 0 * mm, name='c')
        s.circle(c, 10 * mm, name='k')
        axis = s.line(s.point(-10 * mm, 0 * mm),
                      s.point(10 * mm, 0 * mm), name='diam')
        s.construction(axis, name='CL')
        return s

    part.extrude(sk, depth=8 * mm, name='Pad')
    compiler, glsl, field = _compile(part)
    assert compiler.last_undrawn == []
    assert 'Not drawn' not in _notice(compiler)
    assert _sample(field, (0.0, 0.0, 0.004)) < 0.0
    assert 'sdf_cylinder' in glsl


def test_construction_only_lines_never_form_a_drawn_profile():
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        pts = [s.point(x * mm, y * mm)
               for x, y in ((0, 0), (20, 0), (20, 20), (0, 20))]
        for i in range(4):
            line = s.line(pts[i], pts[(i + 1) % 4], name=f'L{i}')
            s.construction(line, name=f'CL{i}')
        return s

    part.extrude(sk, depth=5 * mm, name='Pad')
    compiler, glsl, field = _compile(part)
    assert compiler.last_undrawn
    assert 'Not drawn' in _notice(compiler)
    assert 'sdf_box(' not in glsl
    assert _sample(field, (0.010, 0.010, 0.002)) > 0.0


def test_branched_non_construction_chain_is_undrawn():
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        a = s.point(0 * mm, 0 * mm)
        b = s.point(30 * mm, 0 * mm)
        c = s.point(30 * mm, 20 * mm)
        d = s.point(0 * mm, 20 * mm)
        s.line(a, b)
        s.line(b, c)
        s.line(c, d)
        s.line(d, a)
        s.line(b, s.point(40 * mm, 10 * mm))
        return s

    part.extrude(sk, depth=5 * mm, name='Pad')
    compiler, glsl, field = _compile(part)
    assert compiler.last_undrawn
    notice = _notice(compiler)
    assert 'Not drawn' in notice
    assert 'sdf_box(' not in glsl
    assert _sample(field, (0.015, 0.010, 0.002)) > 0.0


def _outline(kind, plane):
    part = _part()

    @part.sketch(_plane(part, plane), name='sk')
    def sk(s):
        if kind == 'polyline':
            s.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                        (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
        elif kind == 'chain':
            pts = [s.point(x * mm, y * mm) for x, y in (
                (0, 0), (30, 0), (30, 10), (10, 10), (10, 20), (0, 20))]
            for i, p in enumerate(pts):
                s.line(p, pts[(i + 1) % len(pts)])
        elif kind == 'rect_xz':
            pts = [s.point(x * mm, y * mm) for x, y in (
                (0, 0), (40, 0), (40, 20), (0, 20))]
            for i, p in enumerate(pts):
                s.line(p, pts[(i + 1) % 4])
        elif kind == 'circle':
            c = s.point(0 * mm, 0 * mm, name='c')
            s.circle(c, 8 * mm, name='k')
        elif kind == 'ring':
            c = s.point(0 * mm, 0 * mm, name='c')
            s.circle(c, 10 * mm, name='outer')
            s.circle(c, 4 * mm, name='inner')
        return s

    part.extrude(sk, depth=6 * mm, name='E')
    return part


_STILL_DRAW = [
    ('polyline-XY', 'polyline', 'XY', (0.010, 0.010, 0.003)),
    ('polyline-XZ', 'polyline', 'XZ', (0.010, 0.003, 0.010)),
    ('polyline-YZ', 'polyline', 'YZ', (0.003, 0.010, 0.010)),
    ('chain-XY', 'chain', 'XY', (0.005, 0.005, 0.003)),
    ('chain-XZ', 'chain', 'XZ', (0.005, 0.003, 0.005)),
    ('chain-YZ', 'chain', 'YZ', (0.003, 0.005, 0.005)),
    ('rect-lines-XZ', 'rect_xz', 'XZ', (0.020, 0.003, 0.010)),
    ('circle-XY', 'circle', 'XY', (0.0, 0.0, 0.003)),
    ('ring-XY', 'ring', 'XY', (0.007, 0.0, 0.003)),
]


@pytest.mark.parametrize(
    'kind,plane,inside',
    [(k, p, pt) for _i, k, p, pt in _STILL_DRAW],
    ids=[i for i, *_rest in _STILL_DRAW],
)
def test_single_outline_profiles_still_draw(kind, plane, inside):
    part = _outline(kind, plane)
    compiler, glsl, field = _compile(part)
    assert compiler.last_undrawn == []
    assert field.last_undrawn == []
    assert _sample(field, inside) < 0.0
    assert glsl == _forced_none_glsl(part)


def test_undrawn_only_solid_is_the_empty_field_not_the_placeholder_box():
    part, _name = _mixed('XY')
    compiler, glsl, field = _compile(part)
    assert compiler.last_undrawn
    assert 'sdf_box(p, vec3(0.05, 0.05, 0.05))' not in glsl
    assert '1e9' in glsl
    assert _sample(field, (0.0, 0.0, 0.0)) > 0.0
    assert _sample(field, _centre('XY')) > 0.0


def test_consumers_of_an_undrawn_extrude_do_not_crash():
    part = _part()

    @part.sketch(part.XY_plane, name='base_sk')
    def base_sk(s):
        s.polyline([(0 * mm, 0 * mm), (50 * mm, 0 * mm),
                    (50 * mm, 50 * mm), (0 * mm, 50 * mm)])
        return s

    part.extrude(base_sk, depth=8 * mm, name='Base')

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        _square_lines(s)
        c = s.point(12 * mm, 12 * mm, name='c')
        s.circle(c, 5 * mm)
        return s

    plate = part.extrude(sk, depth=6 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=8 * mm)

    @part.sketch(top, name='hole_sk')
    def hole_sk(s):
        c = s.point(10 * mm, 10 * mm, name='c')
        s.circle(c, 2 * mm)
        return s

    part.cut_extrude(hole_sk, depth=8 * mm, name='Hole')
    part.pattern_linear(plate, direction='+X', spacing=30 * mm, count=3,
                        name='Row')
    part.pattern_circular(plate, count=4, name='Ring')
    part.mirror(plate, plane=part.YZ_plane, name='Mir')

    compiler, glsl, field = _compile(part)
    assert isinstance(glsl, str) and 'float sdf_scene' in glsl
    by_name = {item[0]: item for item in compiler.last_undrawn}
    assert by_name['Plate'][1] == 'extrude'
    assert by_name['Row'] == ('Row', 'pattern_linear', 'seed Plate is not drawn')
    assert by_name['Ring'] == ('Ring', 'pattern_circular', 'seed Plate is not drawn')
    assert by_name['Mir'] == ('Mir', 'mirror', 'seed Plate is not drawn')
    # The drawn base is still there; the undrawn plate did not replace it
    # with a box and did not get copied.
    assert _sample(field, (0.025, 0.025, 0.004)) < 0.0
    assert glsl.count('sdf_cylinder_z(') == 1


def test_undrawn_notice_names_the_feature():
    pytest.importorskip('PyQt6', exc_type=ImportError)
    pytest.importorskip('PyQt6.QtWidgets', exc_type=ImportError)
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PyQt6.QtWidgets import QApplication, QLabel

    app = QApplication.instance()
    if app is None:
        app = QApplication([])

    try:
        from kenforma.ui.gl.viewport import KenformaGLViewport
        view = KenformaGLViewport()
    except ImportError as exc:
        pytest.skip(str(exc))

    part = _part('notice')

    @part.sketch(part.XY_plane, name='plate_sk')
    def plate_sk(s):
        _square_lines(s)
        c = s.point(12 * mm, 12 * mm, name='c')
        s.circle(c, 5 * mm)
        return s

    part.extrude(plate_sk, depth=8 * mm, name='Plate')
    view.resize(640, 480)
    view.show()
    app.processEvents()
    view.load_part(part)
    app.processEvents()
    try:
        label = view.findChild(QLabel, 'undrawnNotice')
        assert label is not None
        assert label.isVisible()
        assert 'Not drawn: Plate (extrude)' in label.text()
    finally:
        view.hide()
        view.deleteLater()
        app.processEvents()


def test_empty_undrawn_notice_on_uninitialised_viewport():
    pytest.importorskip('PyQt6', exc_type=ImportError)
    from kenforma.ui.gl.viewport import KenformaGLViewport

    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._show_undrawn_notice(())
    assert '_undrawn_label' not in vars(view)


# GLSL captured at main f0789307 for the two profiles N1 pins.
_MAIN_POLYLINE_XY = '\nfloat _poly1(vec2 q) {\n    float d = dot(q - vec2(0.000000,0.000000), q - vec2(0.000000,0.000000));\n    float s = 1.0;\n    _sdPolygonEdge(q, vec2(0.000000,0.000000), vec2(0.020000,0.000000), d, s);\n    _sdPolygonEdge(q, vec2(0.020000,0.000000), vec2(0.020000,0.020000), d, s);\n    _sdPolygonEdge(q, vec2(0.020000,0.020000), vec2(0.000000,0.020000), d, s);\n    _sdPolygonEdge(q, vec2(0.000000,0.020000), vec2(0.000000,0.000000), d, s);\n    return s * sqrt(d);\n}\nfloat sdf_scene(vec3 p) {\n    float d1 = _poly1(p.xy);\n    float d2 = length(max(vec2(d1, abs(p.z - 0.003000) - 0.003000), 0.0)) + min(max(d1, abs(p.z - 0.003000) - 0.003000), 0.0);\n    return d2;\n}\n'
_MAIN_CIRCLE_XY = '\n\nfloat sdf_scene(vec3 p) {\n    float d1 = sdf_cylinder_z(p - vec3(0.000000, 0.000000, 0.003000), 0.008000, 0.006000);\n    return d1;\n}\n'


def test_polyline_xy_and_circle_xy_match_f0789307():
    poly = GlslSdfCompiler().compile(_outline('polyline', 'XY'))
    circ = GlslSdfCompiler().compile(_outline('circle', 'XY'))
    assert poly == _MAIN_POLYLINE_XY
    assert circ == _MAIN_CIRCLE_XY


def test_nonrectangular_line_chain_cut_keeps_the_notch():
    part = _part()

    @part.sketch(part.XY_plane, name='base_sk')
    def base_sk(s):
        s.polyline([(0 * mm, 0 * mm), (40 * mm, 0 * mm),
                    (40 * mm, 40 * mm), (0 * mm, 40 * mm)])
        return s

    part.extrude(base_sk, depth=10 * mm, name='Base')

    @part.sketch(part.XY_plane, name='cut_sk')
    def cut_sk(s):
        pts = [s.point(x * mm, y * mm) for x, y in (
            (0, 0), (30, 0), (30, 10), (10, 10), (10, 30), (0, 30))]
        for i, p in enumerate(pts):
            s.line(p, pts[(i + 1) % len(pts)])
        return s

    part.cut_extrude(cut_sk, depth=10 * mm, direction='+Z', name='Notch')
    compiler, glsl, field = _compile(part)
    assert compiler.last_undrawn == []
    assert '_sdPolygonEdge' in glsl
    # Inside the L, the cut removed material.
    assert _sample(field, (0.005, 0.005, 0.005)) > 0.0
    # The bounding-box corner of that L is still the plate.
    assert _sample(field, (0.020, 0.020, 0.005)) < 0.0


def test_partial_cut_records_a_notice():
    part = _part()

    @part.sketch(part.XY_plane, name='base_sk')
    def base_sk(s):
        s.polyline([(0 * mm, 0 * mm), (40 * mm, 0 * mm),
                    (40 * mm, 40 * mm), (0 * mm, 40 * mm)])
        return s

    part.extrude(base_sk, depth=10 * mm, name='Base')

    @part.sketch(part.XY_plane, name='cut_sk')
    def cut_sk(s):
        _square_lines(s)
        c = s.point(12 * mm, 12 * mm, name='c')
        s.circle(c, 5 * mm, name='hole')
        return s

    part.cut_extrude(cut_sk, depth=10 * mm, direction='+Z', name='Hole')
    compiler, _glsl, field = _compile(part)
    assert len(compiler.last_undrawn) == 1
    name, kind, reason = compiler.last_undrawn[0]
    assert (name, kind) == ('Hole', 'cut_extrude')
    assert 'only the circles were cut' in reason
    assert _sample(field, (0.012, 0.012, 0.005)) > 0.0
    assert _sample(field, (0.035, 0.035, 0.005)) < 0.0

    ell = _part()

    @ell.sketch(ell.XY_plane, name='base_sk')
    def ell_base(s):
        s.polyline([(0 * mm, 0 * mm), (40 * mm, 0 * mm),
                    (40 * mm, 40 * mm), (0 * mm, 40 * mm)])
        return s

    ell.extrude(ell_base, depth=10 * mm, name='Base')

    @ell.sketch(ell.XZ_plane, name='ell_sk')
    def ell_sk(s):
        c = s.point(10 * mm, 10 * mm, name='c')
        s.ellipse(c, 8 * mm, 4 * mm, name='e')
        return s

    ell.cut_extrude(ell_sk, depth=6 * mm, direction='+Y', name='Slot')
    compiler, glsl, _field = _compile(ell)
    assert compiler.last_undrawn[0][1] == 'cut_extrude'
    assert 'XZ plane' in compiler.last_undrawn[0][2]
    assert 'sdf_ellipse_z' in glsl


def test_rounding_on_an_unreadable_profile_still_raises():
    from kenforma.export.step import FeatureBuildError

    mixed, name = _mixed('XY')
    mixed.fillet(mixed.named_face(f'{name}.top'), radius=1 * mm, name='R')
    with pytest.raises(FeatureBuildError) as caught:
        GlslSdfCompiler().compile(mixed)
    assert 'bounding box' in str(caught.value)

    open_part = _part()

    @open_part.sketch(open_part.XY_plane, name='sk')
    def sk(s):
        a = s.point(0 * mm, 0 * mm, name='a')
        b = s.point(20 * mm, 0 * mm, name='b')
        c = s.point(20 * mm, 10 * mm, name='c')
        s.line(a, b)
        s.line(b, c)
        return s

    open_part.extrude(sk, depth=8 * mm, name='Boss')
    open_part.fillet(open_part.named_face('Boss.top'), radius=1 * mm, name='R')
    with pytest.raises(FeatureBuildError) as caught:
        GlslSdfCompiler().compile(open_part)
    assert 'drawn as separate lines' in str(caught.value)


def test_unreadable_profile_rounding_raises_and_stays_off_the_undrawn_notice():
    """A rounding on an unreadable profile is FeatureBuildError, not a notice."""
    from kenforma.export.step import FeatureBuildError
    from kenforma.ui.gl.viewport import _undrawn_notice_text

    mixed, name = _mixed('XY')
    mixed.fillet(mixed.named_face(f'{name}.top'), radius=1 * mm, name='Rim')
    compiler = GlslSdfCompiler()
    with pytest.raises(FeatureBuildError, match='bounding box'):
        compiler.compile(mixed)
    notice = _undrawn_notice_text(list(getattr(compiler, 'last_undrawn', []) or []))
    assert notice == ''
    assert 'Rim' not in notice
    assert name not in notice


def test_rounding_on_several_circles_or_polylines_is_undrawn():
    circles = _part()

    @circles.sketch(circles.XY_plane, name='sk')
    def sk(s):
        for i, x in enumerate((5, 15, 25)):
            c = s.point(x * mm, 10 * mm, name=f'c{i}')
            s.circle(c, 3 * mm, name=f'k{i}')
        return s

    circles.extrude(sk, depth=6 * mm, name='Boss')
    circles.fillet(circles.named_face('Boss.top'), radius=0.5 * mm, name='R')
    compiler = GlslSdfCompiler()
    compiler.compile(circles)
    assert compiler.last_undrawn[0][0] == 'Boss'
    assert compiler.last_undrawn[0][1] == 'extrude'
    assert '3 circles' in compiler.last_undrawn[0][2]

    polys = _part()

    @polys.sketch(polys.XY_plane, name='sk')
    def sk2(s):
        s.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                    (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
        s.polyline([(20 * mm, 0 * mm), (30 * mm, 0 * mm),
                    (30 * mm, 10 * mm), (20 * mm, 10 * mm)])
        return s

    polys.extrude(sk2, depth=6 * mm, name='Boss')
    polys.fillet(polys.named_face('Boss.top'), radius=0.5 * mm, name='R')
    compiler = GlslSdfCompiler()
    compiler.compile(polys)
    assert compiler.last_undrawn[0][1] == 'extrude'
    assert '2 polylines' in compiler.last_undrawn[0][2]


def test_assembly_notice_follows_splice_spawn_and_delete():
    import types

    from kenforma.gpu.hybrid_bvh import _live_shape_key
    from kenforma.gpu.shape_match import REBUILD, REFIT

    undrawn, _boss = _mixed('XY')
    good = _outline('polyline', 'XY')

    def _inst(name, part, x):
        transform = np.eye(4)
        transform[0, 3] = x
        return types.SimpleNamespace(name=name, part=part, transform=transform)

    def _scene(insts):
        return types.SimpleNamespace(instances=insts, name='scene')

    def _unique_parts(scene_insts):
        seen = {}
        for inst in scene_insts:
            part = inst.part
            if part is not None and id(part) not in seen:
                seen[id(part)] = part
        return list(seen.values())

    def _cache_matches_live_parts(scene_insts):
        parts = _unique_parts(scene_insts)
        assert len(compiler._undrawn_by_key) == len(parts)
        assert set(compiler._undrawn_by_key) == {
            _live_shape_key(part)[0] for part in parts
        }

    insts = [_inst(f'A{i}', undrawn, i * 0.5) for i in range(5)]
    insts.append(_inst('B', good, 3.0))
    compiler = GlslSdfCompiler()
    compiler.update_assembly(_scene(insts))
    assert [item[0] for item in compiler.last_undrawn] == [
        f'A{i}.Boss' for i in range(5)]

    edited = list(insts)
    edited[-1] = _inst('B', _outline('circle', 'XY'), 3.0)
    compiler.update_assembly(_scene(edited))
    assert compiler.last_compile_stats.update == REBUILD
    assert [item[0] for item in compiler.last_undrawn] == [
        f'A{i}.Boss' for i in range(5)]
    _cache_matches_live_parts(edited)

    spawned = edited + [_inst('A5', undrawn, 4.0)]
    compiler.update_assembly(_scene(spawned))
    assert compiler.last_compile_stats.update == REFIT
    assert [item[0] for item in compiler.last_undrawn] == [
        f'A{i}.Boss' for i in range(5)] + ['A5.Boss']

    compiler.update_assembly(_scene(edited))
    assert compiler.last_compile_stats.update == REFIT
    assert [item[0] for item in compiler.last_undrawn] == [
        f'A{i}.Boss' for i in range(5)]

    bad_b = _part()

    @bad_b.sketch(bad_b.XY_plane, name='sk')
    def bad_sk(s):
        for i, x in enumerate((5, 15, 25)):
            c = s.point(x * mm, 10 * mm, name=f'c{i}')
            s.circle(c, 3 * mm, name=f'k{i}')
        return s

    bad_b.extrude(bad_sk, depth=6 * mm, name='Pad')
    spliced_bad = list(edited)
    spliced_bad[-1] = _inst('B', bad_b, 3.0)
    compiler.update_assembly(_scene(spliced_bad))
    assert compiler.last_compile_stats.update == REBUILD
    assert [item[0] for item in compiler.last_undrawn] == [
        f'A{i}.Boss' for i in range(5)] + ['B.Pad']
    b_line = compiler.last_undrawn[-1]
    assert b_line[0] == 'B.Pad'
    assert b_line[1] == 'extrude'
    assert '3 circles' in b_line[2]
    _cache_matches_live_parts(spliced_bad)

    fixed = list(spliced_bad)
    fixed[-1] = _inst('B', _outline('polyline', 'XY'), 3.0)
    compiler.update_assembly(_scene(fixed))
    assert compiler.last_compile_stats.update == REBUILD
    assert [item[0] for item in compiler.last_undrawn] == [
        f'A{i}.Boss' for i in range(5)]
    assert not any(item[0].startswith('B.') for item in compiler.last_undrawn)
    _cache_matches_live_parts(fixed)


def test_a_failed_compile_hides_the_previous_notice():
    from kenforma.export.step import FeatureBuildError
    pytest.importorskip('PyQt6', exc_type=ImportError)
    pytest.importorskip('PyQt6.QtWidgets', exc_type=ImportError)
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PyQt6.QtWidgets import QApplication, QLabel

    app = QApplication.instance() or QApplication([])
    try:
        from kenforma.ui.gl.viewport import KenformaGLViewport
        view = KenformaGLViewport()
    except ImportError as exc:
        pytest.skip(str(exc))

    shown, _boss = _mixed('XY')
    view.resize(640, 480)
    view.show()
    app.processEvents()
    view.load_part(shown)
    app.processEvents()
    label = view.findChild(QLabel, 'undrawnNotice')
    assert label is not None and label.isVisible()

    raised, name = _mixed('XY')
    raised.fillet(raised.named_face(f'{name}.top'), radius=1 * mm, name='R')
    try:
        with pytest.raises(FeatureBuildError):
            view.load_part(raised)
        app.processEvents()
        assert not label.isVisible()
    finally:
        view.hide()
        view.deleteLater()
        app.processEvents()
