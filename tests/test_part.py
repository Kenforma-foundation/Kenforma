"""
tests/test_part.py
==================
Tests for the Kenforma Part class and feature tree.

Run with:
    pytest tests/test_part.py -v
"""

import math
import pytest

from kenforma.part import (
    Part, Material, ReferencePlane, ReferenceAxis, FeatureNode, FeatureStatus,
)
from kenforma.sketch import Sketch, SketchPlane
from kenforma.units import UnitSystem, inch, mm, meter, degree, radian, Q_
from kenforma.color import ColorRegistry


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def units():
    return UnitSystem(length=inch, angle=degree)

@pytest.fixture
def part(units):
    return Part(units=units, name='test_part')

@pytest.fixture
def part_mm():
    return Part(units=UnitSystem(length=mm, angle=degree), name='test_mm')

@pytest.fixture
def examples_dir():
    from pathlib import Path
    return Path(__file__).parent.parent / 'examples'

import pytest   # noqa: F811 (already imported above, just ensuring availability)


#: A minimal real profile for tests that need a feature but do not care
#: what shape it is. These stubs used to be `def profile(sk): return sk`,
#: which is an empty sketch — legal until Part._require_profile started
#: refusing features with nothing to sweep, and never what these tests
#: meant. A unit square keeps them about the feature tree.
_SQUARE = [
    (0.0 * inch, 0.0 * inch),
    (1.0 * inch, 0.0 * inch),
    (1.0 * inch, 1.0 * inch),
    (0.0 * inch, 1.0 * inch),
]


# ── Material ──────────────────────────────────────────────────────────────────

class TestMaterial:

    def test_default_is_aluminum(self):
        m = Material.default()
        assert 'Aluminum' in m.name

    def test_aluminum(self):
        m = Material.aluminum()
        assert m.metallic > 0.9
        assert m.density == pytest.approx(2700.0)

    def test_steel(self):
        m = Material.steel()
        assert 'Steel' in m.name
        assert m.density == pytest.approx(7850.0)

    def test_titanium(self):
        m = Material.titanium()
        assert 'Ti' in m.name
        assert m.density == pytest.approx(4430.0)

    def test_inconel(self):
        m = Material.inconel()
        assert 'Inconel' in m.name

    def test_carbon_fiber(self):
        m = Material.carbon_fiber()
        assert m.metallic == pytest.approx(0.0)
        assert m.clearcoat > 0.0

    def test_anodized_aluminum(self):
        m = Material.aluminum(anodize=True, anodize_color=(0.0, 0.0, 1.0))
        assert m.albedo == (0.0, 0.0, 1.0)
        assert m.clearcoat > 0.0

    def test_albedo_tuple(self):
        m = Material.aluminum()
        assert len(m.albedo) == 3
        assert all(0.0 <= v <= 1.0 for v in m.albedo)

    def test_repr(self):
        m = Material.aluminum()
        assert 'Material' in repr(m)
        assert 'Aluminum' in repr(m)


# ── Reference geometry ────────────────────────────────────────────────────────

class TestReferenceGeometry:

    def test_standard_planes_exist(self, part):
        assert part.XY_plane is not None
        assert part.XZ_plane is not None
        assert part.YZ_plane is not None

    def test_planes_have_correct_sketch_plane(self, part):
        assert part.XY_plane.plane == SketchPlane.XY
        assert part.XZ_plane.plane == SketchPlane.XZ
        assert part.YZ_plane.plane == SketchPlane.YZ

    def test_standard_axes_exist(self, part):
        assert part.axis.X is not None
        assert part.axis.Y is not None
        assert part.axis.Z is not None

    def test_axis_directions(self, part):
        assert part.axis.X.direction == (1.0, 0.0, 0.0)
        assert part.axis.Y.direction == (0.0, 1.0, 0.0)
        assert part.axis.Z.direction == (0.0, 0.0, 1.0)

    def test_origin_at_zero(self, part):
        assert part.origin == (0.0, 0.0, 0.0)

    def test_offset_plane(self, part):
        p = part.offset_plane(part.XY_plane, offset=2.0*inch)
        assert p.plane == SketchPlane.XY
        assert p.offset == pytest.approx(2.0 * 0.0254, rel=1e-6)
        assert p.flipped is False

    def test_offset_plane_flip(self, part):
        flipped = part.offset_plane(part.XY_plane, offset=0.0 * inch, flip=True)
        assert flipped.flipped is True
        inherited = part.offset_plane(flipped, offset=0.0 * inch)
        assert inherited.flipped is True
        unflipped = part.offset_plane(flipped, offset=0.0 * inch, flip=True)
        assert unflipped.flipped is False

    def test_reference_plane_repr(self, part):
        assert 'ReferencePlane' in repr(part.XY_plane)

    def test_reference_axis_repr(self, part):
        assert 'ReferenceAxis' in repr(part.axis.X)


# ── Part initialization ───────────────────────────────────────────────────────

class TestPartInit:

    def test_default_material_is_aluminum(self, part):
        assert 'Aluminum' in part.material.name

    def test_name(self, part):
        assert part.name == 'test_part'

    def test_default_name(self):
        p = Part()
        assert p.name == 'untitled'

    def test_units_stored(self, part, units):
        assert part.units is units

    def test_empty_feature_tree(self, part):
        assert part.n_features == 0
        assert part.features == []

    def test_material_setter(self, part):
        part.material = Material.steel()
        assert 'Steel' in part.material.name

    def test_repr(self, part):
        r = repr(part)
        assert 'Part' in r
        assert 'test_part' in r

    def test_registry_created(self, part):
        assert part.registry is not None

    def test_shared_registry(self, units):
        reg = ColorRegistry()
        p   = Part(units=units, registry=reg)
        assert p.registry is reg


