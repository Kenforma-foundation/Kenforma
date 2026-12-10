"""
kenforma.gpu.glsl_eval
======================
Evaluate the GLSL the renderer already compiles, on the CPU, in numpy.
R1 stage 3's field source.

Why this exists rather than a second geometry engine
----------------------------------------------------
Stage 3 caches a part's signed distance field in a brick grid
(:mod:`kenforma.gpu.brick_grid`), and that module takes the field as a
callable so that everything about the *layout* can be tested without a
GPU. This supplies the callable.

The obvious alternative — walk the feature tree and evaluate it in numpy —
is a second implementation of the geometry, and a second implementation
drifts. When it drifts, the cached tier and the analytic tier disagree,
and the disagreement appears exactly as the artifact stage 3's exit
criterion forbids: a part changing shape as it crosses a tier boundary.
So the field is taken from the one place the shipped renderer takes it,
``GlslSdfCompiler.compile``'s output, and interpreted rather than
re-derived. If the compiler changes, this follows for free; if a
primitive is added to the shader and not here, a test fails rather than a
part quietly caching the wrong shape.

``kenforma/gpu/sdf.py``'s ``KernelEvaluator`` is the placeholder this
replaces for that purpose: it still answers "empty space" for every
point, with a ``TODO Round 2`` above it, and nothing has ever built a
field with it.

What it accepts
---------------
Two things, and deliberately nothing more.

**What ``GlslSdfCompiler`` emits** — 23 distinct statement shapes across
every part in ``examples/``: per-polygon ``_polyN`` helpers, a
straight-line ``sdf_scene`` of ``float dN = <expr>;`` assignments, and a
``return``.

**What this seat's own shaders are written in** (added for R1 stage 3c-2,
:mod:`kenforma.gpu.brick_shader`): ``if``/``else``, ``?:``, comparison and
logical operators, ``float name(args) { … }`` helper functions, integer
vectors, and ``texelFetch`` against samplers bound to numpy arrays. That
second group exists so a *shader* can be executed here and compared
against the Python it was transcribed from — which turns a class of
change that was previously unprovable without a GPU into one a cloud tier
can check.

The expression grammar is otherwise small: literals, ``p`` and its
swizzles, vector constructors (splatting, as GLSL does), the built-ins
the primitives use, ``+ - * /``, and calls to the ``sdf_*`` library.

There is still no loop, no ``switch``, no ``struct``, no storage
qualifier and no side effect anywhere: an ``if`` runs both arms over
every point and selects per element, which is sound *only* because every
callable here is a pure function of its arguments. A test asserts that
rather than trusting this paragraph.

**Anything it does not recognise raises.** That is the whole safety
argument: a silently-wrong field is a part cached in the wrong shape,
which looks like a rendering bug and is not one. A loud
:class:`GlslFieldError` is the only acceptable behaviour for GLSL this
does not understand, so there is no permissive fallback anywhere below.

What it costs, which is a constraint on stage 3
-----------------------------------------------
Measured here, 200 000 samples per part:

| part | edges | samples/s | a 111³ grid (1.4 M samples) |
|---|---|---|---|
| bracket | 0 | 1.42 M | 1.0 s |
| starfighter_wing | 22 | 1.23 M | 1.1 s |
| volute_casing | 146 | 0.13 M | **11 s** |

Polygon profiles dominate, and they dominate by an order of magnitude:
the casing is 11× slower than a part built from primitives. Eleven
seconds is tolerable for a build that happens once per rebuild of a part
and not per frame, and it is *not* tolerable if a dimension change has to
re-grid before the next frame. That is an argument for building the mid
tier on the GPU — the same shader function, rendered into a 3-D texture —
rather than for optimising this further, and it is the first concrete
reason stage 5's interop might be needed rather than merely available.

The 0.13 M/s is already after the one optimisation worth having: the
profile is evaluated vectorised over points *and* edges, which is the
fastest shape until the temporary leaves cache. In one block of 200 000
points the casing ran at 0.020 M/s; in blocks sized by
``_POLY_WORKSET`` it runs at 0.126 M/s, 6.3× faster for the same
arithmetic. A test pins the two to be bit-identical.

Precision
---------
The shader computes in float32; this computes in float64. The two
therefore differ, by around 1e-7 relative — six orders of magnitude below
the brick grid's own ``√3·h`` error at any resolution the mid tier uses,
and in the direction of the *more* accurate answer. It is not a
discrepancy worth reconciling, but it is worth knowing before comparing a
readback against a number from here.
"""

from __future__ import annotations

import math
import re
from typing import Callable

import numpy as np


class GlslFieldError(ValueError):
    """GLSL this module does not understand.

    Raised rather than guessed at. See the module docstring: the cost of
    a wrong answer here is a part cached in the wrong shape.
    """


# ── the primitive library, transcribed from ui/gl/shaders.py ─────────────────
#
# Each of these is the numpy form of a function defined in the fragment
# shader's "SDF primitives" block. They are transcriptions, not
# reimplementations: the arithmetic is in the same order, with the same
# epsilons, because the point of this module is to agree with that file
# rather than to be independently reasonable.
#
# tests/test_gpu_glsl_eval.py reads the shader source and asserts every
# sdf_* it defines appears here, so a primitive added there without one
# here fails loudly instead of caching the wrong shape.


def _length(v):
    return np.linalg.norm(np.atleast_2d(v), axis=-1)


def _vec_n(width: int):
    """A ``vecN``/``ivecN`` constructor of a known width.

    The width matters because GLSL *splats*: ``vec3(0.0)`` is
    ``vec3(0, 0, 0)``, not a one-component anything. A width-agnostic
    constructor silently returns the wrong shape for that, and the
    arithmetic downstream then broadcasts it into a plausible wrong
    answer rather than failing.
    """
    def ctor(*parts):
        if len(parts) == 1 and np.asarray(parts[0]).ndim <= 1:
            return _vec(*([parts[0]] * width))
        v = _vec(*parts)
        if v.shape[1] != width:
            raise GlslFieldError(
                f'vec{width} built from {v.shape[1]} components')
        return v
    return ctor


