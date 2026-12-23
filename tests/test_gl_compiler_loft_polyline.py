"""General loft fields and patterned loft seeds.

Plain tier: the compiled shader and ``compile_part_field``. The
Hausdorff gate is ``occ`` and stays out of this tier. Nothing here
reads ``docs/`` or ``examples/``.
"""

from __future__ import annotations

import math
import re
import types

import numpy as np
import pytest

from kenforma.gpu.glsl_eval import compile_part_field
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.gl.loft_sdf import (
    HIT_BAND_CROSS_M,
    HIT_EPS,
    analyze,
    max_scalar,
    max_scalar_speed,
    max_vector_speed,
)
from kenforma.units import UnitSystem, degree, mm


def _part(name='loft_probe'):
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _compile(part, **kwargs):
    return GlslSdfCompiler().compile(part, **kwargs)


def _at(field, xyz):
    return float(field(np.array([xyz], dtype=np.float64))[0])


def _add_poly(part, plane, name, pts):
    @part.sketch(plane, name=name)
    def section(sk):
        sk.polyline(list(pts))
        return sk

    return section()


def _add_circle(part, plane, name, center, radius):
    @part.sketch(plane, name=name)
    def section(sk):
        c = sk.point(center[0], center[1], name='c')
        sk.circle(c, radius, name='k')
        return sk

    return section()


def _add_ellipse(part, plane, name, center, major, minor, angle):
    @part.sketch(plane, name=name)
    def section(sk):
        c = sk.point(center[0], center[1], name='c')
        sk.ellipse(c, major, minor, angle=angle, name='e')
        return sk

    return section()


def _add_loop(part, plane, name, pts):
    @part.sketch(plane, name=name)
    def section(sk):
        nodes = [
            sk.point(p[0], p[1], name=f'p{i}') for i, p in enumerate(pts)]
        for i, start in enumerate(nodes):
            sk.line(start, nodes[(i + 1) % len(nodes)], name=f'e{i}')
        return sk

    return section()


def _square(x0, y0, size=10.0):
    x = x0 * mm
    y = y0 * mm
    s = size * mm
    return [(x, y), (x + s, y), (x + s, y + s), (x, y + s)]


def _airfoil(n, twist_deg):
    """Thin section, ±6 mm by ±1.5 mm, centred at sketch y = 10 mm."""
    twist = math.radians(twist_deg)
    ca, sa = math.cos(twist), math.sin(twist)
    pts = []
    for i in range(n):
        t = 2.0 * math.pi * i / n
        x = 0.006 * math.cos(t)
        y = 0.0015 * math.sin(t)
        xr = ca * x - sa * y
        yr = sa * x + ca * y + 0.010
        pts.append((xr * 1000.0 * mm, yr * 1000.0 * mm))
    return pts


def blade_row_part(*, count=28, with_hub=True, nvert=27, angle=None,
                   skip=None, pattern=True):
    """Hub plus a 3-section YZ loft, optionally patterned about Z."""
    part = _part('blade_row')
    if with_hub:
        hub = _add_circle(
            part, part.XY_plane, 'hub_sk', (0 * mm, 0 * mm), 22 * mm)
        part.extrude(hub, depth=20 * mm, name='Hub')
    sections = []
    for i, (radius, twist) in enumerate(
            zip((40 * mm, 50 * mm, 60 * mm), (0.0, 4.0, 8.0))):
        plane = part.offset_plane(part.YZ_plane, offset=radius)
        sections.append(_add_poly(
            part, plane, f's{i}', _airfoil(nvert, twist)))
    blade = part.loft(*sections, name='Blade')
    if pattern:
        kwargs = {}
        if angle is not None:
            kwargs['angle'] = angle
        if skip is not None:
            kwargs['skip'] = skip
        part.pattern_circular(
            blade, axis=part.axis.Z, count=count, name='Row', **kwargs)
    return part


def hub_only_part():
    part = _part('hub_only')
    hub = _add_circle(
        part, part.XY_plane, 'hub_sk', (0 * mm, 0 * mm), 22 * mm)
    part.extrude(hub, depth=20 * mm, name='Hub')
    return part


def _loft_on(part, plane_name, offsets, sections, name, kind='poly'):
    planes = []
    for i, offset in enumerate(offsets):
        base = getattr(part, f'{plane_name}_plane')
        planes.append(part.offset_plane(base, offset=offset))
    sketches = []
    for i, (plane, payload) in enumerate(zip(planes, sections)):
        if kind == 'poly':
            sketches.append(_add_poly(part, plane, f'{name}s{i}', payload))
        elif kind == 'circle':
            sketches.append(_add_circle(
                part, plane, f'{name}s{i}', payload[0], payload[1]))
        elif kind == 'ellipse':
            sketches.append(_add_ellipse(
                part, plane, f'{name}s{i}', *payload))
        else:
            sketches.append(_add_loop(part, plane, f'{name}s{i}', payload))
    return part.loft(*sketches, name=name)


def test_three_section_twisted_yz_blade_is_in_the_shader():
    part = blade_row_part(pattern=False, with_hub=False, nvert=8)
    glsl = _compile(part)
    assert 'sdf_frustum' not in glsl
    assert 'loft_hermite2' in glsl
    assert 'float sdf_loft_Blade(' in glsl
    assert '0.040000' in glsl
    assert '0.050000' in glsl
    assert '0.060000' in glsl
    # A section vertex (the +Y tip of the untwisted station) is literal.
    assert '0.006000' in glsl
    field = compile_part_field(part)
    assert field.last_undrawn == []
    # Mid-station centre of the thin section is inside the blade.
    assert _at(field, (0.050, 0.0, 0.010)) < 0.0


def test_two_section_yz_polyline_is_ruled():
    part = _part()
    _loft_on(
        part, 'YZ', (0 * mm, 20 * mm),
        (_square(0, 0), _square(0, 0)),
        'Duct')
    glsl = _compile(part)
    assert 'sdf_box2d' not in glsl
    assert 'sdf_frustum' not in glsl
    assert 'loft_hermite2' in glsl
    field = compile_part_field(part)
    # Prism [0, 20] mm along X, [0, 10] mm in Y and Z.
    assert _at(field, (0.010, 0.005, 0.005)) == pytest.approx(-0.005, abs=1e-6)
    assert _at(field, (0.010, 0.0, 0.005)) == pytest.approx(0.0, abs=1e-6)
    assert _at(field, (0.010, -0.007, 0.005)) == pytest.approx(0.007, abs=1e-6)