# ── Sketch decorator ──────────────────────────────────────────────────────────

class TestSketchDecorator:

    def test_basic_sketch_decorator(self, part):
        """@part.sketch creates a callable that returns a Sketch."""
        @part.sketch(part.XY_plane)
        def my_profile(sk):
            sk.point(0.0*inch, 0.0*inch, name='A')
            return sk

        result = my_profile()
        assert isinstance(result, Sketch)

    def test_sketch_registered_in_feature_tree(self, part):
        """Sketch call adds a node to the feature tree."""
        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.polyline(_SQUARE, name='profile_outline')
            return sk

        profile()
        assert part.n_features == 1
        assert part.features[0].kind == 'sketch'

    def test_sketch_name_from_function(self, part):
        """Sketch node name matches function name."""
        @part.sketch(part.XY_plane)
        def my_bracket(sk):
            sk.polyline(_SQUARE, name='my_bracket_outline')
            return sk

        my_bracket()
        assert part.features[0].name == 'my_bracket'

    def test_sketch_explicit_name(self, part):
        """Explicit name overrides function name."""
        @part.sketch(part.XY_plane, name='custom_name')
        def profile(sk):
            sk.polyline(_SQUARE, name='profile_outline')
            return sk

        profile()
        assert part.features[0].name == 'custom_name'

    def test_sketch_plane_stored(self, part):
        """Sketch plane is stored in feature params."""
        @part.sketch(part.XZ_plane)
        def nozzle(sk):
            sk.polyline(_SQUARE, name='nozzle_outline')
            return sk

        nozzle()
        assert part.features[0].params['plane'] == 'XZ_plane'

    def test_parametric_sketch_now_raises(self, part):
        """The 'parametric variant' pattern (calling the same sketch wrapper
        twice with different kwargs) is no longer supported.

        It used to be documented but was never used in practice — instead,
        users hit it by accident in loops, which produced silent
        wrong-geometry. The duplicate-name guard now rejects it loudly.
        Users wanting parametric features should give each variant its
        own unique sketch name.
        """
        @part.sketch(part.XY_plane)
        def bolt_hole(sk, diameter=0.25*inch):
            sk.circle(sk.origin, radius=diameter / 2, name='C')
            return sk

        small = bolt_hole(diameter=0.25*inch)
        assert isinstance(small, Sketch)
        # Second call now raises
        with pytest.raises(ValueError, match='Duplicate sketch name'):
            bolt_hole(diameter=0.5*inch)

    def test_sketch_uses_part_units(self, part):
        """Sketch created with part's unit system."""
        @part.sketch(part.XY_plane)
        def profile(sk):
            assert sk._units is part.units
            return sk

        profile()

    def test_multiple_calls_raise_on_duplicate(self, part):
        """Calling the same sketch wrapper twice raises ValueError.

        This was the silent-wrong-geometry bug: a @part.sketch decorator
        inside a loop or helper would register many sketches with the
        same name, each silently overwriting the previous. Downstream
        cut/extrude operations would all resolve to the LAST sketch.
        Now the second registration raises with a message pointing at
        pattern_circular and unique-naming as the valid alternatives.
        """
        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.polyline(_SQUARE, name='profile_outline')
            return sk

        profile()
        with pytest.raises(ValueError, match='Duplicate sketch name'):
            profile()

    def test_sketch_on_xz_plane(self, part):
        """Sketch on XZ plane for revolve profiles."""
        @part.sketch(part.XZ_plane)
        def nozzle(sk):
            sk.polyline(_SQUARE, name='nozzle_outline')
            return sk

        sk = nozzle()
        assert sk.plane == SketchPlane.XZ

    def test_wrapper_preserves_function_name(self, part):
        """Decorated function preserves __name__."""
        @part.sketch(part.XY_plane)
        def my_profile(sk):
            sk.polyline(_SQUARE, name='my_profile_outline')
            return sk

        assert my_profile.__name__ == 'my_profile'


# ── Feature commands ──────────────────────────────────────────────────────────

