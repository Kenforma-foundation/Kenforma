"""
tests/test_geometry_sketch_frame.py
===================================
Tests for kenforma.geometry.sketch_frame — where a sketch plane sits in
world space.

The table this module owns had been written down three times (the
named-face propagators, the drawings binder, the STEP evaluator), and
the propagators' copy hard-coded the origin to (0, 0, 0), so a sketch on
an offset plane was predicted as though it sat at the world origin. The
tests below pin the conventions, the offset, and the accessor's tolerance
for the several shapes a "plane" arrives in.

Run with:
    pytest tests/test_geometry_sketch_frame.py -v
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.geometry import (
    SUPPORTED_SKETCH_PLANES,
    FaceFrame,
    SketchPlaneFrame,
    axes_for_normal,
    placed_sketch_frame,
    sketch_frame_for_node,
    sketch_frame_from_face,
    sketch_plane_frame,
    sketch_plane_name,
)


# ── Plane naming ──────────────────────────────────────────────────────────────

class TestSketchPlaneName:

    @pytest.mark.parametrize('name', ['XY', 'XZ', 'YZ'])
    def test_plain_strings_pass_through(self, name):
        assert sketch_plane_name(name) == name

    def test_supported_planes_is_the_same_set(self):
        assert set(SUPPORTED_SKETCH_PLANES) == {'XY', 'XZ', 'YZ'}

    def test_enum_member_resolves_by_value(self):
        plane = SimpleNamespace(value='XZ', name='XZ')
        assert sketch_plane_name(plane) == 'XZ'

    def test_enum_member_resolves_by_name_when_value_is_odd(self):
        """SketchPlane members can stringify as 'SketchPlane.XY'."""
        plane = SimpleNamespace(value='SketchPlane.YZ', name='YZ')
        assert sketch_plane_name(plane) == 'YZ'

    def test_reference_plane_unwraps_to_its_sketch_plane(self):
        ref = SimpleNamespace(plane=SimpleNamespace(value='XY', name='XY'),
                              offset=0.01)
        assert sketch_plane_name(ref) == 'XY'

    def test_none_is_not_a_plane(self):
        assert sketch_plane_name(None) is None

    def test_unknown_plane_is_none(self):
        assert sketch_plane_name('XW') is None
        assert sketch_plane_name(SimpleNamespace(value='oblique',
                                                  name='oblique')) is None


# ── Frames ────────────────────────────────────────────────────────────────────

class TestSketchPlaneFrame:

    def test_xy_axes(self):
        f = sketch_plane_frame('XY')
        assert f.ax_x   == (1.0, 0.0, 0.0)
        assert f.ax_y   == (0.0, 1.0, 0.0)
        assert f.normal == (0.0, 0.0, 1.0)

    def test_xz_maps_sketch_y_to_world_z(self):
        f = sketch_plane_frame('XZ')
        assert f.ax_x   == (1.0, 0.0, 0.0)
        assert f.ax_y   == (0.0, 0.0, 1.0)
        assert f.normal == (0.0, 1.0, 0.0)

    def test_yz_maps_sketch_x_to_world_y(self):
        f = sketch_plane_frame('YZ')
        assert f.ax_x   == (0.0, 1.0, 0.0)
        assert f.ax_y   == (0.0, 0.0, 1.0)
        assert f.normal == (1.0, 0.0, 0.0)

    @pytest.mark.parametrize('name', ['XY', 'XZ', 'YZ'])
    def test_axes_are_orthonormal(self, name):
        f = sketch_plane_frame(name)
        for v in (f.ax_x, f.ax_y, f.normal):
            assert sum(c * c for c in v) == pytest.approx(1.0)
        assert sum(a * b for a, b in zip(f.ax_x, f.ax_y)) == pytest.approx(0.0)
        assert sum(a * b for a, b in zip(f.ax_x, f.normal)) == pytest.approx(0.0)
        assert sum(a * b for a, b in zip(f.ax_y, f.normal)) == pytest.approx(0.0)

    @pytest.mark.parametrize('name,handedness', [
        ('XY',  1.0),
        ('XZ', -1.0),   # see below — deliberate, and load-bearing
        ('YZ',  1.0),
    ])
    def test_handedness_matches_what_step_builds(self, name, handedness):
        """XZ's normal is +Y, which is *minus* (ax_x × ax_y).

        sketch-x → world-x and sketch-y → world-z, whose cross product is
        world -Y, but FeatureEvaluator._plane_normal returns +Y for an XZ
        sketch and every prism, named face and predicted normal in the
        tree is built from that. The frame has to agree with the geometry
        the exporter actually produces, so this asserts the convention
        rather than the textbook. Flipping it would silently reverse
        every XZ-sketch extrude.
        """
        f = sketch_plane_frame(name)
        ax, ay, n = f.ax_x, f.ax_y, f.normal
        cross = (ax[1]*ay[2] - ax[2]*ay[1],
                 ax[2]*ay[0] - ax[0]*ay[2],
                 ax[0]*ay[1] - ax[1]*ay[0])
        assert cross == pytest.approx(tuple(handedness * c for c in n))

    def test_normals_agree_with_the_step_evaluator(self):
        """The exporter is the authority; drift here is a silent bug."""
        from kenforma.export.step import FeatureEvaluator
        from kenforma.sketch._base import SketchPlane

        for member in (SketchPlane.XY, SketchPlane.XZ, SketchPlane.YZ):
            plane_obj = SimpleNamespace(plane=member, offset=0.0)
            expected = FeatureEvaluator._plane_normal(plane_obj)
            assert sketch_plane_frame(plane_obj).normal == pytest.approx(expected)

    def test_no_offset_puts_the_origin_at_the_world_origin(self):
        assert sketch_plane_frame('XY').origin == (0.0, 0.0, 0.0)

    def test_offset_travels_along_the_normal_in_si_metres(self):
        f = sketch_plane_frame('XY', 0.00635)      # 1/4 inch
        assert f.origin == pytest.approx((0.0, 0.0, 0.00635))

    def test_offset_on_xz_goes_along_world_y(self):
        f = sketch_plane_frame('XZ', 0.01)
        assert f.origin == pytest.approx((0.0, 0.01, 0.0))

    def test_offset_on_yz_goes_along_world_x(self):
        f = sketch_plane_frame('YZ', 0.02)
        assert f.origin == pytest.approx((0.02, 0.0, 0.0))

    def test_negative_offset_goes_the_other_way(self):
        f = sketch_plane_frame('XY', -0.005)
        assert f.origin == pytest.approx((0.0, 0.0, -0.005))

    def test_reference_plane_offset_is_used_when_not_given(self):
        ref = SimpleNamespace(plane=SimpleNamespace(value='XY', name='XY'),
                              offset=0.008)
        assert sketch_plane_frame(ref).origin == pytest.approx((0.0, 0.0, 0.008))

    def test_explicit_offset_overrides_the_reference_plane(self):
        ref = SimpleNamespace(plane=SimpleNamespace(value='XY', name='XY'),
                              offset=0.008)
        assert sketch_plane_frame(ref, 0.0).origin == (0.0, 0.0, 0.0)

    def test_reference_plane_with_no_offset_attribute(self):
        ref = SimpleNamespace(plane=SimpleNamespace(value='XY', name='XY'))
        assert sketch_plane_frame(ref).origin == (0.0, 0.0, 0.0)

    def test_reference_plane_with_none_offset(self):
        ref = SimpleNamespace(plane=SimpleNamespace(value='XY', name='XY'),
                              offset=None)
        assert sketch_plane_frame(ref).origin == (0.0, 0.0, 0.0)

    def test_pint_quantity_offset_is_read_as_si(self):
        """Internals are SI, so a Quantity's magnitude is already metres."""
        from kenforma.units import Q_

        f = sketch_plane_frame('XY', Q_(0.00635, 'meter'))
        assert f.origin == pytest.approx((0.0, 0.0, 0.00635))

    def test_unsupported_plane_is_none(self):
        assert sketch_plane_frame('oblique') is None

    def test_unusable_offset_is_none_not_a_nonsense_origin(self):
        assert sketch_plane_frame('XY', 'six millimetres') is None
        assert sketch_plane_frame('XY', float('nan')) is None
        assert sketch_plane_frame('XY', float('inf')) is None

    def test_returns_a_named_tuple(self):
        f = sketch_plane_frame('XY')
        assert isinstance(f, SketchPlaneFrame)
        origin, ax_x, ax_y, normal = f          # unpacks in that order
        assert (origin, ax_x, ax_y, normal) == (f.origin, f.ax_x,
                                                 f.ax_y, f.normal)