def test_circle_ellipse_and_line_loop_on_each_principal_plane():
    circles = _part('circles')
    _loft_on(
        circles, 'YZ', (0 * mm, 15 * mm),
        [((0 * mm, 0 * mm), 5 * mm), ((0 * mm, 0 * mm), 5 * mm)],
        'Tube', kind='circle')
    _loft_on(
        circles, 'XZ', (0 * mm, 12 * mm),
        [((0 * mm, 0 * mm), 4 * mm), ((0 * mm, 0 * mm), 4 * mm)],
        'TubeX', kind='circle')
    xy = _part('xy_circles')
    _loft_on(
        xy, 'XY', (0 * mm, 10 * mm, 20 * mm),
        [((0 * mm, 0 * mm), 6 * mm)] * 3,
        'Strip', kind='circle')
    coaxial = _part('coaxial')
    _loft_on(
        coaxial, 'XY', (0 * mm, 20 * mm),
        [((0 * mm, 0 * mm), 8 * mm), ((0 * mm, 0 * mm), 4 * mm)],
        'Frustum', kind='circle')

    for part in (circles, xy):
        glsl = _compile(part)
        assert 'length(q - c) - r' in glsl
        assert 'loft_hermite1' in glsl
    assert 'sdf_frustum' in _compile(coaxial)
    assert 'loft_hermite1' not in _compile(coaxial)

    tube = _part('tube')
    _loft_on(
        tube, 'YZ', (0 * mm, 15 * mm),
        [((0 * mm, 0 * mm), 5 * mm), ((0 * mm, 0 * mm), 5 * mm)],
        'Tube', kind='circle')
    assert _at(compile_part_field(tube), (0.007, 0.0, 0.0)) < 0.0

    xz = _part('xz')
    _loft_on(
        xz, 'XZ', (0 * mm, 12 * mm),
        [((0 * mm, 0 * mm), 4 * mm), ((0 * mm, 0 * mm), 4 * mm)],
        'TubeX', kind='circle')
    assert _at(compile_part_field(xz), (0.0, 0.006, 0.0)) < 0.0

    ell = _part('ell')
    _loft_on(
        ell, 'XZ', (0 * mm, 10 * mm),
        [
            ((0 * mm, 0 * mm), 10 * mm, 4 * mm, 0.0),
            ((4 * mm, 0 * mm), 14 * mm, 5 * mm, 30.0),
        ],
        'Ell', kind='ellipse')
    eglsl = _compile(ell)
    assert 'sdf_ellipse2d' in eglsl
    plan = analyze(ell, ell.get_feature('Ell'))
    pos = np.array(
        [[e['cx'], e['cy'], e['a'], e['b'], e['angle']]
         for e in plan.ellipses])
    h = plan.stations[1] - plan.stations[0]
    tang = plan.tangents
    centre = max_vector_speed(
        pos[0, 0:2], tang[0, 0:2], pos[1, 0:2], tang[1, 0:2], h)
    major = max_scalar_speed(
        pos[0, 2], tang[0, 2], pos[1, 2], tang[1, 2], h)
    minor = max_scalar_speed(
        pos[0, 3], tang[0, 3], pos[1, 3], tang[1, 3], h)
    turn = max_scalar_speed(
        pos[0, 4], tang[0, 4], pos[1, 4], tang[1, 4], h)
    major_max = max_scalar(
        pos[0, 2], tang[0, 2], pos[1, 2], tang[1, 2], h)
    minor_max = max_scalar(
        pos[0, 3], tang[0, 3], pos[1, 3], tang[1, 3], h)
    expect = centre + max(major, minor) + max(major_max, minor_max) * turn
    assert plan.span_speeds[0] == pytest.approx(expect)
    assert expect > centre + 1e-6
    assert expect > max(major, minor) + 1e-6

    # The longer semi-axis may be the one named ``b``.
    fat = _part('fat')
    _loft_on(
        fat, 'XY', (0 * mm, 10 * mm),
        [
            ((0 * mm, 0 * mm), 3 * mm, 12 * mm, 0.0),
            ((0 * mm, 0 * mm), 3 * mm, 12 * mm, 25.0),
        ],
        'Fat', kind='ellipse')
    fat_plan = analyze(fat, fat.get_feature('Fat'))
    fat_pos = np.array(
        [[e['cx'], e['cy'], e['a'], e['b'], e['angle']]
         for e in fat_plan.ellipses])
    fh = fat_plan.stations[1] - fat_plan.stations[0]
    ft = fat_plan.tangents
    a_only = max_scalar(fat_pos[0, 2], ft[0, 2], fat_pos[1, 2], ft[1, 2], fh)
    b_only = max_scalar(fat_pos[0, 3], ft[0, 3], fat_pos[1, 3], ft[1, 3], fh)
    assert b_only > a_only
    turn_b = max_scalar_speed(
        fat_pos[0, 4], ft[0, 4], fat_pos[1, 4], ft[1, 4], fh)
    axis_speed = max(
        max_scalar_speed(
            fat_pos[0, 2], ft[0, 2], fat_pos[1, 2], ft[1, 2], fh),
        max_scalar_speed(
            fat_pos[0, 3], ft[0, 3], fat_pos[1, 3], ft[1, 3], fh))
    centre_b = max_vector_speed(
        fat_pos[0, 0:2], ft[0, 0:2], fat_pos[1, 0:2], ft[1, 0:2], fh)
    assert fat_plan.span_speeds[0] == pytest.approx(
        centre_b + axis_speed + max(a_only, b_only) * turn_b)
    assert fat_plan.span_speeds[0] > (
        centre_b + axis_speed + a_only * turn_b) + 1e-6

    loop = _part('loop')
    _loft_on(
        loop, 'XY', (0 * mm, 8 * mm),
        (_square(0, 0), _square(0, 0)),
        'Loop', kind='loop')
    lglsl = _compile(loop)
    assert 'loft_hermite2' in lglsl
    assert 'sdf_box2d' not in lglsl
    assert _at(compile_part_field(loop), (0.004, 0.005, 0.005)) < 0.0


def test_six_section_xy_strip():
    part = _part('strip')
    offsets = [0 * mm, 5 * mm, 12 * mm, 20 * mm, 30 * mm, 45 * mm]
    sections = [_square(float(i), 0, 8) for i in range(6)]
    _loft_on(part, 'XY', offsets, sections, 'Strip')
    glsl = _compile(part)
    assert glsl.count('else if') >= 3
    assert 'loft_hermite2' in glsl
    assert 'sdf_box2d' not in glsl
    assert _at(compile_part_field(part), (0.004, 0.004, 0.002)) < 0.0


def test_three_section_sagitta_bound():
    part = _part('sagitta')
    _loft_on(
        part, 'YZ', (0 * mm, 10 * mm, 30 * mm),
        (_square(0, 0), _square(10, 0), _square(10, 0)),
        'Bulge')
    plan = analyze(part, part.get_feature('Bulge'))
    assert plan.kappa > 0.0
    print(f'kappa {plan.kappa}')
    h = plan.stations[1] - plan.stations[0]
    p0 = np.array(plan.vertices[0][1])
    p1 = np.array(plan.vertices[1][1])
    m0 = plan.tangents[0, 2:4]
    m1 = plan.tangents[1, 2:4]
    u = 0.5
    u2, u3 = u * u, u * u * u
    hermite = (
        (2 * u3 - 3 * u2 + 1) * p0
        + (u3 - 2 * u2 + u) * h * m0
        + (-2 * u3 + 3 * u2) * p1
        + (u3 - u2) * h * m1)
    chord = 0.5 * (p0 + p1)
    assert float(np.linalg.norm(hermite - chord)) <= plan.kappa + 1e-12
    field = compile_part_field(part)
    x, y = plan.vertices[0][0]
    assert _at(field, (plan.stations[0], x, y)) == pytest.approx(0.0, abs=1e-6)
    x1, y1 = plan.vertices[2][0]
    assert _at(field, (plan.stations[2], x1, y1)) == pytest.approx(0.0, abs=1e-6)


def test_one_lipschitz_scale_uses_the_fast_span():
    part = _part('fast')
    _loft_on(
        part, 'XY', (0 * mm, 10 * mm, 110 * mm),
        (_square(0, 0), _square(20, 0), _square(40, 0)),
        'Slide')
    plan = analyze(part, part.get_feature('Slide'))
    assert plan.span_speeds[0] > plan.span_speeds[1]
    assert plan.lipschitz == pytest.approx(1.0 + max(plan.span_speeds))
    assert plan.lipschitz == pytest.approx(1.0 + plan.span_speeds[0])
    assert 1.0 + plan.span_speeds[1] < plan.lipschitz - 0.05
    lit = f'{plan.lipschitz:.8f}'
    glsl = _compile(part)
    assert f'// loft_L {lit}' in glsl
    assert glsl.count('d2 /') == 1
    assert f'd2 / {lit}' in glsl
    assert glsl.count(f'd2 / {lit}') == 1


def test_ruled_pair_midpoint_is_the_linear_blend():
    part = _part('ruled')
    _loft_on(
        part, 'YZ', (0 * mm, 20 * mm),
        (_square(0, 0, 20), _square(0, 0, 10)),
        'Taper')
    plan = analyze(part, part.get_feature('Taper'))
    h = plan.stations[1] - plan.stations[0]
    speed = 0.0
    for a, b in zip(plan.vertices[0], plan.vertices[1]):
        speed = max(speed, float(np.linalg.norm(
            (np.array(b) - np.array(a)) / h)))
    assert plan.lipschitz == pytest.approx(1.0 + speed)
    assert plan.kappa == pytest.approx(0.0, abs=1e-12)
    glsl = _compile(part)
    assert f'// loft_L {plan.lipschitz:.8f}' in glsl
    field = compile_part_field(part)
    # Mid station is the linear blend: x from 0 to 10 mm, y from 0 to 5 mm.
    assert _at(field, (0.010, 0.0075, 0.0)) == pytest.approx(0.0, abs=1e-5)
    assert _at(field, (0.010, 0.005, 0.002)) < 0.0


