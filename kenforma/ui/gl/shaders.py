"""
kenforma.ui.gl.shaders
======================
GLSL vertex + fragment shader source and the material color palette.

The viewport compiles ``_VERT_SRC`` together with a fragment shader
built from ``_FRAG_TEMPLATE`` via ``apply_frag_template()`` (defined at
the bottom of this module). The template substitutes two named
placeholders: ``{SDF_SCENE}`` is the user's compiled SDF, and
``{SDF_INSTANCE_ID_STUB}`` is either a no-op stub (single-part mode)
or empty (assembly mode, where the real ``sdf_instance_id`` function
is part of ``{SDF_SCENE}``).

Substitution is strict: ``apply_frag_template()`` raises ``ValueError``
if a placeholder is missing from the substitutions dict, if a
substitution key isn't present in the template, or if the template
still contains unreplaced placeholders after the pass. This catches
the silent-failure class the previous ad-hoc ``.replace()`` chain
allowed (and which was the original Tier 4 motivation — see the
comment history of ``viewport._rebuild_shader``).

The material palette (``_MATERIAL_PRESETS``, ``_RANDOM_PALETTE``) and
``_part_material()`` helper live here so the viewport doesn't have
to know how a Part maps to (albedo, roughness, metalness).
"""

from __future__ import annotations

import re
from typing import Mapping


# ── GLSL shader source ─────────────────────────────────────────────────────────

_VERT_SRC = """
#version 330 core
out vec2 vUV;
void main() {
    vec2 pos[3] = vec2[](vec2(-1,-1), vec2(3,-1), vec2(-1,3));
    gl_Position = vec4(pos[gl_VertexID], 0.0, 1.0);
    vUV = pos[gl_VertexID] * 0.5 + 0.5;
}
"""

