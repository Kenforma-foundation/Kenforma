"""
tests/test_gl_compiler_pattern_circular.py
=========================================
``GlslSdfCompiler.pattern_circular`` must unroll every seed the
extrude / cut path already draws, not only XY circles and ellipses.

#1490: a polyline slot, a point-rectangle, or a circle sketched on
XZ/YZ drew the seed alone. Copies are the same primitive evaluated
at an inverse-rotated query, so a Y-axis hole stays a Y-axis hole
after a Z turn and a rectangle rotates instead of translating its
AABB.

XY circle / ellipse unrolls keep the historical centre-rotate
``sdf_cylinder_z`` / ``sdf_ellipse_z`` form so gearbox / turbine
GLSL does not move.

This is a compiler unit test, not a 1M pad.
1M laptop fps: UNCHANGED vs Lead MEASURED **64.242 ms / 15.6 fps**
(2026-09-17). DualBrep / CADFS parked.
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.glsl_eval import compile_field
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, degree, mm


def _part():
    return Part(name='pat_circ_probe',
                units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())


def _compile(part):
    return GlslSdfCompiler().compile(part)


def _field(part):
    return compile_field(_compile(part))


class TestXyCircleUnrollIsUnchanged:
    """The historical bolt-circle path still emits one Z-cylinder
    per instance, so existing count assertions keep their meaning."""

    def test_four_holes_are_four_cylinders(self):
        part = _part()

        @part.sketch(part.XY_plane)
        def plate(sk):
            sk.polyline([(0 * mm, 0 * mm), (80 * mm, 0 * mm),
                         (80 * mm, 80 * mm), (0 * mm, 80 * mm)])
            return sk

        part.extrude(plate, depth=6 * mm, name='Plate')

        @part.sketch(part.offset_plane(part.XY_plane, offset=6 * mm))
        def hole(sk):
            c = sk.point(30 * mm, 40 * mm, name='c')
            sk.circle(c, 4 * mm, name='h')
            return sk

        cut = part.cut_extrude(hole, depth=7 * mm, name='Cut1')
        part.pattern_circular(cut, axis=part.axis.Z, count=4,
                              angle=360 * degree, name='Ring')

        glsl = _compile(part)
        # seed + 3 copies
        assert glsl.count('sdf_cylinder_z(') == 4
        assert '_q' not in glsl, (
            'an XY circle must keep the centre-rotate unroll, not '
            'the query-rotate path the other seeds take')

        field = compile_field(glsl)
        z = 0.003
        seed = (0.030, 0.040, z)
        # 90° around Z: (x, y) → (-y, x) relative to origin
        copy = (-0.040, 0.030, z)
        pts = np.array([seed, copy, (0.040, 0.040, z)])
        d = field(pts)
        assert d[0] > 0.0 and d[1] > 0.0, (
            'seed and first copy must be holes (outside the solid)')
        assert d[2] < 0.0, 'plate material between holes must remain'


class TestPolylineVaneCopiesAppear:
    """transparency_inner's seed: an XY polyline rectangle, 4× around Z."""

    def _vaned(self):
        part = _part()

        @part.sketch(part.XY_plane)
        def hub(sk):
            o = sk.point(0 * mm, 0 * mm, name='o')
            sk.circle(o, 12 * mm, name='hub')
            return sk

        part.extrude(hub, depth=15 * mm, name='Hub')

        @part.sketch(part.XY_plane)
        def vane(sk):
            sk.polyline([
                (15 * mm, -2 * mm),
                (35 * mm, -2 * mm),
                (35 * mm,  2 * mm),
                (15 * mm,  2 * mm),
            ])
            return sk

        seed = part.extrude(vane, depth=15 * mm, name='Vane0')
        part.pattern_circular(seed, axis=part.axis.Z, count=4,
                              angle=360 * degree, name='Vanes')
        return part

    def test_copies_are_solid_at_the_rotated_centres(self):
        part = self._vaned()
        glsl = _compile(part)
        assert glsl.count('_sdPolygonEdge') >= 4, (
            'the vane profile must be emitted so copies can reuse it')
        assert 'sdf_union' in glsl

        field = compile_field(glsl)
        z = 0.0075
        # Mid-span of the seed vane, then 90° / 180° / 270° around Z.
        pts = np.array([
            (0.025,  0.000, z),
            (0.000,  0.025, z),
            (-0.025, 0.000, z),
            (0.000, -0.025, z),
        ])
        d = field(pts)
        assert np.all(d < 0.0), (
            f'all four vane midpoints must be inside the solid, got {d}')

    def test_without_the_pattern_only_the_seed_vane_is_solid(self):
        """The forcing function: the defect was 'seed alone'."""
        part = _part()

        @part.sketch(part.XY_plane)
        def hub(sk):
            o = sk.point(0 * mm, 0 * mm, name='o')
            sk.circle(o, 12 * mm, name='hub')
            return sk

        part.extrude(hub, depth=15 * mm, name='Hub')

        @part.sketch(part.XY_plane)
        def vane(sk):
            sk.polyline([
                (15 * mm, -2 * mm),
                (35 * mm, -2 * mm),
                (35 * mm,  2 * mm),
                (15 * mm,  2 * mm),
            ])
            return sk

        part.extrude(vane, depth=15 * mm, name='Vane0')
        field = _field(part)
        z = 0.0075
        assert field(np.array([[0.025, 0.0, z]]))[0] < 0.0
        assert field(np.array([[0.0, 0.025, z]]))[0] > 0.0


