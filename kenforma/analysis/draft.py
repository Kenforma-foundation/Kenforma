"""Draft analysis of named faces on a part.

``Part.draft_analysis(pull=…, angle=…)`` classifies every ACTIVE
named face against a mould pull and a required draft angle. The
report is read-only: it does not register a feature and it does
not change the save format.

Classification
--------------
Every face is classified from **sampled** outward normals, not
from the analytic surface type. When pythonocc is present the
sampler walks a UV grid on the real B-rep (``BRepAdaptor_Surface``
+ ``BRepLProp_SLProps``), keeps only points that lie on the
trimmed face, reverses the normal when the face orientation is
``REVERSED`` (material side), and skips zero-length normals.
The draft at a sample is ``asin(N · P)``.

A face is **straddle** only when those samples actually span
both signs. A top-edge fillet (normals 0°…90°) is
``requires-draft`` against a 1° check, not straddle. A full
cylinder pulled across its axis, a sphere, or a barrel loft
that really has both signs is straddle. No samples →
``unknown``, never a guessed straddle.

Given a required angle α ≥ 0 and the sampled span [δmin, δmax]:

* **positive** — every sample is ≥ α
* **requires-draft** — the face stays on the non-negative side
  of the pull but some sample is below α
* **negative** — every sample is against the pull
* **straddle** — sampled drafts include both a positive and a
  negative value (outside the zero-draft band)
* **unknown** — no usable sample (no OCC, degenerate normals,
  or a face the binder cannot predict as a plane)

Without OCC a planar ``named_face_frame`` is one sample. Curved
faces stay ``unknown`` until the B-rep can be sampled.

The viewport overlay
--------------------
:class:`~kenforma.ui.gl.compiler.GlslSdfCompiler` can emit a
colour overlay from a :class:`DraftReport`. That GLSL is an
opt-in append on a **single-part** compile; a compile with no
overlay is byte-identical to the pre-PR ``sdf_scene``. Assembly
partdefs disarm the overlay. ``unknown`` faces are painted the
neutral grey (``COLOR_UNKNOWN``, ``#595959``); they never
receive a class colour. A reported face later consumed
(``FaceNotActiveError``) is warned and treated as unknown;
the compile does not fail. The per-normal fallback runs only
when every face in the report was actually classified. Faces that are neither a
plane nor a cylinder have no hit test: classified ones may
use that fallback, unknown ones stay grey. The four class
colours are Okabe–Ito (positive ``#0072B2``, negative
``#D55E00``, requires-draft ``#F0E442``, straddle ``#CC79A7``),
authored in sRGB and converted to linear light through
:func:`kenforma.color.srgb_to_linear` before they reach the
shader albedo.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Iterable, Optional, Sequence, Tuple

from kenforma.color import Color, srgb_to_linear
from kenforma.geometry.rounding_select import parse_pull_direction

_LOG = logging.getLogger(__name__)

_Vec3 = Tuple[float, float, float]

KIND_POSITIVE = 'positive'
KIND_NEGATIVE = 'negative'
KIND_REQUIRES_DRAFT = 'requires-draft'
KIND_STRADDLE = 'straddle'
KIND_UNKNOWN = 'unknown'

KINDS = (
    KIND_POSITIVE,
    KIND_NEGATIVE,
    KIND_REQUIRES_DRAFT,
    KIND_STRADDLE,
    KIND_UNKNOWN,
)

# Okabe–Ito, authored in sRGB. The overlay emitter converts to linear.
# Positive/negative are blue/vermillion so they are not green/red only.
COLOR_POSITIVE = Color.from_hex('#0072B2').to_tuple()
COLOR_NEGATIVE = Color.from_hex('#D55E00').to_tuple()
COLOR_REQUIRES_DRAFT = Color.from_hex('#F0E442').to_tuple()
COLOR_STRADDLE = Color.from_hex('#CC79A7').to_tuple()
COLOR_UNKNOWN = Color.from_hex('#595959').to_tuple()

OVERLAY_COLORS = {
    KIND_POSITIVE: COLOR_POSITIVE,
    KIND_NEGATIVE: COLOR_NEGATIVE,
    KIND_REQUIRES_DRAFT: COLOR_REQUIRES_DRAFT,
    KIND_STRADDLE: COLOR_STRADDLE,
}

#: Vertical-wall band (radians). Host and shader use this so a
#: 0° wall with float noise is not painted as an undercut.
ZERO_DRAFT_RAD = 1e-6

#: Overlay face-match half-width, **metres** (the shader's SI
#: scene units). 4e-4 m = 0.4 mm. A hit farther than this from
#: the predicted plane or cylinder uses the per-normal fallback.
OVERLAY_FACE_TOLERANCE_M = 4e-4

#: UV samples along each parameter, including both ends. A
#: midpoint is recorded only when two neighbours already
#: disagree in sign — it does not discover a hidden band.
_UV_STEPS = 9
_FALLBACK_RADIAL_TOL_MM = 2.0
_FALLBACK_APEX_SAME_MM = 2.0


@dataclass(frozen=True)
class DraftFace:
    """One named face's draft classification.

    ``draft_rad`` is set when every kept sample agrees. ``n_samples``
    is the number of unit normals that contributed; zero means
    ``unknown``. Degenerate (zero-length) normals are skipped, not
    classified as draft 0.
    """

    identifier: str
    kind: str
    draft_rad: Optional[float] = None
    draft_min_rad: Optional[float] = None
    draft_max_rad: Optional[float] = None
    n_samples: int = 0

    @property
    def color(self) -> Optional[_Vec3]:
        """Authored sRGB class colour, or ``None`` for ``unknown``."""
        if self.kind == KIND_UNKNOWN:
            return None
        return OVERLAY_COLORS.get(self.kind)


@dataclass(frozen=True)
class DraftReport:
    """Read-only draft classification of a part's named faces."""

    pull: _Vec3
    angle_rad: float
    faces: Tuple[DraftFace, ...] = ()

    def _of(self, kind: str) -> Tuple[DraftFace, ...]:
        return tuple(face for face in self.faces if face.kind == kind)

    @property
    def positive(self) -> Tuple[DraftFace, ...]:
        return self._of(KIND_POSITIVE)

    @property
    def negative(self) -> Tuple[DraftFace, ...]:
        return self._of(KIND_NEGATIVE)

    @property
    def requires_draft(self) -> Tuple[DraftFace, ...]:
        return self._of(KIND_REQUIRES_DRAFT)

    @property
    def straddle(self) -> Tuple[DraftFace, ...]:
        return self._of(KIND_STRADDLE)

    @property
    def unknown(self) -> Tuple[DraftFace, ...]:
        return self._of(KIND_UNKNOWN)

    def kind_of(self, identifier: str) -> str:
        """Classification of ``identifier``, or ``KeyError``."""
        for face in self.faces:
            if face.identifier == identifier:
                return face.kind
        raise KeyError(identifier)

    def overlay_colors(self) -> dict:
        """``{identifier: linear rgb}`` for every coloured face."""
        out = {}
        for face in self.faces:
            rgb = face.color
            if rgb is None:
                continue
            out[face.identifier] = srgb_to_linear(rgb)
        return out


