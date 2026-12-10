"""
tests/test_gpu_face_highlight.py
================================
Emphasising the picked *face*, not the whole instance.

Andrew's point-and-click mate acceptance run worked end to end and had
one defect: clicking ``plate_bottom`` then ``plate_top`` lit the whole
instance each time, which he called "not useful". On a two-plate stack it
is worse than not useful — the two candidate faces are on instances of
the same shape, so the thing being emphasised is exactly the thing that
does not tell them apart.

What is checked here, and why it can be
---------------------------------------
The shader has no face ids and is not getting any; that decision belongs
to ``kenforma/gpu/face_pick.py`` and its reason was that face identity
resolved in Python can be tested without a GPU. This adds *one* surface
test to the GLSL, and the tests below run **that emitted source** through
``kenforma.gpu.glsl_eval`` against ``face_pick._distance_to_face`` on
real bolt_stack faces. Not a Python re-implementation of the shader — the
shader's own text. So the one thing that could silently be wrong in GLSL
is the one thing pinned hardest.

What no test here can see is the tint. That needs a display, and the only
display is Andrew's laptop.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from kenforma.gpu import face_highlight as fh
from kenforma.gpu.face_pick import DEFAULT_TOLERANCE_M, MM_PER_M
from kenforma.gpu.face_pick import _distance_to_face


@pytest.fixture(scope='module')
def bolt_stack():
    from kenforma.runner import KenformaRunner
    path = Path(__file__).parent.parent / 'examples' / 'bolt_stack.kenforma'
    return KenformaRunner().run(str(path))


@pytest.fixture(scope='module')
def plate_and_bolt(bolt_stack):
    """``(plate instance, bolt instance)`` from the shipped example."""
    instances = bolt_stack.assembly.instances
    plate = next(i for i in instances if i.name == 'plate_bottom')
    bolt = next(i for i in instances if i.name == 'bolt_1')
    return plate, bolt


@pytest.fixture(scope='module')
def run_glsl():
    return fh.surface_distance_from_glsl()


@pytest.fixture(scope='module')
def points():
    rng = np.random.default_rng(20260908)
    return rng.normal(scale=0.05, size=(300, 3))


def _attrs(instance, identifier):
    from kenforma.drawing.binding.expected import expected_attrs
    part = instance.part
    face = next(f for f in part.named_faces()
                if f.identifier == identifier)
    return expected_attrs(face, part)


# ── the GLSL, against the function it transcribes ────────────────────────────

class TestTheEmittedGlslMatchesThePythonTest:
    """The shader's surface test, run on the CPU, against
    ``face_pick._distance_to_face`` — the function the pick itself uses.
    If these two ever disagree, a click would name one face and the
    screen would light another."""

    @pytest.mark.parametrize('identifier', ['PlateBody.top',
                                            'PlateBody.bottom'])
    def test_a_plate_face_agrees(self, plate_and_bolt, run_glsl, points,
                                 identifier):
        """Both faces of the mate gesture Andrew actually performed."""
        plate, _bolt = plate_and_bolt
        attrs = _attrs(plate, identifier)
        assert attrs['kind'] == 'plane'
        face = fh.face_highlight(attrs)          # local frame, no transform
        got = run_glsl(points, face.kind, face.origin, face.axis,
                       face.radius, face.half_angle)
        want = np.array([_distance_to_face(attrs, p * MM_PER_M) / MM_PER_M
                         for p in points])
        assert got == pytest.approx(want, abs=1e-9)

    def test_a_bolt_cylinder_agrees(self, plate_and_bolt, run_glsl, points):
        """The cylinder arm, on the shank of a real bolt."""
        _plate, bolt = plate_and_bolt
        attrs = _attrs(bolt, 'ShankBody.lateral')
        assert attrs['kind'] == 'cylinder'
        face = fh.face_highlight(attrs)
        got = run_glsl(points, face.kind, face.origin, face.axis,
                       face.radius, face.half_angle)
        want = np.array([_distance_to_face(attrs, p * MM_PER_M) / MM_PER_M
                         for p in points])
        assert got == pytest.approx(want, abs=1e-9)

    def test_the_cone_arm_agrees(self, run_glsl, points):
        """bolt_stack has no cone, and the arm still has to be right:
        the starfighter has fifteen, and a cone read as a cylinder
        matches nothing at all rather than failing loudly."""
        attrs = {'kind': 'cone', 'apex': (0.0, 0.0, 40.0),
                 'axis': (0.0, 0.0, -1.0), 'half_angle': 0.35}
        face = fh.face_highlight(attrs)
        got = run_glsl(points, face.kind, face.origin, face.axis,
                       face.radius, face.half_angle)
        want = np.array([_distance_to_face(attrs, p * MM_PER_M) / MM_PER_M
                         for p in points])
        assert got == pytest.approx(want, abs=1e-9)

    def test_no_face_is_beyond_every_plausible_tolerance(self, run_glsl,
                                                         points):
        """The Python reference says ``inf`` and the GLSL says 1e9,
        because the evaluable subset has no infinity. Both mean the same
        thing — nothing is on a face that was never set — and 1e9 metres
        is not a number any tolerance reaches."""
        got = run_glsl(points, fh.KIND_NONE, (0, 0, 0), (0, 0, 1))
        assert np.all(got > 1e8)
        assert fh.distance_to_surface(None, points[0]) == float('inf')

    def test_the_python_reference_agrees_with_itself_in_metres(
            self, plate_and_bolt):
        """`distance_to_surface` is the metre-space twin of
        `_distance_to_face`; the mm/m boundary is the one place this
        could go quietly wrong by a factor of a thousand."""
        plate, _bolt = plate_and_bolt
        attrs = _attrs(plate, 'PlateBody.top')
        face = fh.face_highlight(attrs)
        p = np.array([0.01, -0.02, 0.03])
        assert fh.distance_to_surface(face, p) == pytest.approx(
            _distance_to_face(attrs, p * MM_PER_M) / MM_PER_M, abs=1e-12)


# ── local to world ───────────────────────────────────────────────────────────

def _rigid(angle=0.0, offset=(0.0, 0.0, 0.0)):
    c, s = math.cos(angle), math.sin(angle)
    m = np.eye(4)
    m[:3, :3] = [[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]]
    m[:3, 3] = offset
    return m


class TestGeometryReachesWorldCoordinates:
    """The shader tests the world hit point it already has, so the
    geometry is moved to world here rather than the instance's inverse
    transform being uploaded. That is only sound because the transform is
    rigid — which is checked rather than assumed."""

    def test_a_plane_is_rotated_and_translated(self):
        attrs = {'kind': 'plane', 'point': (0.0, 0.0, 10.0),
                 'normal': (0.0, 0.0, 1.0)}
        face = fh.face_highlight(attrs, _rigid(math.pi / 2, (1.0, 2.0, 3.0)))
        assert face.origin == pytest.approx((1.0, 2.0, 3.01))
        assert face.axis == pytest.approx((0.0, 0.0, 1.0))

    def test_a_normal_is_rotated_but_not_translated(self):
        attrs = {'kind': 'plane', 'point': (0.0, 0.0, 0.0),
                 'normal': (1.0, 0.0, 0.0)}
        face = fh.face_highlight(attrs, _rigid(math.pi / 2, (5.0, 5.0, 5.0)))
        assert face.axis == pytest.approx((0.0, 1.0, 0.0), abs=1e-12)

    def test_millimetres_become_metres(self):
        attrs = {'kind': 'cylinder', 'point': (100.0, 0.0, 0.0),
                 'axis': (0.0, 0.0, 1.0), 'radius': 25.0}
        face = fh.face_highlight(attrs)
        assert face.origin == pytest.approx((0.1, 0.0, 0.0))
        assert face.radius == pytest.approx(0.025)

    def test_a_half_angle_is_not_a_length_and_is_not_scaled(self):
        attrs = {'kind': 'cone', 'apex': (0.0, 0.0, 50.0),
                 'axis': (0.0, 0.0, -1.0), 'half_angle': 0.5}
        face = fh.face_highlight(attrs, _rigid(0.7, (1.0, 0.0, 0.0)))
        assert face.half_angle == pytest.approx(0.5)

    def test_the_axis_comes_back_unit_length(self):
        attrs = {'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
                 'axis': (0.0, 0.0, 7.0), 'radius': 3.0}
        face = fh.face_highlight(attrs)
        assert np.linalg.norm(face.axis) == pytest.approx(1.0)

    def test_a_real_faces_geometry_moves_with_its_instance(self,
                                                           plate_and_bolt):
        """On real ``expected_attrs``, not a hand-written dict.

        bolt_stack's own plate transforms are near-identity — the mate
        put the plates coincident — so the instance transform is
        composed with a further rotation and offset here. Otherwise this
        test would pass on a function that ignored the transform
        entirely, which is exactly the mistake it exists to catch.
        """
        plate, _bolt = plate_and_bolt
        attrs = _attrs(plate, 'PlateBody.top')
        extra = _rigid(0.6, (0.4, -0.2, 0.05))
        combined = extra @ np.asarray(plate.transform, dtype=np.float64)

        local = fh.face_highlight(attrs, plate.transform)
        world = fh.face_highlight(attrs, combined)
        assert local is not None and world is not None

        expected = (extra[:3, :3] @ np.asarray(local.origin)) + extra[:3, 3]
        assert np.asarray(world.origin) == pytest.approx(expected, abs=1e-12)
        assert np.asarray(world.axis) == pytest.approx(
            extra[:3, :3] @ np.asarray(local.axis), abs=1e-12)
        # And it really did move, so the assertion above is not vacuous.
        assert np.linalg.norm(
            np.asarray(world.origin) - np.asarray(local.origin)) > 0.1


class TestItRefusesRatherThanDrawingSomethingWrong:
    """Every refusal below means "no face uniforms", which means the
    whole-instance emphasis — the behaviour this improves on. None of
    them is an error, and a click must not fail because a highlight
    could not be drawn."""

    def test_a_scaled_transform_is_refused(self):
        m = np.eye(4)
        m[0, 0] = 2.0
        attrs = {'kind': 'plane', 'point': (0.0, 0.0, 0.0),
                 'normal': (0.0, 0.0, 1.0)}
        assert fh.face_highlight(attrs, m) is None
        assert not fh.is_rigid(m)

    def test_a_one_percent_scale_is_caught(self):
        """Not a rounding wobble: a cylinder under it would be
        highlighted at the wrong radius, quietly."""
        m = np.eye(4) * 1.01
        m[3, 3] = 1.0
        assert not fh.is_rigid(m)

    def test_a_reflection_is_refused(self):
        m = np.eye(4)
        m[2, 2] = -1.0
        assert not fh.is_rigid(m)

    def test_float_error_in_a_rotation_is_not_refused(self):
        m = _rigid(0.3) @ _rigid(-0.1) @ _rigid(1.7)
        assert fh.is_rigid(m)

    @pytest.mark.parametrize('attrs', [
        None,
        {},
        {'kind': 'unknown'},
        {'kind': 'nonexistent'},
        {'kind': 'plane'},                                   # no point
        {'kind': 'plane', 'point': (0, 0, 0)},               # no normal
        {'kind': 'plane', 'point': (0, 0, 0), 'normal': (0, 0, 0)},
        {'kind': 'cylinder', 'point': (0, 0, 0), 'axis': (0, 0, 1)},
        {'kind': 'cone', 'axis': (0, 0, 1), 'half_angle': 0.3},
    ])
    def test_unplaceable_geometry_is_none_not_an_exception(self, attrs):
        assert fh.face_highlight(attrs) is None

    def test_a_non_4x4_transform_is_not_rigid(self):
        assert not fh.is_rigid(np.eye(3))


# ── the band ─────────────────────────────────────────────────────────────────

class TestTheTolerance:

    def test_it_is_never_thinner_than_the_pick_could_resolve(self):
        """A band thinner than the pick's own tolerance would emphasise
        less than was actually matched."""
        assert fh.tolerance_m(1e-9) == pytest.approx(DEFAULT_TOLERANCE_M)
        assert fh.tolerance_m(0.0) == pytest.approx(DEFAULT_TOLERANCE_M)

    def test_it_grows_with_the_camera_distance(self):
        """The depth arriving from the pick is quantised to
        t_scale/65535, so far away the band has to widen or it would
        flicker along the face as the camera moves."""
        near = fh.tolerance_m(0.5)
        far = fh.tolerance_m(500.0)
        assert far > near

    def test_it_is_a_few_quantisation_steps(self):
        t_scale = 500.0
        assert fh.tolerance_m(t_scale) == pytest.approx(
            fh.TOLERANCE_DEPTH_STEPS * t_scale / 65535.0)

    def test_a_negative_scale_does_not_produce_a_negative_band(self):
        assert fh.tolerance_m(-1.0) == pytest.approx(DEFAULT_TOLERANCE_M)


# ── the shader wiring ────────────────────────────────────────────────────────
#
# Against the class and the template, not a live widget: QOpenGLWidget's
# constructor aborts under QT_QPA_PLATFORM=offscreen, which is how the
# hardware job runs. Same convention as tests/test_gpu_face_pick.py.

from kenforma.ui.gl.shaders import _FRAG_TEMPLATE            # noqa: E402
from kenforma.ui.gl.viewport import KenformaGLViewport       # noqa: E402


class TestTheTemplateCarriesTheTest:

    def test_the_placeholder_is_declared(self):
        assert '{FACE_HIGHLIGHT}' in _FRAG_TEMPLATE

    def test_the_viewport_supplies_it(self):
        """A placeholder the substitution does not fill is a template
        error at compile time, in the middle of a frame."""
        import inspect
        src = inspect.getsource(KenformaGLViewport._rebuild_shader)
        assert "'FACE_HIGHLIGHT'" in src

    def test_the_emitted_block_declares_every_uniform_it_reads(self):
        glsl = fh.face_highlight_glsl()
        for name in ('uHighlightKind', 'uHighlightOrigin', 'uHighlightAxis',
                     'uHighlightRadius', 'uHighlightAngle', 'uHighlightTol'):
            assert f'uniform int   {name};' in glsl \
                or f'uniform vec3  {name};' in glsl \
                or f'uniform float {name};' in glsl

    def test_every_uniform_the_block_declares_is_actually_sent(self):
        """Exercised, not grepped.

        This read the *source* of `_set_highlight_uniforms` for each
        name. That worked while the names were literals and stopped
        meaning anything the moment U2 built them from a slot prefix in
        a loop — the names were still correct and the test still failed,
        which is the wrong way round. So it now runs the method against
        a recording `ul` and compares the set of names it asked for
        against the set the emitted GLSL declares. A uniform added to
        one side and not the other fails whatever either is written in.

        The three `glUniform*` names are *installed* rather than saved
        and swapped, because the module only binds them under
        `_GL_AVAILABLE` — PyQt6 alone is not enough. Reading them with
        `getattr` raised `AttributeError` in the lead's integration
        environment, which has PyQt6 and no PyOpenGL. The alternative
        was to skip there, but nothing this test asserts is a GL fact:
        the uniform names are decided in Python and read out of emitted
        text, so it should run on every tier rather than only the ones
        that happen to carry the driver bindings. `_MISSING` restores
        the absent case by deleting again, so the module is left exactly
        as it was found either way.
        """
        import re

        asked = []

        class _Stub:
            _set_highlight_uniforms = \
                KenformaGLViewport._set_highlight_uniforms
            emphasis_colors = KenformaGLViewport.DEFAULT_EMPHASIS_COLORS
            DEFAULT_EMPHASIS_COLORS = \
                KenformaGLViewport.DEFAULT_EMPHASIS_COLORS
            _highlight_face = None
            _hover_face = None

            def pick_depth_scale(self):
                return 1.0

        import kenforma.ui.gl.viewport as vp
        _MISSING = object()
        sent = {}
        for fn in ('glUniform1i', 'glUniform1f', 'glUniform3f',
                   'glUniform1iv'):
            sent[fn] = getattr(vp, fn, _MISSING)
        try:
            for fn in sent:
                setattr(vp, fn, lambda name, *a: None)
            _Stub()._set_highlight_uniforms(lambda n: asked.append(n) or n)
        finally:
            for fn, original in sent.items():
                if original is _MISSING:
                    delattr(vp, fn)
                else:
                    setattr(vp, fn, original)

        declared = set(re.findall(r'^uniform \w+\s+(u\w+);',
                                  fh.face_highlight_glsl(), re.M))
        assert declared, 'the emitted block declares no uniforms at all'
        missing = declared - set(asked)
        assert not missing, f'{sorted(missing)} declared but never sent'

    def test_the_kind_codes_are_not_written_down_twice(self):
        """The GLSL is formatted from the Python constants, so a
        renumbering cannot leave the shader testing the old codes."""
        glsl = fh.face_highlight_glsl()
        assert f'kind == {fh.KIND_PLANE}' in glsl
        assert f'kind == {fh.KIND_CYLINDER}' in glsl
        assert f'kind == {fh.KIND_CONE}' in glsl

    @pytest.mark.parametrize('point', ['p1', 'p2'])
    def test_both_emphasis_sites_carry_all_three_levels(self, point):
        """The front hit and the back hit seen through a transparent
        instance. U2 lights the picked face, its part and the hovered
        face at once, and doing that at one site only would make a
        selection change appearance when a transparent shell passes in
        front of it.

        Was `offHighlightedFace(pN)` at both sites, when the emphasis was
        one level and the question was "is this point off the face". The
        levels each need their own answer now."""
        assert f'onHighlightedFace({point})' in _FRAG_TEMPLATE
        assert f'onHoveredFace({point})' in _FRAG_TEMPLATE

    def test_the_hover_level_does_not_require_a_selection(self):
        """Pre-selection says what a click WOULD pick, so it has to
        light a part that is not selected. If the hover test were nested
        inside the selected-instance branch it would only ever appear on
        the part already chosen, which is the one place it is least
        useful."""
        body = _FRAG_TEMPLATE.split('if (onHoveredFace(p1))')[0]
        # The last `if (onSelected` before the hover site, if any, must
        # already be closed — i.e. the hover test is not inside it.
        assert 'onHoveredFace(p1)' in _FRAG_TEMPLATE
        assert body.count('if (onSelected') == 0

    def test_with_no_face_the_test_is_false_everywhere(self):
        """Which is what makes this a refinement and not a replacement:
        an assembly nobody has picked a face on renders exactly as
        before."""
        glsl = fh.face_highlight_glsl()
        assert f'uHighlightKind != {fh.KIND_NONE}' in glsl


class TestTheViewportApi:
    """Signatures and behaviour that need no context. The UI seat calls
    `set_highlight_face(result.instance_index, result.face)` straight
    from a `pick_face_at` result, so those two types are what it has to
    accept."""

    def test_the_method_exists_and_takes_an_instance_and_a_face(self):
        import inspect
        sig = inspect.signature(KenformaGLViewport.set_highlight_face)
        assert list(sig.parameters) == ['self', 'instance_idx', 'face']

    def test_clearing_is_its_own_method(self):
        assert callable(KenformaGLViewport.clear_highlight_face)

    def test_a_ready_made_face_is_taken_as_is(self):
        """The `HighlightFace` branch, exercised without a widget by
        binding the method to an object carrying only what it touches."""
        calls = []

        class _Stub:
            set_highlight_face = KenformaGLViewport.set_highlight_face
            # Shared with set_hover_face since U2: one resolver, so
            # the two emphasis levels cannot read the same click
            # differently.
            _resolve_face = KenformaGLViewport._resolve_face
            _highlight_face = None
            _assembly_instances = []

            def set_selected_instance(self, idx):
                calls.append(idx)

            def update(self):
                calls.append('update')

        face = fh.HighlightFace(fh.KIND_PLANE, (0, 0, 0), (0, 0, 1))
        stub = _Stub()
        assert stub.set_highlight_face(3, face) is True
        assert stub._highlight_face is face
        assert calls[0] == 3 and 'update' in calls

    def test_none_goes_back_to_the_whole_instance(self):
        class _Stub:
            set_highlight_face = KenformaGLViewport.set_highlight_face
            # Shared with set_hover_face since U2: one resolver, so
            # the two emphasis levels cannot read the same click
            # differently.
            _resolve_face = KenformaGLViewport._resolve_face
            _highlight_face = fh.HighlightFace(fh.KIND_PLANE, (0, 0, 0),
                                               (0, 0, 1))
            _assembly_instances = []

            def set_selected_instance(self, idx):
                pass

            def update(self):
                pass

        stub = _Stub()
        assert stub.set_highlight_face(1, None) is False
        assert stub._highlight_face is None

    def test_an_unknown_identifier_is_false_not_an_exception(self):
        class _Stub:
            set_highlight_face = KenformaGLViewport.set_highlight_face
            # Shared with set_hover_face since U2: one resolver, so
            # the two emphasis levels cannot read the same click
            # differently.
            _resolve_face = KenformaGLViewport._resolve_face
            _face_attrs = KenformaGLViewport._face_attrs
            _instance_at = KenformaGLViewport._instance_at
            _highlight_face = None
            _assembly_instances = []

            def set_selected_instance(self, idx):
                pass

            def update(self):
                pass

        assert _Stub().set_highlight_face(0, 'Nope.face') is False

    def test_selecting_another_instance_drops_the_face(self):
        """A face belongs to the instance it was resolved on. Carrying it
        across a selection change would confine the emphasis to a surface
        that is not on the new part — which on screen reads as a click
        that did nothing."""
        class _Stub:
            set_selected_instance = KenformaGLViewport.set_selected_instance
            _selected_instance = 0
            _highlight_face = fh.HighlightFace(fh.KIND_PLANE, (0, 0, 0),
                                               (0, 0, 1))
            _assembly_instances = []

            def update(self):
                pass

        stub = _Stub()
        stub.set_selected_instance(4)
        assert stub._highlight_face is None

    def test_reselecting_the_same_instance_keeps_the_face(self):
        """set_highlight_face selects first and sets after, so the drop
        above must not fire on the no-op selection it makes."""
        face = fh.HighlightFace(fh.KIND_PLANE, (0, 0, 0), (0, 0, 1))

        class _Stub:
            set_selected_instance = KenformaGLViewport.set_selected_instance
            _selected_instance = 2
            _highlight_face = face
            _assembly_instances = []

            def update(self):
                pass

        stub = _Stub()
        stub.set_selected_instance(2)
        assert stub._highlight_face is face

    def test_no_face_uniforms_are_a_named_value(self):
        """"Off" is one object, not a convention repeated at each call
        site."""
        assert fh.NO_FACE.kind == fh.KIND_NONE
        assert fh.NO_FACE.uniforms['uHighlightKind'] == 0


# ── a part run has no instance table ─────────────────────────────────────────
#
# The UI seat's row-to-3D answered False in the part editor. Not a bug in
# their call: `set_highlight_face` took an instance index, a part run
# loads no instances, and the shader's emphasis gate is an index match
# against `id1` — which stays -1 in single-part mode because the material
# lookups have no row to read. There was nothing to pass and nothing that
# would have matched if there had been.

class TestAPartRunCanBeHighlighted:

    @staticmethod
    def _stub(part=None, instances=()):
        class _Stub:
            set_highlight_face = KenformaGLViewport.set_highlight_face
            # Shared with set_hover_face since U2: one resolver, so
            # the two emphasis levels cannot read the same click
            # differently.
            _resolve_face = KenformaGLViewport._resolve_face
            _face_attrs = KenformaGLViewport._face_attrs
            _instance_at = KenformaGLViewport._instance_at
            _highlight_face = None
            _assembly_instances = list(instances)
            _part_ref = part
            selected = None

            def set_selected_instance(self, idx):
                self.selected = idx

            def update(self):
                pass

        return _Stub()

    def test_none_selects_index_zero(self):
        """The shader reads 0 as "the loaded part" in single-part mode,
        so None has to land there rather than on -1."""
        stub = self._stub()
        face = fh.HighlightFace(fh.KIND_PLANE, (0, 0, 0), (0, 0, 1))
        assert stub.set_highlight_face(None, face) is True
        assert stub.selected == 0
        assert stub._highlight_face is face

    def test_an_index_still_selects_that_index(self):
        stub = self._stub()
        face = fh.HighlightFace(fh.KIND_PLANE, (0, 0, 0), (0, 0, 1))
        stub.set_highlight_face(3, face)
        assert stub.selected == 3

    def test_no_instance_means_no_transform(self):
        """A part run's local frame is world. `face_highlight` takes None
        for exactly that, so nothing special is needed downstream."""
        assert self._stub()._instance_at(None) is None

    def test_an_out_of_range_index_is_still_none(self):
        assert self._stub()._instance_at(7) is None

    def test_the_faces_come_from_the_loaded_part(self, plate_and_bolt):
        """With no instance to look through, `_face_attrs` has to find
        the part on `_part_ref` or the identifier form is useless in a
        part run — which is the form the UI seat calls."""
        plate, _bolt = plate_and_bolt
        stub = self._stub(part=plate.part)
        stub._face_resolver = KenformaGLViewport._face_resolver.__get__(stub)
        attrs = stub._face_attrs(None, 'PlateBody.top')
        assert attrs is not None and attrs['kind'] == 'plane'

    def test_an_unknown_face_in_a_part_run_is_false_not_a_raise(
            self, plate_and_bolt):
        plate, _bolt = plate_and_bolt
        stub = self._stub(part=plate.part)
        stub._face_resolver = KenformaGLViewport._face_resolver.__get__(stub)
        assert stub.set_highlight_face(None, 'Nope.face') is False

    def test_a_part_run_with_no_part_loaded_is_false(self):
        assert self._stub().set_highlight_face(None, 'Boss1.top') is False


class TestTheShaderGateAdmitsSinglePartMode:

    def test_the_gate_is_named_once(self):
        """Both the condition and the reason live in one place rather
        than being spelled out at each emphasis site."""
        assert 'bool onSelected' in _FRAG_TEMPLATE
        assert _FRAG_TEMPLATE.count('bool onSelected') == 1
        assert 'if (onSelected)' in _FRAG_TEMPLATE

    def test_the_no_face_path_is_still_whole_instance(self):
        """The behaviour that shipped, kept exactly: a click with no
        face resolved lights the whole instance. U2 adds a level, it
        does not replace this one, and a part run has no face to resolve
        at all."""
        block = _FRAG_TEMPLATE.split('if (onSelected)')[1]
        assert 'if (uHighlightKind == 0)' in block[:400]

    def test_assembly_mode_still_matches_on_the_index(self):
        gate = _FRAG_TEMPLATE.split('bool onSelected')[1].split(';')[0]
        assert 'uNumInstances > 0' in gate
        assert 'id1 == uSelectedInstance' in gate

    def test_single_part_mode_tints_the_whole_part_without_a_face(self):
        """Lead #3546 (option a): ``uSelectedInstance == 0`` is enough.

        Requiring a face left ``set_selected_instance(0)`` as a 0 px
        paint — a part run uploads ``uNumInstances == 0`` and the
        click clears ``_highlight_face``. The face arm
        (``uHighlightKind != 0``) is unchanged; it is not this gate.
        """
        gate = _FRAG_TEMPLATE.split('bool onSelected')[1].split(';')[0]
        assert 'uSelectedInstance == 0' in gate
        assert 'uHighlightKind' not in gate

    def test_the_reason_id1_cannot_be_used_is_written_down(self):
        """-1 is not an oversight; the material lookups have no row."""
        assert 'int   id1    = -1' in _FRAG_TEMPLATE


# ── U2: three levels at once, and the pre-selection that is the third ────────

class TestTheThreeEmphasisLevels:
    """Andrew judged the selection experience against SolidWorks and NX:
    a click should mark the picked FACE solid and its PART lighter, both
    at once, and the face under the cursor should get a third, fainter
    tint before any click.

    Before this the shader had one level. A click lit the whole instance,
    and only mate mode lit the face — never both, because the same test
    (`offHighlightedFace`) chose between them.
    """

    def test_the_two_face_slots_are_the_same_description(self):
        """One resolver, one surface test, two prefixes. If the hovered
        face were described differently from the selected one, a hover
        tint would not line up with the selection tint it turns into."""
        face = fh.HighlightFace(fh.KIND_CYLINDER, (1.0, 2.0, 3.0),
                                (0.0, 0.0, 1.0), radius=0.5)
        sel = face.uniforms_for(fh.SELECTED)
        hov = face.uniforms_for(fh.HOVERED)
        assert set(sel) == {'uHighlightKind', 'uHighlightOrigin',
                            'uHighlightAxis', 'uHighlightRadius',
                            'uHighlightAngle'}
        assert set(hov) == {'uHoverKind', 'uHoverOrigin', 'uHoverAxis',
                            'uHoverRadius', 'uHoverAngle'}
        assert list(sel.values()) == list(hov.values())

    def test_the_default_slot_is_the_one_that_shipped(self):
        """`uniforms` kept its meaning, so nothing that already reads it
        has to move."""
        face = fh.HighlightFace(fh.KIND_PLANE, (0, 0, 0), (0, 0, 1))
        assert face.uniforms == face.uniforms_for(fh.SELECTED)

    def test_an_unknown_slot_is_refused(self):
        face = fh.HighlightFace(fh.KIND_PLANE, (0, 0, 0), (0, 0, 1))
        with pytest.raises(ValueError, match='emphasis slot'):
            face.uniforms_for('Preselect')

    def test_on_and_off_are_not_each_other_s_negation(self):
        """The trap in adding `onHighlightedFace` beside the existing
        `offHighlightedFace`: with NO face set, `off` is false
        everywhere — which is what makes the emphasis cover the whole
        instance — and `on` must also be false everywhere, or "nothing
        picked" would light the entire scene."""
        glsl = fh.face_highlight_glsl()
        for name in ('offHighlightedFace', 'onHighlightedFace',
                     'onHoveredFace'):
            body = glsl.split(f'bool {name}(vec3 p)')[1].split('}')[0]
            assert f'!= {fh.KIND_NONE}' in body, (
                f'{name} does not check that a face is set at all')

    def test_the_hover_slot_has_its_own_tolerance(self):
        """Sharing one tolerance uniform would work today, because the
        viewport sends the same value to both. It would also mean a
        later change to one silently moved the other."""
        glsl = fh.face_highlight_glsl()
        assert 'uniform float uHighlightTol;' in glsl
        assert 'uniform float uHoverTol;' in glsl

    def test_all_three_colours_are_uniforms(self):
        """Configurable without a shader change, which is what the UI
        seat asked for."""
        glsl = fh.face_highlight_glsl()
        for name in ('uSelFaceColor', 'uSelPartColor', 'uHoverFaceColor'):
            assert f'uniform vec3  {name};' in glsl

    def test_the_shader_reads_the_colours_rather_than_literals(self):
        """The cyan used to be written into the shading path three
        times. A configurable colour that some sites ignore is worse
        than a hard-coded one, because it looks settable."""
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        emphasis = _FRAG_TEMPLATE.split('Emphasis, three levels')[1]
        assert 'vec3(0.4, 0.85, 1.0)' not in emphasis
        assert 'uSelFaceColor' in emphasis