def test_end_cap_is_the_station_slab():
    part = _part('cap')
    _loft_on(
        part, 'YZ', (0 * mm, 20 * mm),
        (_square(0, 0), _square(0, 0)),
        'Slab')
    glsl = _compile(part)
    assert 'max(0.000000 - s, s - 0.020000)' in glsl
    assert 'max(d2 /' in glsl
    field = compile_part_field(part)
    assert _at(field, (-0.004, 0.005, 0.005)) == pytest.approx(0.004, abs=1e-6)
    assert _at(field, (0.024, 0.005, 0.005)) == pytest.approx(0.004, abs=1e-6)
    assert _at(field, (0.010, 0.005, 0.005)) < 0.0


def test_pattern_circular_28_loft_copies():
    part = blade_row_part(skip=[3])
    glsl = _compile(part)
    assert '// loft_pattern sector' in glsl
    assert '// loft_omit' in glsl
    assert '// loft_pattern aabb' not in glsl
    assert glsl.count('float sdf_loft_Blade(') == 1
    assert glsl.count('sdf_loft_Blade(') == 4
    assert '// loft_aabb' in glsl
    assert 'mod(' in glsl
    assert '- 3.0) < 0.25' in glsl
    field = compile_part_field(part)
    assert _at(field, (0.050, 0.0, 0.010)) < 0.0
    step = 2.0 * math.pi / 28.0
    ca, sa = math.cos(step), math.sin(step)
    assert _at(field, (0.050 * ca, 0.050 * sa, 0.010)) < 0.0
    ca3, sa3 = math.cos(3 * step), math.sin(3 * step)
    assert _at(field, (0.050 * ca3, 0.050 * sa3, 0.010)) > 0.0

    orbit = GlslSdfCompiler()
    decimated = orbit.compile(part, orbit_vertices=16)
    assert orbit.last_orbit_sagitta > 0.0
    assert decimated.count('loft_hermite2') < glsl.count('loft_hermite2')

    wide = _part('wide')
    _loft_on(
        wide, 'XY', (0 * mm, 8 * mm),
        (_square(-20, -20, 40), _square(-20, -20, 40)),
        'Disk')
    disk = wide.get_feature('Disk')
    wide.pattern_circular(disk, axis=wide.axis.Z, count=8, name='Ring')
    wglsl = _compile(wide)
    assert '// loft_pattern aabb' in wglsl
    assert '// loft_pattern sector' not in wglsl

    partial = blade_row_part(
        count=5, angle=180 * degree, with_hub=False, nvert=6, skip=None)
    pglsl = _compile(partial)
    assert '>= 0.0 &&' in pglsl
    # The index is clamped. ``mod`` recentres atan, it does not wrap k.
    assert 'mod(atan(p.y, p.x)' in pglsl
    assert 'mod(_k' not in pglsl
    assert '// loft_pattern sector' in pglsl


def test_patterned_loft_does_not_re_evaluate_the_identity_seed():
    """Idle-frame pin: the fold is three gated copies, not the seed plus three."""
    part = blade_row_part()
    glsl = _compile(part)
    assert '// loft_pattern sector' in glsl
    assert '// loft_aabb' in glsl
    assert glsl.count('float sdf_loft_Blade(') == 1
    assert glsl.count('sdf_loft_Blade(') == 4
    assert 'sdf_loft_Blade(p)' not in glsl
    unpatterned = _compile(blade_row_part(pattern=False))
    assert 'sdf_loft_Blade(p)' in unpatterned
    assert '// loft_aabb' not in unpatterned


def test_aabb_gate_stays_outside_the_hit_band():
    """The box wall is not a surface. ``bd / scale`` down to zero
    shaded the impeller AABB as blocks. Gate is ``HIT_EPS * scale``
    per seed; #3273 (wrapped-section lofts) stays parked.
    """
    glsl = _compile(blade_row_part())
    assert '// loft_aabb' in glsl
    assert f'> ({HIT_EPS:.6f} * ' in glsl
    assert HIT_EPS == 0.0005
    # The retired 20 mm constant must not be the gate.
    assert '> 0.020000)' not in glsl


def test_hit_eps_clears_the_unclipped_shader_hit_band_below_180_m():
    """OCC S1: HIT_EPS is the fit-distance normal epsilon.

    The unclipped marcher hit band is ``EPS * (1 + 0.05 t)`` with
    ``EPS = 5e-5``. It meets ``HIT_EPS`` only at ``t = 180`` m, so
    ``bd / scale > HIT_EPS`` stays above the hit band on a fitted
    view. Behaviour of the gate is unchanged.
    """
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'gl'
           / 'shaders.py').read_text(encoding='utf-8')
    assert 'const float EPS       = 0.00005;' in src
    assert 'clamp(px * 0.75, 1e-5, 2.5e-4)' in src
    assert HIT_EPS == 0.0005
    assert HIT_BAND_CROSS_M == 180.0
    shader_eps = 5e-5
    assert shader_eps * (1.0 + 0.05 * HIT_BAND_CROSS_M) == pytest.approx(
        HIT_EPS)
    assert shader_eps * (1.0 + 0.05 * 2.0) < HIT_EPS


def test_aabb_gate_takes_the_cheap_path_between_3_and_20_mm():
    """A point 10 mm outside the seed box uses ``bd / scale``.

    The gate is ``HIT_EPS * scale`` (~0.7 mm here). This sample sits
    well outside that gate and inside the retired 20 mm constant, so
    it tells the two apart. 3–20 mm is the sample window, not the
    gate.
    """
    part = blade_row_part(with_hub=False, nvert=8)
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    assert '// loft_aabb' in glsl
    assert f'> ({HIT_EPS:.6f} * ' in glsl
    box = compiler._seed_box['Blade']
    lip = float(compiler._seed_L['Blade'])
    scale = math.sqrt(1.0 + lip * lip)
    (x0, y0, z0), (x1, y1, z1) = box
    px, py, pz = x1 + 0.010, 0.5 * (y0 + y1), 0.5 * (z0 + z1)
    qx = abs(px - 0.5 * (x0 + x1)) - 0.5 * (x1 - x0)
    qy = abs(py - 0.5 * (y0 + y1)) - 0.5 * (y1 - y0)
    qz = abs(pz - 0.5 * (z0 + z1)) - 0.5 * (z1 - z0)
    bd = min(max(qx, qy, qz), 0.0) + math.sqrt(
        max(qx, 0.0) ** 2 + max(qy, 0.0) ** 2 + max(qz, 0.0) ** 2)
    assert 0.003 < bd < 0.020, bd
    field = compile_part_field(part)
    cheap = bd / scale
    got = _at(field, (px, py, pz))
    assert got == pytest.approx(cheap, abs=2e-4)
    # Distinguishes the old 20 mm gate: the loft distance is ~bd.
    assert got < bd - 1e-4


def test_aabb_gate_uses_the_loft_inside_the_hit_eps_scale_band():
    """KR-A S2 / QA2 N2: in-band samples take the loft, not ``bd / scale``.

    ``bd = 0.1 mm`` is cheap on main (``bd > 0.0``) and loft here.
    ``HIT_EPS < bd < HIT_EPS * scale`` is cheap if the gate drops
    ``* scale``.
    """
    part = blade_row_part(with_hub=False, nvert=8)
    compiler = GlslSdfCompiler()
    compiler.compile(part)
    box = compiler._seed_box['Blade']
    lip = float(compiler._seed_L['Blade'])
    scale = math.sqrt(1.0 + lip * lip)
    (x0, y0, z0), (x1, y1, z1) = box
    py, pz = 0.5 * (y0 + y1), 0.5 * (z0 + z1)

    def _bd_at(px):
        qx = abs(px - 0.5 * (x0 + x1)) - 0.5 * (x1 - x0)
        qy = abs(py - 0.5 * (y0 + y1)) - 0.5 * (y1 - y0)
        qz = abs(pz - 0.5 * (z0 + z1)) - 0.5 * (z1 - z0)
        return min(max(qx, qy, qz), 0.0) + math.sqrt(
            max(qx, 0.0) ** 2 + max(qy, 0.0) ** 2 + max(qz, 0.0) ** 2)

    field = compile_part_field(part)
    px = x1 + 0.0001
    bd = _bd_at(px)
    assert bd == pytest.approx(0.0001, abs=1e-6)
    assert _at(field, (px, py, pz)) > bd / scale + 5e-5
    gate = HIT_EPS * scale
    mid = 0.5 * (HIT_EPS + gate)
    assert HIT_EPS < mid < gate
    px2 = x1 + mid
    bd2 = _bd_at(px2)
    assert HIT_EPS < bd2 < gate
    assert _at(field, (px2, py, pz)) > bd2 / scale + 5e-5