def parse_analysis_pull(raw) -> _Vec3:
    """Unit pull from ``'Z'``, ``'+Z'``, a 3-vector, or a ReferenceAxis."""
    if raw is None:
        raw = 'Z'
    direction = getattr(raw, 'direction', None)
    if direction is not None and not isinstance(raw, str):
        return parse_pull_direction(direction)
    if isinstance(raw, str):
        key = raw.strip()
        if key in ('Z', 'Y', 'X'):
            raw = f'+{key}'
        return parse_pull_direction(raw)
    return parse_pull_direction(raw)


def unit_or_none(normal) -> Optional[_Vec3]:
    """Unit vector, or ``None`` when the length is zero."""
    try:
        x, y, z = float(normal[0]), float(normal[1]), float(normal[2])
    except (TypeError, IndexError, ValueError):
        return None
    mag = math.sqrt(x * x + y * y + z * z)
    if mag < 1e-15:
        return None
    return (x / mag, y / mag, z / mag)


def draft_of_normal(normal: _Vec3, pull: _Vec3) -> Optional[float]:
    """Signed draft (radians) of an outward ``normal`` vs ``pull``.

    The normal is unitised first. A zero-length normal returns
    ``None`` rather than draft 0.
    """
    unit = unit_or_none(normal)
    if unit is None:
        return None
    px, py, pz = (float(c) for c in pull)
    pmag = math.sqrt(px * px + py * py + pz * pz)
    if pmag < 1e-15:
        return None
    px, py, pz = px / pmag, py / pmag, pz / pmag
    dot = unit[0] * px + unit[1] * py + unit[2] * pz
    if dot > 1.0:
        dot = 1.0
    elif dot < -1.0:
        dot = -1.0
    return math.asin(dot)