class TestTheHoverApi:
    """`set_hover_face` / `clear_hover_face`, which the UI seat calls on
    mouse-move."""

    @staticmethod
    def _stub(**attrs):
        class _Stub:
            set_hover_face = KenformaGLViewport.set_hover_face
            clear_hover_face = KenformaGLViewport.clear_hover_face
            _resolve_face = KenformaGLViewport._resolve_face
            _face_attrs = KenformaGLViewport._face_attrs
            _instance_at = KenformaGLViewport._instance_at
            _hover_face = None
            _assembly_instances = []
            _part_ref = None
            selections = []
            updates = 0

            def set_selected_instance(self, idx):
                self.selections.append(idx)

            def update(self):
                self.updates += 1

        stub = _Stub()
        for k, value in attrs.items():
            setattr(stub, k, value)
        return stub

    def test_a_ready_made_face_is_taken_as_is(self):
        face = fh.HighlightFace(fh.KIND_PLANE, (0, 0, 0), (0, 0, 1))
        stub = self._stub()
        assert stub.set_hover_face(3, face) is True
        assert stub._hover_face is face

    def test_it_does_not_move_the_selection(self):
        """The whole difference from set_highlight_face. A cursor
        passing over a part must not select it, and a hover that moved
        the selection would make the two levels impossible to tell
        apart."""
        face = fh.HighlightFace(fh.KIND_PLANE, (0, 0, 0), (0, 0, 1))
        stub = self._stub()
        stub.set_hover_face(3, face)
        assert stub.selections == []

    def test_none_clears_it(self):
        stub = self._stub(_hover_face=fh.HighlightFace(
            fh.KIND_PLANE, (0, 0, 0), (0, 0, 1)))
        assert stub.set_hover_face(1, None) is False
        assert stub._hover_face is None

    def test_clearing_says_whether_there_was_one(self):
        """At mouse-move rate this is the difference between a repaint
        per event and a repaint per change."""
        stub = self._stub()
        assert stub.clear_hover_face() is False
        assert stub.updates == 0
        stub.set_hover_face(0, fh.HighlightFace(fh.KIND_PLANE, (0, 0, 0),
                                                (0, 0, 1)))
        before = stub.updates
        assert stub.clear_hover_face() is True
        assert stub.updates == before + 1

    def test_setting_the_same_face_twice_does_not_repaint(self):
        face = fh.HighlightFace(fh.KIND_PLANE, (0, 0, 0), (0, 0, 1))
        stub = self._stub()
        stub.set_hover_face(0, face)
        before = stub.updates
        assert stub.set_hover_face(0, face) is True
        assert stub.updates == before

    def test_an_unknown_identifier_is_false_not_an_exception(self):
        """It runs on mouse-move. It must not raise."""
        stub = self._stub()
        assert stub.set_hover_face(0, 'Nope.face') is False