def test_sector_fold_is_a_lower_bound():
    """A seed about 2.5 sectors wide, sampled at the sector edges."""
    step = 2.0 * math.pi / 8.0
    alpha = 1.25 * step
    corners = []
    for radius in (40.0, 60.0):
        for ang in (alpha, -alpha):
            corners.append((
                radius * math.cos(ang) * mm,
                radius * math.sin(ang) * mm))
    # Walk the boundary so the quad stays simple.
    ordered = [corners[0], corners[2], corners[3], corners[1]]
    part = _part('wide_seed')
    _loft_on(
        part, 'XY', (0 * mm, 5 * mm),
        (ordered, ordered),
        'Wide')
    seed = part.get_feature('Wide')
    bare = _part('wide_bare')
    _loft_on(
        bare, 'XY', (0 * mm, 5 * mm),
        (ordered, ordered),
        'Wide')
    part.pattern_circular(seed, axis=part.axis.Z, count=8, name='Ring')
    glsl = _compile(part)
    assert '// loft_pattern sector' in glsl
    assert '// loft_omit' in glsl
    assert '// loft_pattern aabb' not in glsl
    plan = analyze(part, seed)
    assert plan.kappa == pytest.approx(0.0, abs=1e-9)
    assert glsl.count('sdf_loft_Wide(') == 4
    assert '// loft_aabb' in glsl
    pat = compile_part_field(part)
    lone = compile_part_field(bare)

    def brute(xyz):
        x, y, z = xyz
        vals = []
        for k in range(8):
            th = k * step
            ca, sa = math.cos(th), math.sin(th)
            q = (ca * x + sa * y, -sa * x + ca * y, z)
            vals.append(_at(lone, q))
        return min(vals)

    for k in range(8):
        ang = (k + 0.5) * step
        for radius in (0.030, 0.050):
            for z in (0.0025, -0.010):
                xyz = (radius * math.cos(ang), radius * math.sin(ang), z)
                folded = _at(pat, xyz)
                bound = brute(xyz)
                assert folded <= bound + 1e-7, (k, radius, z, folded, bound)


def test_partial_sweep_past_pi_is_a_lower_bound():
    """5 copies over 180° and 7 over 240° keep every blade, including past π.

    ``atan`` is in (-π, π]. Copy 4 of the 180° row sits on −X, and copies
    5 and 6 of the 240° row sit past π. A raw index drops those samples.
    """
    lone = blade_row_part(pattern=False, with_hub=False, nvert=8)
    lone_field = compile_part_field(lone)

    def brute(xyz, count, step):
        x, y, z = xyz
        vals = []
        for k in range(count):
            th = k * step
            ca, sa = math.cos(th), math.sin(th)
            q = (ca * x + sa * y, -sa * x + ca * y, z)
            vals.append(_at(lone_field, q))
        return min(vals)

    for count, sweep_deg in ((5, 180.0), (7, 240.0)):
        step = math.radians(sweep_deg) / (count - 1)
        part = blade_row_part(
            count=count, angle=sweep_deg * degree,
            with_hub=False, nvert=8, skip=None)
        glsl = _compile(part)
        assert '// loft_pattern sector' in glsl
        assert '// loft_pattern aabb' not in glsl
        field = compile_part_field(part)
        for k in range(count):
            th = k * step
            ca, sa = math.cos(th), math.sin(th)
            for dy in (-0.003, 0.0, 0.003):
                sx, sy, sz = 0.050, dy, 0.010
                xyz = (ca * sx - sa * sy, sa * sx + ca * sy, sz)
                folded = _at(field, xyz)
                bound = brute(xyz, count, step)
                assert folded <= bound + 1e-7, (
                    sweep_deg, k, dy, folded, bound)
                assert folded < 0.0, (sweep_deg, k, dy, folded)


def test_sector_fold_never_zero_in_empty_space():
    """Wide steps must not return 0 in empty space.

    Full sweeps of 3 and 4 copies, and partial sweeps whose step is
    about 90° or more. The fold stays under the brute-force minimum,
    and it stays positive wherever that minimum is more than 1 mm.
    """
    lone = blade_row_part(pattern=False, with_hub=False, nvert=8)
    lone_field = compile_part_field(lone)
    coords = np.linspace(-0.085, 0.085, 13)
    xx, yy = np.meshgrid(coords, coords, indexing='ij')
    planes = []
    for z in (0.0, 0.010, 0.020):
        planes.append(np.stack(
            [xx, yy, np.full_like(xx, z)], axis=-1).reshape(-1, 3))
    pts = np.concatenate(planes, axis=0)

    def brute(count, step):
        x = pts[:, 0]
        y = pts[:, 1]
        z = pts[:, 2]
        vals = []
        for k in range(count):
            th = k * step
            ca, sa = math.cos(th), math.sin(th)
            q = np.stack(
                [ca * x + sa * y, -sa * x + ca * y, z], axis=-1)
            vals.append(lone_field(q))
        return np.min(np.stack(vals, axis=0), axis=0)

    cases = (
        (3, None),
        (4, None),
        (3, 200.0),
        (4, 300.0),
        (5, 180.0),
        (7, 240.0),
    )
    for count, sweep_deg in cases:
        kwargs = dict(count=count, with_hub=False, nvert=8, skip=None)
        if sweep_deg is None:
            step = 2.0 * math.pi / count
        else:
            kwargs['angle'] = sweep_deg * degree
            step = math.radians(sweep_deg) / (count - 1)
        part = blade_row_part(**kwargs)
        glsl = _compile(part)
        assert '// loft_pattern sector' in glsl, (count, sweep_deg)
        assert '// loft_pattern aabb' not in glsl, (count, sweep_deg)
        if sweep_deg is None and count <= 3:
            assert 'loft_ray' not in glsl, (count, sweep_deg)
            assert '// loft_omit' not in glsl, (count, sweep_deg)
        else:
            assert 'loft_ray' in glsl, (count, sweep_deg)
            assert '// loft_omit' in glsl, (count, sweep_deg)
        folded = compile_part_field(part)(pts)
        bound = brute(count, step)
        assert np.all(folded <= bound + 1e-7), (
            count, sweep_deg, float(np.max(folded - bound)))
        empty = bound > 0.001
        assert np.all(folded[empty] > 0.0), (
            count, sweep_deg,
            float(np.min(folded[empty])))


def test_pattern_linear_loft_copies():
    part = _part('lin')
    _loft_on(
        part, 'XY', (0 * mm, 5 * mm, 10 * mm),
        (_square(0, 0, 8), _square(0, 0, 8), _square(0, 0, 8)),
        'Pad')
    pad = part.get_feature('Pad')
    part.pattern_linear(
        pad, direction='+X', spacing=20 * mm, count=3, name='Pads')
    glsl = _compile(part)
    assert glsl.count('float sdf_loft_Pad(') == 1
    assert glsl.count('sdf_loft_Pad(p - vec3(') == 2
    field = compile_part_field(part)
    assert _at(field, (0.004, 0.004, 0.005)) < 0.0
    assert _at(field, (0.024, 0.004, 0.005)) < 0.0
    assert _at(field, (0.014, 0.004, 0.005)) > 0.0