def classify_span(min_rad: float, max_rad: float, angle_rad: float) -> str:
    """Map a sampled draft range onto one of the four class names."""
    lo = 0.0 if abs(min_rad) <= ZERO_DRAFT_RAD else min_rad
    hi = 0.0 if abs(max_rad) <= ZERO_DRAFT_RAD else max_rad
    if lo < 0.0 and hi > 0.0:
        return KIND_STRADDLE
    if hi < 0.0:
        return KIND_NEGATIVE
    if min_rad + ZERO_DRAFT_RAD >= float(angle_rad):
        return KIND_POSITIVE
    return KIND_REQUIRES_DRAFT


def _row(identifier: str, drafts: Sequence[float], angle_rad: float) -> DraftFace:
    if not drafts:
        return DraftFace(identifier=identifier, kind=KIND_UNKNOWN, n_samples=0)
    lo = min(drafts)
    hi = max(drafts)
    return DraftFace(
        identifier=identifier,
        kind=classify_span(lo, hi, angle_rad),
        draft_rad=lo if abs(hi - lo) <= ZERO_DRAFT_RAD else None,
        draft_min_rad=lo,
        draft_max_rad=hi,
        n_samples=len(drafts),
    )


def _occ_available() -> bool:
    try:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface  # noqa: F401
        from OCC.Core.BRepLProp import BRepLProp_SLProps  # noqa: F401
    except ImportError:
        return False
    return True


def _axis_parallel(a, b) -> bool:
    if not a or not b:
        return False
    try:
        dot = abs(float(a[0]) * float(b[0]) + float(a[1]) * float(b[1])
                  + float(a[2]) * float(b[2]))
    except (TypeError, IndexError, ValueError):
        return False
    return dot > 0.999


def _binder_occ_faces(part, ident: str):
    """``NamedFace.occ_faces()`` — part-local, ``posed=False``."""
    try:
        named = part.named_face(ident)
    except Exception:
        return ()
    getter = getattr(named, 'occ_faces', None)
    if getter is None:
        return ()
    try:
        return tuple(getter() or ())
    except Exception:
        return ()


def _occ_faces_for(part, ident: str):
    found = _binder_occ_faces(part, ident)
    if found:
        return found
    hits = _fallback_occ_faces(part, ident)
    if len(hits) != 1:
        return ()
    return hits


def _vec_sub(a, b) -> _Vec3:
    return (float(a[0]) - float(b[0]), float(a[1]) - float(b[1]),
            float(a[2]) - float(b[2]))


def _dot3(a, b) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(a[2]) * float(b[2])