def _vec(*parts):
    """GLSL's vecN constructor, including its flattening of vector args."""
    cols = []
    for x in parts:
        a = np.asarray(x, dtype=np.float64)
        if a.ndim <= 1:
            cols.append(a.reshape(-1, 1) if a.ndim else a.reshape(1, 1))
        else:
            cols.extend(a[:, i:i + 1] for i in range(a.shape[1]))
    n = max(c.shape[0] for c in cols)
    return np.concatenate([np.broadcast_to(c, (n, 1)) for c in cols], axis=1)


def _mat3(*cols):
    """GLSL's ``mat3`` constructor from three column vectors.

    Per point, like everything else here: three ``(n, 3)`` columns become
    one ``(n, 3, 3)`` whose ``[:, :, j]`` is column ``j``. Column-major
    because that is what GLSL's constructor means, and because the
    compiler's own folded literals were written out that way — an
    evaluator that read them as rows would silently transpose every
    instance's rotation and put the geometry somewhere plausible.

    Only the three-column form. ``mat3(scalar)`` and the nine-scalar form
    are legal GLSL and are not emitted, so they raise rather than being
    guessed at.
    """
    if len(cols) != 3:
        raise GlslFieldError(
            f'mat3 takes three column vectors here, got {len(cols)}')
    arrs = []
    for c in cols:
        a = np.asarray(c, dtype=np.float64)
        if a.ndim == 1:
            a = a[None, :]
        if a.shape[-1] != 3:
            raise GlslFieldError('mat3 column is not a vec3')
        arrs.append(a)
    n = max(a.shape[0] for a in arrs)
    arrs = [np.broadcast_to(a, (n, 3)) for a in arrs]
    return np.stack(arrs, axis=2)


def _select(cond, a, b):
    """GLSL's ``?:`` and the assignment inside an ``if``, vectorised.

    ``cond`` is per point, so the two arms are arrays and the choice is
    per element. Broadcast by hand because a (n,) condition against an
    (n, 3) value is not something numpy will line up on its own.
    """
    cond = np.asarray(cond)
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    if a.ndim < b.ndim:
        a = np.broadcast_to(a[..., None] if a.ndim else a, b.shape)
    elif b.ndim < a.ndim:
        b = np.broadcast_to(b[..., None] if b.ndim else b, a.shape)
    if cond.ndim == 1 and a.ndim == 2:
        cond = cond[:, None]
    return np.where(cond, a, b)


def _texel_fetch(sampler, coord, _lod=0):
    """``texelFetch`` for a sampler bound to a numpy array.

    Arrays are stored the way :mod:`kenforma.gpu.brick_texture` packs
    them for upload — a 3-D texture as ``(z, y, x[, c])`` and a 2-D one
    as ``(row, col, c)`` — so the GLSL coordinate, which is ``(x, y, z)``
    and ``(s, t)``, is reversed here rather than in the shader.

    Out-of-range coordinates are clamped. GLSL leaves them undefined, and
    numpy would wrap a negative index round to the far end of the axis and
    return a plausible wrong number; clamping keeps the emulation from
    being *more* surprising than the thing it emulates. Every path that
    can produce one discards the result, and a test covers that.

    Always returns a vec4, padded with zeros, as GLSL does.
    """
    a = np.asarray(sampler)
    c = np.asarray(coord)
    if c.ndim == 1:
        c = c[None, :]
    idx = np.rint(c).astype(np.int64)
    dims = a.shape[:idx.shape[1]][::-1]        # (x, y, z) extents
    for k, n in enumerate(dims):
        idx[:, k] = np.clip(idx[:, k], 0, n - 1)
    gather = tuple(idx[:, k] for k in range(idx.shape[1] - 1, -1, -1))
    v = a[gather]
    if v.ndim == 1:
        v = v[:, None]
    out = np.zeros((v.shape[0], 4), dtype=np.float64)
    out[:, :min(4, v.shape[1])] = v[:, :4]
    return out


def _p_sdf_box(p, b):
    q = np.abs(p) - b
    return (_length(np.maximum(q, 0.0))
            + np.minimum(np.max(q, axis=-1), 0.0))


def _p_sdf_box2d(p, b):
    """The 2-D box, for a profile the emitter read as a rectangle.

    Identical in form to :func:`_p_sdf_box` above, which is the point:
    the shader's own `sdf_box2d` is `sdf_box` with a third axis removed,
    so this transcription is that too and the two cannot drift.
    """
    q = np.abs(p) - b
    return (_length(np.maximum(q, 0.0))
            + np.minimum(np.max(q, axis=-1), 0.0))


def _p_sdf_cylinder(p, r, h):
    d = np.abs(_vec(_length(p[:, [0, 2]]), p[:, 1])) - _vec(r, h * 0.5)
    return np.minimum(np.max(d, axis=-1), 0.0) + _length(np.maximum(d, 0.0))


def _p_sdf_cylinder_z(p, r, h):
    d = np.abs(_vec(_length(p[:, [0, 1]]), p[:, 2])) - _vec(r, h * 0.5)
    return np.minimum(np.max(d, axis=-1), 0.0) + _length(np.maximum(d, 0.0))


def _p_sdf_sphere(p, r):
    return _length(p) - r


def _p_sdf_torus(p, big_r, r):
    q = _vec(_length(p[:, [0, 2]]) - big_r, p[:, 1])
    return _length(q) - r