# ── A frame placed on a named face ────────────────────────────────────────────

class TestSketchFrameFromFace:

    def test_a_plus_z_face_reuses_xy(self):
        face = FaceFrame('plane', (0.0, 0.0, 0.01), normal=(0.0, 0.0, 1.0))
        frame = sketch_frame_from_face(face)
        xy = sketch_plane_frame('XY')
        assert frame.ax_x == xy.ax_x
        assert frame.ax_y == xy.ax_y
        assert frame.normal == xy.normal
        assert frame.origin == (0.0, 0.0, 0.01)

    def test_a_minus_z_face_flips_xy(self):
        face = FaceFrame('plane', (0.0, 0.0, 0.0), normal=(0.0, 0.0, -1.0))
        frame = sketch_frame_from_face(face)
        assert frame.normal == (0.0, 0.0, -1.0)
        assert frame.ax_x == (1.0, 0.0, 0.0)
        assert frame.ax_y == (0.0, -1.0, 0.0)

    def test_stored_axes_win_over_a_canonical_guess(self):
        """X/Y from the face's existing frame if it has one."""
        face = SimpleNamespace(
            kind='plane', is_plane=True,
            point=(0.1, 0.2, 0.3),
            normal=(0.0, 0.0, 1.0),
            ax_x=(0.0, 1.0, 0.0),
            ax_y=(-1.0, 0.0, 0.0),
        )
        frame = sketch_frame_from_face(face)
        assert frame.origin == (0.1, 0.2, 0.3)
        assert frame.ax_x == pytest.approx((0.0, 1.0, 0.0))
        assert frame.ax_y == pytest.approx((-1.0, 0.0, 0.0))

    def test_a_cylinder_has_no_frame(self):
        face = FaceFrame('cylinder', (0.0, 0.0, 0.0),
                         axis=(0.0, 0.0, 1.0), radius=0.01)
        assert sketch_frame_from_face(face) is None

    def test_a_placed_reference_plane_is_the_authority(self):
        placed = SketchPlaneFrame(
            origin=(0.01, 0.02, 0.03),
            ax_x=(1.0, 0.0, 0.0),
            ax_y=(0.0, 1.0, 0.0),
            normal=(0.0, 0.0, 1.0),
        )
        ref = SimpleNamespace(
            plane=SimpleNamespace(value='XY', name='XY'),
            offset=0.0,
            frame=placed,
        )
        assert placed_sketch_frame(ref) == placed
        # An offset override must not move a face origin back to the
        # world-origin projection.
        assert sketch_plane_frame(ref, 0.0).origin == placed.origin

    def test_a_standard_plane_has_no_placed_frame(self):
        ref = SimpleNamespace(plane=SimpleNamespace(value='XY', name='XY'),
                              offset=0.01)
        assert placed_sketch_frame(ref) is None
        assert sketch_plane_frame(ref).origin == pytest.approx((0.0, 0.0, 0.01))

    def test_an_arbitrary_normal_is_right_handed(self):
        n = (1.0, 1.0, 1.0)
        length = sum(c * c for c in n) ** 0.5
        n = (n[0] / length, n[1] / length, n[2] / length)
        frame = axes_for_normal(n)
        cross = (frame.ax_x[1] * frame.ax_y[2] - frame.ax_x[2] * frame.ax_y[1],
                 frame.ax_x[2] * frame.ax_y[0] - frame.ax_x[0] * frame.ax_y[2],
                 frame.ax_x[0] * frame.ax_y[1] - frame.ax_x[1] * frame.ax_y[0])
        assert cross == pytest.approx(frame.normal)
        assert frame.normal == pytest.approx(n)