def _perp_dist(p, q, axis) -> float:
    d = _vec_sub(p, q)
    ax = unit_or_none(axis)
    if ax is None:
        return math.sqrt(_dot3(d, d))
    along = _dot3(d, ax)
    perp = (d[0] - along * ax[0], d[1] - along * ax[1], d[2] - along * ax[2])
    return math.sqrt(_dot3(perp, perp))


def _axial_sep(p, q, axis) -> float:
    d = _vec_sub(p, q)
    ax = unit_or_none(axis)
    if ax is None:
        return 0.0
    return abs(_dot3(d, ax))


def _pose_expected_cone(part, expected: dict) -> dict:
    """Lift part-local cone attrs into the posed evaluator frame."""
    import numpy as np

    pose = getattr(part, '_pose', None)
    if pose is None:
        return expected
    T = np.asarray(pose, dtype=float)
    if T.shape != (4, 4) or np.array_equal(T, np.eye(4)):
        return expected
    out = dict(expected)
    apex = expected.get('apex')
    if apex is not None:
        # ``Part._pose`` is SI metres; expected_attrs is millimetres.
        p = np.array([float(apex[0]) * 0.001, float(apex[1]) * 0.001,
                      float(apex[2]) * 0.001, 1.0])
        world = T @ p
        out['apex'] = (world[0] * 1000.0, world[1] * 1000.0, world[2] * 1000.0)
    axis = expected.get('axis')
    if axis is not None:
        r = T[:3, :3] @ np.array([float(c) for c in axis], dtype=float)
        unit = unit_or_none(r)
        if unit is not None:
            out['axis'] = unit
    return out


def _cone_candidate_score(expected: dict, attrs: dict):
    """Score one OCC cone against ``expected_attrs``, or ``None``.

    Location (apex, radial to the axis) and the sign of the
    geometric half-angle must both agree. A mirrored apex plus
    an opposite half-angle is the drafted-hole binder miss and
    still counts as one face. Two cones that both pass are
    ambiguous — the caller returns unknown rather than merging.
    """
    if attrs.get('kind') != 'cone':
        return None
    if not _axis_parallel(expected.get('axis'), attrs.get('axis')):
        return None
    eh, ah = expected.get('half_angle'), attrs.get('half_angle')
    ea, aa = expected.get('apex'), attrs.get('apex')
    if eh is None or ah is None or ea is None or aa is None:
        return None
    if abs(abs(float(eh)) - abs(float(ah))) >= 1e-3:
        return None
    radial = _perp_dist(ea, aa, expected.get('axis'))
    if radial > _FALLBACK_RADIAL_TOL_MM:
        return None
    axial = _axial_sep(ea, aa, expected.get('axis'))
    sign_same = (float(eh) * float(ah)) > 0.0
    if axial <= _FALLBACK_APEX_SAME_MM:
        if not sign_same:
            return None
        return radial + axial
    if sign_same:
        return None
    return radial


def _fallback_occ_faces(part, ident: str):
    """Binder miss: pick exactly one posed cone, or none.

    ``expected_attrs`` after ``Part.draft`` on a cut wall is a cone
    whose apex is mirrored vs the OCC face. The matcher then
    leaves ``occ_faces`` empty. This fallback keeps a candidate
    only when location/apex *and* half-angle sign agree (or the
    mirrored-apex / opposite-sign pairing). Two hits → unknown;
    samples from several faces are never merged.
    """
    try:
        from kenforma.drawing.binding import expected_attrs
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.export.step import FeatureEvaluator
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return ()
    try:
        expected = expected_attrs(part.named_face(ident), part)
    except Exception:
        return ()
    if not expected or expected.get('kind') != 'cone':
        return ()
    expected = _pose_expected_cone(part, expected)
    try:
        compound, _ = FeatureEvaluator(part, posed=True).evaluate()
    except Exception:
        return ()
    if compound is None:
        return ()
    hits = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        face = topods.Face(explorer.Current())
        explorer.Next()
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        if _cone_candidate_score(expected, attrs) is None:
            continue
        hits.append(face)
    if len(hits) != 1:
        return ()
    return tuple(hits)