_FRAG_TEMPLATE = """
#version 330 core
in  vec2 vUV;
out vec4 fragColor;

uniform vec3  uCamPos;
uniform vec3  uCamTarget;
uniform vec3  uCamUp;       // screen up; world +Z when zero
uniform vec3  uSkyTop;      // theme gradient top (kenforma.ui.theme)
uniform vec3  uSkyBottom;   // theme gradient bottom
uniform vec3  uGridMinor;   // theme grid minor
uniform vec3  uGridMajor;   // theme grid major
uniform vec2  uResolution;
uniform float uTime;
uniform float uFov;
uniform vec3  uAlbedo;      // part material color
uniform float uRoughness;   // 0=mirror 1=matte
uniform float uMetalness;   // 0=dielectric 1=metal
uniform float uSolidGhost;  // 0=opaque; sketch ghost > 0 (#2920)
// Assembly per-instance materials, one row of a texture per instance.
//
// They were four uniform arrays, sized to the scene by a template
// placeholder — and before that fixed at [8] while the viewport uploaded
// uNumInstances = min(n, 8), which silently mapped a 13-instance
// assembly's ids 8..12 onto instance 7. Sizing them to the scene fixed
// that and hit the next wall: vec3[N] plus three float[N] costs about 4N
// fragment uniform vectors and GL 3.3 guarantees 1 024, so 255 instances
// was the ceiling. R1 stage 2 needs a thousand.
//
// RGBA32F, three texels wide, row i = instance i, indexed by the same
// 16-bit id the pick pixel carries:
//
//     texel (0, i)   albedo.rgb                roughness
//     texel (1, i)   metalness  transparency   -    -
//     texel (2, i)   tier       -              -    -
//     texel (3, i)   grid row   -              -    -
//
// texelFetch, so no filtering and no mip selection: these are values,
// not an image. See kenforma/gpu/material_texture.py for the packing.
//
// MATERIAL_FETCH is the sampler + four _matN accessors. Below 1024
// instances it is the shipping sampler2D / ivec2(texel, i) text.
// Past that it is a sampler2DArray. Accessors keep the same names.
{MATERIAL_FETCH}
uniform int   uNumInstances;  // 0 = single part mode

// ── Picking + selection ─────────────────────────────────────────────────────
// uPickMode: 0 = normal shading, 1 = output instance ID.
//   N ≤ 65535: red = low byte, alpha = high byte; 65535 = miss.
//   N > 65535: red/alpha/green = 24-bit id; 16777215 = miss; blue = 8-bit depth.
//            (used by pick_at to render to a 1x1 framebuffer and read back)
// uSelectedInstance: the index of the currently selected instance
//   (-1 = no selection). When set and uPickMode==0, the selected instance
//   gets an outline glow drawn around its silhouette — confined to one
//   face when uHighlightKind names one (see face_highlight.py), and
//   covering the whole instance when it does not.
uniform int   uPickMode;
// Second box/lasso pass only. 1 treats a transparent body as opaque so
// the housing stays selectable. Read only inside uPickMode > 0, so a
// shaded frame never branches on it.
uniform int   uPickKeepTransparent;
// One cutoff for the shade composite, debug mode 4, and the pick hop.
// Bodies below it are transparent. 0.999 is the shade path's old literal.
const float   kTransparentAlpha = 0.999;
// Leaf SDF evaluations on this fragment's primary ray. A fragment-local
// global: every invocation gets its own, so no atomics and no contention.
// Zeroed at the top of the march and incremented inside _bvh_leaf, which
// is the one place both traversals evaluate a leaf. Read only by
// uDebugMode 2; see kenforma/gpu/leaf_histogram.py for what it means.
//
// Declared unconditionally even in single-part mode, where nothing
// increments it and it honestly reads zero. A symbol that exists on some
// scenes and not others is a link error mid-frame on the scene nobody
// compiled — the same argument as brickFetch above.
int _leafEvals;
// TLAS nodes the primary march entered. Same fragment-local global as
// _leafEvals, zeroed with it, read only by uDebugMode 5. The traversal
// increments it once per stack pop, which is a node visit even when the
// box test then rejects the node. A flat scene never increments it.
int _nodeVisits;
/*LEAF_PASS:decl*/

// uDebugMode: 0 = normal. 1 = write the sphere-tracing step count instead
// of shading — red carries steps-1 (so 1..256 maps onto 0..255) and green
// is 255 on a hit, 0 on a miss. 2 = primary-march leaf evaluations only
// (red low byte, green high byte). 5 = primary-march TLAS node visits,
// the same sixteen-bit packing, so a worse tree (more visits) can be
// told apart from a culling miss (visits unchanged, leaves still
// evaluated). Mode 3, every pass, is not in this
// source: set_leaf_pass_debug compiles it in, and a shipping frame does
// not. Mode 4, the transparent-pixel fraction, is the same kind of
// compile: set_transparent_fraction_debug, not a shipping frame.
// R1 stage 0: steps-per-ray is the largest unmeasured term in the
// frame-time model, and the only way to separate ops-per-step from
// steps-per-ray in the measured ops^1.49 growth.
uniform int   uDebugMode;

// Shading attribution. Bits of one uniform, so changing the mask does
// not rebuild the shader. The default the viewport uploads is every bit
// set: each branch below is taken and the shaded frame matches the
// shader with the tests removed. GLSL leaves a uniform at 0 until that
// upload, which would drop AO, the shadow march and the transparent
// second layer, so the upload is unconditional.
const int SHADE_SHADOW      = 1;
const int SHADE_AO          = 2;
const int SHADE_TRANSPARENT = 4;
uniform int uShadeMask;
// Metres corresponding to full scale of the 16-bit depth packed into the
// pick pixel's green/blue bytes. Set from the camera distance rather than
// MAX_DIST: 16 bits over 20 m quantises to 0.3 mm, which is coarse beside
// a 6.35 mm plate seen edge-on. See kenforma/gpu/face_pick.py.
uniform float uPickTScale;
uniform int   uSelectedInstance;
// Multi-tint (box-select / Ctrl-add of more than one). uSelectedInstance
// is still the latest — single-select chrome is unchanged when
// uMultiEmphasis is 0. The list tints every grabbed instance; extras
// past 32 stay selected but un-tinted. Colours are derived from the
// user's selection tint (decision 3c), not a third picker, and are
// not hover.
uniform int   uSelectedCount;
uniform int   uSelectedList[32];
uniform int   uMultiEmphasis;
uniform vec3  uMultiFaceColor;
uniform vec3  uMultiPartColor;

// ── Section view: one half-space clip ─────────────────────────────────────────
// xyz is a unit normal in world metres, w the offset; the plane is
// dot(p, n) = w and the half-space KEPT is dot(p, n) <= w. For the UI
// seat's interactive section view (#319); the viewport sets these from
// set_clip_plane() / clear_clip_plane() and nothing else writes them.
uniform vec4  uClipPlane;
// UNCLIPPED_FOLD: a no-clip compile replaces this uniform with a
// constant. The driver then deletes the eye sample, the tightened
// hit band and the per-hit cap test. A runtime uniform leaves both
// marches in the program, and the unclipped frame pays for the one
// it never takes.
uniform int   uClipEnabled;

// Section-cap look. The numbers live in kenforma/ui/gl/section_cap.py
// (SECTION_CAP) and are uploaded every frame. 0 = shaded (SOLID and
// shaded-with-edges: flat fill, hatch, one outline). 1 = edges
// (wireframe and hidden-line: the outline only).
uniform float uCapDarken;
uniform float uCapLighten;
uniform float uCapDarkLstar;
uniform float uCapHatch;
uniform float uCapPitchPx;
uniform float uCapLinePx;
uniform float uCapLineDarken;
uniform float uCapLineAlpha;
uniform float uCapAlternate;
uniform float uCapOutlinePx;
uniform float uCapAlphaBoost;
uniform vec3  uCapEdgeColor;
uniform float uDevicePixelRatio;
uniform int   uSectionStyle;
// 0 is the shipping path: a cap pixel whose centre sample is already
// past the stroke returns before the six gradient taps. A test sets 1
// to force those taps. The two images match. The viewport uploads 0.
uniform int   uCapPlanarForceFull;

bool instanceOnMultiList(int id) {
    if (uMultiEmphasis == 0 || id < 0) return false;
    for (int i = 0; i < 32; i++) {
        if (i >= uSelectedCount) break;
        if (uSelectedList[i] == id) return true;
    }
    return false;
}

// ── SDF primitives ────────────────────────────────────────────────────────────
float sdf_box(vec3 p, vec3 b) {
    vec3 q = abs(p) - b;
    return length(max(q, 0.0)) + min(max(q.x, max(q.y, q.z)), 0.0);
}
// The 2-D form, for a profile the emitter has read as an axis-aligned
// rectangle. `sdf_box` above is this with a third axis; kept separate
// rather than swizzled out of it because the rounded-extrude path wants
// the profile's own field as a `vec2 -> float` expression, the same
// shape `_poly*` supplies for a polygon.
float sdf_box2d(vec2 p, vec2 b) {
    vec2 q = abs(p) - b;
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0);
}
float sdf_cylinder(vec3 p, float r, float h) {
    vec2 d = abs(vec2(length(p.xz), p.y)) - vec2(r, h * 0.5);
    return min(max(d.x, d.y), 0.0) + length(max(d, 0.0));
}
float sdf_cylinder_z(vec3 p, float r, float h) {
    vec2 d = abs(vec2(length(p.xy), p.z)) - vec2(r, h * 0.5);
    return min(max(d.x, d.y), 0.0) + length(max(d, 0.0));
}
// Concentric frustum (truncated cone) along Z axis.
// r1 = radius at z=0 (bottom), r2 = radius at z=h (top).
// Exact SDF — Inigo Quilez (corrected formulation).
float sdf_frustum(vec3 p, float r1, float r2, float h) {
    vec2 q = vec2(length(p.xy), p.z);
    vec2 k1 = vec2(r2, h);
    vec2 k2 = vec2(r2 - r1, h);
    vec2 ca = vec2(q.x - min(q.x, (q.y < 0.0) ? r1 : r2), abs(q.y - h * 0.5) - h * 0.5);
    vec2 cb = q - k1 + k2 * clamp(dot(k1 - q, k2) / dot(k2, k2), 0.0, 1.0);
    float s = (cb.x < 0.0 && ca.y < 0.0) ? -1.0 : 1.0;
    return s * sqrt(min(dot(ca, ca), dot(cb, cb)));
}
// Hollow frustum — concentric reducer with wall thickness.
// Outer frustum r1_out→r2_out minus inner frustum r1_in→r2_in.
float sdf_frustum_hollow(vec3 p, float r1_out, float r2_out,
                                  float r1_in,  float r2_in, float h) {
    return max(sdf_frustum(p, r1_out, r2_out, h),
              -sdf_frustum(p, r1_in,  r2_in,  h));
}
// Ellipse-cylinder along Z using exact 2D ellipse SDF (Inigo Quilez)
// semi_a = semi-major, semi_b = semi-minor, angle = rotation of major axis (rad)
// 2D ellipse SDF — unrolled Newton iteration on angle parameter.
// g(t)=0 where g(t)=(q-E(t))·E'(t), E(t)=(a*cos(t),b*sin(t)).
// Fully unrolled (no loop) for maximum GPU driver compatibility.
//
// The epsilon keeps the float32 atan and the five divisions finite on the
// axes. It is SCALED BY a*b, which is the dimension of both quantities it
// is added to: `a*q.y` and `gp` are both areas, and the renderer's
// internals are SI metres, so a bare 1e-5 is a different-sized nudge on a
// 50 mm ellipse than on a 1.6 mm one. Measured at points lying exactly on
// the boundary, the absolute epsilon left a residual of 3e-14 m on
// turbine_vane's 50x30 mm ellipse and 2.8e-4 m on spur_gear's 1.571x3.250
// mm tooth gap -- 18% of that ellipse's semi-minor axis, appearing as a
// step of twice that where the sign flips. Relative, the second is
// 7.6e-8 m. See docs/gpu-ellipse-sign-2026-09-08.md.
float sdf_ellipse2d(vec2 p, float a, float b) {
    vec2 q = abs(p);
    float eps = 1e-5*a*b;
    float t = atan(a*q.y + eps, b*q.x + eps);
    float ct, st, ex, ey, g, gp;
    // Step 1
    ct=cos(t); st=sin(t); ex=a*ct; ey=b*st;
    g=(q.x-ex)*a*st-(q.y-ey)*b*ct;
    gp=a*a*st*st+(q.x-ex)*a*ct+b*b*ct*ct+(q.y-ey)*b*st;
    t-=g/(gp+eps);
    // Step 2
    ct=cos(t); st=sin(t); ex=a*ct; ey=b*st;
    g=(q.x-ex)*a*st-(q.y-ey)*b*ct;
    gp=a*a*st*st+(q.x-ex)*a*ct+b*b*ct*ct+(q.y-ey)*b*st;
    t-=g/(gp+eps);
    // Step 3
    ct=cos(t); st=sin(t); ex=a*ct; ey=b*st;
    g=(q.x-ex)*a*st-(q.y-ey)*b*ct;
    gp=a*a*st*st+(q.x-ex)*a*ct+b*b*ct*ct+(q.y-ey)*b*st;
    t-=g/(gp+eps);
    // Step 4
    ct=cos(t); st=sin(t); ex=a*ct; ey=b*st;
    g=(q.x-ex)*a*st-(q.y-ey)*b*ct;
    gp=a*a*st*st+(q.x-ex)*a*ct+b*b*ct*ct+(q.y-ey)*b*st;
    t-=g/(gp+eps);
    // Step 5
    ct=cos(t); st=sin(t); ex=a*ct; ey=b*st;
    g=(q.x-ex)*a*st-(q.y-ey)*b*ct;
    gp=a*a*st*st+(q.x-ex)*a*ct+b*b*ct*ct+(q.y-ey)*b*st;
    t-=g/(gp+eps);
    // Final closest point
    ct=cos(t); st=sin(t);
    vec2 e = vec2(a*ct, b*st);
    float dist = length(e - q);
    vec2 ps = q / vec2(a, b);
    float inside = step(dot(ps,ps), 1.0);
    return dist*(1.0-2.0*inside);
}

float sdf_ellipse_z(vec3 p, float semi_a, float semi_b, float angle, float h) {
    float ca = cos(-angle); float sa = sin(-angle);
    vec2 q = vec2(ca*p.x - sa*p.y, sa*p.x + ca*p.y);
    float r2d = sdf_ellipse2d(q, semi_a, semi_b);
    float dz  = abs(p.z) - h*0.5;
    return length(max(vec2(r2d, dz), 0.0)) + min(max(r2d, dz), 0.0);
}
// 2D signed distance to a closed polygon (Inigo Quilez).
// Points are passed as individual vec2 uniforms via macro-unrolled loop.
// The loop body is emitted once per edge by the GLSL compiler.
// Call via the generated sdf_polyN() functions, not directly.
float _sdPolygonEdge(vec2 p, vec2 a, vec2 b, inout float d, inout float s) {
    vec2 e = b - a;
    vec2 w = p - a;
    float h = clamp(dot(w, e) / dot(e, e), 0.0, 1.0);
    vec2  q = w - e * h;
    d = min(d, dot(q, q));
    bvec3 c = bvec3(p.y >= a.y, p.y < b.y, e.x * w.y > e.y * w.x);
    if (all(c) || all(not(c))) s = -s;
    return d;
}
float sdf_sphere(vec3 p, float r)    { return length(p) - r; }
float sdf_union(float a, float b)    { return min(a, b); }
float sdf_subtract(float a, float b) { return max(a, -b); }
float sdf_intersect(float a, float b){ return max(a, b); }

// ── Whole-face rounding (Phase K1 step 5) ────────────────────────────────────
//
// Exact intersection of two perpendicular constraints. Deliberately not
// sdf_intersect above: max() is a valid lower bound and the right thing
// for the boolean it serves, but it underestimates in the wedge outside
// a convex corner, which is exactly where a rounding lives.
float sdf_intersect_sharp(float a, float b) {
    return length(max(vec2(a, b), 0.0)) + min(max(a, b), 0.0);
}
// The a-b seam rounded by r, and ONLY that seam. Read it by region:
// where both a+r and b+r are positive it is the rolling ball's arc; where
// only one is, it reproduces that field exactly, sharp edges and all.
// That is what keeps the faces this rounding does not touch unchanged —
// and what separates it from sdRoundBox, which rounds every edge of the
// primitive and draws a different solid (docs/phase-k1-step5-sdf-design.md).
float sdf_round_intersect(float a, float b, float r) {
    vec2 u = vec2(a + r, b + r);
    return length(max(u, 0.0)) + min(max(u.x, u.y), 0.0) - r;
}
// One chamfer plane through both setbacks. n is the outward distance to
// the named face, o the outward distance to the other face. Both are
// negative inside the solid. d1 is the setback on the named face, d2
// the setback on the other face. The plane is
// n/d2 + o/d1 + 1 = 0. Straight-edge exactness assumes the 90 degree
// dihedral of an extrude. Where two fillets of different radii share a
// vertex, the field is exact except within max(r) of that vertex.
//
// The outer max is deliberate: length(max(vec2(n,o),0)) is the exact
// corner distance ONLY for a perpendicular pair. max() is a lower bound
// at any angle, which is what a sphere tracer needs.
float sdf_chamfer_intersect(float n, float o, float d1, float d2) {
    float plane = (n / d2 + o / d1 + 1.0)
        / sqrt(1.0 / (d1 * d1) + 1.0 / (d2 * d2));
    return max(sdf_intersect_sharp(n, o), plane);
}
// Equal setbacks. The three-argument form is d2 = d1, the 45° plane.
// spikes/k1_sdf_rounding_probe.py still calls that form.
float sdf_chamfer_intersect(float n, float o, float d) {
    return sdf_chamfer_intersect(n, o, d, d);
}
float sdf_torus(vec3 p, float R, float r) {
    vec2 q = vec2(length(p.xz) - R, p.y);
    return length(q) - r;
}

// ── Brick-grid fetch (injected, R1 stage 3) ──────────────────────────────────
// Always present, never conditionally compiled. A shader that sometimes
// declares a function and sometimes does not is one that compiles on the
// machine that wrote it and fails on the next scene, and the failure is a
// link error in the middle of a frame rather than anything a test sees.
// When nothing is cached every matGridRow is negative and this is dead
// code that costs three bound texture units.
{BRICK_FETCH}

// Injected on the same terms and for the same reason: one surface test,
// always compiled, dead when uHighlightKind is 0 — which it is until the
// UI resolves a face. See kenforma/gpu/face_highlight.py.
{FACE_HIGHLIGHT}

// Frustum TIER_SKIP is a primary-ray cull. sdf_scene tests this flag
// before matSkipped / node cull. calcAO and softShadow set it to 0
// so an off-screen caster still reaches a visible surface. Default 1
// keeps the camera march and sdf_instance_id on the skip.
// Guarded: the BVH preamble emits the same lines so a template that
// injects SDF_SCENE without this block still compiles.
#ifndef _CULL_PRIMARY_DECL
#define _CULL_PRIMARY_DECL
int _cullPrimary = 1;
#endif

// ── Scene SDF (injected) ──────────────────────────────────────────────────────
{SDF_SCENE}

// ── sdf_instance_id stub for single-part mode (empty in assembly mode) ────────
{SDF_INSTANCE_ID_STUB}

// Draft-analysis colour overlay. The compiler appends a real
// draft_overlay_albedo and #define KF_HAS_DRAFT_OVERLAY when the
// overlay is armed. Off, this stub returns a negative sentinel so
// shadeHit keeps the part albedo. Always compiled: a function that
// sometimes exists is a link error on the scene that was not tested.
#ifndef KF_HAS_DRAFT_OVERLAY
vec3 draft_overlay_albedo(vec3 p, vec3 n) { return vec3(-1.0); }
#endif


// ── Ray marching ──────────────────────────────────────────────────────────────
const int   MAX_STEPS = 256;
const float MAX_DIST  = 20.0;
const float EPS       = 0.00005;   // tighter for thin-wall pipes

// World metres across one pixel at distance t. uv is divided by
// uResolution.y and already reaches ±0.5, and the ray offset is
// tan(uFov/2) * uv. Dividing by 0.5*res.y as well would double the
// footprint: that 0.5 is the textbook half-angle, and it is already
// in the coordinate.
float pixelFootprint(float t) {
    return t * tan(radians(uFov * 0.5)) / max(uResolution.y, 1.0);
}

// Hit band. At a fitted view the pixel is larger than EPS and the
// historical EPS*(1+0.05*t) is what every section-free frame was
// shaded with, so those frames stay put. Zoomed in closer than that,
// a fixed 0.05 mm band is several pixels and the cut stops being a
// pixel edge; the band then tracks the pixel.
float hitTolerance(float t) {
    float legacy = EPS * (1.0 + t * 0.05);
    // No section: main's band, and pixelFootprint is not evaluated.
    // The pixel-sized band is the cut only.
    if (uClipEnabled == 0) return legacy;
    float px = pixelFootprint(t);
    if (px >= EPS) return legacy;
    return max(px * 0.75, 1e-6);
}

// Finite-difference tap for the normal. Same gate as the hit band:
// 0.5 mm at fit distance, and half a pixel once the footprint drops
// below EPS, floored at 0.01 mm so a very close tap does not collapse
// into numerical noise. A 0.5 mm tap at a close zoom is tens of pixels
// of shading smeared along an edge that is geometrically one pixel.
float normalEpsilon(float t) {
    float px = pixelFootprint(t);
    if (px >= EPS) return 0.0005;
    return max(px * 0.5, 1e-5);
}

// ── The scene, with the section clip applied ─────────────────────────────────
// Every march below samples the field through here rather than calling
// sdf_scene directly, and that is deliberate: the clip has to be in the
// same field the normal, the AO and the shadow see, or the cut face
// comes back with the normal of whatever was behind it and shades as a
// hole rather than a surface.
//
// max() is SDF intersection, and dot(p, n) - w is the exact distance to
// the half-space when n is a unit vector -- which set_clip_plane
// guarantees by normalising. So the result is still a valid conservative
// field: the march cannot overstep, and the cut face is a real surface
// with a real normal.
float scene_clipped(vec3 p) {
    float d = sdf_scene(p);
    if (uClipEnabled != 0) {
        d = max(d, dot(p, uClipPlane.xyz) - uClipPlane.w);
    }
    return d;
}


// Set by march_counted from the unclipped-by-near sample at the eye.
// Zero on a frame whose eye is outside the kept solid, and scene_viewed
// is then scene_clipped. The dolly is not stopped at the surface:
// OrbitCamera.zoom still multiplies distance by 0.9 down to 0.01 m.
int _eyeInside = 0;
float _insideNear = 0.0;
// Filled in main() from the same forward vector the ray basis uses.
// Kept here, not recomputed, so the basis subtraction stays the first
// one in this file. The view-cube mirror starts its window there.
vec3 _viewFwd = vec3(0.0, 0.0, -1.0);
vec3 _viewRight = vec3(1.0, 0.0, 0.0);
vec3 _viewUp = vec3(0.0, 1.0, 0.0);
float _viewDist = 1.0;

// View-aligned clip in front of an eye that has entered a solid.
// 0.1 mm, or three pixels at this zoom when that is larger. The
// plane must not be the single point at the eye (that point is what
// painted the flat fill) and it is not a fraction of the orbit
// distance: the dolly is allowed to pass the surface.
float insideNearDistance() {
    float px = pixelFootprint(max(_viewDist, 1e-4));
    return max(1e-4, px * 3.0);
}

// scene_clipped, plus the near clip once the eye is inside. The plane
// removes the half-space between the eye and _insideNear, so the march
// hits that plane instead of returning t = 0. Normal, AO and shadow
// sample the same field: a clip that only the primary march sees
// shades the cut as a hole.
float scene_viewed(vec3 p) {
    float d = scene_clipped(p);
    if (_eyeInside != 0) {
        d = max(d, _insideNear - dot(p - uCamPos, _viewFwd));
    }
    return d;
}


// The sphere trace, reporting the number of steps it took.
//
// One loop, and one call. There is no separate `march` and no separate
// debug march: an instrument that walks a *different* loop from the one
// being shipped measures the instrument, and this file has been bitten
// twice already by two call sites computing the same thing separately
// (the dpr mismatch, and pick_at versus _paint_frame). `steps` is a
// write to a register the loop already has; drivers drop it when the
// caller ignores the value.
//
// The sample at the eye is taken through scene_clipped, not scene_viewed.
// The near plane is not in that field yet, so a negative value means the
// eye is inside the kept solid. One more sample at t_near =
// NEAR/dot(rd, fwd) asks whether that view-aligned plane is still
// inside. If it is, the march walks from the eye to the plane instead
// of returning the eye itself: a return at the first sample is
// primary_steps == 1 on every pixel, which is the flat fill.
float march_counted(vec3 ro, vec3 rd, out int steps) {
    float t = 0.0;
    steps = 0;
    _eyeInside = 0;
    // No section. This is main's loop: scene_clipped and the historical
    // band, with no sample at the eye. An eye inside a solid and no
    // section therefore stops at t = 0, the flat interior fill main
    // draws, not the hatched eye cap. The eye sample, the tightened
    // band and scene_viewed are the section march below.
    if (uClipEnabled == 0) {
        for (int i = 0; i < MAX_STEPS; i++) {
            steps = i + 1;
            float d = scene_clipped(ro + rd * t);
            if (d < EPS * (1.0 + t * 0.05)) return t;
            t += d * 0.75;   // conservative under-step — avoids banding on subtract bodies
            if (t > MAX_DIST) break;
        }
        return -1.0;
    }
    float d = scene_clipped(ro);
    if (d < 0.0) {
        _eyeInside = 1;
        _insideNear = insideNearDistance();
        float denom = dot(rd, _viewFwd);
        float t_near = _insideNear / max(denom, 1e-6);
        float dNear = scene_clipped(ro + rd * t_near);
        if (dNear < 0.0) {
            d = scene_viewed(ro);
        } else {
            t = t_near;
            d = dNear;
        }
    }
    for (int i = 0; i < MAX_STEPS; i++) {
        steps = i + 1;
        if (d < hitTolerance(t)) return t;
        t += d * 0.75;   // conservative under-step — avoids banding on subtract bodies
        if (t > MAX_DIST) break;
        d = scene_viewed(ro + rd * t);
    }
    return -1.0;
}

// March past a transparent surface to find what's behind. The ray starts
// at the FRONT face of the transparent body — we need to:
//   1) Step into the body (we're now in negative-SDF territory)
//   2) Step OUT through the back face of the body (exit negative SDF)
//   3) Step a hair further to clear the boundary
//   4) Continue marching normally — return t for the next hit, or -1 on miss
//
// Without this helper, a naive 'march(ro, rd, t+epsilon)' immediately
// re-detects the transparent body's back face (still negative SDF on entry,
// crossing zero on exit), which lands the second hit on the same body
// instead of whatever's behind it.
//
// One exit walk, MAX_STEPS. t starts at the front hit and is not put
// back there after the exit: the air march continues from the sample
// that left the glass. Inside, the step is max(-0.75 * d, TOL(t)).
// TOL is the primary march's hit band, EPS * (1 + 0.05 * t). Once
// hitTolerance(t) lands, that function is TOL. Inside a union,
// |min(dA, dB)| is the depth into the deeper body, and a ball of that
// radius stays inside the union. Inside the clip, max of negatives
// gives the shallower depth, also safe. A smooth-min, or an instance
// whose Lipschitz constant is above 1, overestimates that depth, the
// same reason the primary march under-steps by 0.75, so the step is
// three quarters of it. A secant from the previous inside sample jumps
// toward the exit, capped at 2 mm, the primary march's largest step.
// The first rising sample on a slab straddles the mid-depth kink, so
// that secant overshoots by up to about 0.6 mm and can walk a plate
// 0.3 mm behind the glass as if it were still glass. The jump is taken
// only after two consecutive rising samples, both on the exit side of
// the kink. On a flat wall that secant is the exit. On a curve the
// overshoot stays inside the cap. It is not a 2 mm floor. While the
// field is not rising, a 3 mm square still steps at most 1.125 mm, so
// 256 steps cover at most 288 mm. A 200 mm rod leaves in about 180
// steps.
//
// On exit, push twice the hit band. That point is sampled once, into
// dPrev, and the march steps off it before the loop, so it is not
// sampled again. A hit is a later sample inside the band whose
// distance is lower than the sample before it: a surface being
// approached. Leaving the glass, the distance rises, and the back
// face of the body just left does not count. While the distance is
// rising the step is omega * 0.75 * d, omega 2. If the spheres at
// the last accepted point and the new point stop overlapping, omega
// drops to 1 and the step is taken again from the accepted point.
// While the distance is falling the factor stays 1, the primary
// under-step. The push stays the band, so a plate a millimetre behind
// a thin pane is still a hit.
//
// Still inside after MAX_STEPS returns no back hit. There is no second
// walk.
float marchThroughTransparent(vec3 ro, vec3 rd, float t_start) {
    float t = t_start;
    bool inside = true;
    float tIn = -1.0;
    float dIn = 0.0;
    bool prevRising = false;
    for (int i = 0; i < MAX_STEPS; i++) {
        float d = scene_clipped(ro + rd * t);
        if (d > 0.0) {
            inside = false;
            break;
        }
        float tol = EPS * (1.0 + t * 0.05);
        float stepIn = max(-0.75 * d, tol);
        bool rising = false;
        if (tIn >= 0.0 && d > dIn) {
            rising = true;
        }
        if (rising && prevRising) {
            float toExit = (t - tIn) * (-d) / (d - dIn);
            stepIn = max(stepIn, min(toExit + tol, 0.002));
        }
        prevRising = rising;
        tIn = t;
        dIn = d;
        t += stepIn;
        if (t > MAX_DIST) return -1.0;
    }
    if (inside) return -1.0;
    t += 2.0 * EPS * (1.0 + t * 0.05);
    float dPrev = scene_clipped(ro + rd * t);
    float tAcc = t;
    float stepLen = max(0.75 * dPrev, EPS * (1.0 + t * 0.05));
    t = tAcc + stepLen;
    float omega = 2.0;
    for (int i = 0; i < MAX_STEPS; i++) {
        float d = scene_clipped(ro + rd * t);
        float tol = EPS * (1.0 + t * 0.05);
        if (omega > 1.0 && 0.75 * (dPrev + d) < stepLen) {
            omega = 1.0;
            stepLen = max(0.75 * dPrev, tol);
            t = tAcc + stepLen;
            continue;
        }
        if (d < tol && d < dPrev) return t;
        stepLen = max((d > dPrev ? omega : 1.0) * 0.75 * d, tol);
        dPrev = d;
        tAcc = t;
        t += stepLen;
        if (t > MAX_DIST) return -1.0;
    }
    return -1.0;
}

vec3 calcNormal(vec3 p, float t) {
    // 4-tap tetrahedron normal — more accurate than 6-tap central diff
    vec2 k = vec2(1.0, -1.0) * normalEpsilon(t);
    return normalize(
        k.xyy * scene_viewed(p + k.xyy) +
        k.yyx * scene_viewed(p + k.yyx) +
        k.yxy * scene_viewed(p + k.yxy) +
        k.xxx * scene_viewed(p + k.xxx)
    );
}

// The near plane, once the eye has entered the kept solid. The hit
// sits on that plane (scene_viewed's zero) rather than on the user
// clip, which is now behind the camera. The band is the same idea as
// the user-plane test, with a 0.1 mm floor: hitTolerance near the eye
// collapses to 1e-6 and would miss the cap the march actually stopped on.
bool onNearPlaneCap(vec3 p, float t) {
    if (_eyeInside == 0) return false;
    float along = dot(p - uCamPos, _viewFwd);
    return abs(along - _insideNear) < max(hitTolerance(t) * 4.0, 1e-4);
}

// The ray is inside the solid at a clip. The user plane wins max(sdf,
// plane) when its distance is at least the raw field, within half a
// pixel. That is one extra sdf_scene per hit, outside scene_clipped.
// A hollow part (sdf positive in the cavity) fails the test there, so
// the cap is the wall's ring and the cavity is not filled. The near
// plane: the eye itself is inside, and the hit is the view-aligned
// clip in front of it.
bool onSectionCap(vec3 p, float t) {
    if (onNearPlaneCap(p, t)) return true;
    if (uClipEnabled == 0) return false;
    float planeD = dot(p, uClipPlane.xyz) - uClipPlane.w;
    float px = max(pixelFootprint(t), 1e-8);
    return planeD >= sdf_scene(p) - 0.5 * px;
}

// The finite-difference normal on a thin wall is the wall's side,
// not the cut. The cap faces the camera. A near-plane cut faces back
// along the view; a user-plane cut uses that plane's normal.
vec3 sectionCapNormal(vec3 p, float t, vec3 v) {
    if (onNearPlaneCap(p, t)) return -_viewFwd;
    vec3 n = uClipPlane.xyz;
    if (dot(n, v) < 0.0) n = -n;
    return n;
}

// Flat unlit cap. Linear-RGB mix toward black (or toward white when
// the body is darker than uCapDarkLstar). No Lambert, AO, or shadow:
// the caller skips shadeHit and writes this colour.
float srgbChannelToLinear(float c) {
    return c <= 0.04045 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4);
}

vec3 srgbToLinear3(vec3 c) {
    return vec3(srgbChannelToLinear(c.r),
                srgbChannelToLinear(c.g),
                srgbChannelToLinear(c.b));
}

float labF(float t) {
    float d = 6.0 / 29.0;
    float d3 = d * d * d;
    return t > d3 ? pow(t, 1.0 / 3.0) : t / (3.0 * d * d) + 4.0 / 29.0;
}

float lStarOfLinear(vec3 lin) {
    float y = dot(lin, vec3(0.2126729, 0.7151522, 0.0721750));
    return 116.0 * labF(y) - 16.0;
}

vec3 capFillLinear(vec3 albedo) {
    vec3 lin = srgbToLinear3(albedo);
    if (lStarOfLinear(lin) < uCapDarkLstar) {
        return mix(lin, vec3(1.0), uCapLighten);
    }
    return lin * (1.0 - uCapDarken);
}

// The marched hit is already in the hit band. Snap it onto the plane
// the cap is supposed to be: the analytic ray intersection, rejected
// when a grazing ray would jump. Not an offset surface.
float snapSectionT(vec3 ro, vec3 rd, float t) {
    vec3 p = ro + rd * t;
    float tn = t;
    if (onNearPlaneCap(p, t)) {
        float denom = dot(rd, _viewFwd);
        if (abs(denom) > 1e-8) tn = _insideNear / denom;
    } else if (uClipEnabled != 0) {
        float denom = dot(rd, uClipPlane.xyz);
        if (abs(denom) > 1e-8) {
            tn = (uClipPlane.w - dot(ro, uClipPlane.xyz)) / denom;
        }
    }
    if (tn < 0.0 || abs(tn - t) > 0.01) return t;
    return tn;
}

// gl_FragCoord of a world point, using the same basis main() stored.
// A point behind the eye is not a hatch anchor; the caller still gets
// a finite coordinate.
vec2 projectToFrag(vec3 world) {
    vec3 rel = world - uCamPos;
    float s = dot(rel, _viewFwd);
    float fov = tan(radians(uFov * 0.5));
    float denom = s * fov;
    if (denom < 1e-6) denom = 1e-6;
    vec2 uv = vec2(dot(rel, _viewRight), dot(rel, _viewUp)) / denom;
    return uv * uResolution.y + uResolution * 0.5;
}

// Section-plane origin: the point on the plane closest to the world
// origin (n * w), or the near-plane point on the view axis. Panning
// moves this with the cap, so the hatch does not slide across it.
vec2 sectionPlaneOriginFrag(vec3 p, float t) {
    vec3 origin;
    if (onNearPlaneCap(p, t)) {
        origin = uCamPos + _viewFwd * _insideNear;
    } else {
        origin = uClipPlane.xyz * uClipPlane.w;
    }
    return projectToFrag(origin);
}

float hatchAngleDeg(int id) {
    int body = id < 0 ? 0 : id;
    if (uCapAlternate < 0.5) return 45.0;
    return (body % 2) == 0 ? 45.0 : 135.0;
}

// Analytic coverage of a 1px (times DPR) hatch line. A step on mod()
// stair-steps. coord is linear in gl_FragCoord and perp is unit
// length, so the gradient is exactly 1 device pixel. The constant
// stands in for that length: a derivative here would be taken inside
// the non-uniform cap branch, which GLSL leaves undefined.
//
// The pitch is at least 8 device pixels. The anchor is reduced modulo
// that pitch before it touches the fragment. An eye a fraction of a
// millimetre off the clip projects the plane origin to ~1e8 px, and
// subtracting that raw value quantizes the whole frame to one phase:
// a few wide bands, then a flat fill.
float hatchCoverage(vec2 frag, vec2 origin, float angleDeg) {
    float dpr = max(uDevicePixelRatio, 1.0);
    float pitch = max(max(uCapPitchPx, 8.0) * dpr, 1.0);
    float lineW = max(uCapLinePx, 0.0) * dpr;
    float ang = radians(angleDeg + 90.0);
    vec2 perp = vec2(cos(ang), sin(ang));
    float anchor = dot(origin, perp);
    float phase = 0.0;
    if (anchor == anchor && abs(anchor) < 1.0e6) {
        phase = mod(anchor, pitch);
    }
    float coord = dot(frag, perp) - phase;
    float m = mod(coord, pitch);
    float dist = min(m, pitch - m);
    float aa = 1.0;
    return clamp((lineW * 0.5 - dist) / aa + 0.5, 0.0, 1.0);
}

// Signed distance, in the plane, from p to the solid's surface.
// Negative inside. The silhouette of the cap is that intersection.
// A probe stepped along the plane normal walks out through a 1 mm
// wall when the cut is grazing or lies on the wall's medial axis,
// and the whole band (or the whole cap) comes back as edge colour.
// Dividing by the in-plane part of the material gradient keeps the
// stroke at outline_px on the silhouette from either side. A gradient
// parallel to the plane is the wall face itself, not the cap loop.
float capPlanarDistance(vec3 p, float t, vec3 planeN, float reach, float aa) {
    // |sdf / sinAng| is at least |sdf|, so a pixel past the stroke has
    // outline coverage 0 either way. The centre sample is enough there.
    // The rim, where |sdf| is inside reach + aa, still takes the six
    // taps. A short gradient, or one parallel to the plane, stays
    // interior (-1) on that full path. uCapPlanarForceFull is the test
    // switch that keeps the taps; a shipping frame leaves it at 0.
    float sdf = sdf_scene(p);
    if (uCapPlanarForceFull == 0 && abs(sdf) > reach + aa) return sdf;
    float e = max(pixelFootprint(t) * 0.25, 1.0e-6);
    vec3 g = vec3(
        sdf_scene(p + vec3(e, 0.0, 0.0)) - sdf_scene(p - vec3(e, 0.0, 0.0)),
        sdf_scene(p + vec3(0.0, e, 0.0)) - sdf_scene(p - vec3(0.0, e, 0.0)),
        sdf_scene(p + vec3(0.0, 0.0, e)) - sdf_scene(p - vec3(0.0, 0.0, e)))
        / (2.0 * e);
    float gLen = length(g);
    if (gLen < 1.0e-3) return -1.0;
    vec3 gHat = g / gLen;
    float sinAng = length(gHat - planeN * dot(gHat, planeN));
    if (sinAng < 0.02) return -1.0;
    return sdf / sinAng;
}

// Symmetric stroke centred on the silhouette. `width` is the full
// 1.5 px weight. The march stops about a pixel outside the surface,
// so each side of the zero reaches at least one pixel: no fill
// between the dark stroke and the background, and the same inset
// on both rims of an oblique cut.
float capOutlineCoverage(vec3 p, float t) {
    float px = max(pixelFootprint(t), 1e-8);
    float dpr = max(uDevicePixelRatio, 1.0);
    float width = max(uCapOutlinePx, 0.0) * dpr * px;
    float reach = max(width * 0.5, px);
    float aa = px;
    // The section cap's loop is the user plane. The eye cap's loop is
    // the near plane. Both pass the reach and aa this stroke uses.
    vec3 planeN = onNearPlaneCap(p, t) ? _viewFwd : uClipPlane.xyz;
    float d = capPlanarDistance(p, t, planeN, reach, aa);
    float sd = max(d - reach, -(d + reach));
    return clamp(0.5 - sd / max(aa, 1e-8), 0.0, 1.0);
}

struct CapEval {
    vec3 color;
    float alpha;
    float hole;
};

// color is linear. hole is an edges-style interior (no fill, no hatch):
// the caller writes the background and returns. alpha on an edges
// outline is the coverage times the mark alpha, so the caller can
// blend the stroke over the background.
CapEval evalSectionCap(vec3 p, float t, vec3 albedo, float bodyAlpha, int id) {
    CapEval r;
    r.hole = 0.0;
    float markA = min(1.0, bodyAlpha + uCapAlphaBoost);
    float outline = capOutlineCoverage(p, t);
    if (uSectionStyle != 0) {
        if (outline <= 0.001) {
            r.hole = 1.0;
            r.color = vec3(0.0);
            r.alpha = 0.0;
            return r;
        }
        r.color = srgbToLinear3(uCapEdgeColor);
        r.alpha = outline * markA;
        return r;
    }
    vec3 fill = capFillLinear(albedo);
    vec3 col = fill;
    float a = bodyAlpha;
    if (uCapHatch > 0.5) {
        float cov = hatchCoverage(gl_FragCoord.xy,
                                  sectionPlaneOriginFrag(p, t),
                                  hatchAngleDeg(id));
        vec3 line = fill * (1.0 - uCapLineDarken);
        float ink = cov * uCapLineAlpha;
        col = mix(fill, line, ink);
        a = mix(bodyAlpha, markA, ink);
    }
    if (outline > 0.0) {
        col = mix(col, srgbToLinear3(uCapEdgeColor), outline);
        a = mix(a, markA, outline);
    }
    r.color = col;
    r.alpha = a;
    return r;
}

// ── Ambient occlusion (5-sample cone) ────────────────────────────────────────
float calcAO(vec3 p, vec3 n, float t) {
    float occ = 0.0, sca = 1.0;
    // 5 mm first tap at a fitted view, where that is the frame every
    // section-free golden was shaded with. Closer than EPS, a fixed
    // 5 mm cone is a band; the first tap tracks the pixel, floored
    // at 0.01 mm. The far taps still reach about 0.085 m, which is
    // what the cull pad covers.
    float px = pixelFootprint(t);
    float h0 = px >= EPS ? 0.005 : max(px, 1e-5);
    _cullPrimary = 0;
    for (int i = 1; i <= 5; i++) {
        float h = h0 + 0.08 * float(i) / 5.0;
        float d = scene_viewed(p + h * n);
        occ    += max(0.0, h - d) * sca;
        sca    *= 0.85;
    }
    _cullPrimary = 1;
    return clamp(1.0 - 2.2 * occ, 0.0, 1.0);
}

// ── Soft shadow (penumbra) ────────────────────────────────────────────────────
float softShadow(vec3 ro, vec3 rd, float tmin, float tmax, float k,
                  float surfT) {
    float res = 1.0;
    float t   = tmin;
    // 2 mm minimum step at a fitted view. Closer than EPS that step
    // is many pixels and the penumbra bands; the minimum then tracks
    // the pixel at the shaded point, floored at 0.01 mm. The 0.1 m
    // ceiling is the empty-space stride and stays.
    float px = pixelFootprint(surfT);
    float stepMin = px >= EPS ? 0.002 : max(px, 1e-5);
    _cullPrimary = 0;
    for (int i = 0; i < 32; i++) {
        float d = scene_viewed(ro + rd * t);
        if (d < 0.0001) {
            _cullPrimary = 1;
            return 0.0;
        }
        res = min(res, k * d / t);
        t  += clamp(d, stepMin, 0.1);
        if (t > tmax) break;
    }
    _cullPrimary = 1;
    return clamp(res, 0.0, 1.0);
}

// ── Cook-Torrance GGX BRDF ───────────────────────────────────────────────────
// D — GGX normal distribution
float D_GGX(float NdotH, float roughness) {
    float a  = roughness * roughness;
    float a2 = a * a;
    float d  = NdotH * NdotH * (a2 - 1.0) + 1.0;
    return a2 / (3.14159265 * d * d);
}

// G — Smith GGX geometry masking
float G_Smith(float NdotV, float NdotL, float roughness) {
    float r  = roughness + 1.0;
    float k  = (r * r) / 8.0;
    float gl = NdotL / (NdotL * (1.0 - k) + k);
    float gv = NdotV / (NdotV * (1.0 - k) + k);
    return gl * gv;
}

// F — Fresnel-Schlick
vec3 F_Schlick(float cosTheta, vec3 F0) {
    return F0 + (1.0 - F0) * pow(clamp(1.0 - cosTheta, 0.0, 1.0), 5.0);
}

// Full PBR shading for one light
vec3 pbrLight(
    vec3 albedo, float roughness, float metalness,
    vec3 n, vec3 v, vec3 lDir, vec3 lColor, float lStrength
) {
    vec3 F0 = mix(vec3(0.04), albedo, metalness);
    vec3 l  = normalize(lDir);
    vec3 h  = normalize(v + l);

    float NdotL = max(dot(n, l), 0.0);
    float NdotV = max(dot(n, v), 0.001);
    float NdotH = max(dot(n, h), 0.0);
    float HdotV = max(dot(h, v), 0.0);

    float D = D_GGX(NdotH, roughness);
    float G = G_Smith(NdotV, NdotL, roughness);
    vec3  F = F_Schlick(HdotV, F0);

    vec3 spec   = (D * G * F) / max(4.0 * NdotV * NdotL, 0.001);
    vec3 kD     = (1.0 - F) * (1.0 - metalness);
    vec3 diffuse = kD * albedo / 3.14159265;

    return (diffuse + spec) * lColor * lStrength * NdotL;
}

// ── IBL approximation (hemisphere ambient) ───────────────────────────────────
vec3 iblAmbient(vec3 n, vec3 v, vec3 albedo, float roughness, float metalness, float ao) {
    vec3 F0  = mix(vec3(0.04), albedo, metalness);
    vec3 F   = F_Schlick(max(dot(n, v), 0.0), F0);
    vec3 kD  = (1.0 - F) * (1.0 - metalness);

    // Sky colour as environment proxy — top hemisphere warm, bottom cool
    vec3 skyUp   = vec3(0.18, 0.20, 0.28);   // cooler overhead
    vec3 skyDown = vec3(0.05, 0.05, 0.08);   // dark underside
    vec3 irrad   = mix(skyDown, skyUp, n.y * 0.5 + 0.5);

    // Specular environment (very rough approx — mip-mapped env cube would be better)
    vec3 r       = reflect(-v, n);
    vec3 envUp   = vec3(0.22, 0.24, 0.32);
    vec3 envSpec = mix(skyDown, envUp, clamp(r.y * 0.5 + 0.5, 0.0, 1.0));
    envSpec     *= (1.0 - roughness * 0.7);

    vec3 ambient = kD * albedo * irrad + F * envSpec;
    return ambient * ao;
}

// ── ACES filmic + per-channel contrast ───────────────────────────────────────
vec3 aces(vec3 x) {
    // Narkowicz 2015 approximation
    const float a = 2.51, b = 0.03, c = 2.43, d = 0.59, e = 0.14;
    return clamp((x*(a*x+b))/(x*(c*x+d)+e), 0.0, 1.0);
}

// ── Main ──────────────────────────────────────────────────────────────────────
// ── Per-hit shading helper ────────────────────────────────────────────────────
// Computes the lit surface color at a hit point. Used once for opaque hits,
// twice for transparent (front and back) when alpha blending.
vec3 shadeHit(vec3 p, vec3 n, vec3 v, vec3 albedo,
              float roughness, float metalness, vec3 sky, vec2 uv, float t) {
    vec3 draftTint = draft_overlay_albedo(p, n);
    if (draftTint.x >= 0.0) albedo = draftTint;
    // AO off is a fully lit sample, not a skipped shadeHit: the rest of
    // the lighting stays so a mask run differs from an all-on frame only
    // by this term.
    float ao = 1.0;
    if ((uShadeMask & SHADE_AO) != 0) {
        /*LEAF_PASS:ao_begin*/
        ao = calcAO(p, n, t);
        /*LEAF_PASS:ao_end*/
    }

    // Subtle orientation-based roughness variation — edge chamfers slightly rougher
    float edgeFactor = 1.0 - abs(dot(n, vec3(0.0, 0.0, 1.0)));
    roughness += edgeFactor * 0.08;

    // Three-light studio rig
    vec3 lKeyDir   = normalize(vec3(2.0, 3.0, 1.5));
    vec3 lKeyColor = vec3(1.00, 0.96, 0.90);
    float keyShad = 1.0;
    if ((uShadeMask & SHADE_SHADOW) != 0) {
        /*LEAF_PASS:shadow_begin*/
        keyShad = softShadow(p + n * 0.002, lKeyDir, 0.01, 1.5, 12.0, t);
        /*LEAF_PASS:shadow_end*/
    }
    vec3  keyLight = pbrLight(albedo, roughness, metalness,
                              n, v, lKeyDir, lKeyColor, 3.2) * keyShad;

    vec3 lFillDir   = normalize(vec3(-2.0, 0.8, -0.5));
    vec3 lFillColor = vec3(0.60, 0.70, 0.95);
    vec3  fillLight = pbrLight(albedo, roughness, metalness,
                               n, v, lFillDir, lFillColor, 0.6);

    vec3 lBackDir   = normalize(vec3(-0.5, 1.5, -2.5));
    vec3 lBackColor = vec3(0.45, 0.55, 0.90);
    vec3  backLight = pbrLight(albedo, roughness, metalness,
                               n, v, lBackDir, lBackColor, 0.9);

    vec3 amb = iblAmbient(n, v, albedo, roughness, metalness, ao);
    vec3 col = amb + keyLight + fillLight + backLight;

    float bounce = max(0.0, -dot(n, vec3(0.0, 1.0, 0.0)));
    col += albedo * vec3(0.04, 0.05, 0.08) * bounce * ao;

    // Fog / depth fade
    float fog = 1.0 - exp(-0.8 * max(0.0, t - 0.3));
    col = mix(col, sky * 0.4, fog * 0.15);

    return col;
}

void main() {
    vec2  uv  = (gl_FragCoord.xy - uResolution * 0.5) / uResolution.y;
    float fov = tan(radians(uFov * 0.5));

    // Source of truth: kenforma.gpu.view_basis.pole_safe_basis.
    // |cross(forward, reference)| < 1e-9 selects the next axis.
    // Order: uCamUp (world +Z when the uniform is zero), then
    // fallback +Y, then fallback +X when forward is itself
    // parallel to +Y. Off the pole, right is
    // normalize(cross(fwd, uCamUp)).
    vec3 fwd   = normalize(uCamTarget - uCamPos);
    _viewFwd = fwd;
    _viewDist = length(uCamTarget - uCamPos);
    vec3 refUp = uCamUp;
    if (dot(refUp, refUp) < 1e-12) {
        refUp = vec3(0.0, 0.0, 1.0);
    }
    vec3 right = cross(fwd, refUp);
    if (length(right) < 1e-9) {
        right = cross(fwd, vec3(0.0, 1.0, 0.0));
        if (length(right) < 1e-9) {
            // forward is parallel to +Y; +X is the last resort.
            right = cross(fwd, vec3(1.0, 0.0, 0.0));
        }
    }
    right = normalize(right);
    vec3 up    = cross(right, fwd);
    _viewRight = right;
    _viewUp = up;

    vec3 ro = uCamPos;
    vec3 rd = normalize(fwd + fov * (uv.x * right + uv.y * up));

    // ── Sky / background ──────────────────────────────────────────────────────
    float hy     = rd.y * 0.5 + 0.5;
    vec3 skyZen  = uSkyTop;
    vec3 skyHor  = uSkyBottom;
    vec3 skyMid  = mix(uSkyBottom, uSkyTop, 0.5);
    vec3 sky     = mix(skyHor, skyMid, smoothstep(0.0, 0.3, hy));
    sky          = mix(sky,   skyZen, smoothstep(0.3, 1.0, hy));

    // Background color helper — returns ground or sky depending on ray dir
    vec3 bgColor = sky;
    {
        float tg = (-0.005 - ro.y) / rd.y;
        if (tg > 0.0 && tg < MAX_DIST) {
            vec3 gp = ro + rd * tg;
            vec2 gc = fract(gp.xz / 0.02) - 0.5;
            float gd = min(abs(gc.x), abs(gc.y));
            float grid = 1.0 - smoothstep(0.0, 0.015, gd);
            float fade = 1.0 - smoothstep(0.1, 0.5, length(gp.xz - uCamTarget.xz));
            vec3 groundBase = uGridMinor;
            vec3 groundGrid = uGridMajor;
            bgColor = mix(groundBase, groundGrid, grid * fade * 0.6);
        }
    }

    // ── Scene hit ─────────────────────────────────────────────────────────────
    // Zeroed immediately before the primary march, so the count covers
    // that march and nothing before it — the background and the grid
    // evaluate no leaves, but a later normal or shadow march would, and
    // counting those would answer a different question.
    _leafEvals = 0;
    _nodeVisits = 0;
    /*LEAF_PASS:reset*/
    int primary_steps;
    float t = march_counted(ro, rd, primary_steps);
    /*LEAF_PASS:after_primary*/

    // Debug mode: report how hard that march worked instead of shading
    // it. Reads the count of the march above rather than doing one of its
    // own, so the histogram describes the frame that actually ships.
    if (uDebugMode == 1) {
        fragColor = vec4(float(clamp(primary_steps - 1, 0, 255)) / 255.0,
                         t < 0.0 ? 0.0 : 1.0, 0.0, 1.0);
        return;
    }

    // Leaf-evaluation mode: sixteen bits, red low and green high,
    // because thirteen instances over up to 256 steps is thousands and
    // a byte would wrap the busiest rays onto the quietest. Blue is the
    // hit flag; alpha marks the pixel as written.
    if (uDebugMode == 2) {
        int _le = clamp(_leafEvals, 0, 65535);
        fragColor = vec4(float(_le & 255) / 255.0,
                         float(_le >> 8) / 255.0,
                         t < 0.0 ? 0.0 : 1.0, 1.0);
        return;
    }

    // Node-visit mode. Same packing as the leaf count, so the same
    // decode sums a frame. Read here, before shadow and AO, so the
    // total is the primary march — the march --leaves already reports.
    // Mode 5, not mode 4: mode 4 is the transparent-pixel fraction.
    if (uDebugMode == 5) {
        int _nv = clamp(_nodeVisits, 0, 65535);
        fragColor = vec4(float(_nv & 255) / 255.0,
                         float(_nv >> 8) / 255.0,
                         t < 0.0 ? 0.0 : 1.0, 1.0);
        return;
    }

    // Pick mode: emit the instance ID. Small scenes (N ≤ 65535) keep
    // the 16-bit pack: red low, alpha high, miss 65535, usable 0..65534.
    // Past that, 24 bits in red/alpha/green, miss 16777215, usable
    // 0..16777214. Still RGBA8 — a 32-bit buffer is a product call.
    //
    // Transparency-aware: a body below kTransparentAlpha is see-through.
    // The click walks to the first opaque surface, or keeps this body
    // when nothing is behind it. uPickKeepTransparent is the box/lasso
    // second pass: stop on the transparent surface so it can be selected.
    // The hop still stops on a section cap so it does not walk out of
    // the cut. marchThroughTransparent is not edited here.
    if (uPickMode > 0) {
        if (t < 0.0) {
            // 16-bit miss is (1,0,0,1) = id 65535. 24-bit miss is
            // (1,1,0,1) = id 16777215. The branch is uNumInstances so
            // a small scene still writes the shipping sentinel.
            if (uNumInstances > 65535) {
                fragColor = vec4(1.0, 1.0, 0.0, 1.0);  // 24-bit miss
            } else {
                fragColor = vec4(1.0, 0.0, 0.0, 1.0);  // miss sentinel
            }
            return;
        }
        vec3 p_pick = ro + rd * t;
        float t_hit = t;
        int  id_pick = 0;
        if (uNumInstances > 0) {
            id_pick = clamp(sdf_instance_id(p_pick), 0, uNumInstances - 1);
            float alpha = matTransparency(id_pick);
            // Up to 4 transparent layers — handles a transparent shell over
            // a transparent baffle over an opaque part. Cap prevents
            // infinite loops if the SDF has degenerate geometry.
            float t_cur = t;
            for (int hop = 0; hop < 4; hop++) {
                // A cap pixel picks its body. Walking out of the cut
                // would report whatever is behind the solid.
                if (uPickKeepTransparent != 0) break;
                if (uClipEnabled != 0 && onSectionCap(p_pick, t_cur)) break;
                if (alpha >= kTransparentAlpha) break;
                float t_next = marchThroughTransparent(ro, rd, t_cur + 0.001);
                if (t_next < 0.0) {
                    // Nothing else behind it — fall back to the transparent
                    // hit anyway. Better to pick something than nothing.
                    break;
                }
                t_cur = t_next;
                p_pick = ro + rd * t_cur;
                id_pick = clamp(sdf_instance_id(p_pick), 0, uNumInstances - 1);
                alpha = matTransparency(id_pick);
            }
            // After the transparency hops, this is the surface the user
            // actually picked — the one whose face they mean.
            t_hit = t_cur;
        }
        // Green/blue carry the ray distance as a 16-bit code. They were
        // written as zero before; the face channel therefore costs no
        // second target, no second pass and no extra bandwidth. The CPU
        // reconstructs the hit point from it and resolves the face, which
        // keeps the part that can be wrong in a language this project can
        // test without a GPU.
        //
        // Past 65 535 instances the 16-bit id is the next 1M-ladder
        // ceiling. Staying in RGBA8 (a 32-bit buffer is a product call)
        // the extra eight id bits take green; depth drops to 8 bits in
        // blue. Small-scene arithmetic below is unchanged.
        if (uNumInstances > 65535) {
            float code8 = floor(clamp(t_hit / max(uPickTScale, 1e-6), 0.0, 1.0)
                                * 255.0 + 0.5);
            int id_lo24 = id_pick & 255;
            int id_mid24 = (id_pick >> 8) & 255;
            int id_hi24 = (id_pick >> 16) & 255;
            fragColor = vec4(float(id_lo24) / 255.0,
                             float(id_hi24) / 255.0,
                             code8 / 255.0,
                             float(id_mid24) / 255.0);
            return;
        }
        float code = floor(clamp(t_hit / max(uPickTScale, 1e-6), 0.0, 1.0)
                           * 65535.0 + 0.5);
        float hi = floor(code / 256.0);
        float lo = code - hi * 256.0;
        // The id is 16 bits: red its low byte, alpha its high byte. Red
        // alone capped a pickable scene at 255 instances, and the miss
        // sentinel took one of those. Alpha was written as 1.0 and read
        // by nothing, so the pick pixel now uses all 32 bits: 16 of id
        // and 16 of depth. The old sentinel survives unchanged — red 255
        // with alpha 255 is 65 535, which is the reserved miss id.
        float id_hi = floor(float(id_pick) / 256.0);
        float id_lo = float(id_pick) - id_hi * 256.0;
        fragColor = vec4(id_lo / 255.0, hi / 255.0, lo / 255.0,
                         id_hi / 255.0);
        return;
    }

    if (t < 0.0) {
        /*LEAF_PASS:miss*/
        fragColor = vec4(bgColor, 1.0);
        return;
    }

    // ── First surface ─────────────────────────────────────────────────────────
    vec3  p1 = ro + rd * t;
    /*LEAF_PASS:normal_begin*/
    vec3  n1 = calcNormal(p1, t);
    /*LEAF_PASS:normal_end*/
    vec3  v  = -rd;

    vec3  albedo1;
    float roughness1;
    float metalness1;
    float alpha1 = 1.0;
    int   id1    = -1;  // -1 = single-part mode or no instance
    if (uNumInstances > 0) {
        /*LEAF_PASS:id_begin*/
        id1        = clamp(sdf_instance_id(p1), 0, uNumInstances - 1);
        /*LEAF_PASS:id_end*/
        albedo1    = matAlbedo(id1);
        roughness1 = matRoughness(id1);
        metalness1 = matMetalness(id1);
        alpha1     = matTransparency(id1);
    } else {
        albedo1    = uAlbedo;
        roughness1 = uRoughness;
        metalness1 = uMetalness;
        alpha1     = 1.0 - uSolidGhost;
    }

    // A cap is the analytic plane hit. shadeHit is the lit branch
    // only: no Lambert, AO or shadow on the cut. Vignette and aces()
    // below are the frame's display transform and still apply, so an
    // opaque cap matches the faces beside it. Edges style with no
    // stroke is a hole: the same raw background a miss writes, so the
    // interior is not highlight-tinted. _edgeCov >= 0 blends that
    // stroke over the background after the display transform.
    float _edgeCov = -1.0;
    int _frontIsCap = 0;
    vec3 col;
    // Extra sdf_scene. Not called when the clip is off, so an unclipped
    // hit stays on shadeHit.
    if (uClipEnabled != 0 && onSectionCap(p1, t)) {
        _frontIsCap = 1;
        // The eye cap is opaque. A transparent body would otherwise
        // composite every pixel and the parts behind read as outlines.
        // A user-plane cut keeps the body's alpha.
        bool eyeCap = onNearPlaneCap(p1, t);
        t = snapSectionT(ro, rd, t);
        p1 = ro + rd * t;
        n1 = sectionCapNormal(p1, t, v);
        float capAlpha = eyeCap ? 1.0 : alpha1;
        CapEval cap = evalSectionCap(p1, t, albedo1, capAlpha, id1);
        if (cap.hole > 0.5) {
            fragColor = vec4(bgColor, 1.0);
            return;
        }
        col = cap.color;
        if (uSectionStyle != 0) {
            _edgeCov = clamp(cap.alpha, 0.0, 1.0);
            alpha1 = 1.0;
        } else {
            alpha1 = cap.alpha;
        }
    } else {
        col = shadeHit(p1, n1, v, albedo1, roughness1, metalness1, sky, uv, t);
    }

    /*TRANSPARENT_FRACTION*/
    // ── Single-layer transparency ─────────────────────────────────────────────
    // If the front instance is transparent, march past it to find what's
    // behind, shade that, and alpha-blend. Single bounce only — deeper
    // transparent surfaces would need multi-layer (Option B).
    int id_back = -1;   // promoted to outer scope so outline can apply
    if (alpha1 < kTransparentAlpha && _frontIsCap != 0
            && (uShadeMask & SHADE_TRANSPARENT) != 0) {
        // The cut is not a front face. marchThroughTransparent walks
        // out of a negative field in world steps and terraces whatever
        // is seen through the cap. Body alpha composites over the
        // background instead. A hollow SDF stays a ring: the plane
        // term does not win in the cavity, so nothing here fills it.
        col = mix(bgColor, col, alpha1);
    } else if (alpha1 < kTransparentAlpha && (uShadeMask & SHADE_TRANSPARENT) != 0) {
        // Walk through the front transparent body and find the next
        // surface (or background). marchThroughTransparent handles
        // the negative-SDF region inside the body — without it, the
        // ray immediately re-detects the back face of the SAME body
        // (since we're starting in negative-SDF territory just past
        // the front surface), and the alpha blend is body-front
        // mixed with body-back, which looks opaque.
        /*LEAF_PASS:trans_begin*/
        float t_back = marchThroughTransparent(ro, rd, t + 0.001);
        /*LEAF_PASS:trans_end*/
        vec3 backCol;
        if (t_back < 0.0) {
            backCol = bgColor;
        } else {
            vec3  p2 = ro + rd * t_back;
            /*LEAF_PASS:second_begin*/
            vec3  n2 = calcNormal(p2, t_back);
            vec3  albedo2;
            float roughness2;
            float metalness2;
            if (uNumInstances > 0) {
                id_back = clamp(sdf_instance_id(p2), 0, uNumInstances - 1);
                albedo2    = matAlbedo(id_back);
                roughness2 = matRoughness(id_back);
                metalness2 = matMetalness(id_back);
            } else {
                albedo2    = uAlbedo;
                roughness2 = uRoughness;
                metalness2 = uMetalness;
            }
            if (uClipEnabled != 0 && onSectionCap(p2, t_back)) {
                t_back = snapSectionT(ro, rd, t_back);
                p2 = ro + rd * t_back;
                n2 = sectionCapNormal(p2, t_back, v);
                float backAlpha = 1.0;
                if (uNumInstances > 0 && id_back >= 0) {
                    backAlpha = matTransparency(id_back);
                }
                CapEval capB = evalSectionCap(p2, t_back, albedo2, backAlpha, id_back);
                if (capB.hole > 0.5) {
                    backCol = bgColor;
                } else if (uSectionStyle != 0) {
                    // capB.color is linear, same as the front stroke.
                    // Gamma here, then aces() and gamma in the shared
                    // tail, turns the 0.10 edge into about 0.39.
                    backCol = mix(bgColor, capB.color, clamp(capB.alpha, 0.0, 1.0));
                } else {
                    backCol = capB.color;
                }
            } else {
                backCol = shadeHit(p2, n2, v, albedo2, roughness2, metalness2,
                                   sky, uv, t_back);
            }
            /*LEAF_PASS:second_end*/
            // If the BACK hit is the selected instance, apply a strong
            // color shift to backCol BEFORE blending with the transparent
            // front. The rim-only outline used at the front hit is too
            // subtle through alpha blend (visible parts of through-shell
            // geometry are usually face-on, where rim≈0), so we boost
            // the base tint heavily here. The blue-cyan shift is what
            // the user notices through the tinted shell.
            // The same three levels as the front hit, boosted. The
            // rim-only outline used there is too subtle through an alpha
            // blend — visible through-shell geometry is usually face-on,
            // where rim is near zero — so the base tint carries it here.
            float rim_b = pow(1.0 - abs(dot(n2, v)), 3.0);
            if (onHoveredFace(p2)) {
                backCol = mix(backCol, uHoverFaceColor, 0.22) * 1.12;
            }
            if (uMultiEmphasis != 0 && (instanceOnMultiList(id_back)
                    || (uNumInstances == 0 && uSelectedInstance == 0))) {
                if (uHighlightKind == 0) {
                    backCol = mix(backCol, uMultiPartColor + uMultiFaceColor
                                           * 0.20, 0.40) * 1.20;
                    backCol += uMultiPartColor * rim_b * 0.9;
                } else {
                    backCol = mix(backCol, uMultiPartColor, 0.30) * 1.12;
                    if (onHighlightedFace(p2)) {
                        backCol = mix(backCol, uMultiFaceColor, 0.35) * 1.15;
                        backCol += uMultiFaceColor * rim_b * 1.0;
                    }
                }
            // Mirrors onSelected: id_back stays -1 in a part run, so
            // the index-only test left a see-through single part
            // untinted (UXC MEDIUM 3 / #3548).
            } else if ((uNumInstances > 0)
                    ? (uSelectedInstance >= 0 && id_back == uSelectedInstance)
                    : (uSelectedInstance == 0)) {
                if (uHighlightKind == 0) {
                    // Whole-instance through the shell, unchanged.
                    backCol = mix(backCol, uSelPartColor + uSelFaceColor
                                           * 0.35, 0.55) * 1.4;
                    backCol += uSelFaceColor * rim_b * 1.6;
                } else {
                    backCol = mix(backCol, uSelPartColor, 0.40) * 1.20;
                    if (onHighlightedFace(p2)) {
                        backCol = mix(backCol, uSelFaceColor, 0.45) * 1.25;
                        backCol += uSelFaceColor * rim_b * 1.6;
                    }
                }
            }
        }
        col = mix(backCol, col, alpha1);
    }

    // ── Selection outline glow ────────────────────────────────────────────────
    // If this pixel is on the selected instance, brighten near the silhouette
    // edge. Edge detection: where the surface normal is nearly perpendicular
    // to the view direction, we're at the rim/silhouette.
    // Is this pixel on the thing the UI selected?
    //
    // In assembly mode that is an instance-index match. In single-part
    // mode there is one body and no instance table, so id1 stays -1 —
    // the material lookups have no row to read — and the index test can
    // never hold.
    //
    // Lead #3546 (option a): a part run therefore selects on
    // uSelectedInstance == 0. set_selected_instance(0) uploads that
    // index and clears _highlight_face, so uHighlightKind is 0 and
    // the whole-instance branch tints the body with uSelPartColor —
    // the same colour an assembly instance uses. The old conjunct
    // (uSelectedInstance == 0 && uHighlightKind != 0) left that click
    // as a 0 px paint: uNumInstances is 0 on a part run. A later
    // set_highlight_face still takes the face arm unchanged.
    bool onSelected = (uNumInstances > 0)
        ? (uSelectedInstance >= 0 && id1 == uSelectedInstance)
        : (uSelectedInstance == 0);

    // When a face has been resolved, the emphasis is confined to that
    // face; with none set, offHighlightedFace is always false and this is
    // the whole-instance emphasis exactly as it was. Andrew's report was
    // that lighting the whole instance is "not useful" when both faces
    // being mated are on instances of the same shape.
    // ── Emphasis, three levels at once (U2) ───────────────────────────────────
    //
    // SolidWorks and NX light the picked face solid, its part lighter,
    // and the face under the cursor fainter than either, all at the same
    // time. Before this a click gave whole-instance emphasis and only
    // mate mode gave the face tint: one level at a time, never two.
    //
    // Weakest first, so a pixel that is all three -- the hovered face of
    // the selected part -- reads as the selected face rather than as a
    // muddle. The three colours are uniforms so the UI seat can match a
    // house style without a shader change.
    float rim = 1.0 - abs(dot(n1, v));   // 0 at face-on, 1 at silhouette
    rim = pow(rim, 3.0);                 // most of it at the edge

    // Level 3: pre-selection. Independent of selection, because the
    // point of hover is to say what a click WOULD pick.
    if (onHoveredFace(p1)) {
        col = mix(col, col * 1.08 + uHoverFaceColor * 0.08, 0.30);
    }

    if (uMultiEmphasis != 0 && (instanceOnMultiList(id1)
            || (uNumInstances == 0 && onSelected))) {
        // Multi-selection: every listed instance, derived tint. The
        // latest face (if any) uses uMultiFaceColor so a box of many
        // faces does not read as one primary click. Hover already
        // applied above and is a different stored colour.
        if (uHighlightKind == 0) {
            col += uMultiPartColor * rim * 0.9;
            col = mix(col, col * 1.08 + uMultiPartColor * 0.28, 0.16);
        } else {
            col = mix(col, col * 1.08 + uMultiPartColor * 0.18, 0.14);
            if (onHighlightedFace(p1)) {
                col += uMultiFaceColor * rim * 1.0;
                col = mix(col, col * 1.10 + uMultiFaceColor * 0.10, 0.22);
            }
        }
    } else if (onSelected) {
        if (uHighlightKind == 0) {
            // No face resolved: whole-instance emphasis, unchanged from
            // what shipped. This is the plain-click path in a part run
            // and anywhere the UI has not resolved a face.
            col += uSelFaceColor * rim * 1.6;
            col = mix(col, col * 1.15 + uSelPartColor * 0.32, 0.20);
        } else {
            // Level 2: the whole part, lighter. This is the level that
            // was missing -- a click lit the part OR the face, and
            // Andrew wants both.
            col = mix(col, col * 1.12 + uSelPartColor * 0.24, 0.18);
            // Level 1: the picked face, solid, on top.
            if (onHighlightedFace(p1)) {
                col += uSelFaceColor * rim * 1.6;
                col = mix(col, col * 1.15 + uSelFaceColor * 0.12, 0.30);
            }
        }
    }

    // Level 3 again, on top of a feature's face set (l39_260, UXC
    // condition on l39_252): a feature pick lights up to 16 faces at
    // selection strength, which buries the hover applied above on every
    // one of them. Re-apply it on a lit set face so pre-selection still
    // says which face a click would pick. A single picked face keeps the
    // order above: its hover reads as the selected face, as it always has.
    // Rim-weighted (l39_262, #4274 UXC F1): the selected face's own rim
    // add (uSelFaceColor * rim * 1.6) saturates the silhouette, so the
    // plain mix alone fell to ~0.2 of unselected hover there after
    // ACES + gamma. Only the selected instance (GPU L1): a flush face of
    // another instance within uHighlightTol of the set is not re-mixed.
    if (uHighlightSetCount > 0 && onSelected
            && onHoveredFace(p1) && onHighlightedFace(p1)) {
        col += uHoverFaceColor * rim * 2.0;
        col = mix(col, col * 1.08 + uHoverFaceColor * 0.08, 0.30);
    }

    // Display transform, shared with lit faces. An opaque cap has
    // already skipped shadeHit. Skipping vig and aces() here left the
    // cut about 30% darker than its own faces and full brightness in
    // the corners, where vig² is about 0.4.
    float vig = 1.0 - dot(uv * 0.6, uv * 0.6);
    col *= vig * vig;
    col = aces(col);
    col = pow(max(col, 0.0), vec3(1.0 / 2.2));
    if (_edgeCov >= 0.0) {
        col = mix(bgColor, col, _edgeCov);
    }

    /*LEAF_PASS:emit*/
    fragColor = vec4(col, 1.0);
}
"""


