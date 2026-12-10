"""
kenforma.gpu.brick_shader
=========================
The GLSL that reads a brick grid, and the proof it reads it correctly.
R1 stage 3c-2.

What this is
------------
One function, :data:`BRICK_FETCH_GLSL`, transcribed from
:func:`kenforma.gpu.brick_texture.sample_packed`. The Python is the
specification and the GLSL is its transcription — the relationship
``kenforma.bvh.scene_distance`` already has with the emitted BVH
traversal, and for the same reason: a shader nobody can run on the
machine that writes it needs a definition somewhere that can be run.

Why it can be checked here
--------------------------
Stage 3b built an evaluator for the compiler's own GLSL
(:mod:`kenforma.gpu.glsl_eval`) so a brick grid could be built from the
same field the tracer marches. That evaluator now reads texture fetches
and branches too, so **this GLSL is executed on the CPU, against the same
packed arrays the GPU would get, and compared against the Python it was
transcribed from** — element for element, on a machine with no GPU.

That is worth stating plainly because it is unusual. The normal state of
this seat is that shader changes are unprovable until Andrew runs them.
This one is provable here; what the laptop still has to answer is whether
it *compiles and is fast*, not whether it is right.

The branch, and why it is a branch
----------------------------------
``brickFetch`` tests whether a brick holds samples before doing the eight
texture fetches that interpolate them. Written branchlessly with ``mix``
it would have needed no new machinery in the evaluator at all — and it
would cost the shader eight fetches per step in *empty space*, where a
branch costs one. Since 87% of primary rays miss (stage 0), empty space
is where the frame time is. The evaluator grew a statement grammar
instead; distorting the renderer to suit its test harness is the wrong
way round.

What is not here
----------------
The upload, the uniform binding and the per-frame tier assignment: those
need a GL context and are 3c-3. This module is text and a specification,
and neither needs a card.
"""

from __future__ import annotations

import math

import numpy as np

from kenforma.gpu import brick_texture as bt
from kenforma.gpu.brick_grid import SAFETY_FACTOR

#: Sampler uniform names. Named here so the emitter, the viewport's
#: upload and the evaluator's binding all spell them the same way; a test
#: asserts the GLSL declares exactly these.
ATLAS_SAMPLER = 'uBrickAtlas'
INDEX_SAMPLER = 'uBrickIndex'
PARAM_SAMPLER = 'uBrickParams'

#: float32's machine epsilon, spelled out because the shader has no
#: `numpy.finfo` and the two must be the same number.
EPS32 = float(np.finfo(np.float32).eps)


def _fmt(x: float) -> str:
    """A float literal GLSL will read as a float, not an int."""
    return f'{x:.9g}' if '.' in f'{x:.9g}' or 'e' in f'{x:.9g}' else f'{x:.1f}'