def test_pattern_circular_of_revolve():
    part = _part('rev')
    prof = _add_circle(
        part, part.XZ_plane, 'prof', (25 * mm, 0 * mm), 4 * mm)
    hub = part.revolve(prof, name='Hub')
    part.pattern_circular(
        hub, axis=part.axis.X, count=4, angle=360 * degree, name='Ring')
    glsl = _compile(part)
    assert 'float seed_Hub(' in glsl
    assert '// loft_pattern aabb' in glsl
    assert glsl.count('seed_Hub(') >= 4
    field = compile_part_field(part)
    assert _at(field, (0.0, 0.025, 0.0)) < 0.0
    # 90° about X carries the +Y tube centre to +Z.
    assert _at(field, (0.0, 0.0, 0.025)) < 0.0


def test_pattern_linear_of_sweep():
    part = _part('sweep')
    start = _add_circle(
        part, part.XY_plane, 's0', (0 * mm, 0 * mm), 5 * mm)
    end_plane = part.offset_plane(part.XY_plane, offset=20 * mm)
    end = _add_circle(part, end_plane, 's1', (0 * mm, 0 * mm), 5 * mm)
    stub = part.sweep(start, end, length=20 * mm, name='Stub')
    part.pattern_linear(
        stub, direction='+X', spacing=30 * mm, count=3, name='Stubs')
    glsl = _compile(part)
    assert 'float seed_Stub(' in glsl
    assert 'seed_Stub(p - vec3(' in glsl
    field = compile_part_field(part)
    assert _at(field, (0.0, 0.0, 0.010)) < 0.0
    assert _at(field, (0.030, 0.0, 0.010)) < 0.0
    assert _at(field, (0.015, 0.0, 0.010)) > 0.0


def test_pattern_circular_of_mirror():
    part = _part('mir')
    _loft_on(
        part, 'YZ', (30 * mm, 40 * mm),
        (_square(-4, 0, 8), _square(-4, 0, 8)),
        'Blade')
    blade = part.get_feature('Blade')
    mirrored = part.mirror(blade, plane=part.XY_plane, name='Mir')
    part.pattern_circular(
        mirrored, axis=part.axis.Z, count=4, name='Ring')
    glsl = _compile(part)
    assert glsl.count('float seed_') == 1
    assert glsl.count('float sdf_loft_Blade(') == 1
    assert glsl.count('sdf_loft_Blade(') == 3
    field = compile_part_field(part)
    assert _at(field, (0.035, 0.0, -0.004)) < 0.0
    assert _at(field, (0.0, 0.035, -0.004)) < 0.0


def test_pattern_of_cut_subtracts_the_tool_copies():
    part = _part('cut')
    block = _add_poly(part, part.XY_plane, 'plate', [
        (-40 * mm, -40 * mm), (40 * mm, -40 * mm),
        (40 * mm, 40 * mm), (-40 * mm, 40 * mm),
    ])
    part.extrude(block, depth=20 * mm, name='Block')
    bore0 = _add_circle(
        part, part.XY_plane, 'bore0', (0 * mm, 0 * mm), 3 * mm)
    top = part.offset_plane(part.XY_plane, offset=20 * mm)
    bore1 = _add_circle(part, top, 'bore1', (0 * mm, 0 * mm), 3 * mm)
    cut = part.cut_sweep(bore0, bore1, length=20 * mm, name='Bore')
    part.pattern_linear(
        cut, direction='+X', spacing=20 * mm, count=3, name='Bores')
    glsl = _compile(part)
    assert glsl.count('seed_Bore(p - vec3(') == 2
    assert 'sdf_subtract' in glsl
    window = glsl[glsl.index('seed_Bore(p - vec3'):]
    assert 'sdf_subtract' in window
    field = compile_part_field(part)
    assert _at(field, (0.000, 0.000, 0.010)) > 0.0
    assert _at(field, (0.020, 0.000, 0.010)) > 0.0
    assert _at(field, (0.010, 0.000, 0.010)) < 0.0


def test_boolean_seed_is_one_function():
    part = _part('bool')
    _loft_on(
        part, 'YZ', (40 * mm, 50 * mm),
        (_square(0, -2, 12), _square(0, -2, 12)),
        'BladeA')
    _loft_on(
        part, 'YZ', (40 * mm, 50 * mm),
        (_square(6, -1, 4), _square(6, -1, 4)),
        'BladeB')
    cut = part.difference(
        part.get_feature('BladeA'), part.get_feature('BladeB'), name='Bool')
    part.pattern_circular(cut, axis=part.axis.Z, count=6, name='Ring')
    glsl = _compile(part)
    assert glsl.count('float seed_') == 1
    assert glsl.count('float sdf_loft_') == 2
    assert glsl.count('sdf_loft_BladeA(') == 3
    assert glsl.count('sdf_loft_BladeB(') == 3
    assert glsl.count('seed_Bool(') >= 4
    field = compile_part_field(part)
    # Inside A, outside the bite B takes from it.
    assert _at(field, (0.045, 0.002, 0.0)) < 0.0


def test_unsupported_loft_names_the_feature():
    guided = _part('guided')

    @guided.sketch(guided.XY_plane, name='large')
    def large(sk):
        c = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(c, radius=10 * mm, name='outer')
        return sk

    top = guided.offset_plane(guided.XY_plane, offset=20 * mm)

    @guided.sketch(top, name='small')
    def small(sk):
        c = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(c, radius=6 * mm, name='outer')
        return sk

    @guided.sketch(guided.XZ_plane, name='rail')
    def rail(sk):
        a = sk.point(10 * mm, 0 * mm, name='a')
        b = sk.point(6 * mm, 20 * mm, name='b')
        sk.line(a, b, name='g')
        return sk

    rail()
    guided.loft(large, small, guides='rail', name='Reducer')
    gcompiler = GlslSdfCompiler()
    gglsl = gcompiler.compile(guided)
    assert gcompiler.last_undrawn[0][0] == 'Reducer'
    assert 'guides' in gcompiler.last_undrawn[0][2]
    assert 'sdf_frustum' not in gglsl

    mismatch = _part('mismatch')
    _loft_on(
        mismatch, 'XY', (0 * mm, 10 * mm),
        (_square(0, 0, 8)[:3], _square(0, 0, 8)),
        'Tri')
    mcompiler = GlslSdfCompiler()
    mcompiler.compile(mismatch)
    assert mcompiler.last_undrawn[0][0] == 'Tri'
    assert 'vertex counts differ' in mcompiler.last_undrawn[0][2]

    ring = _part('ring')
    plane = ring.offset_plane(ring.XY_plane, offset=10 * mm)

    def _ring_section(host, pln, name):
        @host.sketch(pln, name=name)
        def section(sk):
            a = sk.point(0 * mm, 0 * mm, name='a')
            b = sk.point(0 * mm, 0 * mm, name='b')
            sk.circle(a, 10 * mm, name='outer')
            sk.circle(b, 4 * mm, name='inner')
            return sk
        return section()

    ring.loft(
        _ring_section(ring, ring.XY_plane, 'r0'),
        _ring_section(ring, plane, 'r1'),
        name='Ring')
    rcompiler = GlslSdfCompiler()
    rcompiler.compile(ring)
    assert rcompiler.last_undrawn[0][0] == 'Ring'
    assert rcompiler.last_undrawn[0][2] == 'a ring'

    curved = _part('curved')
    yz0 = curved.YZ_plane
    yz1 = curved.offset_plane(curved.YZ_plane, offset=10 * mm)

    def _with_arc(host, pln, name):
        @host.sketch(pln, name=name)
        def section(sk):
            sk.polyline(_square(0, 0, 8))
            o = sk.point(0 * mm, 0 * mm, name='o')
            sk.arc(o, radius=3 * mm, start_angle=0 * degree,
                   sweep_angle=90 * degree, name='bow')
            return sk
        return section()

    curved.loft(
        _with_arc(curved, yz0, 'c0'),
        _with_arc(curved, yz1, 'c1'),
        name='Bowed')
    ccompiler = GlslSdfCompiler()
    ccompiler.compile(curved)
    assert ccompiler.last_undrawn[0][0] == 'Bowed'
    assert 'arcs or curves' in ccompiler.last_undrawn[0][2]

    crossed = _part('crossed')
    a = _add_poly(crossed, crossed.XY_plane, 'a', _square(0, 0))
    b = _add_poly(
        crossed,
        crossed.offset_plane(crossed.YZ_plane, offset=10 * mm),
        'b', _square(0, 0))
    crossed.loft(a, b, name='Cross')
    xcompiler = GlslSdfCompiler()
    xcompiler.compile(crossed)
    assert xcompiler.last_undrawn[0][0] == 'Cross'
    assert 'principal family' in xcompiler.last_undrawn[0][2]

    slope = _part('slope')
    _loft_on(
        slope, 'XY', (0 * mm, 20 * mm, 10 * mm),
        (_square(0, 0), _square(0, 0), _square(0, 0)),
        'Back')
    scompiler = GlslSdfCompiler()
    scompiler.compile(slope)
    assert scompiler.last_undrawn[0][0] == 'Back'
    assert 'strictly monotone' in scompiler.last_undrawn[0][2]
    assert 'sdf_loft_Back' not in scompiler.compile(slope)

    neg = _part('neg')
    _loft_on(
        neg, 'XY', (0 * mm, 10 * mm),
        [
            ((0 * mm, 0 * mm), 8 * mm, 3 * mm, 0.0),
            ((0 * mm, 0 * mm), 8 * mm, -1 * mm, 0.0),
        ],
        'Ell', kind='ellipse')
    ncompiler = GlslSdfCompiler()
    ncompiler.compile(neg)
    assert ncompiler.last_undrawn[0][0] == 'Ell'
    assert 'semi-axis' in ncompiler.last_undrawn[0][2]

    shelled = _part('shell')
    plate = _add_poly(shelled, shelled.XY_plane, 'plate', _square(0, 0, 20))
    shelled.extrude(plate, depth=10 * mm, name='Block')
    skin = shelled.shell(1 * mm, name='Skin')
    shelled.pattern_circular(
        skin, axis=shelled.axis.Z, count=4, name='Skins')
    bare = _part('shell_bare')
    plate_b = _add_poly(bare, bare.XY_plane, 'plate', _square(0, 0, 20))
    bare.extrude(plate_b, depth=10 * mm, name='Block')
    bare.shell(1 * mm, name='Skin')
    full = _compile(shelled)
    assert 'undrawn Skins' in full
    assert full != _compile(bare)
    sfield = compile_part_field(shelled)
    assert any(item[0] == 'Skins' for item in sfield.last_undrawn)
    assert _at(sfield, (0.0004, 0.010, 0.005)) < 0.0