def _p_sdf_frustum(p, r1, r2, h):
    q = _vec(_length(p[:, [0, 1]]), p[:, 2])
    k1 = _vec(r2, h)
    k2 = _vec(r2 - r1, h)
    r_sel = np.where(q[:, 1] < 0.0, r1, r2)
    ca = _vec(q[:, 0] - np.minimum(q[:, 0], r_sel),
              np.abs(q[:, 1] - h * 0.5) - h * 0.5)
    t = np.clip(np.sum((k1 - q) * k2, axis=-1)
                / np.sum(k2 * k2, axis=-1), 0.0, 1.0)
    cb = q - k1 + k2 * t[:, None]
    s = np.where((cb[:, 0] < 0.0) & (ca[:, 1] < 0.0), -1.0, 1.0)
    return s * np.sqrt(np.minimum(np.sum(ca * ca, axis=-1),
                                  np.sum(cb * cb, axis=-1)))


def _p_sdf_frustum_hollow(p, r1_out, r2_out, r1_in, r2_in, h):
    return np.maximum(_p_sdf_frustum(p, r1_out, r2_out, h),
                      -_p_sdf_frustum(p, r1_in, r2_in, h))


def _p_sdf_ellipse2d(p, a, b):
    """Five unrolled Newton steps, epsilons included.

    The epsilon is load-bearing in the shader: it keeps the float32 atan
    and the five divisions finite on the axes. It is kept here even
    though float64 would not need it, because agreeing with the shader is
    the point, and it is scaled by ``a*b`` here because the shader scales
    it by ``a*b``.

    It used to be a bare 1e-5 in both, which is an absolute nudge in a
    renderer whose internals are SI metres: exact on a 50 mm ellipse and
    coarse on a 1.6 mm one. Measured at points lying exactly on the
    boundary, the residual was 3e-14 m for the first and 2.8e-4 m for the
    second — 18 % of that ellipse's semi-minor axis. Relative to ``a*b``,
    the dimension of both quantities it is added to, the second is
    7.6e-8 m. Andrew took the change on 2026-09-09 after looking at what
    it does to spur_gear on a display; the transcription follows the
    shader, not the other way round. See
    docs/gpu-ellipse-sign-2026-09-08.md.
    """
    q = np.abs(p)
    qx, qy = q[:, 0], q[:, 1]
    eps = 1e-5 * a * b
    t = np.arctan2(a * qy + eps, b * qx + eps)
    for _ in range(5):
        ct, st = np.cos(t), np.sin(t)
        ex, ey = a * ct, b * st
        g = (qx - ex) * a * st - (qy - ey) * b * ct
        gp = (a * a * st * st + (qx - ex) * a * ct
              + b * b * ct * ct + (qy - ey) * b * st)
        t = t - g / (gp + eps)
    ct, st = np.cos(t), np.sin(t)
    e = _vec(a * ct, b * st)
    dist = _length(e - q)
    ps = q / _vec(np.full(q.shape[0], float(a)), np.full(q.shape[0], float(b)))
    # The shader is `float inside = step(dot(ps,ps), 1.0);`, and GLSL's
    # step(edge, x) is `x >= edge` — so this is `1.0 >= dot(ps,ps)`,
    # which is the *inside* of the ellipse. Transcribed with the
    # arguments the other way round it read `dot(ps,ps) >= 1.0`, the
    # outside, and every ellipse came back with its sign flipped: solid
    # where there is none, empty where the solid is. See
    # tests/test_gpu_glsl_eval.py::TestEveryPrimitiveIsNegativeInside.
    inside = (np.sum(ps * ps, axis=-1) <= 1.0).astype(np.float64)
    return dist * (1.0 - 2.0 * inside)


def _p_sdf_ellipse_z(p, semi_a, semi_b, angle, h):
    ca, sa = math.cos(-angle), math.sin(-angle)
    q = _vec(ca * p[:, 0] - sa * p[:, 1], sa * p[:, 0] + ca * p[:, 1])
    r2d = _p_sdf_ellipse2d(q, semi_a, semi_b)
    dz = np.abs(p[:, 2]) - h * 0.5
    return (_length(np.maximum(_vec(r2d, dz), 0.0))
            + np.minimum(np.maximum(r2d, dz), 0.0))


def _p_sdf_intersect_sharp(a, b):
    return (_length(np.maximum(_vec(a, b), 0.0))
            + np.minimum(np.maximum(a, b), 0.0))


def _p_sdf_round_intersect(a, b, r):
    ua, ub = a + r, b + r
    return (_length(np.maximum(_vec(ua, ub), 0.0))
            + np.minimum(np.maximum(ua, ub), 0.0) - r)


def _p_sdf_chamfer_intersect(n, o, d1, d2=None):
    # n, o are outward distances, negative inside. The plane is
    # n/d2 + o/d1 + 1 = 0. d2 defaults to d1 so an equal chamfer stays
    # (n + o + d) / sqrt(2).
    if d2 is None:
        d2 = d1
    plane = (n / d2 + o / d1 + 1.0) / np.sqrt(
        1.0 / (d1 * d1) + 1.0 / (d2 * d2))
    return np.maximum(_p_sdf_intersect_sharp(n, o), plane)


#: Every ``sdf_*`` the fragment shader defines, mapped to its numpy
#: transcription. A test derives the left-hand side from the shader
#: source rather than from this dict, so the two cannot drift.
PRIMITIVES = {
    'sdf_box': _p_sdf_box,
    'sdf_box2d': _p_sdf_box2d,
    'sdf_cylinder': _p_sdf_cylinder,
    'sdf_cylinder_z': _p_sdf_cylinder_z,
    'sdf_sphere': _p_sdf_sphere,
    'sdf_torus': _p_sdf_torus,
    'sdf_frustum': _p_sdf_frustum,
    'sdf_frustum_hollow': _p_sdf_frustum_hollow,
    'sdf_ellipse2d': _p_sdf_ellipse2d,
    'sdf_ellipse_z': _p_sdf_ellipse_z,
    'sdf_union': lambda a, b: np.minimum(a, b),
    'sdf_subtract': lambda a, b: np.maximum(a, -b),
    'sdf_intersect': lambda a, b: np.maximum(a, b),
    # Phase K1 step 5's whole-face rounding. ``sdf_intersect_sharp`` is
    # deliberately not ``sdf_intersect``: ``max`` is a lower bound, exact
    # only on the faces themselves, and a rounding lives in the wedge
    # outside a convex corner where it is not.
    'sdf_intersect_sharp': _p_sdf_intersect_sharp,
    'sdf_round_intersect': _p_sdf_round_intersect,
    'sdf_chamfer_intersect': _p_sdf_chamfer_intersect,
}