class TestExtrude:

    def _make_sketch(self, part):
        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.polyline(_SQUARE, name='profile_outline')
            return sk
        return profile()

    def test_basic_extrude(self, part):
        sk = self._make_sketch(part)
        boss = part.extrude(sk, depth=2.0*inch)
        assert boss.kind == 'extrude'

    def test_extrude_name_auto(self, part):
        sk = self._make_sketch(part)
        boss = part.extrude(sk, depth=2.0*inch)
        assert 'Boss' in boss.name

    def test_extrude_explicit_name(self, part):
        sk = self._make_sketch(part)
        boss = part.extrude(sk, depth=2.0*inch, name='MyBoss')
        assert boss.name == 'MyBoss'

    def test_extrude_depth_si_conversion(self, part):
        """Depth is converted to SI meters."""
        sk = self._make_sketch(part)
        boss = part.extrude(sk, depth=1.0*inch)  # 1 inch
        depth_si = boss.params['depth_si']
        assert depth_si == pytest.approx(0.0254, rel=1e-6)

    def test_extrude_depth_explicit_mm(self, part):
        """Explicit mm depth overrides ambient inches."""
        sk = self._make_sketch(part)
        boss = part.extrude(sk, depth=Q_(25.4, mm))
        depth_si = boss.params['depth_si']
        assert depth_si == pytest.approx(0.0254, rel=1e-6)

    def test_extrude_registered_in_tree(self, part):
        sk = self._make_sketch(part)
        part.extrude(sk, depth=2.0*inch)
        # profile + extrude
        assert any(f.kind == 'extrude' for f in part.features)

    def test_extrude_direction(self, part):
        sk = self._make_sketch(part)
        boss = part.extrude(sk, depth=1.0*inch, direction='-Z')
        assert boss.params['direction'] == '-Z'

    def test_extrude_symmetric(self, part):
        sk = self._make_sketch(part)
        boss = part.extrude(sk, depth=2.0*inch, symmetric=True)
        assert boss.params['symmetric'] is True

    def test_extrude_with_draft(self, part):
        sk = self._make_sketch(part)
        boss = part.extrude(sk, depth=2.0*inch, draft=2.0*degree)
        draft_rad = boss.params['draft_si']
        assert draft_rad == pytest.approx(2.0 * math.pi / 180, rel=1e-5)

    def test_cut_extrude(self, part):
        sk = self._make_sketch(part)
        cut = part.cut_extrude(sk, depth=1.0*inch)
        assert cut.kind == 'cut_extrude'
        assert 'Cut' in cut.name

    def test_extrude_callable_sketch(self, part):
        """Extrude accepts a sketch function directly."""
        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.polyline(_SQUARE, name='profile_outline')
            return sk

        boss = part.extrude(profile, depth=2.0*inch)
        assert boss.kind == 'extrude'

    def test_extrude_foreign_wrapper_does_not_reuse_local_name(self):
        """a.extrude(B's profile) must not take A's same-named sketch (#3235)."""
        units = UnitSystem(length=inch, angle=degree)
        a = Part(units=units, name='a')
        b = Part(units=units, name='b')

        @a.sketch(a.XY_plane)
        def profile(sk):
            sk.polyline(_SQUARE, name='a_outline')
            return sk

        a_profile = profile
        a_profile()
        a_xy = a_profile._last_sketch

        @b.sketch(b.XZ_plane)
        def profile(sk):
            sk.polyline(_SQUARE, name='b_outline')
            return sk

        b_profile = profile
        b_profile()
        assert a._existing_sketch_for_wrapper(b_profile) is None
        with pytest.raises(ValueError, match='Duplicate sketch name'):
            a.extrude(b_profile, depth=2.0 * inch)
        sketches = [f for f in a.features if f.kind == 'sketch']
        assert len(sketches) == 1
        assert sketches[0].params['sketch'] is a_xy
        assert sketches[0].params['plane'] == 'XY_plane'

    def test_extrude_redefined_wrapper_does_not_reuse_old_sketch(self, part):
        """A later ``def profile`` is not the XY sketch already on the tree."""
        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.polyline(_SQUARE, name='xy_outline')
            return sk

        profile()
        old = profile._last_sketch

        @part.sketch(part.YZ_plane)
        def profile(sk):
            sk.polyline(_SQUARE, name='yz_outline')
            return sk

        assert part._existing_sketch_for_wrapper(profile) is None
        with pytest.raises(ValueError, match='Duplicate sketch name'):
            part.extrude(profile, depth=2.0 * inch)
        sketches = [f for f in part.features if f.kind == 'sketch']
        assert len(sketches) == 1
        assert sketches[0].params['sketch'] is old
        assert sketches[0].params['plane'] == 'XY_plane'

    def test_existing_sketch_two_matches_returns_none(self, part):
        """Two live nodes holding the same Sketch object refuse to guess."""
        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.polyline(_SQUARE, name='profile_outline')
            return sk

        profile()
        last = profile._last_sketch
        part._features.append(FeatureNode(
            name='profile_dup',
            kind='sketch',
            params={'function': 'profile', 'sketch': last},
        ))
        assert part._existing_sketch_for_wrapper(profile) is None


