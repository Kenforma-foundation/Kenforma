"""
kenforma/gpu/face_highlight.py
==============================
Emphasising the *picked face* rather than the whole instance.

Andrew ran the point-and-click mate acceptance test and it worked end to
end — View > Mate two faces, click ``plate_bottom`` then ``plate_top``,
the pick resolved ``PlateBody.side_2``, the mate was written. One defect:
the on-screen emphasis lit the whole instance. He called that "not
useful", and he is right: on a two-plate stack the instance *is* the
thing you are trying to tell apart from the other instance's face.

The split is the one :mod:`kenforma.gpu.face_pick` already chose, and for
the same reason. The shader has no face ids and is not getting any: face
identity is resolved in Python from the hit depth, because that is where
it can be tested without a GPU. So the shader is told about **one**
surface, as a handful of uniforms, and asks one question of each pixel —
"is this point on that surface?" — which is the single test below.
Everything that decides *which* surface stays in Python.

What the shader is given
------------------------
A kind (none / plane / cylinder / cone), an origin, a unit axis, a
radius, a half-angle and a tolerance. That is the whole interface. The
test is a transcription of ``face_pick._distance_to_face``, and
``tests/test_gpu_face_highlight.py`` runs the *emitted GLSL* against that
function through :mod:`kenforma.gpu.glsl_eval` — not a Python
re-implementation of it, the shader source itself — so the two cannot
drift.

World, not local
----------------
The lead's sketch put the face geometry in the instance's local frame,
which would need the instance's inverse transform in the shader as well.
It is not needed: ``PartInstance.transform`` is rigid, and a rigid
transform takes a plane to a plane, a cylinder to a cylinder of the same
radius, and a cone to a cone of the same half-angle. So the geometry is
moved to world coordinates *in Python*, where the transform already
lives, and the shader tests the world hit point it already has. Same
surface, same test, three fewer uniforms and no matrix.

The one thing that would break it is a transform with scale or shear, so
:func:`face_highlight` checks for that and refuses rather than drawing a
confidently wrong band. Refusing means no face uniforms, which means the
whole-instance emphasis — the behaviour we are improving on, not a
crash.

Units
-----
``expected_attrs`` reports millimetres; the scene and the shader are in
metres. The conversion happens once, here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import numpy as np

from kenforma.gpu.face_pick import DEFAULT_TOLERANCE_M, MM_PER_M

#: Surface kinds, as the shader sees them. 0 is "no face highlighted",
#: which is also what an unset uniform reads as — so a shader that was
#: never told about a face falls back to whole-instance emphasis without
#: anything having to remember to switch it off.
KIND_NONE = 0
KIND_PLANE = 1
KIND_CYLINDER = 2
KIND_CONE = 3

_KIND_CODES = {'plane': KIND_PLANE,
               'cylinder': KIND_CYLINDER,
               'cone': KIND_CONE}

#: How far off-orthonormal an instance transform may be before its
#: geometry is not carried to world coordinates. Loose enough for the
#: float error in composing a few rotations, tight enough that a 1 %
#: scale is caught.
RIGID_TOLERANCE = 1.0e-6

#: The highlight band is at least this many times the pick's own depth
#: quantisation. The depth arriving from the pick buffer is quantised to
#: ``t_scale / 65535``; a band thinner than a few of those steps would
#: flicker along the face as the camera moves, for no gain — the band is
#: an emphasis, not a measurement.
TOLERANCE_DEPTH_STEPS = 4.0

#: Full scale of the packed pick depth, mirrored from face_pick so the
#: tolerance rule can be read in one place.
_DEPTH_FULL_SCALE = 65535.0


@dataclass(frozen=True)
class HighlightFace:
    """One surface for the shader to emphasise, in **world metres**.

    ``origin`` is the plane's point, the cylinder's axis point, or the
    cone's apex. ``axis`` is a unit vector: the plane's normal or the
    cylinder's/cone's axis.
    """
    kind: int
    origin: tuple
    axis: tuple
    radius: float = 0.0
    half_angle: float = 0.0

    @property
    def uniforms(self) -> dict:
        """The uniform name -> value map the viewport uploads."""
        return self.uniforms_for(SELECTED)

    def uniforms_for(self, slot: str) -> dict:
        """The same map under one of the emphasis slots.

        U2 wants three levels lit at once — the picked face solid, its
        part lighter, the face under the cursor fainter — so the shader
        carries two independent face descriptions and the Python side
        resolves each exactly as before. ``slot`` is :data:`SELECTED` or
        :data:`HOVERED`, and it is the *only* difference between them:
        the same geometry, the same resolver, two sets of uniforms.
        """
        if slot not in EMPHASIS_SLOTS:
            raise ValueError(f'emphasis slot must be one of '
                             f'{EMPHASIS_SLOTS}, not {slot!r}')
        return {
            f'u{slot}Kind': int(self.kind),
            f'u{slot}Origin': tuple(float(v) for v in self.origin),
            f'u{slot}Axis': tuple(float(v) for v in self.axis),
            f'u{slot}Radius': float(self.radius),
            f'u{slot}Angle': float(self.half_angle),
        }


#: How many faces one feature pick can light at once (#4256 FU(b), Lead 2
#: ruling 2026-11-21: cap 16; over it the first 16 are lit and the rest are
#: logged once, not an error). Fixed because the shader array is sized here.
MAX_HIGHLIGHT_FACES = 16

#: The selected-set uniforms, in upload order. Unused slots carry
#: KIND_NONE, which every arm of the surface test reads as "not on it".
HIGHLIGHT_SET = 'HighlightSet'


def highlight_set_uniforms(faces) -> dict:
    """The uniform name -> per-slot list map for a set of faces.

    Pads to :data:`MAX_HIGHLIGHT_FACES` with :data:`NO_FACE` and drops
    anything past the cap, so the upload is always the same size and a
    shorter set cannot leave an earlier, longer set's tail lit.
    """
    faces = list(faces or ())[:MAX_HIGHLIGHT_FACES]
    count = len(faces)
    faces += [NO_FACE] * (MAX_HIGHLIGHT_FACES - count)
    s = HIGHLIGHT_SET
    return {
        f'u{s}Count': count,
        f'u{s}Kind': [int(f.kind) for f in faces],
        f'u{s}Origin': [tuple(float(v) for v in f.origin) for f in faces],
        f'u{s}Axis': [tuple(float(v) for v in f.axis) for f in faces],
        f'u{s}Radius': [float(f.radius) for f in faces],
        f'u{s}Angle': [float(f.half_angle) for f in faces],
    }


#: The two emphasis slots, as they appear in the uniform names. The
#: selected slot keeps the name it shipped with -- `uHighlightKind` and
#: the rest -- so nothing that already reads those has to move.
SELECTED = 'Highlight'
HOVERED = 'Hover'
EMPHASIS_SLOTS = (SELECTED, HOVERED)


#: What the viewport sends when nothing is highlighted. Named rather than
#: written out at the call site so "off" is one value, not a convention.
NO_FACE = HighlightFace(kind=KIND_NONE, origin=(0.0, 0.0, 0.0),
                        axis=(0.0, 0.0, 1.0))


def is_rigid(transform) -> bool:
    """Whether a 4x4 local->world transform is a rotation and a
    translation, with no scale, shear or reflection."""
    m = np.asarray(transform, dtype=np.float64)
    if m.shape != (4, 4):
        return False
    r = m[:3, :3]
    if not np.allclose(r @ r.T, np.eye(3), atol=RIGID_TOLERANCE):
        return False
    # A reflection preserves distances too, but it turns a right-handed
    # frame over, and nothing in the assembly stack produces one; treating
    # it as unexpected is cheaper than reasoning about whether every test
    # below survives it.
    return abs(float(np.linalg.det(r)) - 1.0) <= RIGID_TOLERANCE


def face_highlight(attrs: dict, transform=None) -> Optional[HighlightFace]:
    """A :class:`HighlightFace` from an ``expected_attrs`` dict, or None.

    ``transform`` is the instance's 4x4 local->world; omit it for
    geometry already in world coordinates. None comes back for anything
    that cannot be placed — an unknown or nonexistent face, a dict
    missing a field, a degenerate axis, or a transform that is not rigid.
    The caller's answer to None is the whole-instance emphasis.
    """
    if not attrs:
        return None
    kind = _KIND_CODES.get(attrs.get('kind'))
    if kind is None:
        return None

    if transform is not None:
        if not is_rigid(transform):
            return None
        m = np.asarray(transform, dtype=np.float64)
        rot, off = m[:3, :3], m[:3, 3]
    else:
        rot, off = np.eye(3), np.zeros(3)

    def to_world_point(mm):
        return rot @ (np.asarray(mm, dtype=np.float64) / MM_PER_M) + off

    def to_world_dir(v):
        if v is None:
            return None
        v = rot @ np.asarray(v, dtype=np.float64)
        n = float(np.linalg.norm(v))
        return None if n == 0.0 else v / n

    if kind == KIND_PLANE:
        point = attrs.get('point') or attrs.get('location')
        axis = to_world_dir(attrs.get('normal'))
        if point is None or axis is None:
            return None
        return HighlightFace(KIND_PLANE, tuple(to_world_point(point)),
                             tuple(axis))

    if kind == KIND_CYLINDER:
        point = attrs.get('point') or attrs.get('location')
        radius = attrs.get('radius')
        axis = to_world_dir(attrs.get('axis'))
        if point is None or axis is None or radius is None:
            return None
        return HighlightFace(KIND_CYLINDER, tuple(to_world_point(point)),
                             tuple(axis), radius=float(radius) / MM_PER_M)

    apex = attrs.get('apex')
    half_angle = attrs.get('half_angle')
    axis = to_world_dir(attrs.get('axis'))
    if apex is None or axis is None or half_angle is None:
        return None
    return HighlightFace(KIND_CONE, tuple(to_world_point(apex)), tuple(axis),
                         half_angle=float(half_angle))


def tolerance_m(depth_scale_m: float) -> float:
    """How thick the highlight band should be, in metres.

    Never thinner than the pick's own tolerance — a band the pick could
    not have resolved would emphasise less than was actually matched —
    and never thinner than a few steps of the depth quantisation at this
    camera distance, which is what makes it hold still while the camera
    moves.
    """
    step = max(float(depth_scale_m), 0.0) / _DEPTH_FULL_SCALE
    return max(DEFAULT_TOLERANCE_M, TOLERANCE_DEPTH_STEPS * step)


def distance_to_surface(face: Optional[HighlightFace], point_world) -> float:
    """Distance in metres from a world point to ``face``'s surface.

    The Python side of the same test the shader runs. ``inf`` when there
    is no face, which is what makes "no face set" mean "nothing is on
    it" without a second flag.
    """
    if face is None or face.kind == KIND_NONE:
        return float('inf')
    p = np.asarray(point_world, dtype=np.float64)
    d = p - np.asarray(face.origin, dtype=np.float64)
    axis = np.asarray(face.axis, dtype=np.float64)

    if face.kind == KIND_PLANE:
        return abs(float(np.dot(d, axis)))

    along = float(np.dot(d, axis))
    radial = float(np.linalg.norm(d - along * axis))
    if face.kind == KIND_CYLINDER:
        return abs(radial - float(face.radius))
    t = float(face.half_angle)
    return abs(radial * math.cos(t) - along * math.sin(t))


# ── the one surface test, in GLSL ────────────────────────────────────────────
#
# Split in two on purpose. `faceSurfaceDistance` takes everything as
# arguments, so tests/test_gpu_face_highlight.py can run *this source*
# through kenforma.gpu.glsl_eval and compare it against
# face_pick._distance_to_face on real parts. `faceHighlightDistance` is
# the uniform plumbing, which has nothing in it to be wrong about.
#
# Branches rather than a select over all three: two of the three arms are
# dead for any given frame, the uniform is coherent across every pixel in
# the draw, and there is no divergence for a branch on a uniform.

_SET_TERMS = '\n'.join(
    f'    dist = min(dist, faceSurfaceDistance(uHighlightSetKind[{i}], p, '
    f'uHighlightSetOrigin[{i}], uHighlightSetAxis[{i}], '
    f'uHighlightSetRadius[{i}], uHighlightSetAngle[{i}]));'
    for i in range(MAX_HIGHLIGHT_FACES))

FACE_HIGHLIGHT_GLSL = f"""
// ── emphasis: three levels at once (U2) ──────────────────────────────────────
//
// SolidWorks and NX light the picked FACE solid, its PART lighter, and
// the face under the cursor fainter than either, all at the same time.
// That is three inputs, not one: the selected instance (already here as
// uSelectedInstance), the selected face, and the hovered face.
//
// The two face slots are the SAME description twice -- same kinds, same
// resolver on the Python side, same surface test below. Only the uniform
// prefix differs. The selected slot keeps the names it shipped with so
// nothing that already reads them has to move.
uniform int   uHighlightKind;      // 0 none, 1 plane, 2 cylinder, 3 cone
uniform vec3  uHighlightOrigin;    // plane point / axis point / cone apex
uniform vec3  uHighlightAxis;      // unit: plane normal, or cylinder/cone axis
uniform float uHighlightRadius;    // cylinder only, metres
uniform float uHighlightAngle;     // cone only, radians
uniform float uHighlightTol;       // half-thickness of the band, metres