def _face_contains(occ_face, surf, u: float, v: float) -> bool:
    """True when ``(u, v)`` is IN or ON the trimmed face."""
    from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON

    try:
        from OCC.Core.BRepTopAdaptor import BRepTopAdaptor_FClass2d
        from OCC.Core.gp import gp_Pnt2d
        state = BRepTopAdaptor_FClass2d(occ_face, 1e-7).Perform(gp_Pnt2d(u, v))
        return state in (TopAbs_IN, TopAbs_ON)
    except Exception:
        pass
    try:
        from OCC.Core.BRepClass import BRepClass_FaceClassifier
        pnt = surf.Value(u, v)
        clf = BRepClass_FaceClassifier()
        clf.Perform(occ_face, pnt, 1e-4)
        return clf.State() in (TopAbs_IN, TopAbs_ON)
    except Exception:
        return False


def _normal_at(occ_face, surf, u: float, v: float):
    from OCC.Core.BRepLProp import BRepLProp_SLProps
    from OCC.Core.TopAbs import TopAbs_REVERSED

    try:
        props = BRepLProp_SLProps(surf, u, v, 1, 1e-6)
    except Exception:
        return None
    if not props.IsNormalDefined():
        return None
    try:
        n = props.Normal()
    except Exception:
        return None
    xyz = (float(n.X()), float(n.Y()), float(n.Z()))
    try:
        if occ_face.Orientation() == TopAbs_REVERSED:
            xyz = (-xyz[0], -xyz[1], -xyz[2])
    except Exception:
        pass
    return unit_or_none(xyz)


def _uv_fracs() -> list:
    """Inclusive 0…1 plus a near-end inset.

    Cell centres alone sit ½-step off the domain edge, so a
    quarter-cylinder fillet (0°…90°) would never sample the
    vertical tangent and would look ``positive`` at 1°. The
    inset keeps a point on the face when the exact edge is
    classified OUT.
    """
    n = _UV_STEPS
    fracs = [i / n for i in range(n + 1)]
    inset = 1e-4
    fracs.extend((inset, 1.0 - inset))
    return sorted(set(fracs))


def _uv_grid(surf) -> list:
    umin, umax = surf.FirstUParameter(), surf.LastUParameter()
    vmin, vmax = surf.FirstVParameter(), surf.LastVParameter()
    if not math.isfinite(umin + umax + vmin + vmax):
        return []
    if umax <= umin or vmax <= vmin:
        return []
    cells = []
    for i, fu in enumerate(_uv_fracs()):
        u = umin + (umax - umin) * fu
        for j, fv in enumerate(_uv_fracs()):
            v = vmin + (vmax - vmin) * fv
            cells.append((u, v, i, j))
    return cells