class TestRevolve:

    def _make_sketch(self, part):
        @part.sketch(part.XZ_plane)
        def profile(sk):
            # Include a polyline so revolve GLSL compiler emits code
            sk.polyline([(0.01*inch, 0.0*inch), (0.02*inch, 0.0*inch),
                         (0.02*inch, 0.01*inch), (0.01*inch, 0.01*inch)],
                        name='rect')
            return sk
        return profile()

    def test_basic_revolve(self, part):
        sk = self._make_sketch(part)
        rev = part.revolve(sk, angle=360.0*degree)
        assert rev.kind == 'revolve'

    def test_revolve_default_angle_is_full_turn(self, part):
        """revolve() with no angle kwarg should default to a full 360°
        revolution and accept it under strict-units mode without
        requiring the caller to spell ``angle=360*degree`` themselves."""
        sk = self._make_sketch(part)
        rev = part.revolve(sk)
        assert rev.params['angle_rad'] == pytest.approx(2 * math.pi, rel=1e-6)

    def test_cut_revolve_default_angle_is_full_turn(self, part):
        sk = self._make_sketch(part)
        cut = part.cut_revolve(sk)
        assert cut.params['angle_rad'] == pytest.approx(2 * math.pi, rel=1e-6)
        assert cut.params.get('hollow') is True

    def test_revolve_name_auto(self, part):
        sk = self._make_sketch(part)
        rev = part.revolve(sk, angle=360*degree)
        assert 'Rev' in rev.name

    def test_revolve_angle_si(self, part):
        """360 degrees → 2π radians."""
        sk = self._make_sketch(part)
        rev = part.revolve(sk, angle=360.0*degree)
        assert rev.params['angle_rad'] == pytest.approx(2 * math.pi, rel=1e-6)

    def test_revolve_partial_angle(self, part):
        sk = self._make_sketch(part)
        rev = part.revolve(sk, angle=270.0*degree)
        assert rev.params['angle_rad'] == pytest.approx(1.5 * math.pi, rel=1e-6)

    def test_revolve_explicit_radian(self, part):
        sk = self._make_sketch(part)
        rev = part.revolve(sk, angle=Q_(math.pi, radian))
        assert rev.params['angle_rad'] == pytest.approx(math.pi, rel=1e-6)

    def test_revolve_default_axis_Z(self, part):
        sk = self._make_sketch(part)
        rev = part.revolve(sk, angle=360*degree)
        assert 'Z' in rev.params['axis']

    def test_revolve_custom_axis(self, part):
        sk = self._make_sketch(part)
        rev = part.revolve(sk, axis=part.axis.X, angle=360*degree)
        assert 'X' in rev.params['axis']

    def test_cut_revolve(self, part):
        sk = self._make_sketch(part)
        rev  = part.revolve(sk, name='Outer', angle=360*degree)
        cut  = part.cut_revolve(sk, name='Inner', angle=360*degree)
        assert cut.params['hollow'] is True
        assert cut.params['axis'] == rev.params['axis']

    def test_revolve_x_axis(self, part):
        sk = self._make_sketch(part)
        rev = part.revolve(sk, axis='X', angle=360*degree)
        assert 'X' in rev.params['axis']
        assert rev.params['axis_dir'] == [1.0, 0.0, 0.0]

    def test_revolve_y_axis(self, part):
        sk = self._make_sketch(part)
        rev = part.revolve(sk, axis='Y', angle=360*degree)
        assert 'Y' in rev.params['axis']
        assert rev.params['axis_dir'] == [0.0, 1.0, 0.0]

    def test_revolve_arbitrary_axis_direction(self, part):
        """Arbitrary axis as [dx,dy,dz] direction through origin."""
        import math
        sk  = self._make_sketch(part)
        rev = part.revolve(sk, axis=[0, 1, 1], angle=360*degree)
        assert rev.params['axis'] == 'CUSTOM'
        d   = rev.params['axis_dir']
        # Should be normalized: [0, 1/sqrt(2), 1/sqrt(2)]
        assert abs(d[0]) < 1e-9
        assert abs(d[1] - 1/math.sqrt(2)) < 1e-9
        assert abs(d[2] - 1/math.sqrt(2)) < 1e-9

    def test_revolve_arbitrary_axis_point_and_dir(self, part):
        """Arbitrary axis as (point, direction) tuple."""
        sk  = self._make_sketch(part)
        rev = part.revolve(sk, axis=([1, 2, 3], [0, 0, 1]), angle=360*degree)
        assert rev.params['axis'] == 'CUSTOM'
        assert rev.params['axis_point'] == [1.0, 2.0, 3.0]
        assert rev.params['axis_dir']   == [0.0, 0.0, 1.0]

    def test_cut_revolve_glsl_subtract(self, part):
        """cut_revolve should produce sdf_subtract in GLSL."""
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        sk  = self._make_sketch(part)
        _   = part.revolve(sk, name='Outer', angle=360*degree)
        _   = part.cut_revolve(sk, name='Inner', angle=360*degree)
        glsl = GlslSdfCompiler().compile(part)
        assert 'sdf_subtract' in glsl

    def test_revolve_x_axis_glsl(self, part):
        """X-axis revolve should use length(p.yz) in GLSL."""
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        sk  = self._make_sketch(part)
        _   = part.revolve(sk, axis='X', angle=360*degree)
        glsl = GlslSdfCompiler().compile(part)
        assert 'length(p.yz)' in glsl

    def test_revolve_y_axis_glsl(self, part):
        """Y-axis revolve should use length(p.xz) in GLSL."""
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        sk  = self._make_sketch(part)
        _   = part.revolve(sk, axis='Y', angle=360*degree)
        glsl = GlslSdfCompiler().compile(part)
        assert 'length(p.xz)' in glsl

    def test_revolve_arbitrary_axis_glsl(self, part):
        """Arbitrary axis revolve should store CUSTOM axis and emit dot() formula."""
        sk = self._make_sketch(part)
        _ = part.revolve(sk, axis=[0, 1, 1], angle=360*degree)  # 45° CUSTOM axis
        # Params check (axis stored correctly)
        assert _.params['axis'] == 'CUSTOM'
        # Direction normalized to [0, 1/sqrt(2), 1/sqrt(2)]
        import math
        d = _.params['axis_dir']
        assert abs(d[1] - 1/math.sqrt(2)) < 1e-6

        # Second sketch with a different name so it doesn't collide
        # with 'profile' from _make_sketch
        @part.sketch(part.XZ_plane, name='profile2')
        def profile2(sk):
            sk.polyline([(0.01*inch, 0.0*inch), (0.02*inch, 0.0*inch),
                         (0.02*inch, 0.01*inch), (0.01*inch, 0.01*inch)],
                        name='rect2')
            return sk
        sk2 = profile2()
        cut = part.cut_revolve(sk2, angle=360.0*degree)
        assert cut.kind == 'revolve'  # kind is 'revolve', hollow flag distinguishes