#: GLSL built-ins the emitted code uses. ``min``/``max`` are componentwise
#: on vectors and scalar-broadcasting, as in GLSL.
BUILTINS = {
    'length': _length,
    'abs': np.abs,
    'sqrt': np.sqrt,
    'sign': np.sign,
    'floor': np.floor,
    'cos': np.cos,
    'sin': np.sin,
    # GLSL overloads atan: one argument is the ordinary arctangent, two
    # are (y, x) in that order -- the opposite of the reading a numpy
    # habit suggests, and sdf_ellipse2d's first line depends on it.
    'atan': lambda y, x=None: (np.arctan(y) if x is None
                               else np.arctan2(y, x)),
    'min': np.minimum,
    'max': np.maximum,
    'dot': lambda a, b: np.sum(np.atleast_2d(a) * np.atleast_2d(b), axis=-1),
    'clamp': lambda x, lo, hi: np.clip(x, lo, hi),
    'step': lambda edge, x: (np.asarray(x) >= edge).astype(np.float64),
    'vec2': _vec_n(2),
    'vec3': _vec_n(3),
    'vec4': _vec_n(4),
    # Integer vectors are constructed the same way and rounded where they
    # are used; nothing here does integer arithmetic, it only indexes.
    'ivec2': _vec_n(2),
    'ivec3': _vec_n(3),
    'mod': lambda a, b: np.mod(a, b),
    'mix': lambda a, b, t: np.asarray(a) * (1.0 - np.asarray(t))
                           + np.asarray(b) * np.asarray(t),
    'texelFetch': _texel_fetch,
    # R1 stage 1b: the shape dispatch multiplies a per-instance rotation
    # read from a texture. Both dispatch modes go through this, so the
    # pair can be compared here rather than only on a GPU.
    'mat3': _mat3,
    # GLSL's int() truncates toward zero, which matters here: a shape
    # index of -1 must stay -1 and not floor to -1 by luck. float() is
    # the identity, since everything is float64 already.
    'int': lambda x: np.trunc(np.asarray(x, dtype=np.float64)),
    'float': lambda x: np.asarray(x, dtype=np.float64),
    # The fragment shader defines the real one from the material
    # texture. This stand-in is "nothing is hidden", so a flat union
    # that guards each slot with ``matSkipped(i) ? 1e9 : sdf`` keeps
    # the same numbers the unguarded union had. The ternary evaluates
    # both arms; the false arm is the SDF.
    'matSkipped': lambda i: np.float64(0.0),
    'matHidden': lambda i: np.float64(0.0),
}


# ── expression parser ────────────────────────────────────────────────────────
#
# Small on purpose. It covers the grammar the compiler emits and refuses
# everything else; a general GLSL front end would be a larger thing to own
# and would trade the loud failure for a quiet one.

_TOKEN = re.compile(r"""
    # `1e9` — no decimal point — is a float literal in GLSL and the
    # emitters use it for "infinitely far". Without this alternative it
    # tokenised as the integer 1 followed by the name e9, and the parse
    # failed several frames later with "trailing 'e9'".
    (?P<num>\d+\.\d*(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?
           |\d+[eE][-+]?\d+|\d+)
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op><=|>=|==|!=|&&|\|\|)
  | (?P<punct>[()+\-*/,.<>!?:])
  | (?P<space>\s+)
""", re.VERBOSE)


def _tokenize(src: str):
    out, i = [], 0
    while i < len(src):
        m = _TOKEN.match(src, i)
        if m is None:
            raise GlslFieldError(f'unparsable at {src[i:i + 24]!r}')
        i = m.end()
        if m.lastgroup != 'space':
            out.append((m.lastgroup, m.group()))
    out.append(('end', ''))
    return out


