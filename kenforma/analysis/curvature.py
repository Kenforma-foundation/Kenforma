"""Curvature analysis of named faces on a part.

``analyze_curvature(part, kind=…)`` samples every ACTIVE named face
on the same UV grid as :mod:`kenforma.analysis.draft` and reports the
span of one curvature kind. The report is read-only: it does not
register a feature and it does not change the save format.

Kinds
-----
``kind`` is one of ``'mean'``, ``'gaussian'``, ``'max'``, or
``'min'``. Values are SI **magnitudes**: 1/m for mean / max / min,
1/m² for gaussian. A bowl and a dome of the same radius report
the same number. UI labels are ``|H| mean``, ``|K| Gaussian``,
``|κ| max``, and ``|κ| min``. A convex sphere of radius 10 mm
reports mean 100 1/m and gaussian 1e4 1/m².

Sampling
--------
When pythonocc is present the sampler walks a UV grid on the real
B-rep (``BRepAdaptor_Surface`` + ``BRepLProp_SLProps`` at order 2),
keeps only points that lie on the trimmed face, and skips samples
whose curvature is undefined. Face resolution is the same binder /
fallback path as draft analysis.

Without OCC the query raises
:class:`~kenforma.analysis.clearance.AnalysisUnavailableError` with
:data:`~kenforma.analysis.contract.OCC_UNAVAILABLE`. An unknown
``kind`` raises ``ValueError`` with :data:`UNKNOWN_KIND`.

The viewport overlay
--------------------
:class:`~kenforma.ui.gl.compiler.GlslSdfCompiler` can emit a colour
overlay from a :class:`CurvatureReport`. That GLSL is an opt-in
append on a **single-part** compile; a compile with no overlay is
byte-identical to the pre-overlay ``sdf_scene``. Assembly partdefs
disarm the overlay. The ramp is Okabe–Ito vermillion → blue (the
same endpoints as draft analysis), authored in sRGB and converted
to linear light through :func:`kenforma.color.srgb_to_linear`.
Draft and curvature overlays are mutually exclusive.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Iterable, Optional, Sequence, Tuple

from kenforma.analysis.clearance import AnalysisUnavailableError
from kenforma.analysis.contract import OCC_UNAVAILABLE
from kenforma.analysis.draft import (
    COLOR_NEGATIVE,
    COLOR_POSITIVE,
    OVERLAY_FACE_TOLERANCE_M,
    _UV_STEPS,
    _face_contains,
    _occ_faces_for,
    _uv_grid,
    unit_or_none,
)
from kenforma.color import srgb_to_linear

_LOG = logging.getLogger(__name__)

_Vec3 = Tuple[float, float, float]

KIND_MEAN = 'mean'
KIND_GAUSSIAN = 'gaussian'
KIND_MAX = 'max'
KIND_MIN = 'min'

KINDS = (KIND_MEAN, KIND_GAUSSIAN, KIND_MAX, KIND_MIN)

#: User-facing kind names. The sampled values are magnitudes
#: (``abs`` of OCC mean / gaussian; max/min of |κ1|, |κ2|).
KIND_LABEL_MEAN = '|H| mean'
KIND_LABEL_GAUSSIAN = '|K| Gaussian'
KIND_LABEL_MAX = '|κ| max'
KIND_LABEL_MIN = '|κ| min'

KIND_LABELS = {
    KIND_MEAN: KIND_LABEL_MEAN,
    KIND_GAUSSIAN: KIND_LABEL_GAUSSIAN,
    KIND_MAX: KIND_LABEL_MAX,
    KIND_MIN: KIND_LABEL_MIN,
}

#: OCC millimetres → SI metres. Linear curvature (1/mm → 1/m).
_CURVATURE_TO_SI = 1.0e3
#: Gaussian curvature (1/mm² → 1/m²).
_GAUSSIAN_TO_SI = 1.0e6

UNKNOWN_KIND = (
    "analyze_curvature(kind=...) must be one of 'mean', 'gaussian', "
    "'max', or 'min'."
)

# Okabe–Ito endpoints, same as draft.py. The overlay emitter converts
# to linear; the panel legend paints the authored sRGB.
RAMP_LO = COLOR_NEGATIVE
RAMP_HI = COLOR_POSITIVE


@dataclass(frozen=True)
class CurvatureFace:
    """One named face's sampled curvature span, in SI."""

    name: str
    min: float
    max: float