class TestBooleans:

    def _make_feature(self, part, name='F'):
        # Use a unique sketch name per call, so that calling _make_feature
        # multiple times in the same test doesn't trip the duplicate-sketch
        # guard. (The guard prevents a real-world bug where users register
        # multiple sketches with the same name in a loop, silently
        # overwriting each other — see the docstring on @part.sketch.)
        @part.sketch(part.XY_plane, name=f'profile_{name}')
        def profile(sk):
            sk.polyline(_SQUARE, name='profile_outline')
            return sk
        sk   = profile()
        return part.extrude(sk, depth=1.0*inch, name=name)

    def test_union(self, part):
        a = self._make_feature(part, 'A')
        b = self._make_feature(part, 'B')
        u = part.union(a, b)
        assert u.kind == 'union'
        assert 'Union' in u.name
        assert 'A' in u.params['bodies']
        assert 'B' in u.params['bodies']

    def test_union_merge_default_true(self, part):
        a = self._make_feature(part, 'A')
        b = self._make_feature(part, 'B')
        u = part.union(a, b)
        assert u.params['merge'] is True

    def test_union_no_merge_registers(self, part):
        a = self._make_feature(part, 'A')
        b = self._make_feature(part, 'B')
        u = part.union(a, b, merge=False)
        assert u.kind == 'union'
        assert u.params['merge'] is False
        assert set(u.params) == {'bodies', 'merge'}

    def test_difference(self, part):
        base = self._make_feature(part, 'Base')
        tool = self._make_feature(part, 'Tool')
        d    = part.difference(base, tool)
        assert d.kind == 'difference'
        assert d.params['base'] == 'Base'
        assert d.params['tool'] == 'Tool'

    def test_difference_accepts_n_tools(self, part):
        base = self._make_feature(part, 'Base')
        t1 = self._make_feature(part, 'T1')
        t2 = self._make_feature(part, 'T2')
        d = part.difference(base, t1, t2, name='Cut')
        assert d.kind == 'difference'
        assert d.params == {'base': 'Base', 'tools': ['T1', 'T2']}
        assert list(d.children) == [base, t1, t2]

    def test_intersection(self, part):
        a = self._make_feature(part, 'A')
        b = self._make_feature(part, 'B')
        i = part.intersection(a, b)
        assert i.kind == 'intersection'

    def test_smooth_union(self, part):
        a = self._make_feature(part, 'A')
        b = self._make_feature(part, 'B')
        u = part.smooth_union(a, b, blend_radius=0.5*inch)
        assert u.kind == 'smooth_union'
        r_si = u.params['blend_radius_si']
        assert r_si == pytest.approx(0.5 * 0.0254, rel=1e-6)

    def test_multi_body_union(self, part):
        bodies = [self._make_feature(part, f'B{i}') for i in range(4)]
        u = part.union(*bodies)
        assert len(u.params['bodies']) == 4


class TestPatterns:

    def _make_feature(self, part, name='F'):
        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.polyline(_SQUARE, name='profile_outline')
            return sk
        sk = profile()
        return part.extrude(sk, depth=1.0*inch, name=name)

    def test_linear_pattern(self, part):
        f   = self._make_feature(part)
        pat = part.pattern_linear(f, direction='+X', spacing=1.0*inch, count=4)
        assert pat.kind == 'pattern_linear'
        assert pat.params['count'] == 4
        assert pat.params['spacing_si'] == pytest.approx(0.0254, rel=1e-6)

    def test_circular_pattern(self, part):
        f   = self._make_feature(part)
        pat = part.pattern_circular(f, count=6, angle=360.0*degree)
        assert pat.kind == 'pattern_circular'
        assert pat.params['count'] == 6
        assert pat.params['angle_rad'] == pytest.approx(2 * math.pi, rel=1e-6)

    def test_circular_pattern_skip(self, part):
        f   = self._make_feature(part)
        pat = part.pattern_circular(f, count=6, angle=360.0*degree, skip=[2, 5])
        assert pat.params['skip'] == [2, 5]

    def test_mirror(self, part):
        f   = self._make_feature(part)
        mir = part.mirror(f, plane=part.XZ_plane)
        assert mir.kind == 'mirror'
        assert mir.params['plane_kind'] == 'XZ'
        assert mir.params['plane_offset_si'] == 0.0

    def test_loft(self, part):
        @part.sketch(part.XY_plane, name='loft_start')
        def start(sk):
            sk.polyline(_SQUARE, name='start_outline')
            return sk

        top = part.offset_plane(part.XY_plane, offset=1.0 * inch)

        @part.sketch(top, name='loft_end')
        def end(sk):
            sk.polyline(_SQUARE, name='end_outline')
            return sk

        node = part.loft(start, end, name='Duct')
        assert node.kind == 'loft'
        assert node.params['sketches'] == ['loft_start', 'loft_end']

    def test_shell(self, part):
        node = part.shell(1.0 * inch, name='Skin')
        assert node.kind == 'shell'
        assert node.params['thickness_si'] == pytest.approx(0.0254, rel=1e-9)


# ── Feature tree ──────────────────────────────────────────────────────────────

class TestFeatureTree:

    def test_features_in_order(self, part):
        """Features are stored in creation order."""
        @part.sketch(part.XY_plane)
        def p1(sk):
            sk.polyline(_SQUARE, name='p1_outline')
            return sk
        @part.sketch(part.XY_plane)
        def p2(sk):
            sk.polyline(_SQUARE, name='p2_outline')
            return sk

        sk1 = p1()
        sk2 = p2()
        part.extrude(sk1, depth=1.0*inch, name='Boss1')
        part.extrude(sk2, depth=2.0*inch, name='Boss2')

        names = [f.name for f in part.features]
        assert names.index('Boss1') < names.index('Boss2')

    def test_get_feature_by_name(self, part):
        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.polyline(_SQUARE, name='profile_outline')
            return sk
        sk   = profile()
        boss = part.extrude(sk, depth=1.0*inch, name='MyBoss')
        found = part.get_feature('MyBoss')
        assert found is boss

    def test_get_missing_feature_returns_none(self, part):
        assert part.get_feature('NotExist') is None

    def test_feature_status_starts_pending(self, part):
        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.polyline(_SQUARE, name='profile_outline')
            return sk
        sk   = profile()
        boss = part.extrude(sk, depth=1.0*inch)
        assert boss.status == FeatureStatus.PENDING

    def test_mark_dirty_propagates(self, part):
        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.polyline(_SQUARE, name='profile_outline')
            return sk
        sk   = profile()
        boss = part.extrude(sk, depth=1.0*inch)
        boss.status = FeatureStatus.COMPUTED

        # Add a child
        boss.status = FeatureStatus.COMPUTED
        child = FeatureNode('child', 'extrude', {}, parent=boss)
        child.status = FeatureStatus.COMPUTED
        boss.children.append(child)

        boss.mark_dirty()
        assert boss.status == FeatureStatus.DIRTY
        assert child.status == FeatureStatus.DIRTY

    def test_feature_tree_summary(self, part):
        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.polyline(_SQUARE, name='profile_outline')
            return sk
        sk = profile()
        part.extrude(sk, depth=1.0*inch, name='Boss1')
        s = part.feature_tree_summary()
        assert 'Part' in s
        assert 'Boss1' in s
        assert 'extrude' in s

    def test_to_dict(self, part):
        d = part.to_dict()
        assert d['name'] == 'test_part'
        assert 'material' in d
        assert 'features' in d