# ── Material color palette ────────────────────────────────────────────────────

_MATERIAL_PRESETS = {
    'aluminum':       ((0.70, 0.73, 0.77), 0.28, 0.85),
    'steel':          ((0.52, 0.54, 0.58), 0.22, 0.90),
    'stainless':      ((0.62, 0.63, 0.66), 0.18, 0.92),
    'titanium':       ((0.62, 0.59, 0.54), 0.32, 0.80),
    'copper':         ((0.78, 0.50, 0.32), 0.25, 0.95),
    'brass':          ((0.80, 0.68, 0.35), 0.30, 0.88),
    'carbon_fiber':   ((0.14, 0.15, 0.17), 0.45, 0.20),
    'abs_plastic':    ((0.85, 0.84, 0.80), 0.75, 0.02),
    'nylon':          ((0.90, 0.88, 0.82), 0.80, 0.01),
    'anodized_blue':  ((0.25, 0.45, 0.78), 0.35, 0.65),
    'anodized_red':   ((0.75, 0.25, 0.25), 0.35, 0.65),
    'anodized_black': ((0.08, 0.09, 0.10), 0.30, 0.70),
    'anodized_green': ((0.25, 0.60, 0.35), 0.35, 0.65),
    'anodized_gold':  ((0.78, 0.62, 0.20), 0.35, 0.65),
    'gold':           ((0.94, 0.78, 0.32), 0.15, 0.98),
}