class _Parser:
    """Recursive descent over ``+ - * /``, unary minus, calls, swizzles."""

    def __init__(self, tokens, env):
        self._t = tokens
        self._i = 0
        self._env = env

    def _peek(self):
        return self._t[self._i]

    def _next(self):
        tok = self._t[self._i]
        self._i += 1
        return tok

    def _expect(self, text):
        kind, val = self._next()
        if val != text:
            raise GlslFieldError(f'expected {text!r}, got {val!r}')

    def parse(self):
        v = self._ternary()
        if self._peek()[0] != 'end':
            raise GlslFieldError(f'trailing {self._peek()[1]!r}')
        return v

    # Precedence, loosest first: ?: then || then && then comparison then
    # + - then * / then unary then postfix. GLSL's own order, restricted
    # to the operators the emitters here actually produce.

    def _ternary(self):
        cond = self._logic_or()
        if self._peek()[1] != '?':
            return cond
        self._next()
        a = self._ternary()
        self._expect(':')
        b = self._ternary()
        # Both arms are evaluated and selected, which is sound only
        # because every function this module can call is pure — see the
        # note on `if` in _run_statements.
        return _select(cond, a, b)

    def _logic_or(self):
        v = self._logic_and()
        while self._peek()[1] == '||':
            self._next()
            v = np.logical_or(v, self._logic_and())
        return v

    def _logic_and(self):
        v = self._compare()
        while self._peek()[1] == '&&':
            self._next()
            v = np.logical_and(v, self._compare())
        return v

    _CMP = {'<': np.less, '>': np.greater, '<=': np.less_equal,
            '>=': np.greater_equal, '==': np.equal, '!=': np.not_equal}

    def _compare(self):
        v = self._sum()
        op = self._peek()[1]
        if op in self._CMP:
            self._next()
            a, b = self._align(v, self._sum())
            return self._CMP[op](a, b)
        return v

    def _sum(self):
        v = self._product()
        while self._peek()[1] in ('+', '-'):
            op = self._next()[1]
            r = self._product()
            v = v + r if op == '+' else v - r
        return v

    def _product(self):
        v = self._unary()
        while self._peek()[1] in ('*', '/'):
            op = self._next()[1]
            r = self._unary()
            v = self._mul(v, r) if op == '*' else self._div(v, r)
        return v

    @staticmethod
    def _align(a, b):
        """GLSL's scalar-with-vector broadcast, which numpy will not do
        for a (n,) scalar field against an (n, k) vector field.

        A per-point ``mat3`` is ``(n, 3, 3)`` and is left alone: it is
        never a broadcast operand, only the left side of a multiply,
        which :meth:`_mul` handles before getting here."""
        a = np.asarray(a, dtype=np.float64)
        b = np.asarray(b, dtype=np.float64)
        if a.ndim == 3 or b.ndim == 3:
            return a, b
        if a.ndim == 2 and b.ndim == 1:
            b = b[:, None]
        elif b.ndim == 2 and a.ndim == 1:
            a = a[:, None]
        return a, b

    def _mul(self, a, b):
        a = np.asarray(a, dtype=np.float64)
        b = np.asarray(b, dtype=np.float64)
        # mat3 * vec3, the one matrix operation the emitted subset has.
        # Written out rather than left to numpy, which would broadcast
        # (n, 3, 3) against (n, 3) elementwise and return a (n, 3, 3) that
        # is not wrong in any way numpy can see.
        if a.ndim == 3 and b.ndim == 2:
            return np.einsum('nij,nj->ni', a, b)
        if a.ndim == 3 or b.ndim == 3:
            raise GlslFieldError(
                'the only matrix product here is mat3 * vec3')
        a, b = self._align(a, b)
        return a * b

    def _div(self, a, b):
        a, b = self._align(a, b)
        return a / b

    def _unary(self):
        if self._peek()[1] == '-':
            self._next()
            return -self._unary()
        if self._peek()[1] == '!':
            self._next()
            return np.logical_not(self._unary())
        if self._peek()[1] == '+':
            self._next()
        return self._postfix()

    def _postfix(self):
        v = self._atom()
        while self._peek()[1] == '.':
            self._next()
            kind, name = self._next()
            if kind != 'name':
                raise GlslFieldError(f'bad swizzle {name!r}')
            v = self._swizzle(v, name)
        return v

    @staticmethod
    def _swizzle(v, name):
        idx = {'x': 0, 'y': 1, 'z': 2, 'w': 3,
               'r': 0, 'g': 1, 'b': 2, 'a': 3}
        v = np.asarray(v, dtype=np.float64)
        if v.ndim != 2:
            raise GlslFieldError(f'cannot swizzle a scalar with .{name}')
        try:
            cols = [idx[c] for c in name]
        except KeyError:
            raise GlslFieldError(f'unknown swizzle .{name}') from None
        if any(c >= v.shape[1] for c in cols):
            raise GlslFieldError(f'.{name} out of range for vec{v.shape[1]}')
        return v[:, cols[0]] if len(cols) == 1 else v[:, cols]

    def _atom(self):
        kind, val = self._next()
        if kind == 'num':
            return float(val)
        if val == '(':
            v = self._ternary()
            self._expect(')')
            return v
        if kind != 'name':
            raise GlslFieldError(f'unexpected {val!r}')
        if self._peek()[1] == '(':
            self._next()
            args = []
            if self._peek()[1] != ')':
                args.append(self._ternary())
                while self._peek()[1] == ',':
                    self._next()
                    args.append(self._ternary())
            self._expect(')')
            fn = self._env.get(val)
            if fn is None or not callable(fn):
                raise GlslFieldError(f'unknown function {val!r}')
            return fn(*args)
        if val in self._env:
            return self._env[val]
        raise GlslFieldError(f'unknown identifier {val!r}')


def _eval_expr(src: str, env: dict):
    return _Parser(_tokenize(src), env).parse()


# ── the polygon helper ───────────────────────────────────────────────────────

_POLY_HEAD = re.compile(r'float\s+(_poly\w+)\s*\(\s*vec2\s+(\w+)\s*\)\s*\{')
_POLY_EDGE = re.compile(
    r'_sdPolygonEdge\(\s*\w+\s*,\s*vec2\(([^)]*)\)\s*,\s*vec2\(([^)]*)\)\s*,')
_SEED = re.compile(r'float\s+d\s*=\s*dot\(\s*\w+\s*-\s*vec2\(([^)]*)\)')


#: Points times edges held in one temporary during a polygon
#: evaluation. Vectorising over both axes at once is the fast shape until
#: the temporary leaves cache, and then it is much the slowest: the volute
#: casing's 146-edge profile ran at 0.020 M samples/s over 200 000 points
#: in one block and **0.129 M/s** — 6.5x — in blocks of about this many
#: elements. Measured, not chosen; the plateau between 4 000 and 16 000
#: points at 146 edges is broad, so the exact value is not delicate.
_POLY_WORKSET = 600_000