# ── Integration: Full bracket part ───────────────────────────────────────────

class TestBracketIntegration:

    def test_full_bracket_feature_tree(self):
        """Build a complete bracket feature tree end to end."""
        units = UnitSystem(length=inch, angle=degree)
        part  = Part(units=units, name='bracket', material=Material.aluminum())

        @part.sketch(part.XY_plane)
        def bracket_profile(sk):
            A  = sk.point(0.0*inch, 0.0*inch, name='A')
            B  = sk.point(6.0*inch, 0.0*inch, name='B')
            C  = sk.point(6.0*inch, 4.0*inch, name='C')
            D  = sk.point(0.0*inch, 4.0*inch, name='D')
            L1 = sk.line(A, B, name='L1')
            L2 = sk.line(B, C, name='L2')
            sk.line(C, D, name='L3')
            sk.line(D, A, name='L4')
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.vertical(L2),
                sk.length(L1) == 6.0,
                sk.length(L2) == 4.0,
            )
            return sk

        @part.sketch(part.XY_plane)
        def bolt_hole(sk, diameter=0.25*inch):
            O = sk.point(3.0*inch, 2.0*inch, name='O')
            sk.circle(O, radius=diameter/2, name='C')
            return sk

        # Build feature tree
        sk_bracket = bracket_profile()
        Boss1      = part.extrude(sk_bracket, depth=2.0*inch, name='Boss1')

        # Bolt holes via parametric sketch
        sk_hole    = bolt_hole(diameter=0.5*inch)
        Cut1       = part.cut_extrude(sk_hole, up_to='all', name='BoltHole1')

        # Pattern the bolt hole
        part.pattern_circular(Cut1, count=4, angle=360.0*degree,
                              name='BoltPattern')

        # Verify feature tree
        assert part.n_features >= 3  # sketch calls + extrude + cut + pattern

        feature_kinds = [f.kind for f in part.features]
        assert 'extrude' in feature_kinds
        assert 'cut_extrude' in feature_kinds
        assert 'pattern_circular' in feature_kinds

        # Verify material
        assert 'Aluminum' in part.material.name

        # Verify units
        boss_depth = Boss1.params['depth_si']
        assert boss_depth == pytest.approx(2.0 * 0.0254, rel=1e-6)

        # Summary should work
        summary = part.feature_tree_summary()
        assert 'Boss1' in summary
        assert 'BoltPattern' in summary

    def test_nozzle_part(self):
        """Revolve-based nozzle profile."""
        units = UnitSystem(length=inch, angle=degree)
        part  = Part(units=units, name='nozzle', material=Material.inconel())

        @part.sketch(part.XZ_plane)
        def nozzle_profile(sk, expansion_ratio=5.0):
            length = 8.0*inch

            CL_start = sk.point(0.0*inch, 0.0*inch, name='CL_start')
            CL_end   = sk.point(length, 0.0*inch, name='CL_end')
            CL_line  = sk.line(CL_start, CL_end, name='CL_line')
            CL       = sk.construction(CL_line, name='CL')

            sk.constrain(
                sk.coincident(CL_start, sk.origin),
                sk.horizontal(CL.underlying),
            )
            return sk

        profile = nozzle_profile(expansion_ratio=8.0)
        Rev1    = part.revolve(profile, axis=part.axis.Z, angle=360.0*degree,
                               name='NozzleBody')

        assert Rev1.kind == 'revolve'
        assert Rev1.params['angle_rad'] == pytest.approx(2 * math.pi, rel=1e-6)
        assert 'Inconel' in part.material.name


# ── Feature suppression + rollback ───────────────────────────────────────────