class TestRectangleSlotCutCopiesAppear:
    """A named-point rectangle cut, the gearbox key-slot spelling."""

    def test_four_slots_around_z(self):
        part = _part()

        @part.sketch(part.XY_plane)
        def plate(sk):
            sk.polyline([(-40 * mm, -40 * mm), (40 * mm, -40 * mm),
                         (40 * mm, 40 * mm), (-40 * mm, 40 * mm)])
            return sk

        part.extrude(plate, depth=6 * mm, name='Plate')
        top = part.offset_plane(part.XY_plane, offset=6 * mm)

        @part.sketch(top)
        def slot(sk):
            a = sk.point(18 * mm, -3 * mm, name='A')
            b = sk.point(30 * mm, -3 * mm, name='B')
            c = sk.point(30 * mm,  3 * mm, name='C')
            d = sk.point(18 * mm,  3 * mm, name='D')
            sk.line(a, b)
            sk.line(b, c)
            sk.line(c, d)
            sk.line(d, a)
            return sk

        cut = part.cut_extrude(slot, depth=7 * mm, name='Slot')
        part.pattern_circular(cut, axis=part.axis.Z, count=4,
                              angle=360 * degree, name='Slots')

        glsl = _compile(part)
        assert glsl.count('sdf_box(') >= 2, (
            'seed box plus at least one rotated copy')
        assert 'vec3 _q' in glsl

        field = compile_field(glsl)
        z = 0.003
        # Slot centre (24, 0); 90° copy at (0, 24).
        pts = np.array([
            (0.024, 0.000, z),
            (0.000, 0.024, z),
            (-0.024, 0.000, z),
            (0.000, -0.024, z),
            (0.000, 0.000, z),
        ])
        d = field(pts)
        assert np.all(d[:4] > 0.0), f'slots must be holes, got {d[:4]}'
        assert d[4] < 0.0, 'plate centre must remain solid'