uniform int   uHoverKind;          // the face under the cursor, same codes
uniform vec3  uHoverOrigin;
uniform vec3  uHoverAxis;
uniform float uHoverRadius;
uniform float uHoverAngle;
uniform float uHoverTol;

// The three tints, configurable so the UI seat can match a house style
// without a shader change. Defaults are set by the viewport, not here.
uniform vec3  uSelFaceColor;       // the picked face: solid
uniform vec3  uSelPartColor;       // the rest of its part: lighter
uniform vec3  uHoverFaceColor;     // pre-selection: fainter than either

// A feature pick lights every face of the feature (#4256 FU(b)): up to
// {MAX_HIGHLIGHT_FACES} descriptions in the same codes as the selected slot,
// tested with the same band (uHighlightTol). Unused slots are kind 0.
uniform int   uHighlightSetCount;
uniform int   uHighlightSetKind[{MAX_HIGHLIGHT_FACES}];
uniform vec3  uHighlightSetOrigin[{MAX_HIGHLIGHT_FACES}];
uniform vec3  uHighlightSetAxis[{MAX_HIGHLIGHT_FACES}];
uniform float uHighlightSetRadius[{MAX_HIGHLIGHT_FACES}];
uniform float uHighlightSetAngle[{MAX_HIGHLIGHT_FACES}];

