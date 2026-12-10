"""
The section-view half-space clip — GPU seat's half.

The UI seat's #319 asked for one thing from this side: a half-space on
the SDF, two uniforms, and a viewport API to set and clear it. Choosing
the plane, dragging the offset and any write-back are theirs.

Nothing here runs GLSL on a GPU. What it checks is the *field*: the
clipped scene is lifted out of the fragment template, the uniforms are
replaced by literals, and the result is evaluated in numpy through
``kenforma.gpu.glsl_eval`` — so the arithmetic that reaches the screen is
the arithmetic under test, rather than a second copy of it written here.

Two things this is really guarding, both of which look fine in a
screenshot and are wrong:

  * **The clip has to be in the field the normal sees.** If only the
    primary march is clipped, the cut face gets the normal of whatever
    lay behind it and shades as a hole. So every march samples through
    ``scene_clipped`` and a test below counts the call sites.
  * **The normal has to be unit.** ``dot(p, n) - w`` is the exact
    distance to the plane only then; a normal of length two halves the
    field near the cut and a sphere trace steps through it.

The wrapper is ``scene_clipped`` and not ``sdf_clipped`` because it is
not a primitive: it reads uniforms and calls the emitted scene, so it can
have no numpy transcription, and ``tests/test_gpu_glsl_eval.py`` requires
every ``sdf_*`` in the template to have one. That guard caught the first
name.
"""

from __future__ import annotations

import re

import numpy as np
import pytest

from kenforma.gpu.glsl_eval import compile_field
from kenforma.ui.gl import shaders


def _clipped_field(normal, offset, scene='length(p) - 0.05'):
    """The template's own ``scene_clipped``, with the uniforms substituted.

    The substitution is the only liberty taken: ``glsl_eval`` has no
    uniforms, so the plane arrives as literals and the enable flag as a
    constant comparison. Everything else is the source that compiles into
    the shader, including the ``max`` that does the work. The scene under
    it is renamed so that the field ``glsl_eval`` evaluates is the
    *clipped* one — evaluating the raw scene and calling it clipped is
    the way this helper can quietly test nothing at all.
    """
    source = re.search(r'^float scene_clipped\(vec3 p\) \{.*?^\}',
                       shaders._FRAG_TEMPLATE, re.M | re.S)
    assert source, 'scene_clipped is not in the fragment template'
    nx, ny, nz = (float(c) for c in normal)
    body = (source.group(0)
            .replace('sdf_scene(p)', 'scene_raw(p)')
            .replace('uClipEnabled != 0',
                     '1 > 0' if offset is not None else '0 > 1')
            .replace('uClipPlane.xyz', f'vec3({nx}, {ny}, {nz})')
            .replace('uClipPlane.w', f'{float(offset or 0.0)}'))
    assert 'scene_raw(p)' in body and 'max(' in body
    return compile_field(
        f'float scene_raw(vec3 p) {{ float d1 = {scene}; return d1; }}\n'
        + body + '\n'
        'float sdf_scene(vec3 p) { float d1 = scene_clipped(p); return d1; }')