class TestPolylineSlotCutCopiesAppear:
    """The same slot, spelled as one ``sk.polyline``."""

    def test_seed_and_copies_cut(self):
        part = _part()

        @part.sketch(part.XY_plane)
        def plate(sk):
            sk.polyline([(-40 * mm, -40 * mm), (40 * mm, -40 * mm),
                         (40 * mm, 40 * mm), (-40 * mm, 40 * mm)])
            return sk

        part.extrude(plate, depth=6 * mm, name='Plate')
        top = part.offset_plane(part.XY_plane, offset=6 * mm)

        @part.sketch(top)
        def slot(sk):
            sk.polyline([
                (18 * mm, -3 * mm),
                (30 * mm, -3 * mm),
                (30 * mm,  3 * mm),
                (18 * mm,  3 * mm),
            ])
            return sk

        cut = part.cut_extrude(slot, depth=7 * mm, name='Slot')
        part.pattern_circular(cut, axis=part.axis.Z, count=4,
                              angle=360 * degree, name='Slots')

        field = compile_field(_compile(part))
        z = 0.003
        pts = np.array([
            (0.024, 0.000, z),
            (0.000, 0.024, z),
            (0.000, 0.000, z),
        ])
        d = field(pts)
        assert d[0] > 0.0 and d[1] > 0.0
        assert d[2] < 0.0


class TestXzCircleCopiesArePlaneAware:
    """A Y-axis hole on XZ, patterned around Z, must stay a through-hole
    of the same axis family — not a Z-cylinder parked on the XY plane."""

    def test_rotated_copy_is_a_hole_on_the_plus_y_face(self):
        part = _part()

        @part.sketch(part.XY_plane)
        def block(sk):
            sk.polyline([(-25 * mm, -25 * mm), (25 * mm, -25 * mm),
                         (25 * mm, 25 * mm), (-25 * mm, 25 * mm)])
            return sk

        part.extrude(block, depth=50 * mm, name='Block')

        @part.sketch(part.XZ_plane)
        def hole(sk):
            c = sk.point(20 * mm, 25 * mm, name='c')
            sk.circle(c, 4 * mm, name='h')
            return sk

        cut = part.cut_extrude(hole, depth=20 * mm, symmetric=True,
                               name='SideHole')
        part.pattern_circular(cut, axis=part.axis.Z, count=4,
                              angle=360 * degree, name='Ring')

        glsl = _compile(part)
        assert 'sdf_cylinder(' in glsl, (
            'XZ copies must use the Y-axis cylinder, not only sdf_cylinder_z')
        # Query rotation is how an XZ seed turns around Z.
        assert 'vec3 _q' in glsl

        field = compile_field(glsl)
        # Seed centre (0.020, 0, 0.025); 90° around Z → (0, 0.020, 0.025).
        pts = np.array([
            (0.020, 0.000, 0.025),
            (0.000, 0.020, 0.025),
            (0.000, 0.000, 0.025),
        ])
        d = field(pts)
        assert d[0] > 0.0, f'seed hole missing, d={d[0]}'
        assert d[1] > 0.0, f'90° copy missing, d={d[1]}'
        assert d[2] < 0.0, f'block core must remain, d={d[2]}'


class TestYzCircleCopiesArePlaneAware:
    def test_rotated_copy_is_a_hole(self):
        part = _part()

        @part.sketch(part.XY_plane)
        def block(sk):
            sk.polyline([(-25 * mm, -25 * mm), (25 * mm, -25 * mm),
                         (25 * mm, 25 * mm), (-25 * mm, 25 * mm)])
            return sk

        part.extrude(block, depth=50 * mm, name='Block')

        @part.sketch(part.YZ_plane)
        def hole(sk):
            c = sk.point(20 * mm, 25 * mm, name='c')
            sk.circle(c, 4 * mm, name='h')
            return sk

        cut = part.cut_extrude(hole, depth=20 * mm, symmetric=True,
                               name='SideHole')
        part.pattern_circular(cut, axis=part.axis.Z, count=4,
                              angle=360 * degree, name='Ring')

        field = compile_field(_compile(part))
        # Seed: X-axis cylinder at (0, 0.020, 0.025).
        # 90° around Z: (x, y) → (-y, x) so (0, 0.020, 0.025) → (-0.020, 0, 0.025).
        pts = np.array([
            (0.000,  0.020, 0.025),
            (-0.020, 0.000, 0.025),
            (0.000,  0.000, 0.025),
        ])
        d = field(pts)
        assert d[0] > 0.0, f'seed hole missing, d={d[0]}'
        assert d[1] > 0.0, f'90° copy missing, d={d[1]}'
        assert d[2] < 0.0