class TestTheEmphasisColours:

    @staticmethod
    def _stub():
        class _Stub:
            set_emphasis_colors = KenformaGLViewport.set_emphasis_colors
            emphasis_colors = KenformaGLViewport.emphasis_colors
            DEFAULT_EMPHASIS_COLORS = \
                KenformaGLViewport.DEFAULT_EMPHASIS_COLORS
            _emphasis_colors = None

            def update(self):
                pass

        return _Stub()

    def test_the_default_selected_face_is_the_theme_selection(self):
        from kenforma.ui.theme import current_theme
        assert KenformaGLViewport.DEFAULT_EMPHASIS_COLORS['selected_face'] \
            == pytest.approx(current_theme().rgb01('selection'))

    def test_one_can_be_overridden_without_the_others(self):
        stub = self._stub()
        got = stub.set_emphasis_colors(hover_face=(1.0, 0.0, 0.0))
        assert got['hover_face'] == (1.0, 0.0, 0.0)
        assert got['selected_face'] == pytest.approx(
            KenformaGLViewport.DEFAULT_EMPHASIS_COLORS['selected_face'])

    def test_an_unknown_name_is_refused(self):
        """A colour that does not take is a UI bug that looks like a
        shader bug."""
        with pytest.raises(ValueError, match='unknown emphasis colour'):
            self._stub().set_emphasis_colors(outline=(1, 1, 1))

    def test_multi_face_is_not_a_user_setting(self):
        """Decision 3c named two tints. Multi is derived, not a picker."""
        with pytest.raises(ValueError, match='unknown emphasis colour'):
            self._stub().set_emphasis_colors(multi_face=(1, 1, 1))

    def test_a_wrong_length_is_refused(self):
        with pytest.raises(ValueError, match='three components'):
            self._stub().set_emphasis_colors(hover_face=(1.0, 0.0))

    def test_the_defaults_are_not_mutated_by_an_override(self):
        stub = self._stub()
        stub.set_emphasis_colors(hover_face=(0.1, 0.2, 0.3))
        from kenforma.ui.theme import current_theme
        assert KenformaGLViewport.DEFAULT_EMPHASIS_COLORS['hover_face'] \
            == pytest.approx(current_theme().rgb01('hover'))


