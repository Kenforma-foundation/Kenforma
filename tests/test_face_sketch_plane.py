"""
A named planar face becomes a ReferencePlane a sketch can sit on.

#497 / #510 left named-face frames overlay-only because
``@part.sketch`` takes a ``ReferencePlane``, not a face id. This
file is the kernel constructor that closes that gap:

* ``part.plane_from_face('Boss.top')`` — the handle, not a guessed
  OCC id — places origin on the face, normal = face normal, X/Y
  from the face's existing frame (XY for a box top).
* ``@part.sketch(that_plane)`` then accepts ``sk.line`` / ``sk.circle``
  the same way XY does.
* A cylinder is ``FeatureBuildError``. Guessing a plane from an
  axis is worse than a named refusal.

What is not in this slice
-------------------------
Openings, booleans, UI write. STATUS / ROADMAP. The overlay still
cannot author a named-face sketch; it now has a kernel API to call.

Existing XY / XZ / YZ / ``offset_plane`` placement is asserted
unchanged so a face-derived ``.frame`` cannot steal that path.
"""

from __future__ import annotations

import pytest

from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.geometry import named_face_frame, sketch_frame_for_node, sketch_plane_frame
from kenforma.part import Material, Part, ReferencePlane
from kenforma.sketch import SketchPlane
from kenforma.units import UnitSystem, degree, inch


INCH = 0.0254


def box() -> Part:
    """A 2 in × 2 in × 0.5 in block, extruded +Z from XY, named Boss."""
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='face_plane_probe', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                     (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    part.extrude(outline, depth=0.5 * inch, name='Boss')
    return part


def cylinder() -> Part:
    """A circular extrude whose wall is ``Cyl.lateral``."""
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='cyl_plane_probe', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        o = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.5 * inch)
        return sk

    part.extrude(disc, depth=1 * inch, name='Cyl')
    return part


# ── The constructor ───────────────────────────────────────────────────────────

class TestPlaneFromFace:

    def test_the_handle_is_the_named_face(self):
        part = box()
        plane = part.plane_from_face('Boss.top')
        assert isinstance(plane, ReferencePlane)
        assert plane.source_face == 'Boss.top'

    def test_a_named_face_object_is_the_same_handle(self):
        part = box()
        face = part.named_face('Boss.top')
        plane = part.plane_from_face(face)
        assert plane.source_face == 'Boss.top'

    def test_origin_sits_on_the_face(self):
        part = box()
        plane = part.plane_from_face('Boss.top')
        face = named_face_frame(part, 'Boss.top')
        assert plane.frame.origin == pytest.approx(face.point)
        assert plane.frame.origin[2] == pytest.approx(0.5 * INCH)

    def test_normal_is_the_face_normal(self):
        part = box()
        plane = part.plane_from_face('Boss.top')
        face = named_face_frame(part, 'Boss.top')
        assert plane.frame.normal == pytest.approx(face.normal)
        assert plane.frame.normal == pytest.approx((0.0, 0.0, 1.0))

    def test_xy_comes_from_the_faces_existing_frame(self):
        """A box top is an XY cap. Reuse XY's axes, not a fresh basis."""
        part = box()
        plane = part.plane_from_face('Boss.top')
        xy = sketch_plane_frame('XY')
        assert plane.frame.ax_x == pytest.approx(xy.ax_x)
        assert plane.frame.ax_y == pytest.approx(xy.ax_y)
        assert plane.plane == SketchPlane.XY


# ── The sketch ────────────────────────────────────────────────────────────────