float faceSurfaceDistance(int kind, vec3 p, vec3 origin, vec3 axis,
                          float radius, float halfAngle) {{
    vec3  d      = p - origin;
    float along  = dot(d, axis);
    float radial = length(d - along * axis);
    // No face set: nothing is within any tolerance of it.
    float dist   = 1.0e9;
    if (kind == {KIND_PLANE}) {{
        // The axis is the plane's normal, so the signed offset along it
        // is already the distance; `radial` is unused on this arm.
        dist = abs(along);
    }} else {{
        if (kind == {KIND_CYLINDER}) {{
            dist = abs(radial - radius);
        }} else {{
            if (kind == {KIND_CONE}) {{
                // In the (along, radial) half-plane the surface is the ray
                // from the apex with direction (cos t, sin t), so this is
                // the 2-D point-to-line distance from that origin.
                dist = abs(radial * cos(halfAngle)
                           - along * sin(halfAngle));
            }}
        }}
    }}
    return dist;
}}

float faceHighlightDistance(vec3 p) {{
    return faceSurfaceDistance(uHighlightKind, p, uHighlightOrigin,
                               uHighlightAxis, uHighlightRadius,
                               uHighlightAngle);
}}

float faceHoverDistance(vec3 p) {{
    return faceSurfaceDistance(uHoverKind, p, uHoverOrigin,
                               uHoverAxis, uHoverRadius, uHoverAngle);
}}

