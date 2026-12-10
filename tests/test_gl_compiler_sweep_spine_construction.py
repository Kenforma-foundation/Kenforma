"""
tests/test_gl_compiler_sweep_spine_construction.py
==================================================
A construction line, arc or polyline in a sweep spine sketch is not a
path edge (Andrew 2026-11-30 12:40 CT, "Recs": the sweep spine ignores
construction lines).

The STEP build already skips construction in ``_open_wire``. The shader
readers in ``kenforma/ui/gl/compiler.py`` read the raw ``_lines`` /
``_arcs`` / ``_polylines`` maps, so one construction line in a spine
turned a straight tube into the 100 mm placeholder box and added a
stray frustum to a line+arc path. Each case here compiles the spine
with construction geometry and its plain twin and pins identical GLSL,
plus equal STEP volume where OCC is installed.
"""

from __future__ import annotations

import pytest

from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import GlslSdfCompiler, open_line_chain
from kenforma.units import UnitSystem, degree, mm


PLACEHOLDER = 'sdf_box(p, vec3(0.05, 0.05, 0.05))'

PATHS = ('line', 'chain', 'polyline', 'arc', 'mixed')
EXTRAS = ('line', 'arc', 'polyline', 'circle')


def _path(sk, kind):
    if kind == 'line':
        sk.line(sk.point(0 * mm, 0 * mm, name='a'),
                sk.point(40 * mm, 0 * mm, name='b'), name='spine')
    elif kind == 'chain':
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(40 * mm, 0 * mm, name='b')
        c = sk.point(40 * mm, 40 * mm, name='c')
        sk.line(a, b, name='s0')
        sk.line(b, c, name='s1')
    elif kind == 'polyline':
        sk.polyline([(0 * mm, 0 * mm), (40 * mm, 0 * mm),
                     (40 * mm, 40 * mm)], name='spine')
    elif kind == 'arc':
        sk.arc(sk.point(0 * mm, 0 * mm, name='C'), radius=20 * mm,
               start_angle=0 * degree, sweep_angle=90 * degree,
               name='spine')
    else:
        p0 = sk.point(0 * mm, 0 * mm, name='p0')
        p1 = sk.point(20 * mm, 0 * mm, name='p1')
        p2 = sk.point(40 * mm, 20 * mm, name='p2')
        p3 = sk.point(40 * mm, 40 * mm, name='p3')
        sk.line(p0, p1, name='inlet')
        sk.arc(sk.point(20 * mm, 20 * mm, name='C'), radius=20 * mm,
               start_angle=-90 * degree, sweep_angle=90 * degree,
               name='elbow')
        sk.line(p2, p3, name='outbound')


def _extra(sk, kind):
    if kind == 'line':
        ent = sk.line(sk.point(-10 * mm, 60 * mm, name='q0'),
                      sk.point(60 * mm, 60 * mm, name='q1'), name='ref')
    elif kind == 'arc':
        ent = sk.arc(sk.point(-30 * mm, -30 * mm, name='qc'),
                     radius=10 * mm, start_angle=0 * degree,
                     sweep_angle=60 * degree, name='ref')
    elif kind == 'circle':
        ent = sk.circle(sk.point(-30 * mm, -30 * mm, name='qc'),
                        radius=10 * mm, name='ref_circle')
    else:
        ent = sk.polyline([(-10 * mm, 70 * mm), (30 * mm, 70 * mm),
                           (30 * mm, 90 * mm)], name='ref')
    sk.construction(ent, name='CL')


def _part(kind, extra=None):
    part = Part(name='spine_twin', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        _path(sk, kind)
        if extra is not None:
            _extra(sk, extra)
        return sk

    # The arc starts at (20, 0) heading +Y; the others start at the
    # origin heading +X.
    arc = kind == 'arc'

    @part.sketch(part.XZ_plane if arc else part.YZ_plane, name='profile')
    def profile(sk):
        sk.circle(sk.point((20 if arc else 0) * mm, 0 * mm, name='O'),
                  radius=5 * mm, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Pipe')
    return part


def _glsl(part):
    return GlslSdfCompiler().compile(part)


@pytest.mark.parametrize('extra', EXTRAS)
@pytest.mark.parametrize('kind', PATHS)
def test_construction_in_the_spine_draws_the_same_pipe(kind, extra):
    plain = _glsl(_part(kind))
    assert PLACEHOLDER not in plain
    assert _glsl(_part(kind, extra)) == plain


@pytest.mark.parametrize('extra', EXTRAS)
@pytest.mark.parametrize('kind', PATHS)
def test_construction_in_the_spine_keeps_the_step_volume(kind, extra):
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from kenforma.export.step import FeatureEvaluator

    def volume(part):
        solid = FeatureEvaluator(part).evaluate()[1][0]
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        return props.Mass()

    assert volume(_part(kind, extra)) == pytest.approx(
        volume(_part(kind)), rel=1e-9)


def test_a_construction_only_sketch_has_no_lines():
    part = Part(name='cl_only', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        _extra(sk, 'line')
        return sk

    sk = path()
    assert open_line_chain(sk) == (None, 'the sketch has no lines')


def test_real_circle_in_spine_is_refused_and_names_the_circle():
    """#4671: a non-construction circle in a spine is refused and named."""
    part = Part(name='real_circle_spine', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        _path(sk, 'line')
        sk.circle(sk.point(-20 * mm, -20 * mm, name='cc'),
                  radius=8 * mm, name='bolt_circle')
        return sk

    @part.sketch(part.YZ_plane, name='profile')
    def profile(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='O'),
                  radius=5 * mm, name='pipe')
        return sk

    with pytest.raises(ValueError, match='bolt_circle'):
        part.sweep(profile, spine=path, name='Pipe')


@pytest.mark.parametrize('kind', ('line', 'chain', 'polyline'))
def test_stray_disconnected_line_reports_reason_in_last_undrawn(kind):
    """#4672: a real stray disconnected line records a reason in last_undrawn
    instead of silently drawing the 100 mm placeholder box."""
    part = Part(name='stray_line_spine', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        _path(sk, kind)
        sk.line(sk.point(-10 * mm, 80 * mm, name='s0_a'),
                sk.point(60 * mm, 80 * mm, name='s0_b'), name='stray')
        return sk

    @part.sketch(part.YZ_plane, name='profile')
    def profile(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='O'),
                  radius=5 * mm, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Pipe')
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)

    assert PLACEHOLDER not in glsl
    assert compiler.last_undrawn, f'Expected last_undrawn reason for {kind} + stray line'
    names = [row[0] for row in compiler.last_undrawn]
    assert 'Pipe' in names
    reasons = [row[2] for row in compiler.last_undrawn if row[0] == 'Pipe']
    assert reasons and reasons[0]