def test_self_crossing_midspan_names_the_feature():
    part = _part('cross')
    s0 = [(0 * mm, 0 * mm), (4 * mm, 0 * mm), (4 * mm, 4 * mm), (0 * mm, 4 * mm)]
    s1 = [(4 * mm, 4 * mm), (0 * mm, 4 * mm), (0 * mm, 0 * mm), (4 * mm, 0 * mm)]
    _loft_on(part, 'YZ', (0 * mm, 10 * mm), (s0, s1), 'Twist')
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    assert compiler.last_undrawn[0][0] == 'Twist'
    assert compiler.last_undrawn[0][2] == 'a span polygon is not simple'
    assert 'sdf_loft_Twist' not in glsl


def test_undrawn_loft_is_not_the_placeholder_box():
    part = _part('empty')
    s0 = [(0 * mm, 0 * mm), (4 * mm, 0 * mm), (4 * mm, 4 * mm), (0 * mm, 4 * mm)]
    s1 = [(4 * mm, 4 * mm), (0 * mm, 4 * mm), (0 * mm, 0 * mm), (4 * mm, 0 * mm)]
    _loft_on(part, 'YZ', (0 * mm, 10 * mm), (s0, s1), 'Twist')
    glsl = _compile(part)
    assert 'sdf_box(p, vec3(0.05, 0.05, 0.05))' not in glsl
    assert '1e9' in glsl
    assert _at(compile_part_field(part), (0.0, 0.0, 0.0)) > 1e8


def test_undrawn_notice_skips_a_host_that_is_not_a_widget():
    try:
        from PyQt6.QtWidgets import QWidget
    except ImportError as exc:
        pytest.skip(f'PyQt6.QtWidgets unavailable: {exc}')
    assert QWidget is not None
    from kenforma.ui.gl.viewport import KenformaGLViewport

    class Host:
        pass

    host = Host()
    KenformaGLViewport._show_undrawn_notice(
        host, [('Blade', 'loft', 'skipped')])
    assert not hasattr(host, '_undrawn_label')


def test_undrawn_notice_empty_items_on_unconstructed_viewport():
    pytest.importorskip('PyQt6')
    from kenforma.ui.gl.viewport import KenformaGLViewport

    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._show_undrawn_notice(())
    assert '_undrawn_label' not in vars(view)


def test_last_undrawn_resets_and_is_on_the_field():
    bad = _part('bad')
    s0 = [(0 * mm, 0 * mm), (4 * mm, 0 * mm), (4 * mm, 4 * mm), (0 * mm, 4 * mm)]
    s1 = [(4 * mm, 4 * mm), (0 * mm, 4 * mm), (0 * mm, 0 * mm), (4 * mm, 0 * mm)]
    _loft_on(bad, 'YZ', (0 * mm, 10 * mm), (s0, s1), 'Twist')
    good = _part('good')
    _loft_on(
        good, 'YZ', (0 * mm, 10 * mm),
        (_square(0, 0), _square(0, 0)),
        'Ok')
    compiler = GlslSdfCompiler()
    compiler.compile(bad)
    assert compiler.last_undrawn
    compiler.compile(good)
    assert compiler.last_undrawn == []
    field = compile_part_field(bad)
    assert field.last_undrawn[0][0] == 'Twist'
    assert field.last_undrawn[0][1] == 'loft'


def test_yz_loft_pattern_aabb_encloses_copies():
    part = _part('frame')
    section = [
        (0 * mm, -2 * mm), (10 * mm, -2 * mm),
        (10 * mm, 2 * mm), (0 * mm, 2 * mm),
    ]
    _loft_on(
        part, 'YZ', (40 * mm, 50 * mm),
        (section, section),
        'Blade')
    blade = part.get_feature('Blade')
    part.pattern_circular(blade, axis=part.axis.Z, count=4, name='Row')
    lo, hi = part.bbox_si()
    # Corner (0.040, 0.010, 0.002) rotated 90° about Z, plus κ + 0.05 mm.
    margin = 5e-5
    rx, ry, rz = -0.010, 0.040, 0.002
    assert lo[0] <= rx - margin + 1e-9
    assert hi[1] >= ry + margin - 1e-9
    assert lo[2] <= rz - margin + 1e-9
    assert hi[2] >= rz + margin - 1e-9
    xmin, xmax, ymin, ymax, zmin, zmax = (
        GlslSdfCompiler()._part_local_extents(part))
    assert xmin <= rx - margin + 1e-9
    assert ymax >= ry + margin - 1e-9
    assert zmin <= rz - margin + 1e-9
    assert zmax >= rz + margin - 1e-9


_HAUSDORFF_GATE_BAND = 5e-5


def _ruled_hausdorff_part():
    """Two-section YZ loft. The mid-station is a flat (κ = 0) span."""
    part = _part('haus_ruled')
    _loft_on(
        part, 'YZ', (0 * mm, 20 * mm),
        (_square(0, 0, 12), _square(2, 1, 8)),
        'Ruled')
    return part


@pytest.mark.occ
def test_loft_hausdorff_every_interior_span():
    """κ + 0.05 mm against ThruSections. The gate is not loosened."""
    pytest.importorskip('OCC.Core')

    ruled = _ruled_hausdorff_part()
    _assert_loft_hausdorff(ruled, 'Ruled', 'YZ')

    smooth = _part('haus_smooth')
    _loft_on(
        smooth, 'YZ', (0 * mm, 10 * mm, 30 * mm),
        (_square(0, 0, 10), _square(4, 1, 10), _square(6, 0, 8)),
        'Smooth')
    _assert_loft_hausdorff(smooth, 'Smooth', 'YZ')