class TestTheUniformsAndTheCallSites:
    """Surface, on the emitted GLSL. Cheap, and it is what breaks when
    someone adds a sixth march and calls sdf_scene from it."""

    def test_both_uniforms_are_declared(self):
        assert re.search(r'^uniform vec4\s+uClipPlane;', shaders._FRAG_TEMPLATE,
                         re.M)
        assert re.search(r'^uniform int\s+uClipEnabled;', shaders._FRAG_TEMPLATE,
                         re.M)

    def test_the_wrapper_intersects_the_half_space(self):
        source = re.search(r'^float scene_clipped\(vec3 p\) \{.*?^\}',
                           shaders._FRAG_TEMPLATE, re.M | re.S).group(0)
        assert 'max(d, dot(p, uClipPlane.xyz) - uClipPlane.w)' in source
        assert 'uClipEnabled != 0' in source

    def test_every_march_samples_through_the_wrapper(self):
        """Marches sample the wrapper. The cap test and the in-plane
        outline are the only other unclipped samples below it."""
        tpl = shaders._FRAG_TEMPLATE
        below = tpl[tpl.index('float scene_clipped(vec3 p) {'):]
        # scene_clipped itself, plus the cap test (plane term versus the
        # raw field). The cap outline also samples the unclipped field:
        # the in-plane distance to the solid, which a push along the
        # plane normal cannot see inside a thin wall. Marches, normals,
        # AO and shadow stay on the wrapper.
        cap = below.split('bool onSectionCap', 1)[1].split(
            'vec3 sectionCapNormal', 1)[0]
        assert 'sdf_scene(p)' in cap
        wrapper = below.split('float scene_clipped', 1)[1].split('\n}', 1)[0]
        assert wrapper.count('sdf_scene(') == 1
        planar = below.split('float capPlanarDistance', 1)[1].split(
            'float capOutlineCoverage', 1)[0]
        assert planar.count('sdf_scene(') == 7
        outside = below.count('sdf_scene(') - wrapper.count('sdf_scene(')
        assert outside == cap.count('sdf_scene(') + planar.count('sdf_scene(')
        for caller in ('march_counted', 'calcNormal', 'calcAO', 'softShadow',
                       'marchThroughTransparent'):
            assert caller in below, f'{caller} moved above the wrapper'


class TestTheClippedFieldIsStillAField:
    """A sphere tracer's one requirement is that the value never
    overstates the distance. `max` of two lower bounds is a lower bound,
    so this holds by construction — which is worth an assertion,
    because it is the reason a half-space may be applied this way at
    all and not, say, by discarding fragments."""

    SPHERE_R = 0.05

    @staticmethod
    def _points(n=4000, seed=3):
        return np.random.default_rng(seed).uniform(-0.12, 0.12, size=(n, 3))

    def test_it_matches_the_intersection_it_claims_to_be(self):
        n, w = (0.0, 0.0, 1.0), 0.01
        field = _clipped_field(n, w)
        p = self._points()
        got = field(p)
        want = np.maximum(np.linalg.norm(p, axis=1) - self.SPHERE_R,
                          p @ np.asarray(n) - w)
        assert np.abs(got - want).max() == 0.0

    def test_nothing_is_solid_on_the_far_side_of_the_plane(self):
        n, w = (0.0, 0.0, 1.0), 0.0
        field = _clipped_field(n, w)
        p = self._points()
        removed = p[:, 2] > w
        assert removed.any()
        assert (field(p)[removed] > 0.0).all()

    def test_the_kept_half_is_untouched(self):
        n, w = (0.0, 0.0, 1.0), 0.0
        clipped = _clipped_field(n, w)
        plain = _clipped_field(n, None)
        p = self._points()
        deep = p[:, 2] < w - 0.03      # far enough in that the plane cannot bind
        assert deep.any()
        assert np.abs(clipped(p)[deep] - plain(p)[deep]).max() == 0.0

    def test_it_never_overstates_the_distance(self):
        """The licence for marching through it at all."""
        n, w = (0.4, -0.5, 0.766), 0.005
        n = tuple(np.asarray(n) / np.linalg.norm(n))
        field = _clipped_field(n, w)
        p = self._points(seed=8)
        exact = np.maximum(np.linalg.norm(p, axis=1) - self.SPHERE_R,
                           p @ np.asarray(n) - w)
        assert (field(p) <= exact + 1e-12).all()

    def test_it_is_one_lipschitz(self):
        """A unit normal keeps it so. This is the assertion that fails if
        the shader is ever handed an unnormalised plane."""
        n, w = (0.0, 1.0, 0.0), 0.0
        field = _clipped_field(n, w)
        rng = np.random.default_rng(12)
        a = rng.uniform(-0.12, 0.12, size=(6000, 3))
        step = rng.normal(scale=0.004, size=a.shape)
        b = a + step
        ratio = (np.abs(field(a) - field(b))
                 / np.maximum(np.linalg.norm(step, axis=1), 1e-12))
        assert ratio.max() <= 1.0 + 1e-9

    def test_a_normal_of_length_two_would_not_be(self):
        """Why set_clip_plane normalises rather than trusting its caller:
        the same field with a doubled normal is 2-Lipschitz where the
        plane binds, and a sphere trace steps through it."""
        field = _clipped_field((0.0, 2.0, 0.0), 0.0)
        rng = np.random.default_rng(13)
        # Well outside the sphere and well above the plane, so `max`
        # picks the plane term and the step is along its normal.
        a = np.stack([rng.uniform(-0.02, 0.02, 2000),
                      rng.uniform(0.08, 0.14, 2000),
                      rng.uniform(-0.02, 0.02, 2000)], axis=1)
        step = np.zeros_like(a)
        step[:, 1] = 0.004
        ratio = (np.abs(field(a) - field(a + step)) / 0.004)
        assert ratio.max() == pytest.approx(2.0, abs=1e-6)