# ── Resolution from a feature node ────────────────────────────────────────────

def _sketch_node(plane_obj=None, sketch=None, plane_offset=None):
    params = {}
    if plane_obj is not None:
        params['plane_obj'] = plane_obj
    if sketch is not None:
        params['sketch'] = sketch
    if plane_offset is not None:
        params['plane_offset'] = plane_offset
    return SimpleNamespace(name='sk0', kind='sketch', params=params,
                           suppressed=False)


class TestSketchFrameForNode:

    def test_reference_plane_is_the_authority(self):
        ref = SimpleNamespace(plane=SimpleNamespace(value='XZ', name='XZ'),
                              offset=0.01)
        f = sketch_frame_for_node(_sketch_node(plane_obj=ref))
        assert f.normal == (0.0, 1.0, 0.0)
        assert f.origin == pytest.approx((0.0, 0.01, 0.0))

    def test_a_face_placed_frame_is_the_authority(self):
        placed = SketchPlaneFrame(
            origin=(0.0127, 0.0127, 0.00635),
            ax_x=(1.0, 0.0, 0.0),
            ax_y=(0.0, 1.0, 0.0),
            normal=(0.0, 0.0, 1.0),
        )
        ref = SimpleNamespace(
            plane=SimpleNamespace(value='XY', name='XY'),
            offset=0.0,
            frame=placed,
        )
        f = sketch_frame_for_node(_sketch_node(plane_obj=ref))
        assert f.origin == pytest.approx(placed.origin)
        assert f.normal == placed.normal

    def test_falls_back_to_the_sketch_objects_own_plane(self):
        sk = SimpleNamespace(_plane=SimpleNamespace(value='YZ', name='YZ'))
        f = sketch_frame_for_node(_sketch_node(sketch=sk))
        assert f.normal == (1.0, 0.0, 0.0)
        assert f.origin == (0.0, 0.0, 0.0)

    def test_fallback_picks_up_the_nodes_plane_offset(self):
        sk = SimpleNamespace(_plane=SimpleNamespace(value='XY', name='XY'))
        f = sketch_frame_for_node(_sketch_node(sketch=sk, plane_offset=0.00635))
        assert f.origin == pytest.approx((0.0, 0.0, 0.00635))

    def test_node_with_no_plane_at_all_is_none(self):
        assert sketch_frame_for_node(_sketch_node()) is None

    def test_none_node_is_none(self):
        assert sketch_frame_for_node(None) is None

    def test_node_with_no_params_is_none(self):
        assert sketch_frame_for_node(SimpleNamespace(name='x', kind='sketch',
                                                      params=None)) is None