class TestASketchOnThatPlane:

    def test_the_box_top_hosts_a_sketch_whose_frame_sits_on_that_face(self):
        part = box()
        that_plane = part.plane_from_face('Boss.top')

        @part.sketch(that_plane, name='on_top')
        def on_top(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='C')
            a = sk.point(-0.2 * inch, 0 * inch, name='A')
            b = sk.point(0.2 * inch, 0 * inch, name='B')
            sk.line(a, b, name='L')
            return sk

        sketch = on_top()
        assert 'C' in sketch._circles
        assert 'L' in sketch._lines

        node = part.get_feature('on_top')
        frame = sketch_frame_for_node(node)
        face = named_face_frame(part, 'Boss.top')
        assert frame.origin == pytest.approx(face.point)
        assert frame.normal == pytest.approx(face.normal)
        assert frame.ax_x == pytest.approx((1.0, 0.0, 0.0))
        assert frame.ax_y == pytest.approx((0.0, 1.0, 0.0))

    def test_line_and_circle_are_the_same_calls_xy_takes(self):
        part = box()
        that_plane = part.plane_from_face('Boss.top')

        @part.sketch(that_plane, name='same_as_xy')
        def same_as_xy(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            a = sk.point(0.5 * inch, 0 * inch, name='A')
            sk.line(o, a, name='L')
            sk.circle(o, radius=0.1 * inch, name='C')
            return sk

        @part.sketch(part.XY_plane, name='on_xy')
        def on_xy(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            a = sk.point(0.5 * inch, 0 * inch, name='A')
            sk.line(o, a, name='L')
            sk.circle(o, radius=0.1 * inch, name='C')
            return sk

        face_sk = same_as_xy()
        xy_sk = on_xy()
        assert set(face_sk._lines) == set(xy_sk._lines) == {'L'}
        assert set(face_sk._circles) == set(xy_sk._circles) == {'C'}

    def test_sketch_zero_projects_to_the_face_origin(self):
        """STEP (and bbox) lift (0, 0) onto the face, not the world origin."""
        part = box()
        that_plane = part.plane_from_face('Boss.top')
        face = named_face_frame(part, 'Boss.top')
        world_mm = FeatureEvaluator._project_to_3d(that_plane, 0.0, 0.0)
        assert world_mm == pytest.approx(tuple(c * 1000.0 for c in face.point))
        assert FeatureEvaluator._plane_normal(that_plane) == pytest.approx(
            face.normal)


# ── Refusals ──────────────────────────────────────────────────────────────────

class TestACylinderIsFeatureBuildError:

    def test_the_wall_is_refused_by_name(self):
        part = cylinder()
        with pytest.raises(FeatureBuildError) as caught:
            part.plane_from_face('Cyl.lateral')
        message = str(caught.value)
        assert 'Cyl.lateral' in message
        assert 'cylinder' in message.lower() or 'axis' in message.lower()

    def test_the_handle_is_not_guessed(self):
        """A miss is still KeyError — we do not invent an id."""
        part = box()
        with pytest.raises(KeyError):
            part.plane_from_face('NoSuch.top')


# ── Existing planes stay on the name-and-offset path ──────────────────────────

class TestExistingPlanesUnchanged:

    def test_xy_xz_yz_have_no_placed_frame(self):
        part = box()
        for plane in (part.XY_plane, part.XZ_plane, part.YZ_plane):
            assert plane.frame is None
            assert plane.source_face is None

    def test_offset_plane_is_still_name_and_offset(self):
        part = box()
        top = part.offset_plane(part.XY_plane, offset=0.5 * inch)
        assert top.plane == SketchPlane.XY
        assert top.offset == pytest.approx(0.5 * INCH)
        assert top.frame is None
        assert sketch_plane_frame(top).origin == pytest.approx(
            (0.0, 0.0, 0.5 * INCH))

    def test_step_projection_of_xy_is_unchanged(self):
        part = box()
        assert FeatureEvaluator._project_to_3d(
            part.XY_plane, 0.01, 0.02) == pytest.approx((10.0, 20.0, 0.0))
        off = part.offset_plane(part.XY_plane, offset=0.25 * inch)
        assert FeatureEvaluator._project_to_3d(
            off, 0.01, 0.02) == pytest.approx((10.0, 20.0, 6.35))
        assert FeatureEvaluator._plane_normal(part.XZ_plane) == (0.0, 1.0, 0.0)
        assert FeatureEvaluator._plane_normal(part.YZ_plane) == (1.0, 0.0, 0.0)
        assert FeatureEvaluator._plane_normal(part.XY_plane) == (0.0, 0.0, 1.0)