@dataclass(frozen=True)
class CurvatureReport:
    """Read-only curvature samples of a part's named faces."""

    kind: str
    faces: Tuple[CurvatureFace, ...] = ()

    def face_named(self, name: str) -> CurvatureFace:
        """The row for ``name``, or ``KeyError``."""
        for face in self.faces:
            if face.name == name:
                return face
        raise KeyError(name)

    @property
    def span(self) -> Tuple[float, float]:
        """Global (min, max) across every reported face."""
        if not self.faces:
            return (0.0, 0.0)
        return (
            min(face.min for face in self.faces),
            max(face.max for face in self.faces),
        )


def ramp_t(value: float, vmin: float, vmax: float) -> float:
    """Unit parameter of ``value`` on ``[vmin, vmax]``.

    Clipped to ``[0, 1]``. A zero-width span maps every value to 0.5
    so a constant field still lands on a defined colour.
    """
    lo = float(vmin)
    hi = float(vmax)
    if not math.isfinite(lo) or not math.isfinite(hi) or hi <= lo:
        return 0.5
    t = (float(value) - lo) / (hi - lo)
    if t < 0.0:
        return 0.0
    if t > 1.0:
        return 1.0
    return t


def ramp_color(value: float, vmin: float, vmax: float) -> _Vec3:
    """Linear RGB of ``value`` on the Okabe–Ito vermillion→blue ramp.

    Pure and deterministic: the same three floats always yield the
    same triple. Interpolation is in linear light.
    """
    t = ramp_t(value, vmin, vmax)
    lo = srgb_to_linear(RAMP_LO)
    hi = srgb_to_linear(RAMP_HI)
    return (
        lo[0] + t * (hi[0] - lo[0]),
        lo[1] + t * (hi[1] - lo[1]),
        lo[2] + t * (hi[2] - lo[2]),
    )


def display_scale(kind: str) -> float:
    """SI → display (1/mm or 1/mm²) conversion for ``kind``."""
    if kind == KIND_GAUSSIAN:
        return 1.0 / _GAUSSIAN_TO_SI
    return 1.0 / _CURVATURE_TO_SI


def display_unit(kind: str) -> str:
    """Legend unit for ``kind``."""
    if kind == KIND_GAUSSIAN:
        return '1/mm²'
    return '1/mm'


def kind_label(kind: str) -> str:
    """User-facing magnitude label for ``kind`` (``|H| mean``, …)."""
    return KIND_LABELS.get(str(kind).strip().lower(), str(kind))


def _occ_available() -> bool:
    try:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface  # noqa: F401
        from OCC.Core.BRepLProp import BRepLProp_SLProps  # noqa: F401
    except ImportError:
        return False
    return True


def _require_occ() -> None:
    if not _occ_available():
        raise AnalysisUnavailableError(OCC_UNAVAILABLE)


def _validate_kind(kind: str) -> str:
    key = str(kind).strip().lower()
    if key not in KINDS:
        raise ValueError(UNKNOWN_KIND)
    return key


def _curvature_si(props, kind: str) -> Optional[float]:
    """One sample in SI, or ``None`` when curvature is undefined."""
    try:
        if not props.IsCurvatureDefined():
            return None
        k_max = float(props.MaxCurvature())
        k_min = float(props.MinCurvature())
    except Exception:
        return None
    if not math.isfinite(k_max) or not math.isfinite(k_min):
        return None
    mag_max = abs(k_max)
    mag_min = abs(k_min)
    if kind == KIND_GAUSSIAN:
        try:
            gauss = float(props.GaussianCurvature())
        except Exception:
            gauss = k_max * k_min
        if not math.isfinite(gauss):
            return None
        return abs(gauss) * _GAUSSIAN_TO_SI
    if kind == KIND_MEAN:
        try:
            mean = float(props.MeanCurvature())
        except Exception:
            mean = 0.5 * (k_max + k_min)
        if not math.isfinite(mean):
            return None
        return abs(mean) * _CURVATURE_TO_SI
    if kind == KIND_MAX:
        return max(mag_max, mag_min) * _CURVATURE_TO_SI
    return min(mag_max, mag_min) * _CURVATURE_TO_SI