def sample_face_drafts(occ_face, pull: _Vec3) -> list:
    """Signed drafts (radians) on one OCC face, material-side normals."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface

    try:
        surf = BRepAdaptor_Surface(occ_face, True)
    except Exception:
        return []
    cells = _uv_grid(surf)
    if not cells:
        return []
    drafts = {}
    for u, v, i, j in cells:
        if not _face_contains(occ_face, surf, u, v):
            continue
        unit = _normal_at(occ_face, surf, u, v)
        if unit is None:
            continue
        delta = draft_of_normal(unit, pull)
        if delta is None:
            continue
        drafts[(i, j)] = (u, v, delta)
    # Midpoint only when neighbours already disagree in sign. That
    # does not find a hidden same-sign band; it just records the
    # zero crossing the ends already proved.
    extras = []
    seen = set()
    for (i, j), _delta in list(drafts.items()):
        for ni, nj in ((i + 1, j), (i, j + 1)):
            key = ((i, j), (ni, nj))
            if key in seen or (ni, nj) not in drafts:
                continue
            seen.add(key)
            a = drafts[(i, j)][2]
            b = drafts[(ni, nj)][2]
            if (a < -ZERO_DRAFT_RAD and b > ZERO_DRAFT_RAD) or (
                    a > ZERO_DRAFT_RAD and b < -ZERO_DRAFT_RAD):
                u = 0.5 * (drafts[(i, j)][0] + drafts[(ni, nj)][0])
                v = 0.5 * (drafts[(i, j)][1] + drafts[(ni, nj)][1])
                if not _face_contains(occ_face, surf, u, v):
                    continue
                unit = _normal_at(occ_face, surf, u, v)
                if unit is None:
                    continue
                mid = draft_of_normal(unit, pull)
                if mid is not None:
                    extras.append(mid)
    return [row[2] for row in drafts.values()] + extras


def sample_named_face_drafts(part, ident: str, pull: _Vec3) -> list:
    """Union of :func:`sample_face_drafts` over every OCC face of ``ident``.

    Binder faces are part-local. The unique-face fallback evaluates
    the posed solid, so those samples use the posed pull.
    """
    binder = _binder_occ_faces(part, ident)
    if binder:
        occs, sample_pull = binder, pull
    else:
        occs = _fallback_occ_faces(part, ident)
        if len(occs) != 1:
            return []
        sample_pull = _posed_direction(part, pull)
    out = []
    for occ in occs:
        out.extend(sample_face_drafts(occ, sample_pull))
    return out


def _planar_fallback(part, ident: str, pull: _Vec3) -> list:
    from kenforma.geometry.face_frame import named_face_frame

    try:
        frame = named_face_frame(part, ident)
    except Exception:
        frame = None
    if frame is None or not getattr(frame, 'is_plane', False):
        return []
    delta = draft_of_normal(frame.normal, pull)
    return [] if delta is None else [delta]


def _classify_one(part, ident: str, pull: _Vec3, angle_rad: float) -> DraftFace:
    drafts: list = []
    if _occ_available():
        drafts = sample_named_face_drafts(part, ident, pull)
    if not drafts:
        drafts = _planar_fallback(part, ident, pull)
    return _row(ident, drafts, angle_rad)


def _angle_rad(angle) -> float:
    """Required draft in radians. A Quantity is converted; a float is SI."""
    if hasattr(angle, 'to'):
        from kenforma.units import radian
        return float(angle.to(radian).magnitude)
    return float(angle)


def analyze_draft(part, pull='Z', angle=None) -> DraftReport:
    """Classify ``part``'s ACTIVE named faces. See the module docstring."""
    if angle is None:
        raise TypeError(
            "Part.draft_analysis(angle=...) requires an angle Quantity "
            "(e.g. 1 * deg)."
        )
    angle = _angle_rad(angle)
    pull_vec = parse_analysis_pull(pull)
    try:
        faces = list(part.named_faces())
    except Exception:
        faces = []
    rows = []
    seen = set()
    for face in faces:
        ident = getattr(face, 'identifier', None)
        if not ident or ident in seen:
            continue
        seen.add(ident)
        rows.append(_classify_one(part, ident, pull_vec, float(angle)))
    rows.sort(key=lambda row: row.identifier)
    return DraftReport(
        pull=pull_vec,
        angle_rad=float(angle),
        faces=tuple(rows),
    )


