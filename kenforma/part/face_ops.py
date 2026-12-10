"""Authoring helpers for thicken, offset-face, delete-face, move-face,
and rotate-face.

Pure Python — no OCC. The evaluator builds the solid from the
params this module normalises.
"""

from __future__ import annotations

from kenforma.part.surfaces import (
    KNIT_VIEWPORT_UNAVAILABLE,
    REPLACE_FACE_VIEWPORT_UNAVAILABLE,
    SURFACE_EXTRUDE_VIEWPORT_UNAVAILABLE,
    PLANAR_SURFACE_VIEWPORT_UNAVAILABLE,
    SURFACE_OFFSET_VIEWPORT_UNAVAILABLE,
    SURFACE_REVOLVE_VIEWPORT_UNAVAILABLE,
    SURFACE_TRIM_VIEWPORT_UNAVAILABLE,
    SURFACE_EXTEND_VIEWPORT_UNAVAILABLE,
)
from kenforma.part.thread import THREAD_VIEWPORT_UNAVAILABLE
from kenforma.part.wrap import WRAP_VIEWPORT_UNAVAILABLE

THICKEN_SIDES = ('one', 'midplane', 'both')

_SIDE_ALIASES = {
    'one': 'one',
    'one_side': 'one',
    'first': 'one',
    'first_side': 'one',
    'both': 'both',
    'both_sides': 'both',
    'two': 'both',
    'two_side': 'both',
    'two_sides': 'both',
    'midplane': 'midplane',
    'mid_plane': 'midplane',
    'mid': 'midplane',
    'symmetric': 'midplane',
    'centre': 'midplane',
    'center': 'midplane',
}

#: Project minimum length (1e-3 mm). Thinner than this is a
#: degenerate sheet the B-rep cannot thicken.
MIN_THICKNESS_MM = 1e-3
MIN_THICKNESS_SI = MIN_THICKNESS_MM * 1e-3

NONPOSITIVE_THICKNESS = (
    'Part.thicken(thickness=...) must be a positive length.'
)

TOO_THIN = (
    'Part.thicken(thickness=...) must be at least '
    f'{MIN_THICKNESS_MM:g} mm.'
)

BAD_SIDE = (
    "Part.thicken(side=...) must be 'one', 'midplane', or "
    "'both', got {value!r}."
)

NO_TARGET = (
    'Part.thicken needs a planar sketch or a named face.'
)

NO_FACES = (
    'Part.{method} needs a named face or a non-empty list of '
    'named faces.'
)

NESTED_FACES = (
    'Part.{method}(faces=...) takes named faces or identifiers, '
    'not a nested collection.'
)

NONPOSITIVE_DISTANCE = (
    'Part.offset_face(distance=...) must be a non-zero length.'
)

TOO_SMALL_DISTANCE = (
    'Part.offset_face(distance=...) must be at least '
    f'{MIN_THICKNESS_MM:g} mm in magnitude.'
)

NO_BODY_THICKEN_FACE = (
    "'{name}': thicken of a face needs an existing solid. "
    "Add a pad or imported body first, or thicken a sketch."
)

NO_BODY_OFFSET = (
    "'{name}': offset_face needs an existing solid. Add a pad "
    "or imported body first."
)

NO_BODY_DELETE = (
    "'{name}': delete_face needs an existing solid. Add a pad "
    "or imported body first."
)

NO_BODY_MOVE = (
    "'{name}': move_face needs an existing solid. Add a pad "
    "or imported body first."
)

ZERO_TRANSLATE = (
    "'{name}': move_face translate must be a non-zero length."
)

TOO_SMALL_TRANSLATE = (
    "'{name}': move_face translate must be at least "
    f'{MIN_THICKNESS_MM:g} mm in magnitude.'
)

IN_PLANE_MOVE = (
    "'{name}': move_face of {face!r} only moves along the face "
    "normal for now. An oblique or in-plane translate is S5."
)
NOT_ALONG_NORMAL = IN_PLANE_MOVE

MOVE_FACE_UNCHANGED = (
    "'{name}': move_face left the solid's volume unchanged at "
    "{volume:.3f} mm3. The translate may be in-plane, or may "
    "not reach the body."
)

MOVE_FACE_COLLAPSE = (
    "'{name}': move_face of {face!r} would collapse the solid "
    "(inward {inward:.3f} mm, local thickness {thickness:.3f} mm). "
    "Shorten the translate or pick a different face."
)

MOVE_FACE_SLIVER = (
    "'{name}': move_face of {face!r} would leave a sliver "
    "({remaining:.4f} mm, minimum {minimum:g} mm). "
    "Shorten the translate or pick a different face."
)

NO_BODY_ROTATE = (
    "'{name}': rotate_face needs an existing solid. Add a pad "
    "or imported body first."
)

ZERO_ANGLE = (
    "'{name}': rotate_face angle must be a non-zero angle."
)

ANGLE_TOO_LARGE = (
    "'{name}': rotate_face angle must be inside ±90 degrees."
)

ZERO_AXIS = (
    "'{name}': rotate_face axis direction must be a non-zero vector."
)

