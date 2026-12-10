"""
tests/test_gl_fit_scene.py
==========================
``fit_scene()`` — the public re-frame the UI seat's context menu needs.

The viewport frames the camera once, inside ``load_part`` and
``load_assembly``. #386 lists a Fit row on the context menu, which needs
that same framing on demand and needs to know whether it framed
anything, so the row can be greyed out rather than silently doing
nothing.

No GL context and no Qt platform: the viewport is built with
``__new__`` and given only the attributes the two methods read, which is
the pattern ``tests/test_gpu_clip_plane.py`` already uses. What that
cannot cover is the picture; the only display is Andrew's laptop.
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.viewport import KenformaGLViewport
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _viewport(**attrs):
    """A viewport with a real camera and nothing else."""
    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._camera = OrbitCamera()
    view._part_ref = None
    view._assembly_materials = []
    view._assembly_instances = []
    for k, v in attrs.items():
        setattr(view, k, v)
    return view


def _part(w_mm=60.0, h_mm=40.0, depth_mm=10.0, origin=(0.0, 0.0)):
    part = Part(name='fit_probe', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())
    ox, oy = origin

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([((ox + 0.0) * mm, (oy + 0.0) * mm),
                     ((ox + w_mm) * mm, (oy + 0.0) * mm),
                     ((ox + w_mm) * mm, (oy + h_mm) * mm),
                     ((ox + 0.0) * mm, (oy + h_mm) * mm)])
        return sk

    part.extrude(profile, depth=depth_mm * mm, name='E')
    return part


class TestSceneBounds:

    def test_an_empty_viewport_has_none(self):
        assert _viewport().scene_bounds() is None

    def test_a_loaded_part_gives_its_own_box(self):
        part = _part()
        view = _viewport(_part_ref=part)
        lo, hi = view.scene_bounds()
        want_lo, want_hi = part.bbox_si()
        assert lo == pytest.approx(tuple(float(v) for v in want_lo))
        assert hi == pytest.approx(tuple(float(v) for v in want_hi))

    def test_a_part_whose_box_will_not_compute_is_none_not_a_raise(self):
        """A Fit row must not take the application down because a part
        the viewport is already displaying has an unsupported feature."""
        class Broken:
            name = 'broken'

            def bbox_si(self):
                raise ValueError('unsupported feature')

        assert _viewport(_part_ref=Broken()).scene_bounds() is None

    def test_an_assembly_covers_every_instance(self):
        """Not the first one, and not the union of the *parts* — the
        instances are placed, so the box is in world space."""
        part = _part(origin=(0.0, 0.0))

        class _Inst:
            def __init__(self, p, dx):
                self.part = p
                T = np.eye(4)
                T[0, 3] = dx
                self.transform = T
                self._initial_transform = T

        one = _viewport(_part_ref=part,
                        _assembly_materials=[part],
                        _assembly_instances=[_Inst(part, 0.0)])
        lo1, hi1 = one.scene_bounds()
        span = hi1[0] - lo1[0]

        two = _viewport(_part_ref=part,
                        _assembly_materials=[part, part],
                        _assembly_instances=[_Inst(part, 0.0),
                                             _Inst(part, 0.5)])
        lo, hi = two.scene_bounds()
        # Measured against the one-instance span rather than a literal,
        # so this asserts the union and not `_part_world_bbox`'s own
        # padding, which is not what is under test here.
        assert hi[0] - lo[0] == pytest.approx(span + 0.5, abs=1e-9)
        assert lo[0] == pytest.approx(lo1[0], abs=1e-9)

    def test_assembly_mode_wins_over_the_part_reference(self):
        """A viewport in assembly mode also holds a `_part_ref` for the
        material fallback. Answering with that would frame one instance
        out of a thousand — and would look like a camera bug, not like
        the wrong question being asked."""
        part = _part()

        class _Inst:
            def __init__(self, p, dx):
                self.part = p
                T = np.eye(4)
                T[0, 3] = dx
                self.transform = T
                self._initial_transform = T

        view = _viewport(_part_ref=part,
                         _assembly_materials=[part, part],
                         _assembly_instances=[_Inst(part, 0.0),
                                              _Inst(part, 2.0)])
        lo, hi = view.scene_bounds()
        assert hi[0] - lo[0] > 1.9, 'framed only the part, not the assembly'

    def test_it_reads_the_transform_the_scene_was_loaded_with(self):
        """`load_assembly` frames on `_initial_transform`, so this does
        too: a solved mate moves `transform`, and re-framing on that
        would walk the camera every time the solver ran."""
        part = _part()

        class _Inst:
            part = None
            transform = np.eye(4)
            _initial_transform = np.eye(4)

        inst = _Inst()
        inst.part = part
        moved = np.eye(4)
        moved[0, 3] = 5.0
        inst.transform = moved            # as if a mate had solved
        view = _viewport(_assembly_materials=[part],
                         _assembly_instances=[inst])
        lo, hi = view.scene_bounds()
        assert hi[0] < 1.0, 'framed the solved pose, not the loaded one'


class TestFitScene:

    def test_an_empty_viewport_reports_that_it_framed_nothing(self):
        view = _viewport()
        before = (view._camera.target.copy(), float(view._camera.distance))
        assert view.fit_scene() is False
        assert np.array_equal(view._camera.target, before[0])
        assert float(view._camera.distance) == before[1]

    def test_a_degenerate_scene_is_not_framed(self):
        """A zero-extent box would put the camera microns from the
        origin. `load_part` has the same floor."""
        class Flat:
            name = 'flat'

            def bbox_si(self):
                return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)

        assert _viewport(_part_ref=Flat()).fit_scene() is False

    def test_it_frames_the_part_and_says_so(self):
        part = _part()
        view = _viewport(_part_ref=part)
        assert view.fit_scene() is True
        (xmin, ymin, zmin), (xmax, ymax, zmax) = part.bbox_si()
        centre = np.array([(xmin + xmax) / 2, (ymin + ymax) / 2,
                           (zmin + zmax) / 2])
        assert view._camera.target == pytest.approx(centre, abs=1e-9)
        assert float(view._camera.distance) > 0.0

    def test_it_agrees_with_the_framing_load_part_does(self):
        """Exactly, not approximately. A Fit that framed a part
        differently from the way it arrived would look like a bug in
        whichever of the two the user noticed second."""
        part = _part()
        reference = OrbitCamera()
        (lo, hi) = part.bbox_si()
        reference.fit(lo, hi, margin=2.2, min_span=0.005)

        view = _viewport(_part_ref=part)
        view.fit_scene()
        assert view._camera.target == pytest.approx(reference.target,
                                                    abs=1e-12)
        assert float(view._camera.distance) == pytest.approx(
            float(reference.distance), abs=1e-12)

    def test_it_keeps_the_orbit_the_user_chose(self):
        """Zoom to Fit re-frames; it does not reset the view direction.
        `load_part` opens on `home_angles()` once, on load — doing it
        again here would throw away whatever the user has orbited to."""
        view = _viewport(_part_ref=_part())
        view._camera.azimuth, view._camera.elevation = 137.0, -12.0
        assert view.fit_scene() is True
        assert view._camera.azimuth == pytest.approx(137.0)
        assert view._camera.elevation == pytest.approx(-12.0)

    def test_it_moves_the_camera_when_the_scene_has_changed(self):
        """The row's whole purpose: a camera left somewhere by orbiting
        and panning comes back to the scene."""
        part = _part()
        view = _viewport(_part_ref=part)
        view._camera.target = np.array([3.0, -2.0, 7.0])
        view._camera.distance = 40.0
        assert view.fit_scene() is True
        assert float(np.linalg.norm(view._camera.target)) < 0.2
        assert float(view._camera.distance) < 1.0

    def test_a_widget_that_has_not_been_shown_does_not_raise(self):
        """A menu action must not raise because there is no GL context
        yet — the same contract `set_highlight_face` has."""
        view = _viewport(_part_ref=_part())

        def _boom():
            raise RuntimeError('wrapped C/C++ object has been deleted')

        view.update = _boom
        assert view.fit_scene() is True

    def test_the_ui_seat_can_call_it_without_touching_a_private_name(self):
        """It is the public surface #386 asked for, so it is public and
        it is on the class rather than bolted onto an instance."""
        assert callable(KenformaGLViewport.fit_scene)
        assert callable(KenformaGLViewport.scene_bounds)
        assert callable(KenformaGLViewport.fit_bounds)
        assert not KenformaGLViewport.fit_scene.__name__.startswith('_')


class TestFitBounds:

    def test_it_frames_the_box_it_was_handed(self):
        view = _viewport()
        lo, hi = (0.0, 0.0, 0.0), (0.040, 0.020, 0.010)
        assert view.fit_bounds(lo, hi) is True
        centre = np.array([0.020, 0.010, 0.005])
        assert view._camera.target == pytest.approx(centre, abs=1e-9)
        assert float(view._camera.distance) > 0.0

    def test_a_degenerate_box_is_refused(self):
        view = _viewport()
        before = float(view._camera.distance)
        assert view.fit_bounds((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)) is False
        assert float(view._camera.distance) == before

    def test_it_keeps_the_orbit(self):
        view = _viewport()
        view._camera.azimuth, view._camera.elevation = 88.0, 11.0
        assert view.fit_bounds((0.0, 0.0, 0.0), (0.03, 0.02, 0.01)) is True
        assert view._camera.azimuth == pytest.approx(88.0)
        assert view._camera.elevation == pytest.approx(11.0)

    def test_fit_scene_uses_fit_bounds(self):
        part = _part()
        view = _viewport(_part_ref=part)
        assert view.fit_scene() is True
        lo, hi = part.bbox_si()
        reference = OrbitCamera()
        reference.fit(lo, hi, margin=2.2, min_span=0.005)
        assert view._camera.target == pytest.approx(reference.target, abs=1e-12)