def _curvature_at(occ_face, surf, u: float, v: float, kind: str):
    from OCC.Core.BRepLProp import BRepLProp_SLProps

    try:
        props = BRepLProp_SLProps(surf, u, v, 2, 1e-6)
    except Exception:
        return None
    return _curvature_si(props, kind)


def sample_face_curvature(occ_face, kind: str) -> list:
    """SI curvature samples on one OCC face for ``kind``."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface

    try:
        surf = BRepAdaptor_Surface(occ_face, True)
    except Exception:
        return []
    cells = _uv_grid(surf)
    if not cells:
        return []
    values = []
    for u, v, _i, _j in cells:
        if not _face_contains(occ_face, surf, u, v):
            continue
        value = _curvature_at(occ_face, surf, u, v, kind)
        if value is None:
            continue
        values.append(value)
    return values


def sample_named_face_curvature(part, ident: str, kind: str) -> list:
    """Union of :func:`sample_face_curvature` over every OCC face of ``ident``.

    Binder faces are part-local. The unique-face fallback is the same
    cone matcher draft analysis uses.
    """
    occs = _occ_faces_for(part, ident)
    if not occs:
        return []
    out = []
    for occ in occs:
        out.extend(sample_face_curvature(occ, kind))
    return out


def _row(ident: str, samples: Sequence[float]) -> Optional[CurvatureFace]:
    if not samples:
        return None
    return CurvatureFace(
        name=ident,
        min=float(min(samples)),
        max=float(max(samples)),
    )


def analyze_curvature(part, kind: str = KIND_MEAN) -> CurvatureReport:
    """Sample ``part``'s ACTIVE named faces. See the module docstring."""
    kind = _validate_kind(kind)
    _require_occ()
    # Pin the draft UV density so a future _uv_grid change is visible.
    if _UV_STEPS < 1:
        raise RuntimeError('draft UV grid is empty')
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
        samples = sample_named_face_curvature(part, ident, kind)
        row = _row(ident, samples)
        if row is not None:
            rows.append(row)
    rows.sort(key=lambda row: row.name)
    return CurvatureReport(kind=kind, faces=tuple(rows))


def overlay_glsl(report: CurvatureReport, part=None) -> str:
    """GLSL that colours a hit by the report's per-face ramp.

    Emitted only when the compiler overlay is armed, and only on a
    single-part compile (assembly partdefs disarm it).
    ``curvature_overlay_albedo(vec3 p, vec3 n)`` returns a ramp
    colour of the reported **magnitude** (``|H| mean``,
    ``|K| Gaussian``, ``|κ| max``, or ``|κ| min``). Faces the binder
    cannot hit-test as a plane or cylinder fall through to a
    negative sentinel so ``shadeHit`` keeps the part albedo. A
    reported face that a later feature has consumed
    (``FaceNotActiveError``) is warned and skipped; the compile does
    not fail.

    Plane / cylinder hit tests use :data:`OVERLAY_FACE_TOLERANCE_M`
    (metres). Colours are linear (Okabe–Ito endpoints through
    :func:`kenforma.color.srgb_to_linear`).
    """
    vmin, vmax = report.span
    label = kind_label(report.kind)
    lo = _vec3(srgb_to_linear(RAMP_LO))
    hi = _vec3(srgb_to_linear(RAMP_HI))
    tests = []
    for face in report.faces:
        snippet = _overlay_face_test(part, face, vmin, vmax, label)
        if snippet:
            tests.append(snippet)
    body = '\n'.join(tests)
    tol = float(OVERLAY_FACE_TOLERANCE_M)
    return (
        f'// {label} (magnitude)\n'
        '#define KF_HAS_CURVATURE_OVERLAY 1\n'
        '#define KF_HAS_DRAFT_OVERLAY 1\n'
        f'const float KF_CURV_FACE_TOL = {tol:.8f}; // metres (SI scene)\n'
        f'const vec3 KF_CURV_LO = {lo};\n'
        f'const vec3 KF_CURV_HI = {hi};\n'
        'vec3 curvature_overlay_albedo(vec3 p, vec3 n) {\n'
        '    float nlen = length(n);\n'
        '    if (nlen < 1e-12) return vec3(-1.0);\n'
        '    vec3 nn = n / nlen;\n'
        f'{body}'
        '    return vec3(-1.0);\n'
        '}\n'
        'vec3 draft_overlay_albedo(vec3 p, vec3 n) {\n'
        '    return curvature_overlay_albedo(p, n);\n'
        '}\n'
    )