@pytest.mark.occ
def test_ruled_loft_hausdorff_without_interior_mesh_nodes():
    """A flat span with no BRepMesh node still has a finite Hausdorff."""
    pytest.importorskip('OCC.Core')
    from kenforma.export.step import FeatureEvaluator

    part = _ruled_hausdorff_part()
    node = part.get_feature('Ruled')
    plan = analyze(part, node)
    assert not isinstance(plan, str)
    assert plan.kappa == pytest.approx(0.0, abs=1e-12)
    mid = 0.5 * (plan.stations[0] + plan.stations[1])
    _compound, shapes = FeatureEvaluator(part).evaluate()
    near = [
        p for p in _mesh_nodes(shapes[0])
        if abs(_station(p, 'YZ') - mid) < 5e-4
    ]
    assert near == [], (
        f'expected no mesh nodes near station {mid}, found {len(near)}')
    rows = _assert_loft_hausdorff(part, 'Ruled', 'YZ')
    assert rows, 'every interior station must be measured'
    for station, worst, gate, n in rows:
        assert math.isfinite(worst), (station, worst)
        assert n > 0, station
        assert worst <= gate, (station, worst, gate)


def _assert_loft_hausdorff(part, node_name, plane, *, gate_band=_HAUSDORFF_GATE_BAND):
    """Both-direction Hausdorff at every interior mid-station. Gate unchanged."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
    from OCC.Core.gp import gp_Pnt

    from kenforma.export.step import FeatureEvaluator

    node = part.get_feature(node_name)
    plan = analyze(part, node)
    assert not isinstance(plan, str)
    _compound, shapes = FeatureEvaluator(part).evaluate()
    solid = shapes[0]
    field = compile_part_field(part)
    lip = plan.lipschitz
    gate = plan.kappa + gate_band
    rows = []
    for span in range(len(plan.stations) - 1):
        mid = 0.5 * (plan.stations[span] + plan.stations[span + 1])
        measured = []
        occ_pts = _section_points(solid, mid, plane)
        if not occ_pts:
            import logging
            logging.getLogger('kenforma.gl.loft').warning(
                'loft Hausdorff: BRepAlgoAPI_Section empty at station %s; '
                'using mesh-plane-crossing fallback', mid)
            occ_pts = _mesh_plane_crossings(solid, mid, plane)
        assert occ_pts, (
            f'no OCC section at station {mid}; '
            f'kappa={plan.kappa} gate={gate}')
        for p in occ_pts:
            measured.append(abs(_at(field, p)) * lip)
        origin = _centroid_world(plan, span, plane)
        assert _at(field, origin) < 0.0, origin
        hits = 0
        for direction in _ray_directions(plan, span, plane, origin):
            hit = _bisect_zero(field, origin, direction)
            assert hit is not None, (span, direction)
            vert = BRepBuilderAPI_MakeVertex(gp_Pnt(
                hit[0] * 1000.0, hit[1] * 1000.0, hit[2] * 1000.0,
            )).Vertex()
            dist = BRepExtrema_DistShapeShape(vert, solid)
            dist.Perform()
            measured.append(float(dist.Value()) * 1e-3)
            hits += 1
        assert hits, f'no SDF surface samples at station {mid}'
        worst = max(measured)
        assert math.isfinite(worst), (mid, worst)
        print(
            f'station {mid:.6f} measured {worst:.6e} m '
            f'kappa {plan.kappa:.6e} m gate {gate:.6e} m n={len(measured)}')
        assert worst <= gate, (
            f'station {mid}: measured {worst:.6e} m, kappa {plan.kappa:.6e} m, '
            f'gate {gate:.6e} m (kappa + 0.05 mm, not loosened), '
            f'n={len(measured)}')
        rows.append((mid, worst, gate, len(measured)))
    assert rows, 'keep every interior station; skip none'
    return rows


def _station(point, plane):
    if plane == 'YZ':
        return point[0]
    if plane == 'XZ':
        return point[1]
    return point[2]


def _pnt_m(point):
    return (
        float(point.X()) * 1e-3,
        float(point.Y()) * 1e-3,
        float(point.Z()) * 1e-3,
    )


def _station_plane_mm(mid, plane):
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    if plane == 'YZ':
        return gp_Pln(gp_Pnt(mid * 1000.0, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0))
    if plane == 'XZ':
        return gp_Pln(gp_Pnt(0.0, mid * 1000.0, 0.0), gp_Dir(0.0, 1.0, 0.0))
    return gp_Pln(gp_Pnt(0.0, 0.0, mid * 1000.0), gp_Dir(0.0, 0.0, 1.0))


def _section_points(solid, mid, plane):
    """OCC ∩ station plane. Independent of BRepMesh nodes."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer

    tool = BRepBuilderAPI_MakeFace(
        _station_plane_mm(mid, plane), -200.0, 200.0, -200.0, 200.0,
    ).Face()
    section = BRepAlgoAPI_Section(solid, tool)
    section.Build()
    if hasattr(section, 'IsDone') and not section.IsDone():
        return []
    shape = section.Shape()
    if shape is None or shape.IsNull():
        return []
    pts = []
    verts = TopExp_Explorer(shape, TopAbs_VERTEX)
    while verts.More():
        pts.append(_pnt_m(BRep_Tool.Pnt(verts.Current())))
        verts.Next()
    edges = TopExp_Explorer(shape, TopAbs_EDGE)
    while edges.More():
        curve = BRepAdaptor_Curve(edges.Current())
        u0, u1 = curve.FirstParameter(), curve.LastParameter()
        for frac in (0.25, 0.5, 0.75):
            pts.append(_pnt_m(curve.Value(u0 + frac * (u1 - u0))))
        edges.Next()
    return pts


def _mesh_nodes(solid):
    """BRepMesh vertices in metres. Empty on a flat span's interior."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
    from OCC.Core.TopLoc import TopLoc_Location

    from kenforma.geometry.step_import import iter_faces

    mesher = BRepMesh_IncrementalMesh(solid, 0.02, False, 0.5, True)
    if hasattr(mesher, 'Perform'):
        mesher.Perform()
    samples = []
    for face in iter_faces(solid):
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation(face, loc)
        if tri is None:
            continue
        transform = loc.Transformation()
        identity = (
            transform.IsIdentity()
            if hasattr(transform, 'IsIdentity') else False)
        for i in range(1, int(tri.NbNodes()) + 1):
            point = tri.Node(i) if hasattr(tri, 'Node') else None
            if point is None:
                continue
            if not identity:
                point = point.Transformed(transform)
            samples.append(_pnt_m(point))
    return samples


def _mesh_plane_crossings(solid, mid, plane):
    """Interpolate triangulation edges that cross the station plane."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
    from OCC.Core.TopLoc import TopLoc_Location

    from kenforma.geometry.step_import import iter_faces

    axis = 0 if plane == 'YZ' else 1 if plane == 'XZ' else 2
    mesher = BRepMesh_IncrementalMesh(solid, 0.02, False, 0.5, True)
    if hasattr(mesher, 'Perform'):
        mesher.Perform()
    pts = []
    for face in iter_faces(solid):
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation(face, loc)
        if tri is None:
            continue
        transform = loc.Transformation()
        identity = (
            transform.IsIdentity()
            if hasattr(transform, 'IsIdentity') else False)
        nodes = []
        for i in range(1, int(tri.NbNodes()) + 1):
            point = tri.Node(i) if hasattr(tri, 'Node') else None
            if point is None:
                nodes.append(None)
                continue
            if not identity:
                point = point.Transformed(transform)
            nodes.append(_pnt_m(point))
        n_tris = int(tri.NbTriangles())
        for t in range(1, n_tris + 1):
            triangle = tri.Triangle(t)
            if hasattr(triangle, 'Get'):
                n1, n2, n3 = triangle.Get()
            else:
                n1, n2, n3 = triangle.Value(1), triangle.Value(2), triangle.Value(3)
            for a, b in ((n1, n2), (n2, n3), (n3, n1)):
                p, q = nodes[a - 1], nodes[b - 1]
                if p is None or q is None:
                    continue
                s0, s1 = p[axis], q[axis]
                if (s0 - mid) * (s1 - mid) > 0.0:
                    continue
                denom = s1 - s0
                if abs(denom) < 1e-15:
                    continue
                frac = (mid - s0) / denom
                if frac < -1e-9 or frac > 1.0 + 1e-9:
                    continue
                frac = min(1.0, max(0.0, frac))
                pts.append(tuple(
                    p[k] + frac * (q[k] - p[k]) for k in range(3)))
    return pts