def overlay_glsl(report: DraftReport, part=None) -> str:
    """GLSL that colours a hit by the report's per-face class.

    Emitted only when the compiler overlay is armed, and only on a
    single-part compile (assembly partdefs disarm it).
    ``draft_overlay_albedo(vec3 p, vec3 n)`` returns a class colour.
    Matched straddle faces use ``KF_DRAFT_STR``. Unknown faces
    return ``KF_DRAFT_UNK`` (neutral grey). A reported face that
    a later feature has consumed (``FaceNotActiveError``) is
    warned and treated as unknown; the compile does not fail.
    The per-normal fallback runs only when the report has no
    unknown faces; it
    uses the same zero-draft band as :func:`classify_span` so a
    vertical wall is not painted as an undercut. A single pixel
    cannot be straddle, so the fallback never returns STR.

    Plane / cylinder hit tests use :data:`OVERLAY_FACE_TOLERANCE_M`
    (metres). Colours are linear (sRGB authored constants run
    through :func:`kenforma.color.srgb_to_linear`).
    """
    px, py, pz = (float(c) for c in report.pull)
    if part is not None:
        px, py, pz = _posed_direction(part, (px, py, pz))
    pos = _vec3(srgb_to_linear(COLOR_POSITIVE))
    neg = _vec3(srgb_to_linear(COLOR_NEGATIVE))
    req = _vec3(srgb_to_linear(COLOR_REQUIRES_DRAFT))
    stl = _vec3(srgb_to_linear(COLOR_STRADDLE))
    unk = _vec3(srgb_to_linear(COLOR_UNKNOWN))
    tests = []
    has_unknown = False
    for face in report.faces:
        snippet, treat_as_unknown = _overlay_face_test(part, face)
        if snippet:
            tests.append(snippet)
        if face.kind == KIND_UNKNOWN or treat_as_unknown:
            has_unknown = True
    body = '\n'.join(tests)
    if has_unknown:
        fallback = '    return KF_DRAFT_UNK;\n'
    else:
        fallback = (
            '    float s = clamp(dot(nn, KF_DRAFT_PULL), -1.0, 1.0);\n'
            '    float delta = asin(s);\n'
            '    if (delta < -KF_DRAFT_ZERO) return KF_DRAFT_NEG;\n'
            '    if (delta + KF_DRAFT_ZERO < KF_DRAFT_ANGLE) return KF_DRAFT_REQ;\n'
            '    return KF_DRAFT_POS;\n'
        )
    tol = float(OVERLAY_FACE_TOLERANCE_M)
    zero = float(ZERO_DRAFT_RAD)
    return (
        '#define KF_HAS_DRAFT_OVERLAY 1\n'
        f'const vec3 KF_DRAFT_PULL = vec3({px:.6f}, {py:.6f}, {pz:.6f});\n'
        f'const float KF_DRAFT_ANGLE = {float(report.angle_rad):.8f};\n'
        f'const float KF_DRAFT_ZERO = {zero:.8f};\n'
        f'const float KF_DRAFT_FACE_TOL = {tol:.8f}; // metres (SI scene)\n'
        f'const vec3 KF_DRAFT_POS = {pos};\n'
        f'const vec3 KF_DRAFT_NEG = {neg};\n'
        f'const vec3 KF_DRAFT_REQ = {req};\n'
        f'const vec3 KF_DRAFT_STR = {stl};\n'
        f'const vec3 KF_DRAFT_UNK = {unk};\n'
        'vec3 draft_overlay_albedo(vec3 p, vec3 n) {\n'
        '    float nlen = length(n);\n'
        '    if (nlen < 1e-12) return vec3(-1.0);\n'
        '    vec3 nn = n / nlen;\n'
        f'{body}'
        f'{fallback}'
        '}\n'
    )


def _vec3(rgb: Iterable[float]) -> str:
    r, g, b = (float(c) for c in rgb)
    return f'vec3({r:.6f}, {g:.6f}, {b:.6f})'


def _posed_direction(part, direction: _Vec3) -> _Vec3:
    import numpy as np
    pose = getattr(part, '_pose', None)
    if pose is None:
        return direction
    T = np.asarray(pose, dtype=float)
    if T.shape != (4, 4) or np.array_equal(T, np.eye(4)):
        return direction
    rotated = T[:3, :3] @ np.asarray(direction, dtype=float)
    unit = unit_or_none(rotated)
    return direction if unit is None else unit