// Nearest face of the selected set. Unrolled (no loop, no dynamic
// index) so kenforma.gpu.glsl_eval can run this text; kind 0 slots
// return 1.0e9 and never win.
float faceSetDistance(vec3 p) {{
    float dist = 1.0e9;
{_SET_TERMS}
    return dist;
}}

// True when this point is ON the selected face or any face of the
// selected set. With neither set it is false everywhere, or "no face
// selected" would light the whole scene.
bool onHighlightedFace(vec3 p) {{
    return (uHighlightKind != {KIND_NONE}
            && faceHighlightDistance(p) <= uHighlightTol)
        || (uHighlightSetCount > 0
            && faceSetDistance(p) <= uHighlightTol);
}}

// True when a face (or a set) is highlighted and this point is not on
// it. With nothing set the answer is always false, so the emphasis
// covers the whole instance exactly as before.
bool offHighlightedFace(vec3 p) {{
    return (uHighlightKind != {KIND_NONE} || uHighlightSetCount > 0)
        && !onHighlightedFace(p);
}}

bool onHoveredFace(vec3 p) {{
    return uHoverKind != {KIND_NONE}
        && faceHoverDistance(p) <= uHoverTol;
}}
"""


def face_highlight_glsl() -> str:
    """The emitted surface test. A function so the kind codes cannot be
    written down twice — they are formatted in from the constants above.
    """
    return FACE_HIGHLIGHT_GLSL


def surface_distance_from_glsl(glsl: str | None = None):
    """The *emitted* ``faceSurfaceDistance`` as a numpy callable.

    Wraps it in the shape :func:`kenforma.gpu.glsl_eval.compile_field`
    expects, so the shader's own text can be checked against
    :func:`distance_to_surface` and against
    ``face_pick._distance_to_face`` without a GPU. Returns
    ``f(points, kind, origin, axis, radius, half_angle)``.
    """
    from kenforma.gpu.glsl_eval import compile_field

    body = (glsl if glsl is not None else FACE_HIGHLIGHT_GLSL)
    # The uniform declarations and the two functions that read them are
    # not part of the evaluable subset; the parameterised test is, and it
    # is the part with arithmetic in it.
    body = body[body.index('float faceSurfaceDistance'):
                body.index('float faceHighlightDistance')]

    def run(points, kind, origin, axis, radius=0.0, half_angle=0.0):
        o = tuple(float(v) for v in origin)
        a = tuple(float(v) for v in axis)
        src = body + f"""