_RANDOM_PALETTE = [
    ((0.68, 0.52, 0.45), 0.40, 0.60),  # terracotta
    ((0.42, 0.62, 0.68), 0.38, 0.62),  # steel blue
    ((0.55, 0.68, 0.45), 0.42, 0.55),  # sage green
    ((0.72, 0.58, 0.42), 0.36, 0.65),  # warm brass
    ((0.58, 0.45, 0.72), 0.40, 0.58),  # slate purple
    ((0.68, 0.42, 0.42), 0.38, 0.65),  # muted red
    ((0.45, 0.68, 0.62), 0.40, 0.58),  # teal
    ((0.65, 0.65, 0.42), 0.42, 0.55),  # olive
]


def _part_material(part) -> tuple:
    """
    Return (albedo_rgb, roughness, metalness) for a part.

    Priority:
    1. material.color_hue → Oklch(L=0.68, C=0.12, h) albedo
       (auto-assigned per part name, stable across sessions)
    2. Preset lookup by material name
    3. Hash-based palette fallback
    """
    if part is None:
        return _MATERIAL_PRESETS['aluminum']

    mat = getattr(part, 'material', None)

    # 1. Oklch hue (primary — auto-set by Part.__init__)
    hue = getattr(mat, 'color_hue', None) if mat else None
    if hue is not None:
        # Strip Pint quantity if the AST transformer accidentally wrapped it.
        # Specific failure modes: hue is a non-numeric type (TypeError), or a
        # Quantity whose magnitude isn't a single value (AttributeError on
        # array-like wraps). Anything else is a real bug we want to surface.
        try:
            hue = float(hue.magnitude) if hasattr(hue, 'magnitude') else float(hue)
        except (TypeError, ValueError, AttributeError):
            hue = None
    if hue is not None:
        try:
            from kenforma.color.oklch import part_color_from_hue
            albedo    = part_color_from_hue(hue)
            # Roughness/metalness from material preset if available
            mat_name  = (getattr(mat, 'name', '') or '').lower().replace(' ','_')
            rough, metal = 0.35, 0.75   # defaults
            for key, (_, r, m) in _MATERIAL_PRESETS.items():
                if key in mat_name or mat_name in key:
                    rough, metal = r, m
                    break
            return (albedo, rough, metal)
        except (ImportError, ValueError, TypeError) as e:
            # ImportError if the color module is missing; ValueError/TypeError
            # if the hue is out of range or wrong type. Any other exception
            # (e.g. assertion failures in the color math) is a real bug.
            import logging
            logging.getLogger('kenforma.viewport').warning(
                "Failed to compute Oklch color from hue=%r: %s; "
                "falling back to material preset.", hue, e,
            )

    # 2. Named preset
    name = (getattr(mat, 'name', '') or '').lower().replace(' ', '_').replace('-', '_')
    for key, vals in _MATERIAL_PRESETS.items():
        if key in name or name in key:
            return vals
    for alias, preset in [
        ('al','aluminum'),('6061','aluminum'),('7075','aluminum'),
        ('304','stainless'),('316','stainless'),('4140','steel'),
        ('ti','titanium'),('cf','carbon_fiber'),('cfrp','carbon_fiber'),
        ('pla','abs_plastic'),('petg','abs_plastic'),
    ]:
        if alias in name:
            return _MATERIAL_PRESETS[preset]

    # 3. Palette fallback
    idx = abs(hash(getattr(part, 'name', '') or '')) % len(_RANDOM_PALETTE)
    return _RANDOM_PALETTE[idx]