def brick_fetch_glsl() -> str:
    """The ``brickFetch`` function, with this build's constants baked in.

    Generated rather than written out so that
    :data:`kenforma.gpu.brick_grid.SAFETY_FACTOR` and
    :data:`kenforma.gpu.brick_texture.PACK_MARGIN_FACTOR` cannot be
    changed in Python while the shader keeps the old value. A test
    asserts the emitted text contains the current ones.
    """
    safety = _fmt(SAFETY_FACTOR)
    margin_k = _fmt(bt.PACK_MARGIN_FACTOR)
    eps = _fmt(EPS32)
    root3 = _fmt(math.sqrt(3.0))
    empty = _fmt(bt.EMPTY_SLOT)

    return f"""
// ── R1 stage 3: the mid tier's brick-grid fetch ──────────────────────────────
// Transcribed from kenforma/gpu/brick_texture.py::sample_packed, which is
// the specification. tests/test_gpu_brick_shader.py runs this very text
// through kenforma.gpu.glsl_eval against the same packed arrays and
// asserts the two agree, so this is checked rather than hoped about.
//
// Returns a *lower bound* on the distance to the part's surface — never
// an overestimate, which is the one thing a sphere trace requires.
uniform sampler3D {ATLAS_SAMPLER};
uniform sampler3D {INDEX_SAMPLER};
uniform sampler2D {PARAM_SAMPLER};

float brickFetch(int part, vec3 p) {{
    vec4 c0 = texelFetch({PARAM_SAMPLER}, ivec2(0, part), 0);
    vec4 c1 = texelFetch({PARAM_SAMPLER}, ivec2(1, part), 0);
    vec4 c2 = texelFetch({PARAM_SAMPLER}, ivec2(2, part), 0);

    vec3  origin = c0.xyz;
    float h      = c0.w;
    vec3  bdims  = c1.xyz;
    float zoff   = c1.w;
    vec3  slots  = c2.xyz;
    float bedge  = c2.w;

    vec3 cells = bdims * bedge;
    vec3 hi    = origin + cells * h;
    vec3 cl    = clamp(p, origin, hi);
    float outside = length(p - cl);

    // Cell containing the clamped point, and the fraction within it. The
    // far face belongs to the last cell, which is what the clamp to
    // cells - 1 is for: without it the top corner indexes past the brick.
    vec3 fi    = (cl - origin) / h;
    vec3 i0    = clamp(floor(fi), vec3(0.0), cells - vec3(1.0));
    vec3 frac  = fi - i0;
    vec3 brick = floor(i0 / bedge);
    vec3 local = i0 - brick * bedge;

    // One fetch gives both the brick's atlas slot and its centre sample.
    // They are in one texture precisely so they cannot disagree.
    vec2 idx = texelFetch({INDEX_SAMPLER},
                          ivec3(brick.x, brick.y, zoff + brick.z), 0).rg;

    // Empty brick: the Lipschitz bound from its centre. Tighter than any
    // constant that could be stored for the whole brick, and it costs one
    // length() rather than a second fetch.
    float span   = h * bedge;
    vec3  centre = origin + (brick + vec3(0.5)) * span;
    float d = idx.g - length(cl - centre);

    if (idx.r > {empty}) {{
        // Stored brick: trilinear over the cell's eight corners, all of
        // them inside this brick's own block because a brick keeps
        // bedge + 1 samples per axis.
        float slot   = idx.r;
        float sedge  = bedge + 1.0;
        vec3  base   = vec3(mod(slot, slots.x),
                            mod(floor(slot / slots.x), slots.y),
                            floor(slot / (slots.x * slots.y))) * sedge;
        vec3  t = base + local;

        float c000 = texelFetch({ATLAS_SAMPLER}, ivec3(t.x,       t.y,       t.z      ), 0).r;
        float c001 = texelFetch({ATLAS_SAMPLER}, ivec3(t.x,       t.y,       t.z + 1.0), 0).r;
        float c010 = texelFetch({ATLAS_SAMPLER}, ivec3(t.x,       t.y + 1.0, t.z      ), 0).r;
        float c011 = texelFetch({ATLAS_SAMPLER}, ivec3(t.x,       t.y + 1.0, t.z + 1.0), 0).r;
        float c100 = texelFetch({ATLAS_SAMPLER}, ivec3(t.x + 1.0, t.y,       t.z      ), 0).r;
        float c101 = texelFetch({ATLAS_SAMPLER}, ivec3(t.x + 1.0, t.y,       t.z + 1.0), 0).r;
        float c110 = texelFetch({ATLAS_SAMPLER}, ivec3(t.x + 1.0, t.y + 1.0, t.z      ), 0).r;
        float c111 = texelFetch({ATLAS_SAMPLER}, ivec3(t.x + 1.0, t.y + 1.0, t.z + 1.0), 0).r;

        float mx = 1.0 - frac.x;
        float my = 1.0 - frac.y;
        float mz = 1.0 - frac.z;
        float interp = c000 * mx     * my     * mz
                     + c001 * mx     * my     * frac.z
                     + c010 * mx     * frac.y * mz
                     + c011 * mx     * frac.y * frac.z
                     + c100 * frac.x * my     * mz
                     + c101 * frac.x * my     * frac.z
                     + c110 * frac.x * frac.y * mz
                     + c111 * frac.x * frac.y * frac.z;

        // Trilinear interpolation of a 1-Lipschitz field overstates it by
        // at most the cell's half diagonal. Taking that off is what makes
        // the reconstruction a lower bound rather than an approximation.
        d = interp - {safety} * h;
    }}

    if (outside > 0.0) {{
        // The box the surface lives in is float32 here, so it can have
        // rounded outward; the same margin the packer subtracted from the
        // samples applies to the box distance. Recomputed rather than
        // stored, from values this function already has.
        float margin = {margin_k} * ({root3} * max(abs(origin.x),
                                     max(abs(origin.y), abs(origin.z)))
                                     * {eps}
                                     + max(cells.x, max(cells.y, cells.z))
                                       * h * {eps});
        d = max(outside - margin, d - outside);
    }}

    return d;
}}
"""


#: The emitted text for this build. A module-level constant so callers
#: need not remember that it is generated.
BRICK_FETCH_GLSL = brick_fetch_glsl()


def field_from_glsl(packed: bt.PackedBrickTextures, part: int, glsl=None):
    """A callable evaluating the *shader's* brickFetch on the CPU.

    Wraps the emitted function in the ``sdf_scene`` shape
    :func:`kenforma.gpu.glsl_eval.compile_field` expects and binds the
    packed arrays as samplers, so the GLSL runs against exactly the data
    the GPU would be handed. Used by the tests, and available to anyone
    who wants to know what the shader would answer without a card.
    """
    from kenforma.gpu.glsl_eval import compile_field

    src = (glsl if glsl is not None else BRICK_FETCH_GLSL) + f"""
#ifndef _CULL_PRIMARY_DECL
#define _CULL_PRIMARY_DECL
int _cullPrimary = 1;
#endif
float sdf_scene(vec3 p) {{
    float d = brickFetch({int(part)}, p);
    return d;
}}
"""
    return compile_field(src, samplers={
        ATLAS_SAMPLER: packed.atlas,
        INDEX_SAMPLER: packed.index,
        PARAM_SAMPLER: packed.params,
    })