float sdf_scene(vec3 p) {{
    return faceSurfaceDistance({int(kind)}, p,
                               vec3({o[0]!r}, {o[1]!r}, {o[2]!r}),
                               vec3({a[0]!r}, {a[1]!r}, {a[2]!r}),
                               {float(radius)!r}, {float(half_angle)!r});
}}
"""
        return compile_field(src)(np.asarray(points, dtype=np.float64))

    return run


def set_distance_from_glsl(glsl: str | None = None):
    """The *emitted* ``faceSetDistance`` as a numpy callable.

    Same harness as :func:`surface_distance_from_glsl`: the array
    uniforms are replaced by literals for one set of faces, and the
    shader text itself is evaluated. Returns ``f(points, faces)`` where
    ``faces`` is a sequence of :class:`HighlightFace` (padded and capped
    exactly as the upload is).
    """
    import re

    from kenforma.gpu.glsl_eval import compile_field

    src = (glsl if glsl is not None else FACE_HIGHLIGHT_GLSL)
    surface = src[src.index('float faceSurfaceDistance'):
                  src.index('float faceHighlightDistance')]
    body = src[src.index('float faceSetDistance'):
               src.index('// True when this point is ON')]

    def run(points, faces):
        u = highlight_set_uniforms(faces)

        def lit(m):
            name, i = m.group(1), int(m.group(2))
            v = u[f'u{HIGHLIGHT_SET}{name}'][i]
            if name == 'Kind':
                return str(int(v))
            if name in ('Origin', 'Axis'):
                return 'vec3({!r}, {!r}, {!r})'.format(*v)
            return repr(float(v))

        code = re.sub(r'uHighlightSet(Kind|Origin|Axis|Radius|Angle)'
                      r'\[(\d+)\]', lit, body)
        code = code.replace('float faceSetDistance(vec3 p)',
                            'float sdf_scene(vec3 p)')
        return compile_field(surface + code)(
            np.asarray(points, dtype=np.float64))

    return run