# ── Shading-attribution mask ──────────────────────────────────────────────────
#
# Bits of ``uShadeMask``. The viewport uploads ``SHADE_ALL`` unless a
# harness asks otherwise, so the default frame takes every branch.

SHADE_SHADOW = 1
SHADE_AO = 2
SHADE_TRANSPARENT = 4
SHADE_ALL = SHADE_SHADOW | SHADE_AO | SHADE_TRANSPARENT

#: Debug mode 3 writes one of these per capture, in this order, through
#: the same 16-bit framebuffer encoding as mode 2. ``all`` is the
#: fragment's ``_leafEvals`` after every pass, which is the primary
#: march plus the shading passes.
LEAF_PASSES = (
    'primary',
    'normal',
    'id',
    'ao',
    'shadow',
    'transparent',
    'second_shade',
    'all',
)


# Sentinels in ``_FRAG_TEMPLATE``. Comments until debug mode 3 is
# selected; ``instrument_leaf_passes`` turns them into the counters.
# A shipping compile never sees ``uDebugMode == 3``.
_LEAF_PASS_GLSL = {
    '/*LEAF_PASS:decl*/': """
int _leafPrimary = 0;
int _leafNormal = 0;
int _leafId = 0;
int _leafAO = 0;
int _leafShadow = 0;
int _leafTransparent = 0;
int _leafSecond = 0;
int _leafSecondShade = 0;
uniform int uLeafPass;

int _leafPassShown() {
    if (uLeafPass == 1) return _leafNormal;
    if (uLeafPass == 2) return _leafId;
    if (uLeafPass == 3) return _leafAO;
    if (uLeafPass == 4) return _leafShadow;
    if (uLeafPass == 5) return _leafTransparent;
    if (uLeafPass == 6) return _leafSecond;
    if (uLeafPass == 7) return _leafEvals;
    return _leafPrimary;
}

void _writeLeafPass(float hit01) {
    int _le = clamp(_leafPassShown(), 0, 65535);
    fragColor = vec4(float(_le & 255) / 255.0,
                     float(_le >> 8) / 255.0,
                     hit01, 1.0);
}
""",
    '/*LEAF_PASS:reset*/': """
    _leafPrimary = 0;
    _leafNormal = 0;
    _leafId = 0;
    _leafAO = 0;
    _leafShadow = 0;
    _leafTransparent = 0;
    _leafSecond = 0;
    _leafSecondShade = 0;
""",
    '/*LEAF_PASS:after_primary*/': '    _leafPrimary = _leafEvals;\n',
    '/*LEAF_PASS:normal_begin*/': '    int _leafMarkNormal = _leafEvals;\n',
    '/*LEAF_PASS:normal_end*/': (
        '    _leafNormal += _leafEvals - _leafMarkNormal;\n'),
    '/*LEAF_PASS:id_begin*/': '        int _leafMarkId = _leafEvals;\n',
    '/*LEAF_PASS:id_end*/': (
        '        _leafId += _leafEvals - _leafMarkId;\n'),
    '/*LEAF_PASS:ao_begin*/': '        int _leafMarkAO = _leafEvals;\n',
    '/*LEAF_PASS:ao_end*/': (
        '        if (_leafSecondShade == 0) '
        '_leafAO += _leafEvals - _leafMarkAO;\n'),
    '/*LEAF_PASS:shadow_begin*/': '        int _leafMarkShadow = _leafEvals;\n',
    '/*LEAF_PASS:shadow_end*/': (
        '        if (_leafSecondShade == 0) '
        '_leafShadow += _leafEvals - _leafMarkShadow;\n'),
    '/*LEAF_PASS:trans_begin*/': '        int _leafMarkTrans = _leafEvals;\n',
    '/*LEAF_PASS:trans_end*/': (
        '        _leafTransparent += _leafEvals - _leafMarkTrans;\n'),
    '/*LEAF_PASS:second_begin*/': """
            _leafSecondShade = 1;
            int _leafMarkSecond = _leafEvals;
""",
    '/*LEAF_PASS:second_end*/': """
            _leafSecond += _leafEvals - _leafMarkSecond;
            _leafSecondShade = 0;
""",
    '/*LEAF_PASS:miss*/': """
        if (uDebugMode == 3) { _writeLeafPass(0.0); return; }
""",
    '/*LEAF_PASS:emit*/': """
    if (uDebugMode == 3) { _writeLeafPass(t < 0.0 ? 0.0 : 1.0); return; }
""",
}