class TestMultiTint:
    """Box-select / Ctrl-add of more than one: a derived tint on every
    listed instance, distinct from single-select chrome and from hover.
    """

    @staticmethod
    def _stub():
        class _Stub:
            set_selected_list = KenformaGLViewport.set_selected_list
            set_multi_emphasis = KenformaGLViewport.set_multi_emphasis
            set_selected_instance = KenformaGLViewport.set_selected_instance
            set_selected_instance_count = (
                KenformaGLViewport.set_selected_instance_count)
            _box_selected_instance_count = (
                KenformaGLViewport._box_selected_instance_count)
            _selected_instance = -1
            _selected_instance_count = 0
            _selected_list = []
            _multi_emphasis = False
            _highlight_face = None
            _assembly_instances = []
            updates = 0

            def update(self):
                self.updates += 1

            class partSelected:
                @staticmethod
                def emit(name):
                    pass

        return _Stub()

    def test_the_shader_declares_the_multi_uniforms(self):
        from kenforma.ui.emphasis import MAX_MULTI_SELECTED
        assert f'uniform int   uSelectedList[{MAX_MULTI_SELECTED}]' in \
            _FRAG_TEMPLATE
        assert 'uniform int   uMultiEmphasis' in _FRAG_TEMPLATE
        assert 'uniform vec3  uMultiFaceColor' in _FRAG_TEMPLATE
        assert 'uniform vec3  uMultiPartColor' in _FRAG_TEMPLATE
        assert 'bool instanceOnMultiList(int id)' in _FRAG_TEMPLATE

    def test_single_select_chrome_still_reads_the_selection_tint(self):
        """uMultiEmphasis == 0 keeps today's path. A colour that some
        sites ignore when the list is one is worse than a hard-coded
        one, because it looks settable."""
        block = _FRAG_TEMPLATE.split('} else if (onSelected)')[1]
        assert 'uSelFaceColor' in block
        assert 'uMultiFaceColor' not in block.split('// ── Vignette')[0]

    def test_multi_path_does_not_use_the_hover_tint(self):
        body = _FRAG_TEMPLATE.split('instanceOnMultiList(id1)')[1]
        arm = body.split('} else if (onSelected)')[0]
        assert 'uMultiPartColor' in arm
        assert 'uMultiFaceColor' in arm
        assert 'uHoverFaceColor' not in arm

    @pytest.mark.parametrize('site', ['id1', 'id_back'])
    def test_both_emphasis_sites_consult_the_list(self, site):
        assert f'instanceOnMultiList({site})' in _FRAG_TEMPLATE

    def test_the_list_caps_and_drops_junk(self):
        stub = self._stub()
        stub.set_selected_list([-1, 2, 2, 'x', 0, 4])
        assert stub._selected_list == [2, 0, 4]

    def test_the_list_caps_at_thirty_two(self):
        from kenforma.ui.emphasis import MAX_MULTI_SELECTED
        stub = self._stub()
        stub.set_selected_list(range(40))
        assert stub._selected_list == list(range(MAX_MULTI_SELECTED))

    def test_multi_emphasis_does_not_write_the_filter_count(self):
        """Auto / #533 keys off the count. A multi-face box must not
        flip that to 'many instances'."""
        stub = self._stub()
        stub.set_selected_instance(0)
        stub.set_selected_instance_count(1)
        stub.set_selected_list([0, 1])
        stub.set_multi_emphasis(True)
        assert stub._box_selected_instance_count() == 1
        assert stub._multi_emphasis is True
        assert stub._selected_list == [0, 1]

    def test_clearing_the_tint_clears_the_multi_list(self):
        stub = self._stub()
        stub.set_selected_instance(1)
        stub.set_selected_list([0, 1])
        stub.set_multi_emphasis(True)
        stub.set_selected_instance(-1)
        assert stub._selected_list == []
        assert stub._multi_emphasis is False