class TestFeatureSuppression:

    def _make_part(self):
        from kenforma.part import Part, Material
        from kenforma.units import UnitSystem, inch, degree
        from kenforma.color import ColorRegistry
        from kenforma.sketch import Sketch, SketchPlane
        units = UnitSystem(length=inch, angle=degree)
        return Part(name='test', units=units,
                    material=Material.aluminum(), registry=ColorRegistry())

    # These three suppress ``HolePattern`` rather than ``Cut1``, and the
    # reason is worth knowing: declaring PMI on a face makes the feature
    # that created it un-suppressible. ``validate_datum_table`` and
    # ``validate_tolerance_table`` run on every registry rebuild and
    # raise when a declared face is gone, and a suppressed feature's
    # faces *are* gone from the registry. That already applied to
    # ``Boss1`` (datums A, B and C); it now applies to ``Cut1`` too,
    # since bracket declares a position tolerance on ``Cut1.wall``.
    # ``HolePattern`` is the remaining feature with nothing declared on
    # it, and these tests are about suppression mechanics rather than
    # about any particular feature.

    def test_suppress_excludes_from_active(self, examples_dir):
        from kenforma.runner import KenformaRunner
        r    = KenformaRunner().run(str(examples_dir / 'bracket.kenforma'))
        part = r.part
        pattern = part.get_feature('HolePattern')
        assert pattern is not None
        assert not pattern.suppressed
        assert pattern in part.active_features

        part.suppress(pattern)
        assert pattern.suppressed
        assert pattern not in part.active_features

    def test_unsuppress_restores(self, examples_dir):
        from kenforma.runner import KenformaRunner
        r    = KenformaRunner().run(str(examples_dir / 'bracket.kenforma'))
        part = r.part
        pattern = part.get_feature('HolePattern')
        part.suppress(pattern)
        part.unsuppress(pattern)
        assert not pattern.suppressed
        assert pattern in part.active_features

    def test_active_features_default_all(self, examples_dir):
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples_dir / 'bracket.kenforma'))
        assert len(r.part.active_features) == len(r.part.features)

    def test_rollback_to_by_name(self, examples_dir):
        from kenforma.runner import KenformaRunner
        r    = KenformaRunner().run(str(examples_dir / 'bracket.kenforma'))
        part = r.part
        part.rollback_to('Boss1')
        assert part.rollback_index == 1  # index of Boss1
        assert part.rollback_feature_name == 'Boss1'
        # Only features up to and including Boss1 are active
        for f in part.active_features:
            assert part.features.index(f) <= 1

    def test_rollback_to_by_feature(self, examples_dir):
        from kenforma.runner import KenformaRunner
        r    = KenformaRunner().run(str(examples_dir / 'bracket.kenforma'))
        part = r.part
        boss1 = part.get_feature('Boss1')
        part.rollback_to(boss1)
        assert part.rollback_index is not None
        assert boss1 in part.active_features

    def test_clear_rollback(self, examples_dir):
        from kenforma.runner import KenformaRunner
        r    = KenformaRunner().run(str(examples_dir / 'bracket.kenforma'))
        part = r.part
        part.rollback_to('Boss1')
        part.clear_rollback()
        assert part.rollback_index is None
        assert len(part.active_features) == len(part.features)

    def test_rollback_to_none_clears(self, examples_dir):
        from kenforma.runner import KenformaRunner
        r    = KenformaRunner().run(str(examples_dir / 'bracket.kenforma'))
        part = r.part
        part.rollback_to('Boss1')
        part.rollback_to(None)
        assert part.rollback_index is None

    def test_rollback_invalid_name_raises(self, examples_dir):
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples_dir / 'bracket.kenforma'))
        with pytest.raises(ValueError, match="not found"):
            r.part.rollback_to('NonExistentFeature')

    def test_suppress_and_rollback_combined(self, examples_dir):
        from kenforma.runner import KenformaRunner
        r    = KenformaRunner().run(str(examples_dir / 'bracket.kenforma'))
        part = r.part
        pattern = part.get_feature('HolePattern')
        part.suppress(pattern)
        part.rollback_to('Boss1')
        # active = unsuppressed features up to Boss1
        active = part.active_features
        assert pattern not in active
        for f in active:
            assert part.features.index(f) <= part.rollback_index

    def test_visible_flag_default_false(self, examples_dir):
        """Sketches default to hidden in 3D overlay — user enables via eye button."""
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples_dir / 'bracket.kenforma'))
        for f in r.part.features:
            assert f.visible is False

    def test_visible_flag_settable(self, examples_dir):
        from kenforma.runner import KenformaRunner
        r    = KenformaRunner().run(str(examples_dir / 'bracket.kenforma'))
        part = r.part
        sk   = next(f for f in part.features if f.kind == 'sketch')
        sk.visible = False
        assert not sk.visible
        sk.visible = True
        assert sk.visible

    def test_glsl_compiler_uses_active_features(self, examples_dir):
        """Suppressing Cut1 removes the cylinder subtraction from GLSL."""
        from kenforma.runner import KenformaRunner
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        r    = KenformaRunner().run(str(examples_dir / 'bracket.kenforma'))
        part = r.part

        # Baseline: 4 holes
        glsl_full = GlslSdfCompiler().compile(part)
        assert glsl_full.count('sdf_cylinder_z(') == 4

        # Suppress the cut — holes should disappear from GLSL.
        #
        # This one really does need ``Cut1``: suppressing ``HolePattern``
        # would leave the seed hole and take the count to 1, not 0. So
        # it drops the position tolerance bracket declares on
        # ``Cut1.wall`` first, using the escape hatch
        # ``kenforma.geometry.tolerance`` documents for exactly this —
        # otherwise the registry rebuild raises
        # ``ToleranceFaceConsumedError`` because the declared face has
        # gone. Dropping the declaration is the honest move rather than
        # a workaround: a part that no longer has the hole should not
        # still be carrying a requirement about where the hole is.
        from kenforma.drawing.annotation import Characteristic
        part.clear_tolerance('Cut1.wall', Characteristic.POSITION)

        cut1 = part.get_feature('Cut1')
        part.suppress(cut1)
        glsl_supp = GlslSdfCompiler().compile(part)
        assert glsl_supp.count('sdf_cylinder_z(') == 0

        # Also rollback before Cut1 — same result
        part.unsuppress(cut1)
        part.rollback_to('Boss1')
        glsl_rb = GlslSdfCompiler().compile(part)
        assert glsl_rb.count('sdf_cylinder_z(') == 0


# ── Undo / redo ──────────────────────────────────────────────────────────────