def instrument_transparent_fraction(src: str, enabled: bool) -> str:
    """Compile debug mode 4, or leave the shipping shader alone.

    Mode 4 writes red 255 when the front hit's alpha is below
    ``kTransparentAlpha`` and the hit is not a section cap, and red 0
    for an opaque hit or a cap pixel. A headless capture counts those
    pixels. The shipping compile never sees the branch: ``enabled``
    False returns ``src`` with the sentinel still a comment.
    """
    if not enabled:
        return src
    key = '/*TRANSPARENT_FRACTION*/'
    if key not in src:
        raise ValueError(
            'transparent-fraction marker missing from the fragment shader')
    # The sentinel sits indented in main(), after _frontIsCap is set.
    # The replacement keeps that indent and writes alpha 1, the same
    # "this pixel was drawn" mark the other debug modes use. A cap
    # pixel is not a transparent front.
    repl = """if (uDebugMode == 4) {
        fragColor = vec4(alpha1 < kTransparentAlpha && _frontIsCap == 0 ? 1.0 : 0.0, 1.0, 0.0, 1.0);
        return;
    }
"""
    return src.replace(key, repl, 1)


def instrument_leaf_passes(src: str, enabled: bool) -> str:
    """Splice debug mode 3 into an assembled fragment shader.

    ``enabled`` False returns ``src`` unchanged, sentinels and all.
    Those sentinels are comments, so the compiled shipping shader has
    no pass counters and no ``uDebugMode == 3`` branch. True replaces
    every sentinel; a missing one is a drifted template, not a quiet
    zero.
    """
    if not enabled:
        return src
    missing = [key for key in _LEAF_PASS_GLSL if key not in src]
    if missing:
        raise ValueError(
            'leaf-pass debug markers missing from the fragment shader: '
            + ', '.join(missing))
    for key, repl in _LEAF_PASS_GLSL.items():
        src = src.replace(key, repl, 1)
    return src