def _overlay_face_test(part, face: DraftFace) -> tuple[str, bool]:
    """GLSL snippet and whether the face must be treated as unknown.

    ``FaceNotActiveError`` is the only swallowed exception: a later
    feature consumed the reported face, the compile must not fail,
    and the hit is painted ``KF_DRAFT_UNK``. Any other error raises.
    """
    from kenforma.geometry.face_frame import named_face_frame, pose_frame
    from kenforma.geometry.registry import FaceNotActiveError

    color_names = {
        KIND_POSITIVE: 'KF_DRAFT_POS',
        KIND_NEGATIVE: 'KF_DRAFT_NEG',
        KIND_REQUIRES_DRAFT: 'KF_DRAFT_REQ',
        KIND_STRADDLE: 'KF_DRAFT_STR',
        KIND_UNKNOWN: 'KF_DRAFT_UNK',
    }
    if face.kind not in color_names:
        raise ValueError(f'unknown draft kind {face.kind!r}')
    color = color_names[face.kind]
    frame = None
    if part is not None:
        try:
            frame = named_face_frame(part, face.identifier)
        except FaceNotActiveError:
            _LOG.warning(
                "draft overlay: face %r is not ACTIVE; treating it as unknown",
                face.identifier,
            )
            return f'    // {face.identifier} unknown (not ACTIVE)\n', True
        frame = pose_frame(part, frame)
    comment = f'    // {face.identifier} {face.kind}\n'
    if frame is not None and getattr(frame, 'is_plane', False) and frame.normal:
        unit = unit_or_none(frame.normal)
        if unit is None:
            return comment, False
        nx, ny, nz = unit
        px, py, pz = (float(c) for c in frame.point)
        offset = nx * px + ny * py + nz * pz
        return (
            comment
            + f'    if (abs(dot(p, vec3({nx:.6f}, {ny:.6f}, {nz:.6f}))'
            f' - {offset:.6f}) < KF_DRAFT_FACE_TOL\n'
            + f'            && abs(dot(nn, vec3({nx:.6f}, {ny:.6f},'
            f' {nz:.6f}))) > 0.92)\n'
            + f'        return {color};\n',
            False,
        )
    if frame is not None and getattr(frame, 'is_cylinder', False) and frame.axis:
        axis = unit_or_none(frame.axis)
        if axis is None:
            return comment, False
        ax, ay, az = axis
        px, py, pz = (float(c) for c in frame.point)
        radius = float(frame.radius or 0.0)
        return (
            comment
            + '    {\n'
            + f'        vec3 w = p - vec3({px:.6f}, {py:.6f}, {pz:.6f});\n'
            + f'        vec3 a = vec3({ax:.6f}, {ay:.6f}, {az:.6f});\n'
            + '        vec3 radial = w - a * dot(w, a);\n'
            + '        float rr = length(radial);\n'
            + f'        if (abs(rr - {radius:.6f}) < KF_DRAFT_FACE_TOL'
            f' && rr > 1e-9\n'
            + '                && abs(dot(nn, radial / rr)) > 0.92)\n'
            + f'            return {color};\n'
            + '    }\n',
            False,
        )
    return comment, False


__all__ = [
    'COLOR_NEGATIVE',
    'COLOR_POSITIVE',
    'COLOR_REQUIRES_DRAFT',
    'COLOR_STRADDLE',
    'COLOR_UNKNOWN',
    'DraftFace',
    'DraftReport',
    'KIND_NEGATIVE',
    'KIND_POSITIVE',
    'KIND_REQUIRES_DRAFT',
    'KIND_STRADDLE',
    'KIND_UNKNOWN',
    'KINDS',
    'OVERLAY_COLORS',
    'OVERLAY_FACE_TOLERANCE_M',
    'ZERO_DRAFT_RAD',
    'analyze_draft',
    'classify_span',
    'draft_of_normal',
    'overlay_glsl',
    'parse_analysis_pull',
    'sample_face_drafts',
    'sample_named_face_drafts',
    'unit_or_none',
]
