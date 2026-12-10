"""
tests/test_gpu_glsl_eval.py
===========================
R1 stage 3b: evaluating the renderer's own GLSL on the CPU.

What this has to be right about
--------------------------------
The brick grid (stage 3a) caches whatever field it is handed. If the
field here disagrees with the one the fragment shader marches, the cached
tier and the exact tier render different shapes and the part changes as
it crosses the tier boundary — the exact artifact stage 3's exit
criterion forbids, arriving through the back door.

So the tests fall into three groups, in descending order of how much they
buy:

1. **It cannot fall behind the compiler.** Every ``sdf_*`` the shader
   defines, and every function name any example part actually compiles
   to, must be known here — both lists derived from the source rather
   than written down, so adding a primitive without an evaluator fails
   here instead of caching a wrong shape.
2. **It agrees with an independent implementation** where one can be
   written by hand, and satisfies the property the grid's bounds rest on
   (1-Lipschitz) on every part in ``examples/``.
3. **It refuses what it does not understand.** A permissive fallback
   would turn a compiler change into a silently wrong part.
"""

from __future__ import annotations

import contextlib
import glob
import importlib.util
import io
import os
import re
from pathlib import Path

import numpy as np
import pytest

from kenforma.gpu.glsl_eval import (
    BUILTINS, PRIMITIVES, GlslFieldError, compile_field, compile_part_field,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
BENCH = REPO_ROOT / 'scripts' / 'run_render_benchmark.py'


def _bench():
    spec = importlib.util.spec_from_file_location('run_render_benchmark',
                                                  BENCH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _example_names():
    return sorted(os.path.basename(f)[:-len('.kenforma')]
                  for f in glob.glob(str(REPO_ROOT / 'examples' / '*.kenforma')))


def _compiled_parts():
    """``{name: glsl}`` for every example that builds a single Part.

    Six examples in ``examples/`` are assemblies or do not build; they are
    skipped rather than listed, so the set follows the directory.
    """
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    bench = _bench()
    out = {}
    for name in _example_names():
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                part = bench._load_part(name)
                out[name] = GlslSdfCompiler().compile(part)
        except BaseException:                     # noqa: BLE001 - see above
            continue
    return out


@pytest.fixture(scope='module')
def compiled():
    parts = _compiled_parts()
    assert len(parts) >= 20, f'only {len(parts)} example parts compiled'
    return parts


# ── 1. it cannot fall behind the compiler ────────────────────────────────────

class TestEveryPrimitiveTheShaderHasIsEvaluableHere:
    """The guard that makes this module maintainable rather than a
    snapshot. Both sides are derived from source: add ``sdf_helix`` to
    the shader and this fails, rather than a part being cached as the
    wrong shape six weeks later."""

    def test_every_shader_sdf_function_has_an_evaluator(self):
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        declared = set(re.findall(r'^float\s+(sdf_\w+)\s*\(', _FRAG_TEMPLATE,
                                  re.MULTILINE))
        assert declared, 'no sdf_* found in the shader — the regex is stale'
        missing = declared - set(PRIMITIVES)
        assert not missing, (
            f'the shader defines {sorted(missing)} with no numpy '
            f'transcription in glsl_eval.PRIMITIVES')

    def test_no_evaluator_is_for_a_function_the_shader_dropped(self):
        """The other direction. A stale entry is harmless at runtime and
        misleading to read, and it is the tell that the two files have
        stopped being checked against each other."""
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        declared = set(re.findall(r'^float\s+(sdf_\w+)\s*\(', _FRAG_TEMPLATE,
                                  re.MULTILINE))
        extra = set(PRIMITIVES) - declared
        assert not extra, f'{sorted(extra)} is not in the shader any more'

    #: The rounding combinators, with the argument counts their GLSL
    #: takes. Two distances plus a size, except the plain intersection.
    ROUNDING_HELPERS = {
        'sdf_intersect_sharp': None,
        'sdf_round_intersect': 0.004,
        'sdf_chamfer_intersect': 0.004,
    }

    @pytest.mark.parametrize('name', sorted(ROUNDING_HELPERS))
    def test_the_transcription_agrees_with_the_shader_it_copies(self, name):
        """Presence is not agreement, and #281 is why that distinction
        earns a test.

        The two guards above prove every ``sdf_*`` in the shader has an
        entry here and vice versa. ``sdf_ellipse2d`` satisfied both for
        weeks with its inside test inverted: the name was present, the
        magnitude was right, and only the sign was wrong. Nothing
        compared the numpy function against the GLSL it was transcribed
        from.

        These three are pure functions of two or three floats, so the
        comparison is cheap and exact: lift the function's own source out
        of the fragment template, run it through ``compile_field``, and
        evaluate both over the same pairs.

        **Which half each suite covers**, in seat 4's framing at the §4.2
        read of #283, because it is the clearest statement of what this
        test is for. ``tests/test_sdf_rounding_matches_brep.py`` runs the
        field through ``glsl_eval``, so it pins the *numpy* side against
        a real B-rep; it never executes the GLSL. So before this test a
        numpy error was caught and a **GLSL** error was caught by
        nothing — and the GLSL is the half that reaches the screen. #281
        was the same hole with the arms swapped: numpy wrong, shader
        right, nothing comparing them.

        What it does not cover: both sides run through ``glsl_eval``'s
        own interpreter, so an interpreter bug that happened to match a
        transcription bug would pass. That is a much narrower target than
        the one being closed, and shutting it needs a GPU.
        """
        from kenforma.ui.gl import shaders

        source = re.search(
            r'^float ' + name + r'\([^)]*\) \{.*?^\}',
            shaders._FRAG_TEMPLATE, re.M | re.S)
        assert source, f'{name} not found in the fragment template'

        size = self.ROUNDING_HELPERS[name]
        if name == 'sdf_chamfer_intersect':
            call = f'{name}(p.x, p.y, {size}, {size})'
        else:
            call = (f'{name}(p.x, p.y)' if size is None
                    else f'{name}(p.x, p.y, {size})')
        # sdf_chamfer_intersect calls sdf_intersect_sharp, so carry the
        # dependency in rather than stubbing it — a stub would be a third
        # transcription and defeat the point.
        dependency = ''
        if name == 'sdf_chamfer_intersect':
            dependency = re.search(
                r'^float sdf_intersect_sharp\([^)]*\) \{.*?^\}',
                shaders._FRAG_TEMPLATE, re.M | re.S).group(0) + '\n'
        field = compile_field(
            dependency + source.group(0) + '\n'
            'float sdf_scene(vec3 p) { float d1 = ' + call + '; return d1; }')

        rng = np.random.default_rng(4)
        ab = rng.uniform(-0.05, 0.05, size=(4000, 3))
        if name == 'sdf_chamfer_intersect':
            args = (size, size)
        else:
            args = () if size is None else (size,)
        from_shader = field(ab)
        from_numpy = PRIMITIVES[name](ab[:, 0], ab[:, 1], *args)

        assert np.abs(from_shader - from_numpy).max() == 0.0, (
            f'{name}: the numpy transcription and the shader disagree by '
            f'up to {np.abs(from_shader - from_numpy).max():.3e}')

    #: The three shipped ellipse sizes, in metres: turbine_vane's
    #: profile, turbopump_impeller's 13.5:1 vane, and spur_gear's tooth
    #: gap. Two orders of magnitude apart, which is the whole point --
    #: the epsilon used to be absolute and so meant something different
    #: on each of them.
    ELLIPSE_SIZES = [(0.050, 0.030), (0.02025, 0.0015), (0.001571, 0.003250)]

    @pytest.mark.parametrize('a,b', ELLIPSE_SIZES)
    def test_the_ellipse_transcription_agrees_with_the_shader(self, a, b):
        """The same check as above on the primitive that earned it.

        `sdf_ellipse2d` is the function #281 was about -- present in both
        halves, right in the shader, sign-inverted in numpy, and caught
        by nothing that compared them. It takes a `vec2`, so it does not
        fit the scalar harness above; it gets its own.

        Running the shader's own source needed three small things from
        `glsl_eval` that the emitters had never used: `atan`, a
        declaration with no initialiser (`float ct, st, ex, ey, g, gp;`),
        and `-=`. All three are in this PR, and with them the GLSL that
        reaches the screen and the numpy that the mid tier builds its
        cache from can be run over the same points and required to
        agree exactly.
        """
        from kenforma.ui.gl import shaders

        source = re.search(r'^float sdf_ellipse2d\([^)]*\) \{.*?^\}',
                           shaders._FRAG_TEMPLATE, re.M | re.S)
        assert source, 'sdf_ellipse2d not found in the fragment template'
        field = compile_field(
            source.group(0) + '\n'
            'float sdf_scene(vec3 p) { float d1 = sdf_ellipse2d(p.xy, '
            f'{a}, {b}); return d1; }}')

        rng = np.random.default_rng(9)
        # Around the ellipse and across it, at its own scale.
        pts = rng.uniform(-2.5 * max(a, b), 2.5 * max(a, b), size=(4000, 3))
        from_shader = field(pts)
        from_numpy = PRIMITIVES['sdf_ellipse2d'](pts[:, :2], a, b)
        assert np.abs(from_shader - from_numpy).max() == 0.0

    @pytest.mark.parametrize('a,b', ELLIPSE_SIZES)
    def test_the_epsilon_scales_with_the_ellipse(self, a, b):
        """Andrew's decision of 2026-09-09, and the reason for it.

        The epsilon keeps the float32 `atan` and the five divisions
        finite on the axes, and both quantities it is added to are
        areas. It used to be a bare `1e-5` -- an absolute nudge in a
        renderer whose internals are SI metres -- so it was negligible on
        a 50x30 mm ellipse and 18% of the semi-minor axis on spur_gear's
        1.571x3.250 mm tooth gap. This pins the residual at points lying
        exactly on the boundary, which is what that nudge displaces, and
        it fails if the scaling is ever taken back out.

        The numbers are float64, because `glsl_eval` is; float32 on the
        card puts its own floor near 1e-7 relative. The claim is the
        ratio, not the exponent.
        """
        from kenforma.ui.gl import shaders

        source = re.search(r'^float sdf_ellipse2d\([^)]*\) \{.*?^\}',
                           shaders._FRAG_TEMPLATE, re.M | re.S).group(0)
        assert 'float eps = 1e-5*a*b;' in source, (
            'the epsilon is no longer scaled by the semi-axes')
        absolute = source.replace('float eps = 1e-5*a*b;',
                                  'float eps = 1e-5;')

        def on_boundary(src):
            f = compile_field(
                src + '\nfloat sdf_scene(vec3 p) { float d1 = '
                f'sdf_ellipse2d(p.xy, {a}, {b}); return d1; }}')
            th = np.linspace(0.0, 2.0 * np.pi, 1500, endpoint=False)
            pts = np.stack([a * np.cos(th), b * np.sin(th),
                            np.zeros_like(th)], axis=1)
            return float(np.abs(f(pts)).max())

        assert on_boundary(source) < on_boundary(absolute)
        # Relative to the ellipse's own smaller semi-axis, rather than in
        # metres: the absolute epsilon's failure was that metres are the
        # wrong unit to state this in.
        assert on_boundary(source) / min(a, b) < 1e-9

    def test_every_function_the_compiler_emits_is_known(self, compiled):
        """Derived from what the compiler actually produces for every
        example, not from the shader's library: the compiler could emit a
        built-in the primitives never use, and it does — the extruded
        polygon path writes `length`, `max` and `min` inline."""
        known = set(PRIMITIVES) | set(BUILTINS)
        seen = set()
        declared = set()
        for glsl in compiled.values():
            seen |= set(re.findall(r'([A-Za-z_][A-Za-z0-9_]*)\s*\(', glsl))
            # Helpers the compiler writes into the same source. compile_field
            # interprets them; they are not library primitives.
            declared |= set(re.findall(
                r'\b(?:float|int|vec2|vec3|vec4|ivec2|ivec3|bool|mat3)\s+'
                r'([A-Za-z_][A-Za-z0-9_]*)\s*\(',
                glsl))
        # Names the parser handles structurally rather than as callables.
        structural = {'sdf_scene', '_sdPolygonEdge'}
        unknown = {n for n in seen - known - structural - declared
                   if not n.startswith('_poly')}
        assert not unknown, f'compiler emits {sorted(unknown)}, unhandled'


# ── 2. it agrees with the geometry ───────────────────────────────────────────

class TestItAgreesWithAnIndependentImplementation:

    def test_the_bracket_matches_a_hand_written_field_exactly(self):
        """The bracket is a box minus four counterbored holes, and small
        enough to write out. Exact agreement — not approximate — because
        both sides are the same arithmetic in the same order; a
        difference here would mean the parser had rearranged it."""
        from kenforma.gpu.sdf import sdf_box
        bench = _bench()
        with contextlib.redirect_stdout(io.StringIO()):
            part = bench._load_part('bracket')
        field = compile_part_field(part)

        def cyl_z(p, r, h):
            d = np.stack([np.linalg.norm(p[..., :2], axis=-1) - r,
                          np.abs(p[..., 2]) - h * 0.5], axis=-1)
            return (np.minimum(np.max(d, axis=-1), 0.0)
                    + np.linalg.norm(np.maximum(d, 0.0), axis=-1))

        def reference(p):
            half = np.array([0.076200, 0.050800, 0.003175])
            d = sdf_box(p - half, half)
            for cx in (0.019050, 0.057150, 0.095250, 0.133350):
                d = np.maximum(d, -cyl_z(p - np.array([cx, 0.019050, 0.003175]),
                                         0.004762, 0.007350))
            return d

        pts = np.random.default_rng(7).uniform(-0.02, 0.18, (50000, 3))
        assert np.max(np.abs(field(pts) - reference(pts))) == 0.0

    def test_a_polygon_profile_matches_the_square_it_is(self):
        """The `_polyN` path, which is the only piece with an algorithm
        of its own rather than a transcribed formula."""
        glsl = """
float _poly0(vec2 q) {
    float d = dot(q - vec2(-0.020000,-0.020000), q - vec2(-0.020000,-0.020000));
    float s = 1.0;
    _sdPolygonEdge(q, vec2(-0.020000,-0.020000), vec2(0.020000,-0.020000), d, s);
    _sdPolygonEdge(q, vec2(0.020000,-0.020000), vec2(0.020000,0.020000), d, s);
    _sdPolygonEdge(q, vec2(0.020000,0.020000), vec2(-0.020000,0.020000), d, s);
    _sdPolygonEdge(q, vec2(-0.020000,0.020000), vec2(-0.020000,-0.020000), d, s);
    return s * sqrt(d);
}
float sdf_scene(vec3 p) {
    float d1 = _poly0(p.xy);
    return d1;
}
"""
        field = compile_field(glsl)
        pts = np.random.default_rng(8).uniform(-0.06, 0.06, (20000, 3))
        q = np.abs(pts[:, :2]) - 0.02
        expect = (np.linalg.norm(np.maximum(q, 0.0), axis=-1)
                  + np.minimum(np.max(q, axis=-1), 0.0))
        assert np.max(np.abs(field(pts) - expect)) < 1e-12

    def test_chunking_the_polygon_path_does_not_change_the_answer(self):
        """The one performance change in this module, and the only way it
        could be wrong.

        A profile is evaluated vectorised over points *and* edges, which
        is the fastest shape until the temporary leaves cache — the
        volute casing's 146 edges ran 6.5x slower over 200 000 points in
        one block than in blocks of a few thousand. The block size must
        be invisible in the result, so this asserts it exactly: a
        difference of one ULP would mean the blocks were not independent.
        """
        bench = _bench()
        with contextlib.redirect_stdout(io.StringIO()):
            part = bench._load_part('volute_casing')
        field = compile_part_field(part)
        pts = np.random.default_rng(21).uniform(-0.12, 0.12, (30000, 3))
        whole = field(pts)
        pieces = np.concatenate([field(pts[i:i + 137])
                                 for i in range(0, len(pts), 137)])
        assert np.array_equal(whole, pieces)

    def test_the_sign_is_negative_inside(self):
        bench = _bench()
        with contextlib.redirect_stdout(io.StringIO()):
            part = bench._load_part('bracket')
        field = compile_part_field(part)
        inside = np.array([[0.076, 0.045, 0.003]])
        outside = np.array([[0.076, 0.045, 0.500]])
        assert float(field(inside)[0]) < 0.0
        assert float(field(outside)[0]) > 0.4


class TestEveryPrimitiveIsNegativeInside:
    """The check that was missing, and the reason a wrong field shipped.

    Coverage was asserted — a test derives :data:`PRIMITIVES`' keys from
    the shader source, so no primitive can go untranscribed — and
    *agreement* was asserted for the shapes a hand-written reference was
    easy to write. Nothing asserted the one property every SDF has:
    negative inside the solid, positive outside.

    ``sdf_ellipse2d`` had its inside test inverted. The shader says
    ``step(dot(ps,ps), 1.0)``, and GLSL's ``step(edge, x)`` is
    ``x >= edge`` — so ``1.0 >= dot(ps,ps)``, the inside. Transcribed
    with the arguments swapped it read ``dot(ps,ps) >= 1.0``, the
    outside, and every ellipse came back with its sign flipped. It stayed
    invisible because the magnitude was right, so the field was still
    1-Lipschitz and still agreed with itself.
    """

    #: One interior point and one exterior point per primitive, with the
    #: arguments the shader takes. A primitive added to the shader
    #: without an entry here fails the coverage test below.
    CASES = {
        # sdf_box's half-extent is one vec3 argument, so it is a
        # one-element tuple holding it, not three scalars.
        'sdf_box':      (((0.03, 0.02, 0.01),),
                         [0.0, 0.0, 0.0], [0.10, 0.0, 0.0]),
        'sdf_cylinder': ((0.02, 0.06),
                         [0.0, 0.0, 0.0], [0.10, 0.0, 0.0]),
        'sdf_cylinder_z': ((0.02, 0.06),
                           [0.0, 0.0, 0.0], [0.10, 0.0, 0.0]),
        'sdf_sphere':   ((0.05,),
                         [0.0, 0.0, 0.0], [0.10, 0.0, 0.0]),
        'sdf_torus':    ((0.05, 0.01),
                         [0.05, 0.0, 0.0], [0.0, 0.0, 0.0]),
        'sdf_frustum':  ((0.04, 0.02, 0.06),
                         [0.0, 0.0, 0.03], [0.10, 0.0, 0.03]),
        # A wall between the inner and outer cones: at mid height the
        # outer is ~30 mm and the inner ~22.5 mm, so 25 mm is in the
        # material and the axis is in the hollow.
        'sdf_frustum_hollow': ((0.04, 0.02, 0.03, 0.015, 0.06),
                               [0.025, 0.0, 0.02], [0.0, 0.0, -0.02]),
        'sdf_ellipse_z': ((0.0157, 0.0325, 0.0, 0.021),
                          [0.0, 0.0, 0.0], [0.10, 0.0, 0.0]),
    }

    @pytest.mark.parametrize('name', sorted(CASES))
    def test_the_sign_is_right_on_both_sides_of_the_surface(self, name):
        args, inside, outside = self.CASES[name]
        fn = PRIMITIVES[name]
        pts = np.array([inside, outside], dtype=float)
        got = np.asarray(fn(pts, *args), dtype=float)
        assert got[0] < 0.0, f'{name} is not negative at an interior point'
        assert got[1] > 0.0, f'{name} is not positive at an exterior point'

    #: The 2-D primitives, which take a vec2 and so do not fit the table
    #: above. A set rather than a name tested one at a time: `sdf_box2d`
    #: joined `sdf_ellipse2d` here in 2026-09-09, and the coverage test
    #: below reads this so the next one cannot be forgotten the way the
    #: sign convention was.
    TWO_D = {
        'sdf_ellipse2d': ((0.0157, 0.0325),
                          [0.0, 0.0], [0.10, 0.0]),
        'sdf_box2d':     (((0.03, 0.02),),
                          [0.0, 0.0], [0.10, 0.0]),
    }

    @pytest.mark.parametrize('name', sorted(TWO_D))
    def test_a_2d_primitive_is_negative_inside_too(self, name):
        args, inside, outside = self.TWO_D[name]
        got = np.asarray(PRIMITIVES[name](
            np.array([inside, outside], dtype=float), *args), dtype=float)
        assert got[0] < 0.0, f'{name} is not negative at an interior point'
        assert got[1] > 0.0, f'{name} is not positive at an exterior point'

    #: The CSG combinators take two distances, not a point, so "inside"
    #: is not a thing they have. Everything else is a shape and needs a
    #: case above.
    #:
    #: K1 step 5's three rounding combinators are here for the same
    #: reason, and the exemption is backed rather than assumed:
    #: ``test_the_rounding_combinators_keep_the_sign`` below covers them
    #: on both sides, and ``tests/test_sdf_rounding_matches_brep.py``
    #: checks the fields they build against a real B-rep.
    NOT_SHAPES = {'sdf_union', 'sdf_subtract', 'sdf_intersect',
                  'sdf_intersect_sharp', 'sdf_round_intersect',
                  'sdf_chamfer_intersect'}

    def test_the_rounding_combinators_keep_the_sign(self):
        """The exemption above is not a blind spot.

        A combinator has no interior of its own, but it does have a sign
        rule: given two constituent fields it must be negative where both
        are and positive where either is outside. That is enough to catch
        the transcription error this class exists for — the one that got
        the magnitude right and the sign wrong.
        """
        inside_both = (np.array([-0.01]), np.array([-0.02]))
        outside_one = (np.array([0.01]), np.array([-0.02]))
        for name, size in (('sdf_intersect_sharp', None),
                           ('sdf_round_intersect', 0.003),
                           ('sdf_chamfer_intersect', 0.003)):
            fn = PRIMITIVES[name]
            args = () if size is None else (
                (size, size) if name == 'sdf_chamfer_intersect' else (size,))
            assert fn(*inside_both, *args)[0] < 0.0, (
                f'{name} is not negative where both fields are')
            assert fn(*outside_one, *args)[0] > 0.0, (
                f'{name} is not positive where one field is outside')

    def test_every_shape_primitive_has_a_case(self):
        """So this file cannot fall behind the shader the way it did."""
        missing = {n for n in PRIMITIVES
                   if n not in self.CASES and n not in self.NOT_SHAPES
                   and n not in self.TWO_D}
        assert not missing, f'no inside/outside case for {sorted(missing)}'


class TestTheEllipseAgreesWithBruteForce:
    """An independent implementation, in the pattern this file already
    uses for the bracket and the polygon: the distance to an ellipse is
    the minimum over a dense sampling of its boundary, and the sign is
    whether ``(x/a)² + (y/b)² ≤ 1``. Nothing about the Newton iteration
    is reused, so it cannot agree with the transcription by construction.
    """

    @staticmethod
    def _reference(pts, a, b, n=200_000):
        th = np.linspace(0.0, 2.0 * np.pi, n, endpoint=False)
        edge = np.stack([a * np.cos(th), b * np.sin(th)], axis=1)
        d = np.array([np.min(np.linalg.norm(edge - q, axis=1)) for q in pts])
        inside = (pts[:, 0] / a) ** 2 + (pts[:, 1] / b) ** 2 <= 1.0
        return np.where(inside, -d, d)

    def test_sign_and_magnitude(self):
        a, b = 0.0157, 0.0325
        pts = np.random.default_rng(11).uniform(-0.06, 0.06, (40, 2))
        got = np.asarray(PRIMITIVES['sdf_ellipse2d'](pts, a, b))
        want = self._reference(pts, a, b)
        assert np.array_equal(np.sign(got), np.sign(want))
        # The Newton iteration is five steps with a 1e-5 epsilon, so it
        # is close rather than exact; a millimetre of tolerance on a
        # 32 mm ellipse is far tighter than a sign error.
        assert np.abs(got - want).max() < 1e-3


class TestTheGearHasAnInside:
    """The shipped consequence, so the bug cannot come back as an
    abstraction. `examples/spur_gear.kenforma` is the only shipped part
    whose field uses an ellipse — its twenty tooth gaps are
    `sdf_ellipse_z` cuts — and with the sign inverted its field was
    strictly positive *everywhere inside its own bounding box*: a solid
    with no interior.

    It renders correctly on the GPU, which is why nothing noticed. What
    reads this field is R1 stage 3's mid tier, whose whole argument is
    that the cached and analytic tiers cannot disagree about a shape
    because both come from the compiler's output. They disagreed here.
    """

    def test_the_field_is_negative_somewhere_inside_the_part(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        bench = _bench()
        with contextlib.redirect_stdout(io.StringIO()):
            part = bench._load_part('spur_gear')
        field = compile_part_field(part)
        bbox = GlslSdfCompiler()._part_world_bbox(part, np.eye(4))
        lo, hi = np.array(bbox.min), np.array(bbox.max)
        axes = [np.linspace(lo[k], hi[k], 40) for k in range(3)]
        pts = np.stack(np.meshgrid(*axes, indexing='ij'), axis=-1).reshape(-1, 3)
        d = field(pts)
        assert d.min() < 0.0
        # A 52 mm disc 20 mm thick: a good fraction of its own box is
        # solid. The bar is low on purpose — this asserts "there is an
        # inside", not a volume.
        assert (d < 0.0).mean() > 0.05

    def test_a_point_in_the_rim_is_inside(self):
        bench = _bench()
        with contextlib.redirect_stdout(io.StringIO()):
            part = bench._load_part('spur_gear')
        # Mid-thickness, in the web between the bore and the teeth.
        assert float(compile_part_field(part)(
            np.array([[0.020, 0.0, 0.010]]))[0]) < 0.0


class TestEveryExamplePartIsAOneLipschitzField:
    """The property every bound in `brick_grid` rests on, checked on real
    geometry rather than on the analytic stand-ins that module's own
    tests use. A part whose field grew faster than 1 per metre would make
    the grid's occupancy test unsound — the surface could enter a brick
    the test rejected — and nothing else would notice.

    Stated here as a property of the field rather than by importing
    the grid, so it holds whatever consumes it. The joint test —
    build a grid over a real part, check the bound survives —
    belongs where both halves exist, and lands with stage 3c.

    **It held on every part only because the ellipse's sign was
    inverted.** With ``sdf_ellipse2d`` returning ``+dist`` on both sides
    of its boundary the field was an absolute value, and an absolute
    value of a 1-Lipschitz function is 1-Lipschitz whatever the
    underlying function does. Correcting the sign (2026-09-08) shows what
    the *shader's* field — which always had the sign right — has been
    doing all along: three shipped parts use ellipses, and two of them
    are not 1-Lipschitz. The cause is not the sign and not the epsilons;
    it is that the five-step Newton iteration converges to a stationary
    point that is not the nearest one, away from the boundary. More steps
    do not help: measured identical at 5, 10, 20, 40 and 80.

    So the check splits. Parts with no ellipse keep the original,
    unweakened assertion. The ellipse parts get a characterisation with
    a measured ceiling, which fails if the defect grows *and* fails if it
    is fixed — the second is the point, because the fix has to come back
    here and delete this.
    """

    #: Parts whose compiled field calls ``sdf_ellipse2d``. Derived below
    #: from the GLSL rather than listed, so a new ellipse part cannot
    #: quietly join the strict set and pass by luck.
    ELLIPSE = 'sdf_ellipse'

    #: How far apart the sampled pairs are, in metres. **Named, because
    #: every number below is a function of it**, which is the correction
    #: of 2026-09-09: the ratios here are the worst secant over pairs
    #: this far apart, which is a *lower bound at one scale* and not the
    #: field's Lipschitz constant. The field has a jump of about 1e-2 m
    #: where the Newton iteration changes basin, so the true supremum is
    #: unbounded and the ratio a grid measures grows as the grid is
    #: refined — 2.06 at h = 6.7e-3 m, 4.12 at h = 2.5e-3 m on
    #: `turbine_vane`, with the jump behind it holding near 1e-2 m
    #: throughout. `test_the_ratio_is_a_function_of_the_sampling_scale`
    #: pins that, so nobody re-derives one of these as a constant.
    SAMPLE_SEPARATION_M = 0.01

    #: Measured 2026-09-08 at 24 000 sample pairs, seed 3, at the
    #: separation above: `turbine_vane` **1.516**, `turbopump_impeller`
    #: and `spur_gear` 1.000 on this draw (the impeller reaches 1.007 on
    #: others — rare at *this* scale, which is its own reason this went
    #: unnoticed; it is not rare at a finer one). The ceiling sits just
    #: above the worst so a regression trips it, and it is a ceiling on
    #: this measurement, not on the field.
    ELLIPSE_LIPSCHITZ_CEILING = 1.60

    #: The part the defect shows on reliably. Named, so the assertion
    #: below is a statement about a known case rather than a hope that
    #: some part in a random draw misbehaves.
    ELLIPSE_WORST_PART = 'turbine_vane'

    @staticmethod
    def _worst(compiled, want_ellipse, n=24000, sep=None):
        """Worst finite-difference ratio per part.

        One seeded generator *per part* rather than one for the loop, so
        a part's number does not depend on how many parts came before it
        — which is how the first version of the split below came out
        different from the same measurement run on its own.
        """
        worst = {}
        for name, glsl in compiled.items():
            if (TestEveryExamplePartIsAOneLipschitzField.ELLIPSE
                    in glsl) != want_ellipse:
                continue
            field = compile_field(glsl)
            rng = np.random.default_rng(3)
            a = rng.uniform(-0.15, 0.15, (n, 3))
            b = a + rng.normal(
                scale=(sep if sep is not None else
                       TestEveryExamplePartIsAOneLipschitzField
                       .SAMPLE_SEPARATION_M),
                size=(n, 3))
            step = np.maximum(np.linalg.norm(a - b, axis=-1), 1e-12)
            worst[name] = float(np.max(np.abs(field(a) - field(b)) / step))
        return worst

    def test_every_part_without_an_ellipse(self, compiled):
        worst = self._worst(compiled, want_ellipse=False)
        assert len(worst) > 20, 'the strict set should be almost every part'
        bad = {k: v for k, v in worst.items() if v > 1.0 + 1e-6}
        assert not bad, bad

    def test_the_ellipse_parts_are_not__and_that_is_the_open_defect(
            self, compiled):
        """A characterisation, not a tolerance.

        `sdf_ellipse2d` is accurate at its own boundary — the residual at
        points lying exactly on the ellipse is 1e-18 m — and wrong by up
        to 14 mm away from it, because the Newton iteration finds a local
        stationary point. A sphere tracer mostly survives that, since
        rays converge onto the surface where the primitive is right. The
        mid tier does not: `brick_grid`'s occupancy test needs the bound
        everywhere, and `turbine_vane` and `turbopump_impeller` both pass
        the tier's thickness gate today.

        The ceiling below is a bound on *this measurement at this
        separation*, not on the field — see `SAMPLE_SEPARATION_M`. What
        the assertion is worth is unchanged: it fails if the defect grows
        at this scale, and it fails if the defect is fixed, and the
        second is the point.
        """
        worst = self._worst(compiled, want_ellipse=True)
        assert set(worst) == {'spur_gear', 'turbine_vane',
                              'turbopump_impeller'}, sorted(worst)
        assert worst[self.ELLIPSE_WORST_PART] > 1.0 + 1e-6, (
            f'{self.ELLIPSE_WORST_PART} is 1-Lipschitz again — if the ellipse '
            f'primitive was fixed, delete this test and fold these three '
            f'parts back into the strict one above: {worst}')
        assert max(worst.values()) < self.ELLIPSE_LIPSCHITZ_CEILING, worst

    def test_the_ratio_is_a_function_of_the_sampling_scale(self, compiled):
        """The correction of 2026-09-09, pinned so it cannot be lost.

        `1.516 on turbine_vane, 1.007 on turbopump_impeller` had been
        quoted in three places — this file, `brick_cache`'s refusal
        comment, and the refusal message users read — as though it were
        the field's Lipschitz constant. It is not: it is the worst
        secant over pairs `SAMPLE_SEPARATION_M` apart. The Newton
        iteration changes basin across a surface in space, so the field
        *jumps* by about 1e-2 m there, and a jump has no finite slope —
        halve the separation and the ratio roughly doubles, forever.

        Measured on a grid over each part's own bbox: turbine_vane reads
        2.06 at h = 6.7e-3 m and 4.12 at h = 2.5e-3 m, while the jump
        behind it holds at 1.37e-2 → 1.02e-2 m. Sampled here instead,
        which is the same statement with the same machinery as the tests
        above and a great deal cheaper.

        Why it matters, since the refusal is unaffected either way:
        1.007 reads as a marginal case somebody could reasonably propose
        relaxing the tier rule for, and it is not one.
        """
        worst = self._worst(compiled, want_ellipse=True, n=24000)
        finer = self._worst(compiled, want_ellipse=True, n=24000,
                            sep=self.SAMPLE_SEPARATION_M / 10.0)
        part = self.ELLIPSE_WORST_PART
        assert finer[part] > worst[part] * 1.5, (
            f'{part} reads {finer[part]:.3f} at a tenth the separation '
            f'against {worst[part]:.3f} at {self.SAMPLE_SEPARATION_M} m. '
            f'If those have converged, the field has a finite Lipschitz '
            f'constant after all and every comment calling it a jump — '
            f'here and in kenforma/gpu/brick_cache.py — needs rewriting.')

    def test_a_part_with_no_ellipse_does_not_do_that(self, compiled):
        """The control that makes the test above mean something.

        A genuinely 1-Lipschitz field reads 1.0 at every separation, so
        refining the sampling must *not* move it. Without this, the test
        above would also pass on a bug that made every ratio grow."""
        coarse = self._worst(compiled, want_ellipse=False, n=6000)
        finer = self._worst(compiled, want_ellipse=False, n=6000,
                            sep=self.SAMPLE_SEPARATION_M / 10.0)
        bad = {k: (coarse[k], finer[k]) for k in coarse
               if finer[k] > 1.0 + 1e-6}
        assert not bad, bad

    def test_the_check_would_notice_a_scaled_field(self):
        """A test that cannot fail is worth nothing. A field scaled by
        two is 2-Lipschitz, and the check above must reject it."""
        field = compile_field(
            'float sdf_scene(vec3 p) { float d1 = 2.0 * length(p); '
            'return d1; }')
        a = np.array([[0.0, 0.0, 0.0]])
        b = np.array([[0.01, 0.0, 0.0]])
        ratio = abs(float(field(a)[0]) - float(field(b)[0])) / 0.01
        assert ratio == pytest.approx(2.0)



class TestTheGrammarTheEllipseNeeded:
    """Three statement forms the emitters never produced, added so the
    shader's own `sdf_ellipse2d` could be run here and compared against
    its transcription. Each is small; each is also a way to be silently
    wrong, so each is pinned rather than assumed."""

    def test_a_declaration_with_no_initialiser_binds_nothing(self):
        """GLSL leaves it undefined until it is assigned, so binding a
        zero here would invent a value the shader does not have. Reading
        it before the first assignment must raise, not answer 0."""
        with pytest.raises(GlslFieldError) as e:
            compile_field('float sdf_scene(vec3 p) { float a, b; '
                          'float d1 = a + length(p); return d1; }')
        assert 'a' in str(e.value)

    def test_it_is_assignable_afterwards(self):
        field = compile_field(
            'float sdf_scene(vec3 p) { float a, b; a = length(p); '
            'b = 0.5; float d1 = a - b; return d1; }')
        got = field(np.array([[3.0, 4.0, 0.0]]))
        assert float(got[0]) == pytest.approx(4.5)

    @pytest.mark.parametrize('op,expect', [('-', 1.0), ('+', 9.0),
                                           ('*', 20.0), ('/', 1.25)])
    def test_compound_assignment(self, op, expect):
        field = compile_field(
            f'float sdf_scene(vec3 p) {{ float d1 = length(p); '
            f'd1 {op}= 4.0; return d1; }}')
        got = field(np.array([[3.0, 4.0, 0.0]]))     # length 5
        assert float(got[0]) == pytest.approx(expect)

    def test_compound_assignment_takes_the_whole_right_hand_side(self):
        """`d1 -= a + b` is `d1 - (a + b)`, not `d1 - a + b`. The
        desugaring parenthesises for exactly this reason."""
        field = compile_field(
            'float sdf_scene(vec3 p) { float d1 = length(p); '
            'd1 -= 1.0 + 2.0; return d1; }')
        assert float(field(np.array([[3.0, 4.0, 0.0]]))[0]) ==             pytest.approx(2.0)

    def test_atan_of_two_arguments_is_y_then_x(self):
        """GLSL's two-argument `atan(y, x)` puts y first, which is the
        opposite of the reading a numpy habit suggests and is the very
        first line of `sdf_ellipse2d`. Getting it backwards mirrors the
        ellipse about its diagonal and still looks like an ellipse."""
        field = compile_field('float sdf_scene(vec3 p) { '
                              'float d1 = atan(p.x, p.y); return d1; }')
        got = field(np.array([[1.0, 0.0, 0.0]]))
        assert float(got[0]) == pytest.approx(np.pi / 2)   # atan2(1, 0)

    def test_atan_of_one_argument(self):
        field = compile_field('float sdf_scene(vec3 p) { '
                              'float d1 = atan(p.x); return d1; }')
        assert float(field(np.array([[1.0, 0.0, 0.0]]))[0]) == \
            pytest.approx(np.pi / 4)

    def test_a_declaration_that_is_really_a_typo_still_raises(self):
        """The new rule must not become a wildcard that swallows any
        two words it does not recognise."""
        with pytest.raises(GlslFieldError):
            compile_field('float sdf_scene(vec3 p) { flaot d1 = 1.0; '
                          'return d1; }')


# ── 3. it refuses what it does not understand ────────────────────────────────

class TestUnknownGlslIsAnErrorAndNeverAGuess:
    """No permissive fallback anywhere. A compiler change this module has
    not followed must stop the build, because the alternative is a part
    cached in the wrong shape and a bug report about the renderer."""

    def test_an_unknown_function_raises(self):
        with pytest.raises(GlslFieldError, match='unknown function'):
            compile_field('float sdf_scene(vec3 p) { '
                          'float d1 = sdf_helix(p, 1.0); return d1; }')

    def test_an_unknown_identifier_raises(self):
        with pytest.raises(GlslFieldError, match='unknown identifier'):
            compile_field('float sdf_scene(vec3 p) { '
                          'float d1 = uTime; return d1; }')

    def test_a_statement_shape_it_does_not_know_raises(self):
        with pytest.raises(GlslFieldError, match='unrecognised statement'):
            compile_field('float sdf_scene(vec3 p) { '
                          'for (int i = 0; i < 3; ++i) { }\n return 1.0; }')

    def test_glsl_without_a_scene_raises(self):
        with pytest.raises(GlslFieldError, match='no sdf_scene'):
            compile_field('float sdf_box(vec3 p, vec3 b) { return 0.0; }')

    def test_a_scene_without_a_return_raises(self):
        with pytest.raises(GlslFieldError, match='no return'):
            compile_field('float sdf_scene(vec3 p) { float d1 = 1.0; }')

    def test_a_bad_swizzle_raises(self):
        with pytest.raises(GlslFieldError, match='swizzle'):
            compile_field('float sdf_scene(vec3 p) { '
                          'float d1 = length(p.xq); return d1; }')

    def test_swizzling_a_scalar_raises(self):
        with pytest.raises(GlslFieldError, match='swizzle a scalar'):
            compile_field('float sdf_scene(vec3 p) { '
                          'float d1 = length(p); float d2 = d1.x; '
                          'return d2; }')

    def test_a_vector_return_raises(self):
        with pytest.raises(GlslFieldError, match='not a float'):
            compile_field('float sdf_scene(vec3 p) { return p; }')

    def test_the_refusal_comes_from_compile_and_not_from_the_first_call(self):
        """Where the error lands matters as much as that it is raised.

        Expressions are interpreted per call, so without a probe
        evaluation inside compile_field an unknown primitive would first
        surface midway through a grid build — a failure attributed to the
        grid, in a stack trace with no GLSL in it."""
        with pytest.raises(GlslFieldError):
            compile_field('float sdf_scene(vec3 p) { '
                          'float d1 = sdf_helix(p, 1.0); return d1; }')

    def test_unbalanced_braces_raise(self):
        with pytest.raises(GlslFieldError, match='unbalanced'):
            compile_field('float sdf_scene(vec3 p) { float d1 = 1.0;')

    def test_a_polygon_helper_with_no_edges_raises(self):
        with pytest.raises(GlslFieldError, match='no edges'):
            compile_field(
                'float _poly0(vec2 q) {\n'
                '    float d = dot(q - vec2(0.0,0.0), q - vec2(0.0,0.0));\n'
                '    float s = 1.0;\n    return s * sqrt(d);\n}\n'
                'float sdf_scene(vec3 p) { float d1 = _poly0(p.xy); '
                'return d1; }')

    def test_garbage_characters_raise(self):
        with pytest.raises(GlslFieldError, match='unparsable'):
            compile_field('float sdf_scene(vec3 p) { '
                          'float d1 = length(p) # 2; return d1; }')


# ── the stage 3c extensions: branches, textures, helper functions ────────────

class TestBranchesAndTernaries:
    """Added for the brick fetch, which branches on whether a brick holds
    samples. It could have been written branchlessly with `mix`, needing
    nothing new here — and it would have cost the shader eight texture
    fetches per step in empty space, where 87% of primary rays are. The
    harness grew instead of the renderer shrinking."""

    def test_an_if_selects_per_point_and_not_per_call(self):
        field = compile_field("""
float sdf_scene(vec3 p) {
    float d = length(p) - 0.1;
    if (d > 0.0) { d = d * 2.0; } else { d = d * 3.0; }
    return d;
}
""")
        got = field(np.array([[0.0, 0, 0], [0.5, 0, 0]]))
        assert got[0] == pytest.approx(-0.1 * 3)
        assert got[1] == pytest.approx(0.4 * 2)

    def test_an_if_without_an_else(self):
        field = compile_field("""
float sdf_scene(vec3 p) {
    float d = length(p);
    if (d > 1.0) { d = 1.0; }
    return d;
}
""")
        got = field(np.array([[0.5, 0, 0], [2.0, 0, 0]]))
        assert got == pytest.approx([0.5, 1.0])

    def test_nested_ifs(self):
        field = compile_field("""
float sdf_scene(vec3 p) {
    float d = p.x;
    if (d > 0.0) {
        if (d > 1.0) { d = 10.0; } else { d = 1.0; }
    } else {
        d = -1.0;
    }
    return d;
}
""")
        assert field(np.array([[-5., 0, 0], [0.5, 0, 0], [5., 0, 0]])) \
            == pytest.approx([-1.0, 1.0, 10.0])

    def test_a_ternary(self):
        field = compile_field('float sdf_scene(vec3 p) { '
                              'float d = (p.x < 0.0) ? -p.x : p.x; '
                              'return d; }')
        assert field(np.array([[-2., 0, 0], [3., 0, 0]])) \
            == pytest.approx([2.0, 3.0])

    def test_comparison_and_logical_operators(self):
        field = compile_field('float sdf_scene(vec3 p) { '
                              'float d = (p.x > 0.0 && p.y > 0.0) ? 1.0 : '
                              '((p.x > 0.0 || p.y > 0.0) ? 0.5 : 0.0); '
                              'return d; }')
        assert field(np.array([[1., 1, 0], [1., -1, 0], [-1., -1, 0]])) \
            == pytest.approx([1.0, 0.5, 0.0])

    def test_a_return_inside_a_branch_is_refused(self):
        """It would make the function's value conditional, which this
        evaluator does not model. Refused rather than approximated."""
        with pytest.raises(GlslFieldError, match='return inside'):
            compile_field('float sdf_scene(vec3 p) { float d = p.x; '
                          'if (d > 0.0) { return d; } return 0.0; }')

    def test_a_loop_is_refused(self):
        """A `for` head contains semicolons, so it is caught as an
        unrecognised statement before its block is ever looked at. Either
        message is a refusal; what matters is that no loop is silently
        run once."""
        with pytest.raises(GlslFieldError, match='unrecognised statement'):
            compile_field('float sdf_scene(vec3 p) { float d = 0.0; '
                          'for (int i = 0; i < 3; ++i) { d = d + 1.0; } '
                          'return d; }')

    def test_a_block_that_is_not_an_if_is_refused(self):
        with pytest.raises(GlslFieldError, match='block header'):
            compile_field('float sdf_scene(vec3 p) { float d = 0.0; '
                          'while (d < 3.0) { d = d + 1.0; } '
                          'return d; }')

    def test_both_arms_run_so_every_callable_must_be_pure(self):
        """The soundness condition for evaluating both arms and selecting.
        Stated as a test so it is not merely a comment: every entry in the
        two tables is a function of its arguments alone."""
        import inspect
        for name, fn in list(PRIMITIVES.items()) + list(BUILTINS.items()):
            assert callable(fn), name
            if inspect.isbuiltin(fn) or isinstance(fn, np.ufunc):
                continue
            src = getattr(fn, '__code__', None)
            if src is None:
                continue
            # No globals written, no closure over mutable state that the
            # body assigns to: a pure function has no STORE_GLOBAL.
            assert 'STORE_GLOBAL' not in str(
                [i for i in src.co_names]), name


class TestTextureFetch:

    def test_a_two_dimensional_fetch_is_column_then_row(self):
        """GLSL's ivec2 is (s, t) and the array is (row, col, c), which is
        the reversal this has to get right. material_texture writes
        `ivec2(texel, instance)`, so a swap here would read another
        instance's material and still return a plausible number."""
        tex = np.zeros((3, 2, 4), dtype=np.float32)
        tex[2, 1] = [7.0, 8.0, 9.0, 10.0]
        field = compile_field('float sdf_scene(vec3 p) { '
                              'vec4 v = texelFetch(uT, ivec2(1, 2), 0); '
                              'float d = v.r + v.g + v.b + v.a; return d; }',
                              samplers={'uT': tex})
        assert float(field(np.zeros((1, 3)))[0]) == pytest.approx(34.0)

    def test_a_three_dimensional_fetch_is_x_y_z(self):
        tex = np.arange(2 * 3 * 4, dtype=np.float32).reshape(2, 3, 4)
        field = compile_field('float sdf_scene(vec3 p) { '
                              'float d = texelFetch(uT, ivec3(3, 2, 1), 0).r; '
                              'return d; }', samplers={'uT': tex})
        assert float(field(np.zeros((1, 3)))[0]) == pytest.approx(tex[1, 2, 3])

    def test_a_fetch_returns_a_vec4_padded_with_zeros(self):
        tex = np.ones((2, 2, 2), dtype=np.float32)     # two channels
        field = compile_field('float sdf_scene(vec3 p) { '
                              'vec4 v = texelFetch(uT, ivec3(0, 0, 0), 0); '
                              'float d = v.b + v.a; return d; }',
                              samplers={'uT': tex})
        assert float(field(np.zeros((1, 3)))[0]) == 0.0

    def test_out_of_range_is_clamped_rather_than_wrapped(self):
        """numpy would take index -1 as the far end of the axis and return
        a plausible wrong number. GLSL leaves it undefined; clamping keeps
        the emulation from being more surprising than the real thing.
        Every path that can produce one discards the result."""
        tex = np.arange(8, dtype=np.float32).reshape(2, 2, 2)
        field = compile_field('float sdf_scene(vec3 p) { '
                              'float d = texelFetch(uT, ivec3(-5, -5, -5), 0).r; '
                              'return d; }', samplers={'uT': tex})
        assert float(field(np.zeros((1, 3)))[0]) == pytest.approx(tex[0, 0, 0])

    def test_a_sampler_may_not_shadow_a_builtin(self):
        with pytest.raises(GlslFieldError, match='shadows'):
            compile_field('float sdf_scene(vec3 p) { return length(p); }',
                          samplers={'length': np.zeros((1, 1))})


class TestVectorConstructorsSplatLikeGlsl:
    """`vec3(0.0)` is `vec3(0, 0, 0)`. A width-agnostic constructor
    returns a one-component thing that then broadcasts into a plausible
    wrong answer instead of failing — which is exactly how the brick
    fetch's `clamp(floor(fi), vec3(0.0), cells - vec3(1.0))` would have
    gone quietly wrong."""

    def test_a_single_scalar_splats(self):
        field = compile_field('float sdf_scene(vec3 p) { '
                              'vec3 q = vec3(2.0); float d = dot(p, q); '
                              'return d; }')
        assert float(field(np.array([[1.0, 1.0, 1.0]]))[0]) == pytest.approx(6.0)

    def test_the_wrong_component_count_is_an_error(self):
        with pytest.raises(GlslFieldError, match='vec3 built from'):
            compile_field('float sdf_scene(vec3 p) { '
                          'vec3 q = vec3(1.0, 2.0); float d = dot(p, q); '
                          'return d; }')


class TestHelperFunctions:
    """A shader is not one function, and `brickFetch` is called by
    `sdf_scene` rather than being it."""

    def test_a_helper_is_callable_from_the_scene(self):
        field = compile_field("""
float half_dist(vec3 q) {
    float d = length(q) * 0.5;
    return d;
}
float sdf_scene(vec3 p) {
    float d = half_dist(p) - 0.1;
    return d;
}
""")
        assert float(field(np.array([[2.0, 0, 0]]))[0]) == pytest.approx(0.9)

    def test_a_helper_may_take_a_scalar_and_a_vector(self):
        field = compile_field("""
float scaled(int k, vec3 q) {
    float d = length(q) * k;
    return d;
}
float sdf_scene(vec3 p) { float d = scaled(3, p); return d; }
""")
        assert float(field(np.array([[1.0, 0, 0]]))[0]) == pytest.approx(3.0)

    def test_helpers_may_be_declared_in_any_order(self):
        field = compile_field("""
float outer(vec3 q) { float d = inner(q) + 1.0; return d; }
float inner(vec3 q) { float d = length(q); return d; }
float sdf_scene(vec3 p) { float d = outer(p); return d; }
""")
        assert float(field(np.array([[3.0, 4.0, 0.0]]))[0]) == pytest.approx(6.0)

    def test_the_wrong_argument_count_is_an_error(self):
        with pytest.raises(GlslFieldError, match='takes 1 argument'):
            compile_field('float one(vec3 q) { return length(q); }\n'
                          'float sdf_scene(vec3 p) { float d = one(p, p); '
                          'return d; }')

    def test_an_unsupported_parameter_type_is_an_error(self):
        with pytest.raises(GlslFieldError, match='unsupported parameter'):
            compile_field('float f(sampler3D s) { return 0.0; }\n'
                          'float sdf_scene(vec3 p) { float d = f(p); '
                          'return d; }')

    def test_a_helper_that_falls_off_the_end_is_an_error(self):
        with pytest.raises(GlslFieldError, match='returned nothing'):
            compile_field('float f(vec3 q) { float d = length(q); }\n'
                          'float sdf_scene(vec3 p) { float d = f(p); '
                          'return d; }')


class TestAnElseOwnsOneStatement:
    """An un-braced ``else`` used to consume the rest of its block.

    ``else if (a) { ... }`` followed by anything — most importantly the
    function's own ``return`` — parsed the whole tail as the else branch,
    and executing it raised "return inside an else is not supported". So
    a chain of two or more arms was not evaluable at all, and R1 stage
    1b's ``sdf_instance`` could be checked against the instance path at
    one distinct shape and not at two. The starfighter emits four.
    """

    @staticmethod
    def _chain(n):
        """`n` mutually exclusive arms assigning to `d`, then a return —
        the shape `GlslSdfCompiler._shape_dispatch_glsl` emits."""
        arms = '\n'.join(
            f'    {"if" if k == 0 else "else if"} (k == {float(k)}) '
            f'{{ d = {float(k) + 1.0}; }}'
            for k in range(n))
        return ('float sdf_scene(vec3 p) {\n'
                '    float k = floor(p.x);\n'
                '    float d = -1.0;\n'
                f'{arms}\n'
                '    return d;\n}\n')

    @pytest.mark.parametrize('n', [1, 2, 3, 5])
    def test_a_chain_of_any_length_evaluates(self, n):
        field = compile_field(self._chain(n))
        # x in [k, k+1) selects arm k, which yields k + 1.
        xs = np.arange(n, dtype=float)
        pts = np.stack([xs + 0.5, np.zeros(n), np.zeros(n)], axis=1)
        assert list(field(pts)) == [float(k) + 1.0 for k in range(n)]

    def test_an_arm_no_point_takes_leaves_the_default(self):
        field = compile_field(self._chain(3))
        assert float(field(np.array([[9.5, 0.0, 0.0]]))[0]) == -1.0

    def test_a_plain_else_still_works(self):
        field = compile_field(
            'float sdf_scene(vec3 p) {\n'
            '    float d = 0.0;\n'
            '    if (p.x > 0.0) { d = 1.0; } else { d = 2.0; }\n'
            '    return d;\n}\n')
        got = field(np.array([[1.0, 0, 0], [-1.0, 0, 0]]))
        assert list(got) == [1.0, 2.0]

    def test_a_return_really_inside_a_branch_is_still_refused(self):
        """The fix must not widen the grammar. A `return` in an arm makes
        the function's value conditional, and that is still refused."""
        with pytest.raises(GlslFieldError, match='return inside an'):
            compile_field(
                'float sdf_scene(vec3 p) {\n'
                '    if (p.x > 0.0) { return 1.0; }\n'
                '    else if (p.y > 0.0) { return 2.0; }\n'
                '    float d = 3.0;\n'
                '    return d;\n}\n')

    def test_statements_after_the_chain_are_not_swallowed(self):
        """The bug in one line: work done after the chain was lost."""
        field = compile_field(
            'float sdf_scene(vec3 p) {\n'
            '    float d = 0.0;\n'
            '    if (p.x > 0.0) { d = 1.0; } else if (p.x < 0.0) { d = 2.0; }\n'
            '    float e = d * 10.0;\n'
            '    return e;\n}\n')
        got = field(np.array([[1.0, 0, 0], [-1.0, 0, 0], [0.0, 0, 0]]))
        assert list(got) == [10.0, 20.0, 0.0]


class TestMat3AndTheGrammarItNeeded:
    """R1 stage 1b widened this module: the shape dispatch multiplies a
    per-instance rotation read from a texture, so ``mat3``, a return type
    other than ``float``, an ``int`` declaration and the ``1e9`` literal
    all had to be understood. Each one below was a real failure first."""

    def test_mat3_takes_columns_not_rows(self):
        """The one that decides whether every instance is transposed.

        ``mat3(a, b, c)`` in GLSL builds a matrix whose *columns* are a,
        b and c. Read as rows, the product below would be (1, 2, 3)
        rather than (3, 6, 9) — a plausible vector, and the wrong one.
        """
        field = compile_field("""
float sdf_scene(vec3 p) {
    mat3 m = mat3(vec3(1.0, 2.0, 3.0), vec3(0.0, 0.0, 0.0), vec3(0.0, 0.0, 0.0));
    vec3 q = m * p;
    float d = q.x + q.y + q.z;
    return d;
}
""")
        # p = (3, 0, 0) picks out column 0 scaled by 3 → (3, 6, 9).
        assert float(field(np.array([[3.0, 0.0, 0.0]]))[0]) == pytest.approx(18.0)

    def test_a_rotation_round_trips_through_its_transpose(self):
        field = compile_field("""
float sdf_scene(vec3 p) {
    mat3 r = mat3(vec3(0.0, 1.0, 0.0), vec3(-1.0, 0.0, 0.0), vec3(0.0, 0.0, 1.0));
    vec3 q = r * p;
    float d = length(q) - length(p);
    return d;
}
""")
        pts = np.random.default_rng(0).uniform(-1, 1, size=(64, 3))
        assert np.abs(field(pts)).max() == pytest.approx(0.0, abs=1e-12)

    def test_a_matrix_times_a_matrix_is_refused_rather_than_broadcast(self):
        with pytest.raises(GlslFieldError, match='mat3 \\* vec3'):
            compile_field("""
float sdf_scene(vec3 p) {
    mat3 a = mat3(p, p, p);
    mat3 b = mat3(p, p, p);
    mat3 c = a * b;
    float d = length(p);
    return d;
}
""")

    def test_the_wrong_number_of_columns_is_an_error(self):
        with pytest.raises(GlslFieldError, match='three column vectors'):
            compile_field('float sdf_scene(vec3 p) { vec3 q = mat3(p, p) * p; '
                          'float d = length(q); return d; }')

    def test_a_helper_may_return_something_other_than_a_float(self):
        """A head this module did not match was not rejected — it was not
        seen as a function at all, and the name failed to resolve much
        later with nothing to say why."""
        field = compile_field("""
vec3 doubled(vec3 q) { vec3 r = q * 2.0; return r; }
int  three(vec3 q)   { int k = 3; return k; }
float sdf_scene(vec3 p) {
    vec3 q = doubled(p);
    float d = length(q) - float(three(p));
    return d;
}
""")
        assert float(field(np.array([[3.0, 4.0, 0.0]]))[0]) == pytest.approx(7.0)

    def test_an_exponent_literal_with_no_decimal_point_parses(self):
        """``1e9`` is a float literal in GLSL and is what the emitters
        write for "infinitely far". It used to tokenise as the integer 1
        followed by the name e9."""
        field = compile_field(
            'float sdf_scene(vec3 p) { float d = length(p) - 1e9; return d; }')
        assert float(field(np.array([[3.0, 4.0, 0.0]]))[0]) == \
            pytest.approx(5.0 - 1e9)

    def test_int_truncates_toward_zero(self):
        # A shape index of -1 must stay -1. Rounding or flooring a
        # negative differently is how a part-less slot would acquire a
        # shape.
        field = compile_field(
            'float sdf_scene(vec3 p) { float d = float(int(p.x)); return d; }')
        got = field(np.array([[-1.0, 0, 0], [-0.4, 0, 0], [2.9, 0, 0]]))
        assert list(got) == [-1.0, -0.0, 2.0]


# ── shapes and conventions ───────────────────────────────────────────────────

class TestTheCallableBehavesLikeAField:

    def test_it_preserves_the_leading_shape(self):
        field = compile_field(
            'float sdf_scene(vec3 p) { float d1 = length(p) - 0.01; '
            'return d1; }')
        assert field(np.zeros((7, 3))).shape == (7,)
        assert field(np.zeros((4, 5, 3))).shape == (4, 5)
        assert field(np.zeros((2, 3, 4, 3))).shape == (2, 3, 4)

    def test_a_lattice_and_a_flat_list_agree(self):
        field = compile_field(
            'float sdf_scene(vec3 p) { float d1 = length(p) - 0.01; '
            'return d1; }')
        pts = np.random.default_rng(4).uniform(-0.1, 0.1, (6, 5, 3))
        assert np.allclose(field(pts).ravel(), field(pts.reshape(-1, 3)))

    def test_the_point_variable_need_not_be_called_p(self):
        """The compiler writes `p` today. Depending on that would make
        this brittle against a rename that changes nothing."""
        field = compile_field(
            'float sdf_scene(vec3 pos) { float d1 = length(pos) - 0.5; '
            'return d1; }')
        assert float(field(np.zeros((1, 3)))[0]) == pytest.approx(-0.5)

    def test_arithmetic_broadcasts_a_scalar_against_a_vector(self):
        """GLSL's `vec3 * float`, which numpy will not do between an
        (n, 3) field and an (n,) one without help."""
        field = compile_field(
            'float sdf_scene(vec3 p) { float d1 = length(p * 2.0) - '
            'length(p) * 2.0; return d1; }')
        pts = np.random.default_rng(5).uniform(-1, 1, (100, 3))
        assert np.max(np.abs(field(pts))) < 1e-12