# ── Template substitution (Tier 4: strict template helper) ────────────────────

# A placeholder in the fragment template looks like ``{NAME}`` where NAME
# is all-caps with underscores and digits. The GLSL source uses literal
# ``{...}`` for function bodies and struct literals, but those always
# either start with whitespace/newline or contain mixed-case content —
# never bare ALL_CAPS — so the regex below doesn't false-match them.
# (Verified against the current _FRAG_TEMPLATE, which has 50 brace pairs
# from GLSL constructs and the named placeholders.)
_PLACEHOLDER_RE = re.compile(r'\{([A-Z][A-Z0-9_]*)\}')


_CLIP_UNIFORM = 'uniform int   uClipEnabled;'
_CLIP_OFF = 'const int uClipEnabled = 0;'


def specialize_unclipped_frag(src: str) -> str:
    """Fragment source for a frame with no clip plane.

    The template keeps ``uClipEnabled`` as a uniform so a section can
    turn the three clip-only paths on without a rebuild of that
    variant. Compiling the uniform as written leaves both marches in
    one program. Replacing it with a constant zero is what makes the
    unclipped march the same program as main's loop.
    """
    if 'UNCLIPPED_FOLD' not in src or _CLIP_UNIFORM not in src:
        return src
    return src.replace(_CLIP_UNIFORM, _CLIP_OFF, 1)