class TestXzPolylinePadCopiesAppear:
    """starfighter RootPad: XZ rectangle extruded along Y, 4× around Z."""

    def test_four_pads_around_the_axis(self):
        part = _part()

        @part.sketch(part.XY_plane)
        def body(sk):
            o = sk.point(0 * mm, 0 * mm, name='o')
            sk.circle(o, 20 * mm, name='body')
            return sk

        part.extrude(body, depth=40 * mm, name='Body')

        # Pad sits on +Y, profile in XZ, extrude along +Y.
        pad_base = part.offset_plane(part.XZ_plane, offset=18 * mm)

        @part.sketch(pad_base)
        def pad(sk):
            sk.polyline([
                (-8 * mm, 10 * mm),
                ( 8 * mm, 10 * mm),
                ( 8 * mm, 30 * mm),
                (-8 * mm, 30 * mm),
            ])
            return sk

        seed = part.extrude(pad, depth=8 * mm, name='RootPad')
        part.pattern_circular(seed, axis=part.axis.Z, count=4,
                              angle=360 * degree, name='WingPads')

        field = compile_field(_compile(part))
        # Seed pad centre ≈ (0, 22 mm, 20 mm); 90° copy ≈ (-22, 0, 20).
        pts = np.array([
            ( 0.000,  0.022, 0.020),
            (-0.022,  0.000, 0.020),
            ( 0.000, -0.022, 0.020),
            ( 0.022,  0.000, 0.020),
        ])
        d = field(pts)
        assert np.all(d < 0.0), f'all four pads must be solid, got {d}'


class TestSkipIsHonoured:
    def test_skipped_index_is_not_emitted(self):
        part = _part()

        @part.sketch(part.XY_plane)
        def plate(sk):
            sk.polyline([(0 * mm, 0 * mm), (80 * mm, 0 * mm),
                         (80 * mm, 80 * mm), (0 * mm, 80 * mm)])
            return sk

        part.extrude(plate, depth=6 * mm, name='Plate')

        @part.sketch(part.offset_plane(part.XY_plane, offset=6 * mm))
        def hole(sk):
            c = sk.point(30 * mm, 40 * mm, name='c')
            sk.circle(c, 4 * mm, name='h')
            return sk

        cut = part.cut_extrude(hole, depth=7 * mm, name='Cut1')
        part.pattern_circular(cut, axis=part.axis.Z, count=4,
                              angle=360 * degree, skip=[1], name='Ring')

        glsl = _compile(part)
        # seed + copies at i=2,3  (i=1 skipped)
        assert glsl.count('sdf_cylinder_z(') == 3


class TestShippedCirclePatternsStillCompile:
    @pytest.mark.parametrize('name', [
        'gearbox_flange',
        'turbine_vane',
        'transparency_inner',
    ])
    def test_example_compiles(self, name):
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(f'examples/{name}.kenforma')
        assert r.success, r.error
        glsl = _compile(r.part)
        assert 'float sdf_scene(vec3 p)' in glsl
        if name == 'transparency_inner':
            field = compile_field(glsl)
            z = 0.0075
            d = field(np.array([
                [0.025, 0.000, z],
                [0.000, 0.025, z],
                [-0.025, 0.000, z],
                [0.000, -0.025, z],
            ]))
            assert np.all(d < 0.0), (
                f'transparency_inner vanes must all appear, got {d}')
        if name == 'gearbox_flange':
            # Annular body is the 2-D annulus slab (#3272), not two
            # cylinders. Seed bolt + 9 copies stay sdf_cylinder_z.
            assert 'abs(length(p.xy' in glsl
            assert glsl.count('sdf_cylinder_z(') == 10