AXIS_NOT_IN_PLANE = (
    "'{name}': rotate_face of {face!r} needs an axis that lies in "
    "the face plane. An out-of-plane axis is a follow-up."
)

ROTATE_FACE_WALLS_NOT_SQUARE = (
    "'{name}': rotate_face of {face!r} needs adjacent faces "
    "perpendicular to the host. A draft or chamfer wall is a follow-up."
)

AXIS_SPLITS_FACE = (
    "'{name}': rotate_face of {face!r} needs an axis on the face "
    "boundary. An axis that crosses the face is a follow-up."
)

ROTATE_FACE_UNCHANGED = (
    "'{name}': rotate_face left the solid's volume unchanged at "
    "{volume:.3f} mm3. The axis may be in-plane with no lever, "
    "or the angle may not reach the body."
)

ROTATE_FACE_COLLAPSE = (
    "'{name}': rotate_face of {face!r} would collapse the solid "
    "(inward {inward:.3f} mm, local thickness {thickness:.3f} mm). "
    "Shorten the angle or pick a different axis."
)

ROTATE_FACE_SLIVER = (
    "'{name}': rotate_face of {face!r} would leave a sliver "
    "({remaining:.4f} mm, minimum {minimum:g} mm). "
    "Shorten the angle or pick a different axis."
)

NO_SKETCH = (
    "'{name}': thicken sketch {sketch!r} was not found."
)

NOT_PLANAR = (
    "'{name}': {op} needs a planar face; {face!r} is not planar. "
    "This slice offsets and thickens planes. A cylinder or spline "
    "face is a follow-up."
)

NO_SOLID = (
    "'{name}': {op} produced no solid."
)

DELETE_DID_NOT_HEAL = (
    "'{name}': delete_face of {faces} did not heal to a closed "
    "solid ({reason}). This refuses rather than exporting an "
    "open shell."
)

OFFSET_UNCHANGED = (
    "'{name}': offset_face left the solid's volume unchanged at "
    "{volume:.3f} mm3. The face may not be planar, or the "
    "distance may not reach the body."
)

THICKEN_UNCHANGED = (
    "'{name}': thicken left the solid's volume unchanged at "
    "{volume:.3f} mm3. That is an error, not a silent no-op."
)

FACE_THICKEN_OUTWARD_ONLY = (
    "'{name}': Thicken on a solid face only adds outward; "
    "use Offset Face to move a face inward."
)

DELETE_WOULD_OPEN = (
    'Deleting {face} would open the body; Delete Face only '
    'removes faces its neighbours can close over — use Shell '
    'to open a face.'
)

NOT_A_SINGLE_SOLID = (
    "'{name}': {op} must produce a single valid closed solid, "
    "not a compound or loose faces."
)

THICKNESS2_REQUIRES_BOTH = (
    "Part.thicken(thickness2=...) is only used when side='both'."
)

FACE_OP_EDIT_NO_SPAN = (
    'Could not replace the feature call in the source.'
)

NONPOSITIVE_THICKNESS2 = (
    'Part.thicken(thickness2=...) must be a positive length.'
)

TOO_THIN2 = (
    'Part.thicken(thickness2=...) must be at least '
    f'{MIN_THICKNESS_MM:g} mm.'
)

#: Dialog / combo labels. Lead 2: say exactly this.
MIDPLANE_SIDE_LABEL = (
    'Midplane: total thickness T, split T/2 each side'
)
BOTH_SIDE_LABEL = (
    'Both: T for the first side, T2 for the second, T2 defaults to T'
)
ONE_SIDE_LABEL = 'One'

#: Shared undrawn-notice gate. Viewport stand-in is the next PR.
THICKEN_VIEWPORT_UNAVAILABLE = (
    'Thicken built; viewport preview unavailable for this body'
)
OFFSET_FACE_VIEWPORT_UNAVAILABLE = (
    'Offset face built; viewport preview unavailable for this body'
)
DELETE_FACE_VIEWPORT_UNAVAILABLE = (
    'Delete face built; viewport preview unavailable for this body'
)
MOVE_FACE_VIEWPORT_UNAVAILABLE = (
    'Move face built; viewport preview unavailable for this body'
)
ROTATE_FACE_VIEWPORT_UNAVAILABLE = (
    'Rotate face built; viewport preview unavailable for this body'
)
VIEWPORT_PREVIEW_UNAVAILABLE = THICKEN_VIEWPORT_UNAVAILABLE
VIEWPORT_UNAVAILABLE_BY_KIND = {
    'thicken': THICKEN_VIEWPORT_UNAVAILABLE,
    'offset_face': OFFSET_FACE_VIEWPORT_UNAVAILABLE,
    'delete_face': DELETE_FACE_VIEWPORT_UNAVAILABLE,
    'move_face': MOVE_FACE_VIEWPORT_UNAVAILABLE,
    'rotate_face': ROTATE_FACE_VIEWPORT_UNAVAILABLE,
    'wrap': WRAP_VIEWPORT_UNAVAILABLE,
    'surface_extrude': SURFACE_EXTRUDE_VIEWPORT_UNAVAILABLE,
    'surface_revolve': SURFACE_REVOLVE_VIEWPORT_UNAVAILABLE,
    'surface_offset': SURFACE_OFFSET_VIEWPORT_UNAVAILABLE,
    'planar_surface': PLANAR_SURFACE_VIEWPORT_UNAVAILABLE,
    'surface_trim': SURFACE_TRIM_VIEWPORT_UNAVAILABLE,
    'surface_extend': SURFACE_EXTEND_VIEWPORT_UNAVAILABLE,
    'knit': KNIT_VIEWPORT_UNAVAILABLE,
    'replace_face': REPLACE_FACE_VIEWPORT_UNAVAILABLE,
    'thread': THREAD_VIEWPORT_UNAVAILABLE,
}
VIEWPORT_UNAVAILABLE_REASONS = frozenset(
    VIEWPORT_UNAVAILABLE_BY_KIND.values())