class TestTheViewportContract:
    """The API the UI seat calls, exercised without a GL context — which
    is also the state a section gesture can arrive in, and the reason it
    returns False rather than raising."""

    class Bare:
        """A stand-in with the attributes the two methods read. A real
        widget offscreen has no context and answers False to everything,
        so it would make every assertion below pass for the wrong
        reason."""

        def __init__(self, program=object(), error=None, valid=True):
            self._program = program
            self._error = error
            self._valid = valid
            self._clip_plane = None
            self.updates = 0

        def isValid(self):
            return self._valid

        def update(self):
            self.updates += 1

    @staticmethod
    def _api():
        from kenforma.ui.gl.viewport import KenformaGLViewport
        return (KenformaGLViewport.set_clip_plane,
                KenformaGLViewport.clear_clip_plane)

    def test_it_normalises_the_normal(self):
        set_clip_plane, _ = self._api()
        w = self.Bare()
        assert set_clip_plane(w, (0.0, 0.0, 5.0), 0.02) is True
        assert w._clip_plane == pytest.approx((0.0, 0.0, 1.0, 0.02))

    def test_a_zero_normal_is_refused_and_changes_nothing(self):
        set_clip_plane, _ = self._api()
        w = self.Bare()
        assert set_clip_plane(w, (0.0, 0.0, 0.0), 0.02) is False
        assert w._clip_plane is None
        assert w.updates == 0

    @pytest.mark.parametrize('normal,offset', [
        ((float('nan'), 0.0, 1.0), 0.0),
        ((0.0, 0.0, 1.0), float('inf')),
        ((0.0, 1.0), 0.0),
    ])
    def test_a_plane_that_is_not_one_is_refused(self, normal, offset):
        set_clip_plane, _ = self._api()
        w = self.Bare()
        assert set_clip_plane(w, normal, offset) is False
        assert w._clip_plane is None

    def test_no_context_is_false_and_not_an_error(self):
        set_clip_plane, _ = self._api()
        for kwargs in ({'program': None}, {'error': 'boom'},
                       {'valid': False}):
            w = self.Bare(**kwargs)
            assert set_clip_plane(w, (0.0, 0.0, 1.0), 0.0) is False
            assert w._clip_plane is None

    def test_clearing_says_whether_there_was_one(self):
        set_clip_plane, clear_clip_plane = self._api()
        w = self.Bare()
        assert clear_clip_plane(w) is False
        set_clip_plane(w, (1.0, 0.0, 0.0), 0.0)
        assert clear_clip_plane(w) is True
        assert w._clip_plane is None

    def test_setting_the_same_plane_twice_does_not_repaint(self):
        set_clip_plane, _ = self._api()
        w = self.Bare()
        set_clip_plane(w, (0.0, 0.0, 2.0), 0.01)
        after = w.updates
        assert set_clip_plane(w, (0.0, 0.0, 1.0), 0.01) is True
        assert w.updates == after