def _centroid_world(plan, span, plane):
    h = plan.stations[span + 1] - plan.stations[span]
    u = 0.5
    u2, u3 = u * u, u * u * u
    acc = np.zeros(2)
    n = len(plan.vertices[0])
    for i in range(n):
        p0 = np.array(plan.vertices[span][i])
        p1 = np.array(plan.vertices[span + 1][i])
        m0 = plan.tangents[span, 2 * i: 2 * i + 2]
        m1 = plan.tangents[span + 1, 2 * i: 2 * i + 2]
        acc += (
            (2 * u3 - 3 * u2 + 1) * p0
            + (u3 - 2 * u2 + u) * h * m0
            + (-2 * u3 + 3 * u2) * p1
            + (u3 - u2) * h * m1)
    acc /= n
    s = 0.5 * (plan.stations[span] + plan.stations[span + 1])
    if plane == 'YZ':
        return (s, float(acc[0]), float(acc[1]))
    if plane == 'XZ':
        return (float(acc[0]), s, float(acc[1]))
    return (float(acc[0]), float(acc[1]), s)


def _ray_directions(plan, span, plane, origin):
    h = plan.stations[span + 1] - plan.stations[span]
    u = 0.5
    u2, u3 = u * u, u * u * u
    dirs = []
    n = len(plan.vertices[0])
    for i in range(0, n, max(1, n // 4)):
        p0 = np.array(plan.vertices[span][i])
        p1 = np.array(plan.vertices[span + 1][i])
        m0 = plan.tangents[span, 2 * i: 2 * i + 2]
        m1 = plan.tangents[span + 1, 2 * i: 2 * i + 2]
        pos = (
            (2 * u3 - 3 * u2 + 1) * p0
            + (u3 - 2 * u2 + u) * h * m0
            + (-2 * u3 + 3 * u2) * p1
            + (u3 - u2) * h * m1)
        if plane == 'YZ':
            world = np.array([origin[0], pos[0], pos[1]])
        elif plane == 'XZ':
            world = np.array([pos[0], origin[1], pos[1]])
        else:
            world = np.array([pos[0], pos[1], origin[2]])
        vec = world - np.array(origin)
        norm = float(np.linalg.norm(vec))
        if norm < 1e-9:
            continue
        dirs.append(vec / norm)
    return dirs


def _bisect_zero(field, origin, direction):
    origin = np.asarray(origin, dtype=np.float64)
    direction = np.asarray(direction, dtype=np.float64)
    lo = 0.0
    hi = 1e-4
    outside = None
    for _ in range(24):
        point = origin + hi * direction
        if _at(field, tuple(point)) > 0.0:
            outside = hi
            break
        hi *= 2.0
        if hi > 0.5:
            return None
    if outside is None:
        return None
    for _ in range(40):
        mid = 0.5 * (lo + outside)
        point = origin + mid * direction
        if _at(field, tuple(point)) > 0.0:
            outside = mid
        else:
            lo = mid
    return origin + 0.5 * (lo + outside) * direction


def _rotor(name, hub_mm, stations_mm):
    """Same feature names, different radii, so two parts do not share."""
    part = _part(name)
    prof = _add_circle(
        part, part.XZ_plane, 'prof', (hub_mm * mm, 0 * mm), 3 * mm)
    part.revolve(prof, name='Revolve1')
    sections = []
    for i, (radius, twist) in enumerate(
            zip(stations_mm, (0.0, 4.0, 8.0))):
        plane = part.offset_plane(part.YZ_plane, offset=radius * mm)
        sections.append(_add_poly(
            part, plane, f's{i}', _airfoil(8, twist)))
    blade = part.loft(*sections, name='Blade')
    part.pattern_circular(blade, axis=part.axis.Z, count=6, name='Row')
    return part


def _rotors(*parts):
    insts = []
    for i, part in enumerate(parts):
        T = np.eye(4)
        T[0, 3] = 0.25 * i
        insts.append(types.SimpleNamespace(part=part, transform=T))
    return types.SimpleNamespace(instances=insts, name='rotors')


_FLOAT_DEF = re.compile(r'\bfloat\s+(\w+)\s*\(')


def _assert_defs_once(src: str) -> None:
    names = _FLOAT_DEF.findall(src)
    dupes = sorted(n for n in set(names) if names.count(n) != 1)
    assert dupes == []
    assert src.count('vec2 loft_hermite2(') == 1
    assert src.count('float loft_hermite1(') == 1
    assert src.count('float loft_ray(') == 1
    first_part = src.index('float sdf_partdef_')
    assert src.index('vec2 loft_hermite2(') < first_part
    assert src.index('float loft_ray(') < first_part
    assert 'float seed_Revolve1(' not in src
    assert 'float sdf_loft_Blade(' not in src
    assert src.count('float seed_d0_Revolve1(') == 1
    assert src.count('float seed_d1_Revolve1(') == 1
    assert src.count('float sdf_loft_d0_Blade(') == 1
    assert src.count('float sdf_loft_d1_Blade(') == 1


def test_assembly_loft_preamble_is_defined_once():
    """Two parts with the same feature names must not collide.

    ``compile()`` resets the loft-helper flags, and ``seed_`` /
    ``sdf_loft_`` used to keep the feature name. Both are duplicate
    definitions once the parts share an assembly shader.
    """
    from kenforma.gpu.glsl_eval import GlslFieldError, compile_field
    from kenforma.gpu.shape_match import REBUILD
    from kenforma.gpu.transform_texture import pack_transforms

    left = _rotor('left', 18.0, (30.0, 40.0, 50.0))
    right = _rotor('right', 26.0, (35.0, 48.0, 62.0))
    # The text key is the pre-rename body, so a second instance of
    # ``left`` shares sdf_partdef_0 instead of defining it again.
    again = _rotor('left-again', 18.0, (30.0, 40.0, 50.0))
    compiler = GlslSdfCompiler()
    src = compiler.compile_assembly(_rotors(left, right, again))
    assert compiler.last_compile_stats.distinct_shapes == 2
    _assert_defs_once(src)
    key_left, body_left, helpers = GlslSdfCompiler._namespace_partdef(
        compiler.compile(left), 0)
    key_right, _body_right, _helpers_right = GlslSdfCompiler._namespace_partdef(
        compiler.compile(right), 0)
    assert key_left != key_right
    assert 'seed_Revolve1' in key_left
    assert 'float seed_d0_Revolve1(' not in key_left
    assert 'loft_ray' in helpers
    assert 'float loft_ray(' not in body_left
    assert 'float seed_d0_Revolve1(' in body_left

    kept = compiler._last_blas_bodies[0]
    third = _rotor('third', 14.0, (28.0, 36.0, 44.0))
    insts = []
    for i, part in enumerate((left, third, again)):
        T = np.eye(4)
        T[0, 3] = 0.25 * i
        insts.append(types.SimpleNamespace(part=part, transform=T))
    spliced = compiler.update_assembly(
        types.SimpleNamespace(instances=insts, name='spliced'))
    stats = compiler.last_compile_stats
    assert stats.update == REBUILD
    assert stats.rebuilt_shapes == 1
    assert compiler._last_blas_bodies[0] == kept
    assert kept in spliced
    _assert_defs_once(spliced)

    rows = pack_transforms(compiler.last_instance_transforms)
    try:
        field = compile_field(spliced, samplers={'uInstanceXf': rows})
    except GlslFieldError as exc:
        pytest.fail(f'glsl_eval could not run the spliced assembly: {exc}')
    sample = field(np.array([[0.05, 0.0, 0.0]], dtype=np.float64))
    assert np.isfinite(sample).all()


def test_omit_literals_stay_on_the_safe_side_of_six_digits():
    from kenforma.ui.gl.loft_sdf import _g_omit

    for value in (
        0.0, 1e-9, 5e-7, 1e-6, 1.0000004, 1.0000006,
        0.012345678, 1.41421356237, 2.5, 10.00000049,
    ):
        low = float(_g_omit(value, high=False))
        high = float(_g_omit(value, high=True))
        assert low <= value + 1e-12, (value, low)
        assert high + 1e-12 >= value, (value, high)