def normalize_thicken_side(value) -> str:
    """``'one'``, ``'midplane'``, or ``'both'``."""
    key = str(value or 'one').strip().lower()
    side = _SIDE_ALIASES.get(key)
    if side is None:
        raise ValueError(BAD_SIDE.format(value=value))
    return side


def thickness_offsets_mm(thickness_mm: float, side: str, flip: bool,
                         thickness2_mm=None) -> tuple[float, float]:
    """``(t_neg, t_pos)`` along the face / sketch normal, millimetres.

    SolidWorks / Fusion:

    * ``one`` — whole thickness T on the + side (the − side when
      ``flip``).
    * ``midplane`` — total thickness T, split T/2 each side.
    * ``both`` — T on the first side, T2 on the second. T2 defaults
      to T. First side is +normal; ``flip`` swaps the two.
    """
    t = float(thickness_mm)
    t2 = t if thickness2_mm is None else float(thickness2_mm)
    if side == 'one':
        if flip:
            return (t, 0.0)
        return (0.0, t)
    if side == 'both':
        if flip:
            return (t, t2)
        return (t2, t)
    return (t * 0.5, t * 0.5)


def thicken_span_mm(thickness_mm: float, side: str,
                    thickness2_mm=None) -> float:
    """Total prism length in millimetres."""
    t_neg, t_pos = thickness_offsets_mm(
        thickness_mm, side, flip=False, thickness2_mm=thickness2_mm)
    return t_neg + t_pos


def collect_face_ids(part, faces, *, method: str) -> list[str]:
    """Canonical identifiers for a face or a list of faces."""
    from kenforma.geometry.rounding_select import identifier_of

    items = (list(faces)
             if isinstance(faces, (list, tuple, set))
             else [faces])
    if not items:
        raise TypeError(NO_FACES.format(method=method))
    ids = []
    seen = set()
    for item in items:
        if isinstance(item, (list, tuple, set)):
            raise TypeError(NESTED_FACES.format(method=method))
        raw = identifier_of(item)
        named = part.named_face(raw)
        if named.identifier not in seen:
            seen.add(named.identifier)
            ids.append(named.identifier)
    return ids


def target_is_sketch(target) -> bool:
    """True when ``target`` is a Sketch or a sketch wrapper."""
    from kenforma.sketch import Sketch
    if isinstance(target, Sketch):
        return True
    # A @part.sketch wrapper is callable. A NamedFace / identifier
    # string is not.
    return callable(target) and not isinstance(target, type)


def rodrigues(vector, axis, angle) -> tuple[float, float, float]:
    """Rotate ``vector`` about unit ``axis`` by ``angle`` radians."""
    import math

    vx, vy, vz = (float(c) for c in vector)
    kx, ky, kz = (float(c) for c in axis)
    c = math.cos(float(angle))
    s = math.sin(float(angle))
    dot = vx * kx + vy * ky + vz * kz
    cx = ky * vz - kz * vy
    cy = kz * vx - kx * vz
    cz = kx * vy - ky * vx
    return (
        vx * c + cx * s + kx * dot * (1.0 - c),
        vy * c + cy * s + ky * dot * (1.0 - c),
        vz * c + cz * s + kz * dot * (1.0 - c),
    )


def signed_axis_distance(point, origin, axis_dir, normal) -> float:
    """Signed in-plane distance from ``origin`` along ``n × u``."""
    px, py, pz = (float(c) for c in point)
    ox, oy, oz = (float(c) for c in origin)
    ux, uy, uz = (float(c) for c in axis_dir)
    nx, ny, nz = (float(c) for c in normal)
    bx = ny * uz - nz * uy
    by = nz * ux - nx * uz
    bz = nx * uy - ny * ux
    return (px - ox) * bx + (py - oy) * by + (pz - oz) * bz


def shear_point_along_normal(point, origin, axis_dir, normal, angle):
    """Move ``point`` along ``normal`` by ``d · tan(angle)``."""
    import math

    delta = signed_axis_distance(point, origin, axis_dir, normal) * math.tan(
        float(angle))
    nx, ny, nz = (float(c) for c in normal)
    px, py, pz = (float(c) for c in point)
    return (px + nx * delta, py + ny * delta, pz + nz * delta)