# ── The propagators use it ────────────────────────────────────────────────────

class TestPropagatorUsesTheFrame:
    """resolve_extrude_side_plane used a private table whose origin was
    always (0, 0, 0). A side face on an offset-plane extrude was
    therefore predicted one offset away from where it is."""

    def _line_chain_part(self, plane_obj):
        """A square line-chain extrude on the given plane."""
        from kenforma.geometry._propagation import resolve_extrude_side_plane

        pts = [SimpleNamespace(_x_si=0.0,  _y_si=0.0),
               SimpleNamespace(_x_si=0.02, _y_si=0.0),
               SimpleNamespace(_x_si=0.02, _y_si=0.02),
               SimpleNamespace(_x_si=0.0,  _y_si=0.02)]
        lines = {f'L{i}': SimpleNamespace(start=pts[i], end=pts[(i + 1) % 4])
                 for i in range(4)}
        sk = SimpleNamespace(_polylines={}, _lines=lines, _circles={},
                             _ellipses={}, _curves={},
                             _plane=SimpleNamespace(value='XY', name='XY'))
        sketch_node = _sketch_node(plane_obj=plane_obj, sketch=sk)
        extrude = SimpleNamespace(
            name='B1', kind='extrude', suppressed=False,
            params={'sketch': 'sk0', 'depth_si': 0.01},
        )
        part = SimpleNamespace(
            _features=[sketch_node, extrude],
            _feature_index={'sk0': sketch_node, 'B1': extrude},
        )
        return resolve_extrude_side_plane, extrude, part

    def test_side_plane_on_an_unoffset_sketch(self):
        ref = SimpleNamespace(plane=SimpleNamespace(value='XY', name='XY'),
                              offset=0.0)
        resolve, extrude, part = self._line_chain_part(ref)
        attrs = resolve(extrude, part, 0)
        assert attrs['kind'] == 'plane'
        # Mid-height of a 10 mm extrude from z=0.
        assert attrs['point'][2] == pytest.approx(5.0)

    def test_offset_plane_lifts_the_side_face_with_it(self):
        ref = SimpleNamespace(plane=SimpleNamespace(value='XY', name='XY'),
                              offset=0.00635)     # 6.35 mm
        resolve, extrude, part = self._line_chain_part(ref)
        attrs = resolve(extrude, part, 0)
        # 6.35 mm up, plus half of the 10 mm extrude.
        assert attrs['point'][2] == pytest.approx(6.35 + 5.0)

    def test_offset_does_not_disturb_the_normal(self):
        flat = SimpleNamespace(plane=SimpleNamespace(value='XY', name='XY'),
                               offset=0.0)
        high = SimpleNamespace(plane=SimpleNamespace(value='XY', name='XY'),
                               offset=0.05)
        resolve, extrude, part = self._line_chain_part(flat)
        n_flat = resolve(extrude, part, 0)['normal']
        resolve, extrude, part = self._line_chain_part(high)
        n_high = resolve(extrude, part, 0)['normal']
        assert n_flat == pytest.approx(n_high)