def apply_frag_template(template: str, substitutions: Mapping[str, str]) -> str:
    """Substitute ``{NAME}`` placeholders in a GLSL template, strictly.

    Used by the viewport to assemble the runtime fragment shader from
    ``_FRAG_TEMPLATE`` + the user's compiled SDF. Strict semantics catch
    the failure class the previous ad-hoc ``.replace()`` chain allowed:

      1. **Missing key.** Template references ``{FOO}`` but ``substitutions``
         doesn't have ``'FOO'`` — would previously pass through to the
         GLSL compiler, which produces a confusing parse error on the
         raw brace. Now raises ``ValueError`` naming the missing key.
      2. **Extra / stale key.** ``substitutions`` includes a key the
         template doesn't use. Indicates the caller is out of sync with
         the template (template renamed a placeholder, caller didn't
         update). Raises ``ValueError`` naming the orphan key.
      3. **Unreplaced after pass.** Sanity check that nothing slipped
         through — defends against a future change where the placeholder
         regex misses a syntactic variant. Raises ``ValueError``.

    Parameters
    ----------
    template
        The GLSL source with zero or more ``{NAME}`` placeholders.
    substitutions
        Mapping ``{NAME → replacement}``. Both key and value are strings;
        replacement is interpolated literally with no further processing
        (so the replacement may itself contain GLSL with braces — those
        won't be re-scanned for placeholders).

    Returns
    -------
    str
        The template with all placeholders substituted.

    Raises
    ------
    ValueError
        On any of the three failure modes above. The message names the
        offending placeholder(s) so the caller can identify which side
        of the contract drifted.
    """
    template_keys     = set(_PLACEHOLDER_RE.findall(template))
    substitution_keys = set(substitutions.keys())

    missing = template_keys - substitution_keys
    if missing:
        raise ValueError(
            f"apply_frag_template: template references "
            f"{sorted('{' + k + '}' for k in missing)} but no "
            f"substitution was provided for "
            f"{sorted(missing)}."
        )

    orphan = substitution_keys - template_keys
    if orphan:
        raise ValueError(
            f"apply_frag_template: substitution provides "
            f"{sorted(orphan)} but the template does not reference "
            f"any of these placeholders. The caller is out of sync "
            f"with the template — was a placeholder renamed?"
        )

    # Single pass to replace every placeholder. Using `re.sub` with a
    # lambda guarantees each placeholder is processed exactly once and
    # avoids the well-known `.replace` pitfall where an earlier
    # substitution introduces text that looks like a later placeholder.
    result = _PLACEHOLDER_RE.sub(
        lambda m: substitutions[m.group(1)],
        template,
    )

    # Defense in depth: confirm no placeholder survived. This should be
    # impossible given the disjoint-set checks above, but if the regex
    # is ever loosened in a way that admits placeholders inside
    # substitution values, this catches it loudly.
    leftover = _PLACEHOLDER_RE.findall(result)
    if leftover:
        raise ValueError(
            f"apply_frag_template: after substitution, {sorted(set(leftover))} "
            f"are still unreplaced. Did a substitution value contain a "
            f"placeholder syntax?"
        )

    return result