def _vec3(rgb: Iterable[float]) -> str:
    r, g, b = (float(c) for c in rgb)
    return f'vec3({r:.6f}, {g:.6f}, {b:.6f})'


def _overlay_face_test(
        part, face: CurvatureFace, vmin: float, vmax: float, label: str,
) -> str:
    """GLSL snippet that paints ``face`` its ramp colour, or a comment."""
    from kenforma.geometry.face_frame import named_face_frame, pose_frame
    from kenforma.geometry.registry import FaceNotActiveError

    value = 0.5 * (float(face.min) + float(face.max))
    color = _vec3(ramp_color(value, vmin, vmax))
    frame = None
    if part is not None:
        try:
            frame = named_face_frame(part, face.name)
        except FaceNotActiveError:
            _LOG.warning(
                "curvature overlay: face %r is not ACTIVE; skipping it",
                face.name,
            )
            return f'    // {face.name} skipped (not ACTIVE)\n'
        frame = pose_frame(part, frame)
    comment = f'    // {face.name} {label} {value:.8g}\n'
    if frame is not None and getattr(frame, 'is_plane', False) and frame.normal:
        unit = unit_or_none(frame.normal)
        if unit is None:
            return comment
        nx, ny, nz = unit
        px, py, pz = (float(c) for c in frame.point)
        offset = nx * px + ny * py + nz * pz
        return (
            comment
            + f'    if (abs(dot(p, vec3({nx:.6f}, {ny:.6f}, {nz:.6f}))'
            f' - {offset:.6f}) < KF_CURV_FACE_TOL\n'
            + f'            && abs(dot(nn, vec3({nx:.6f}, {ny:.6f},'
            f' {nz:.6f}))) > 0.92)\n'
            + f'        return {color};\n'
        )
    if frame is not None and getattr(frame, 'is_cylinder', False) and frame.axis:
        axis = unit_or_none(frame.axis)
        if axis is None:
            return comment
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
            + f'        if (abs(rr - {radius:.6f}) < KF_CURV_FACE_TOL'
            f' && rr > 1e-9\n'
            + '                && abs(dot(nn, radial / rr)) > 0.92)\n'
            + f'            return {color};\n'
            + '    }\n'
        )
    return comment


__all__ = [
    'KIND_GAUSSIAN',
    'KIND_LABELS',
    'KIND_LABEL_GAUSSIAN',
    'KIND_LABEL_MAX',
    'KIND_LABEL_MEAN',
    'KIND_LABEL_MIN',
    'KIND_MAX',
    'KIND_MEAN',
    'KIND_MIN',
    'KINDS',
    'RAMP_HI',
    'RAMP_LO',
    'UNKNOWN_KIND',
    'CurvatureFace',
    'CurvatureReport',
    'analyze_curvature',
    'display_scale',
    'display_unit',
    'kind_label',
    'overlay_glsl',
    'ramp_color',
    'ramp_t',
    'sample_face_curvature',
    'sample_named_face_curvature',
]