class TestUndoRedo:
    """Tier 5 (3): snapshot-based undo / redo on Part.

    Every mutator (sketch decorator + feature add + suppress / unsuppress /
    rollback_to / clear_rollback) pushes a snapshot to the undo stack.
    Undo pops the snapshot back into place and saves the current state on
    the redo stack. Redo reverses.
    """

    def _make_part(self, units):
        return Part(units=units, name='undo_part')

    def _add_extrude(self, part, sketch_name, feature_name):
        @part.sketch(part.XY_plane, name=sketch_name)
        def profile(sk):
            sk.polyline([
                (0*inch, 0*inch),
                (1*inch, 0*inch),
                (1*inch, 1*inch),
                (0*inch, 1*inch),
            ])
            return sk
        return part.extrude(profile, depth=0.5*inch, name=feature_name)

    def test_initial_state_has_no_undo_or_redo(self, units):
        part = self._make_part(units)
        assert not part.can_undo
        assert not part.can_redo

    def test_feature_add_makes_undo_available(self, units):
        part = self._make_part(units)
        self._add_extrude(part, 'sk', 'B1')
        assert part.can_undo
        assert not part.can_redo   # no redo until an undo has happened

    def test_undo_removes_last_feature(self, units):
        part = self._make_part(units)
        self._add_extrude(part, 'sk', 'B1')
        n_before = len(part._features)
        assert part.undo() is True
        # Feature is gone
        assert len(part._features) == n_before - 1
        assert part.get_feature('B1') is None

    def test_redo_restores_last_undo(self, units):
        part = self._make_part(units)
        self._add_extrude(part, 'sk', 'B1')
        names_before = [f.name for f in part._features]
        part.undo()
        assert part.redo() is True
        assert [f.name for f in part._features] == names_before

    def test_undo_then_new_mutation_clears_redo(self, units):
        part = self._make_part(units)
        self._add_extrude(part, 'sk1', 'B1')
        self._add_extrude(part, 'sk2', 'B2')
        part.undo()                            # roll back B2
        assert part.can_redo
        self._add_extrude(part, 'sk3', 'B3')   # new mutation
        assert not part.can_redo

    def test_undo_returns_false_when_empty(self, units):
        part = self._make_part(units)
        assert part.undo() is False

    def test_redo_returns_false_when_empty(self, units):
        part = self._make_part(units)
        self._add_extrude(part, 'sk', 'B1')
        assert part.redo() is False

    def test_undo_stack_bounded_by_max_depth(self, units):
        part = self._make_part(units)
        max_depth = Part._UNDO_MAX_DEPTH
        # Push more than max_depth mutations
        for i in range(max_depth + 5):
            self._add_extrude(part, f'sk{i}', f'B{i}')
        # Stack must not exceed the cap
        assert len(part._undo_stack) <= max_depth

    def test_suppress_is_undoable(self, units):
        part = self._make_part(units)
        f = self._add_extrude(part, 'sk', 'B1')
        part.suppress(f)
        assert part.get_feature('B1').suppressed is True
        part.undo()
        # After undo, the part's tree holds a fresh FeatureNode instance from
        # the snapshot. The original ``f`` reference is now stale and still
        # has suppressed=True, but the current feature is unsuppressed.
        assert part.get_feature('B1').suppressed is False

    def test_rollback_to_is_undoable(self, units):
        part = self._make_part(units)
        self._add_extrude(part, 'sk1', 'B1')
        self._add_extrude(part, 'sk2', 'B2')
        part.rollback_to('B1')
        assert part.rollback_index is not None
        part.undo()
        assert part.rollback_index is None

    def test_rollback_to_record_false_does_not_push(self, units):
        """Chrome / load_part restore hook. Exploring the bar must not
        steal viewport Ctrl+Z; the program API stays the default."""
        part = self._make_part(units)
        self._add_extrude(part, 'sk1', 'B1')
        self._add_extrude(part, 'sk2', 'B2')
        depth = len(part._undo_stack)
        part.rollback_to('B1', record=False)
        assert part.rollback_index is not None
        assert part.rollback_feature_name == 'B1'
        assert len(part._undo_stack) == depth
        assert not part.can_redo

    def test_clear_rollback_record_false_does_not_push(self, units):
        part = self._make_part(units)
        self._add_extrude(part, 'sk1', 'B1')
        part.rollback_to('B1', record=False)
        depth = len(part._undo_stack)
        part.clear_rollback(record=False)
        assert part.rollback_index is None
        assert part.rollback_feature_name is None
        assert len(part._undo_stack) == depth

    def test_rollback_feature_name_is_none_without_a_bar(self, units):
        part = self._make_part(units)
        self._add_extrude(part, 'sk1', 'B1')
        assert part.rollback_feature_name is None

    def test_snapshots_are_independent_of_live_tree(self, units):
        """Snapshots are deep-copied, so in-place mutation of a feature
        after the snapshot was taken must not affect the snapshot."""
        part = self._make_part(units)
        f1 = self._add_extrude(part, 'sk1', 'B1')
        # Now there's a snapshot on the undo stack capturing the pre-B1 state.
        # Add B2, which snapshots the [base, B1] state.
        self._add_extrude(part, 'sk2', 'B2')
        # Mutate B1 in place AFTER the snapshot for B2 was taken
        f1.params['depth_si'] = 999.0
        # Undo B2 → restore the snapshot taken before B2 was added.
        # That snapshot captured B1's original depth, not the post-mutation 999.0.
        part.undo()
        restored_b1 = part.get_feature('B1')
        assert restored_b1 is not None
        # Snapshot should have the original depth, not the in-place mutation
        assert restored_b1.params['depth_si'] != 999.0