def _make_polygon(body: str, name: str) -> Callable:
    """A ``_polyN`` block as a vectorised closed-polygon distance.

    The same algorithm as ``_sdPolygonEdge`` in the shader: the minimum
    squared distance to any edge, and a sign from the crossing-number
    parity. Vectorised over edges as well as points, because a profile
    here runs to ninety edges and the grid asks for hundreds of thousands
    of samples.
    """
    seed = _SEED.search(body)
    if seed is None:
        raise GlslFieldError(f'{name}: no seed vertex')
    edges = _POLY_EDGE.findall(body)
    if not edges:
        raise GlslFieldError(f'{name}: no edges')

    def _pair(text):
        parts = [float(x) for x in text.split(',')]
        if len(parts) != 2:
            raise GlslFieldError(f'{name}: bad vec2 {text!r}')
        return parts

    a = np.array([_pair(e[0]) for e in edges], dtype=np.float64)   # (E, 2)
    b = np.array([_pair(e[1]) for e in edges], dtype=np.float64)
    seed_v = np.array(_pair(seed.group(1)), dtype=np.float64)

    e = b - a
    ee = np.sum(e * e, axis=-1)
    ee = np.where(ee > 0.0, ee, 1.0)      # a zero-length edge cannot win

    chunk = int(np.clip(_POLY_WORKSET // max(1, len(a)), 256, 65536))

    def _block(q):
        d = np.sum((q - seed_v) ** 2, axis=-1)
        w = q[:, None, :] - a[None, :, :]
        h = np.clip(np.sum(w * e[None, :, :], axis=-1) / ee[None, :], 0.0, 1.0)
        r = w - e[None, :, :] * h[:, :, None]
        d = np.minimum(d, np.min(np.sum(r * r, axis=-1), axis=-1))

        c1 = q[:, 1][:, None] >= a[None, :, 1]
        c2 = q[:, 1][:, None] < b[None, :, 1]
        c3 = (e[None, :, 0] * w[:, :, 1]) > (e[None, :, 1] * w[:, :, 0])
        flip = (c1 & c2 & c3) | (~c1 & ~c2 & ~c3)
        s = np.where(np.sum(flip, axis=-1) % 2 == 1, -1.0, 1.0)
        return s * np.sqrt(d)

    def poly(q):
        q = np.atleast_2d(np.asarray(q, dtype=np.float64))
        if len(q) <= chunk:
            return _block(q)
        return np.concatenate([_block(q[i:i + chunk])
                               for i in range(0, len(q), chunk)])

    return poly


# ── the whole field ──────────────────────────────────────────────────────────

_SCENE_HEAD = re.compile(r'float\s+sdf_scene\s*\(\s*vec3\s+(\w+)\s*\)\s*\{')
_TYPES = 'float|int|vec2|vec3|vec4|ivec2|ivec3|bool|mat3'
_ASSIGN = re.compile(
    r'^(?:(?:' + _TYPES + r')\s+)?'
    r'(\w+)\s*=\s*(.+)$')
#: ``float ct, st, ex, ey, g, gp;`` -- a declaration with no initialiser,
#: which sdf_ellipse2d uses to hoist its Newton scratch out of the five
#: unrolled steps. Nothing needs to happen: GLSL leaves such a variable
#: undefined until it is assigned, so binding a value here would invent
#: one. Reading it before its first assignment then raises "unknown
#: identifier", which is the right failure and not a silent zero.
_DECL_ONLY = re.compile(r'^(?:' + _TYPES + r')\s+\w+(?:\s*,\s*\w+)*$')
#: ``t -= g/(gp+eps);`` and its family, desugared to the plain form.
_COMPOUND = re.compile(r'^(\w+)\s*([-+*/])=\s*(.+)$')
_RETURN = re.compile(r'^return\s+(.+)$')
_IF = re.compile(r'^if\s*\((.*)\)$', re.DOTALL)


def _parse_statements(body: str, depth: int = 0):
    """A brace-aware statement list: assignments, ``if``/``else``, return.

    Written when the brick-fetch emitter needed a branch. The alternative
    was to emit branchless GLSL with ``mix`` and ``step``, which this
    parser already handled — and which would have cost the *shader* eight
    texture fetches per step in empty space, where a branch costs one.
    Distorting the renderer to suit its test harness is the wrong way
    round, so the harness grew instead.

    Still deliberately small. There is no loop, no ``switch``, no
    user-defined function beyond the ``_polyN`` helpers, and anything
    outside this grammar raises rather than being approximated.
    """
    if depth > 8:
        raise GlslFieldError('statements nested deeper than 8')

    stmts = []
    i = 0
    n = len(body)
    while i < n:
        # Find the end of this statement: a `;` at brace depth 0, or a
        # `{` that opens a block.
        j = i
        brace = None
        while j < n:
            c = body[j]
            if c == ';':
                break
            if c == '{':
                brace = j
                break
            j += 1
        head = ' '.join(body[i:j].split())

        if brace is None:
            if not head:
                break
            stmts.append(_leaf_statement(head))
            i = j + 1
            continue

        # A block. Match its closing brace.
        k, d = brace + 1, 1
        while k < n and d:
            d += (body[k] == '{') - (body[k] == '}')
            k += 1
        if d:
            raise GlslFieldError('unbalanced braces in sdf_scene')
        inner = body[brace + 1:k - 1]

        m = _IF.match(head)
        if not m:
            raise GlslFieldError(f'unrecognised block header: {head!r}')
        then = _parse_statements(inner, depth + 1)

        # An optional `else`, which may itself be a block or `else if`.
        rest = body[k:]
        lead = rest[:len(rest) - len(rest.lstrip())]
        after = rest.lstrip()
        otherwise = []
        if after.startswith('else'):
            tail = after[4:]
            if tail[:1] not in ('', ' ', '\t', '\n', '{', '\r'):
                raise GlslFieldError(f'unrecognised token after else: {tail[:8]!r}')
            tail_stripped = tail.lstrip()
            if tail_stripped.startswith('{'):
                e, d2 = 1, 1
                while e < len(tail_stripped) and d2:
                    d2 += (tail_stripped[e] == '{') - (tail_stripped[e] == '}')
                    e += 1
                if d2:
                    raise GlslFieldError('unbalanced braces in else')
                otherwise = _parse_statements(tail_stripped[1:e - 1], depth + 1)
                consumed = len(lead) + 4 + (len(tail) - len(tail_stripped)) + e
            else:
                # An un-braced `else`, which in the emitted subset is
                # always `else if`. It owns exactly ONE statement, and
                # taking the whole tail instead swallowed everything
                # after the chain — including the function's own final
                # `return`, which then surfaced as "return inside an
                # else is not supported". A chain of two or more arms was
                # simply not evaluable, which is why R1 stage 1b's
                # `sdf_instance` could be checked here at one distinct
                # shape and not at two.
                end = _statement_extent(tail_stripped)
                otherwise = _parse_statements(tail_stripped[:end], depth + 1)
                consumed = (len(lead) + 4
                            + (len(tail) - len(tail_stripped)) + end)
            i = k + consumed
        else:
            i = k
        stmts.append(('if', m.group(1), then, otherwise))
    return stmts


def _statement_extent(src: str) -> int:
    """End offset of the first statement in ``src``.

    The same rules :func:`_parse_statements`' own loop uses — a ``;`` at
    brace depth zero, or a ``{`` whose matching ``}`` ends the block —
    plus one addition: a trailing ``else`` continues the *same*
    statement, so ``if (a) {} else if (b) {} else {}`` is one.

    Exists so an un-braced ``else`` can consume one statement rather
    than the rest of its enclosing block.
    """
    n = len(src)
    j = 0
    brace = None
    while j < n:
        if src[j] == ';':
            return j + 1
        if src[j] == '{':
            brace = j
            break
        j += 1
    if brace is None:
        return n

    k, d = brace + 1, 1
    while k < n and d:
        d += (src[k] == '{') - (src[k] == '}')
        k += 1
    if d:
        raise GlslFieldError('unbalanced braces in else')

    rest = src[k:]
    after = rest.lstrip()
    if after.startswith('else'):
        offset = k + (len(rest) - len(after)) + 4
        return offset + _statement_extent(src[offset:])
    return k


def _leaf_statement(head: str):
    m = _RETURN.match(head)
    if m:
        return ('return', m.group(1))
    if _DECL_ONLY.match(head):
        return ('declare',)
    m = _COMPOUND.match(head)
    if m:
        name, op, rhs = m.groups()
        return ('assign', name, f'{name} {op} ({rhs})')
    m = _ASSIGN.match(head)
    if m:
        return ('assign', m.group(1), m.group(2))
    raise GlslFieldError(f'unrecognised statement: {head!r}')


def _run_statements(stmts, env):
    """Execute a statement list against ``env``, returning the value
    ``return`` produced, or None.

    An ``if`` runs **both** arms over every point and selects per element.
    That is only sound because nothing here has a side effect: every
    callable in :data:`BUILTINS` and :data:`PRIMITIVES` is a pure
    function of its arguments, and ``texelFetch`` clamps rather than
    faulting, so evaluating the arm a point did not take cannot do
    anything but waste time. Masking instead would be faster and much
    fiddlier, and this runs offline.

    A ``return`` inside a branch is refused rather than approximated: it
    would make the whole function's value conditional, and none of the
    emitters here produce one.
    """
    for st in stmts:
        if st[0] == 'assign':
            env[st[1]] = _eval_expr(st[2], env)
        elif st[0] == 'return':
            return _eval_expr(st[1], env)
        elif st[0] == 'declare':
            continue          # no initialiser: nothing to bind, see _DECL_ONLY
        else:
            _, cond_src, then, otherwise = st
            cond = _eval_expr(cond_src, env)
            env_then = dict(env)
            env_else = dict(env)
            if _run_statements(then, env_then) is not None:
                raise GlslFieldError('return inside an if is not supported')
            if _run_statements(otherwise, env_else) is not None:
                raise GlslFieldError('return inside an else is not supported')
            touched = {k for k in set(env_then) | set(env_else)
                       if k not in env
                       or env_then.get(k) is not env.get(k)
                       or env_else.get(k) is not env.get(k)}
            for name in touched:
                if name not in env_then or name not in env_else:
                    # Declared in one arm only: it cannot be read after
                    # the block in GLSL either, so drop it rather than
                    # invent a value for the other arm.
                    continue
                env[name] = _select(cond, env_then[name], env_else[name])
    return None


#: Return types a user-defined function may declare. `float` was the
#: only one until R1 stage 1b: the transform accessors it emits return a
#: `mat3`, a `vec3`, a `vec4` and an `int`, and a head this did not match
#: was not skipped loudly — it was not seen as a function at all, so the
#: name went unresolved much further down with nothing to say why. The
#: type itself is still checked and then ignored, for the reason
#: :data:`_PARAM`'s are: numpy has already decided the representation.
_FUNC_HEAD = re.compile(
    r'\b(?:float|int|vec2|vec3|vec4|ivec2|ivec3|bool|mat3)'
    r'\s+(\w+)\s*\(([^)]*)\)\s*\{')

#: Parameter types a user-defined function may take. Scalars and vectors
#: only: nothing here passes a sampler or an array, and accepting one
#: would mean pretending to model GLSL's storage qualifiers.
_PARAM = re.compile(r'^(float|int|vec2|vec3|vec4|ivec2|ivec3|bool)\s+(\w+)$')


def _make_function(name: str, params: str, body: str, env_ref: dict):
    """A ``float name(args) { ... }`` block as a Python callable.

    ``env_ref`` is the shared environment, mutated after every function
    is built, so functions may call functions declared later — which the
    emitters do not need today but which costs nothing to allow and
    removes an ordering trap.

    Only the parameter *names* are bound; the types are checked for being
    ones this module understands and then ignored, because numpy has
    already decided the representation and pretending otherwise would be
    theatre.
    """
    names = []
    for part in params.split(','):
        part = ' '.join(part.split())
        if not part:
            continue
        m = _PARAM.match(part)
        if not m:
            raise GlslFieldError(f'{name}: unsupported parameter {part!r}')
        names.append(m.group(2))
    stmts = _parse_statements(
        '\n'.join(line.split('//')[0] for line in body.splitlines()))

    def call(*args):
        if len(args) != len(names):
            raise GlslFieldError(
                f'{name} takes {len(names)} arguments, got {len(args)}')
        local = dict(env_ref)
        local.update(zip(names, args))
        out = _run_statements(stmts, local)
        if out is None:
            raise GlslFieldError(f'{name} returned nothing')
        return out

    return call


def _split_blocks(src: str):
    """``(polys, helpers, scene_body, point_name)`` from GLSL.

    Brace matching rather than a regex over the whole body: a profile's
    helper contains no nested braces today, and relying on that would be
    a silent trap the first time one does.

    ``_polyN`` blocks get a hand-written closure because they are the hot
    path — a profile runs to ninety edges and a grid asks for hundreds of
    thousands of samples, so they are vectorised over edges rather than
    interpreted statement by statement. Every other ``float f(...)`` is
    interpreted, which is what lets a shader function such as
    ``brickFetch`` be run against the same packed textures the GPU gets.
    """
    polys, helpers, scene = {}, {}, None
    point_name = 'p'
    pending = []
    i = 0
    while i < len(src):
        m = _FUNC_HEAD.search(src, i)
        if m is None:
            break
        depth, j = 1, m.end()
        while j < len(src) and depth:
            depth += (src[j] == '{') - (src[j] == '}')
            j += 1
        if depth:
            raise GlslFieldError('unbalanced braces')
        body = src[m.end():j - 1]
        name, params = m.group(1), m.group(2)
        if _POLY_HEAD.match(src, m.start()):
            polys[name] = _make_polygon(body, name)
        elif name == 'sdf_scene':
            sm = _SCENE_HEAD.match(src, m.start())
            if sm is None:
                raise GlslFieldError(
                    'sdf_scene must take a single vec3 argument')
            scene, point_name = body, sm.group(1)
        else:
            pending.append((name, params, body))
        i = j
    if scene is None:
        raise GlslFieldError('no sdf_scene in this GLSL')
    return polys, (pending, helpers), scene, point_name


def compile_field(glsl: str, samplers: dict | None = None
                  ) -> Callable[[np.ndarray], np.ndarray]:
    """A compiled part's GLSL as a numpy field, ``(..., 3) -> (...)``.

    ``samplers`` binds sampler uniform names to numpy arrays, packed the
    way :mod:`kenforma.gpu.brick_texture` packs them for upload. With it,
    GLSL that reads a texture can be evaluated here — which is what lets
    the brick fetch be checked against its specification on a machine
    with no GPU.

    The callable :func:`kenforma.gpu.brick_grid.build_brick_grid` wants,
    and the reason it can want one: the grid is then built from the same
    definition the fragment shader marches, so the cached tier and the
    exact tier cannot disagree about the shape.

    Raises :class:`GlslFieldError` for anything outside the emitted
    subset — see the module docstring for why there is no fallback.
    """
    polys, (pending, helpers), scene, point_name = _split_blocks(glsl)

    # Line comments run to end of line and would otherwise swallow the
    # next statement, so they go before anything is split.
    stripped = '\n'.join(line.split('//')[0] for line in scene.splitlines())
    statements = _parse_statements(stripped)
    if not any(st[0] == 'return' for st in statements):
        raise GlslFieldError('sdf_scene has no return')

    base_env = dict(BUILTINS)
    base_env.update(PRIMITIVES)
    base_env.update(polys)
    # Helpers see the finished environment, so one may call another
    # regardless of the order they were declared in.
    for name, params, body in pending:
        helpers[name] = _make_function(name, params, body, base_env)
    base_env.update(helpers)
    if samplers:
        overlap = set(samplers) & set(base_env)
        if overlap:
            raise GlslFieldError(
                f'sampler name shadows a built-in: {sorted(overlap)}')
        base_env.update(samplers)

    def field(points):
        pts = np.asarray(points, dtype=np.float64)
        shape = pts.shape[:-1]
        flat = pts.reshape(-1, 3)
        env = dict(base_env)
        env[point_name] = flat
        out = _run_statements(statements, env)
        if out is None:
            raise GlslFieldError('sdf_scene returned nothing')
        out = np.asarray(out, dtype=np.float64)
        if out.ndim == 0:
            # A constant return (``float d1 = 1e9; return d1;``) never
            # touches ``p``. GLSL fills every sample with that scalar.
            out = np.full(flat.shape[0], float(out), dtype=np.float64)
        elif out.ndim != 1 or out.shape[0] != flat.shape[0]:
            raise GlslFieldError('sdf_scene returned a vector, not a float')
        return out.reshape(shape)

    # Evaluate once, here, so that GLSL this module cannot read is an
    # error from compile_field rather than from the first call. Without
    # it the expressions are only parsed when a field is sampled, and the
    # thing that would surface an unknown primitive is a grid build
    # halfway through a scene rather than the attempt to compile it.
    #
    # The probe point is generic — no zero component — so a part is not
    # rejected for a degeneracy that only exists on an axis.
    field(np.array([[1.0e-3, 2.0e-3, 3.0e-3]]))

    return field


def compile_part_field(part) -> Callable[[np.ndarray], np.ndarray]:
    """:func:`compile_field` of ``GlslSdfCompiler().compile(part)``.

    The import is deferred because ``kenforma.ui.gl`` pulls in the Qt/GL
    availability probe, and this module is meant to be usable in a tier
    that has neither. ``field._viewport_omissions`` is internal (G5);
    it is not public API.
    """
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    field = compile_field(glsl)
    field.last_undrawn = list(getattr(compiler, 'last_undrawn', []) or [])
    # Internal G5 diagnostic (Lead: not public API).
    field._viewport_omissions = tuple(
        getattr(compiler, '_viewport_omissions', ()) or ())
    return field