# ── Public annular helper ─────────────────────────────────────────────────────

class TestAnnularProfile:
    """`annular_profile` is the public name for the annulus test.

    It lived in `_propagation` as `_resolve_annular_profile` until the
    drawings binder and the STEP evaluator both started reaching through
    the underscore to call it.
    """

    def _part(self, circles):
        """A fake part whose feature 'F1' sketches the given circles."""
        sk = SimpleNamespace(
            _polylines={}, _lines={}, _ellipses={}, _curves={}, _arcs={},
            _circles={
                f'C{i}': SimpleNamespace(
                    center=SimpleNamespace(x=cx, y=cy), radius=r)
                for i, (cx, cy, r) in enumerate(circles)
            },
        )
        sketch = SimpleNamespace(name='sk0', kind='sketch',
                                 params={'sketch': sk}, suppressed=False)
        feature = SimpleNamespace(name='F1', kind='extrude', suppressed=False,
                                  params={'sketch': 'sk0', 'depth_si': 0.01})
        part = SimpleNamespace(_features=[sketch, feature],
                               _feature_index={'sk0': sketch, 'F1': feature})
        return feature, part

    def test_two_concentric_circles_are_an_annulus(self):
        from kenforma.geometry import annular_profile
        feature, part = self._part([(0.0, 0.0, 0.05), (0.0, 0.0, 0.02)])
        assert annular_profile(feature, part) == (0.05, 0.02)

    def test_outer_comes_first_whatever_the_sketch_order(self):
        from kenforma.geometry import annular_profile
        feature, part = self._part([(0.0, 0.0, 0.02), (0.0, 0.0, 0.05)])
        assert annular_profile(feature, part) == (0.05, 0.02)

    def test_non_concentric_circles_are_not_an_annulus(self):
        from kenforma.geometry import annular_profile
        feature, part = self._part([(0.0, 0.0, 0.02), (0.10, 0.0, 0.02)])
        assert annular_profile(feature, part) is None

    def test_a_single_circle_is_not_an_annulus(self):
        from kenforma.geometry import annular_profile
        feature, part = self._part([(0.0, 0.0, 0.05)])
        assert annular_profile(feature, part) is None

    def test_the_private_name_still_works(self):
        """Kept as an alias; `export/step.py` and the binder call it."""
        from kenforma.geometry import annular_profile
        from kenforma.geometry._propagation import _resolve_annular_profile
        feature, part = self._part([(0.0, 0.0, 0.05), (0.0, 0.0, 0.02)])
        assert _resolve_annular_profile(feature, part) == \
               annular_profile(feature, part)

    def test_a_shipped_annular_part(self):
        from pathlib import Path
        from kenforma.geometry import annular_profile
        from kenforma.runner import KenformaRunner

        examples = Path(__file__).parent.parent / 'examples'
        result = KenformaRunner().run(str(examples / 'gearbox_flange.kenforma'))
        radii = annular_profile(
            result.part._feature_index['FlangeBody'], result.part)
        assert radii is not None
        outer, inner = radii
        assert outer > inner > 0
