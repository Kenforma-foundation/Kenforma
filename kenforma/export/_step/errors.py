"""STEP export exceptions and imported-boolean refusal helpers."""

from __future__ import annotations

#: Decision 9 (2026-09-13) let the four public booleans export STEP
#: with a warning and leave the solid unchanged. That ruling was
#: superseded 2026-09-20: ``union`` / ``difference`` / ``intersection``
#: now build (``BOOLEAN_BUILD_KINDS``). The warn-and-write stub is
#: revoked. The constant stays empty so existing imports and the
#: "this slice did not grow a warn set" greps keep a single name
#: rather than a deleted symbol.
BOOLEAN_STEP_WARN_KINDS: frozenset[str] = frozenset()


class ExportUnavailableError(RuntimeError):
    """Raised when pythonocc-core is not installed."""


class ExportError(RuntimeError):
    """Raised when export fails due to a geometry or I/O problem."""


class ITARViolationError(RuntimeError):
    """Raised when attempting to export an ITAR-controlled part without override."""


class PMIUnavailable(RuntimeError):
    """``export_step(..., pmi=True)`` cannot write geometric tolerances.

    D7 §5: a partial MBD dataset is more dangerous than none. pythonocc
    7.9.3 does not wrap ``XCAFDoc_GeomTolerance``, so a tolerance
    label with no object attached writes nothing at all. The message
    names the class and the pythonocc version.
    """


class PMIUnbound(RuntimeError):
    """A tolerance is declared on a ``NamedFace`` the exporter cannot bind.

    D7 §5, same shape as ``UnboundFaceError`` on a sheet: there is
    nowhere to hang the callout, so the export refuses rather than
    writing a tolerance that describes a different solid.
    """


class FeatureBuildError(RuntimeError):
    """A feature failed to build and must NOT be skipped.

    Optional fields (``faces``, ``feature``, ``seed``, ``extra_edges``,
    ``sets``, ``edge_ids``, ``values``, ``stripe_status``, ``mode``)
    are set when a caller has them. A one-string raise stays a
    one-string error.

    ``FeatureEvaluator.evaluate`` catches everything else a feature can
    raise and turns it into a warning, which is right for the wide,
    barely-importable zoo of exceptions OCC throws: one bad feature
    should not abort an export that is otherwise fine, and the user gets
    a warning naming it.

    It is wrong for a feature whose absence changes the part into a
    different part. That is Andrew's ruling on K1's question 2 — *"a
    part exported without a fillet somebody asked for is wrong, and
    would go to a vendor as wrong"* — and this exception is how a
    feature says so. ``evaluate`` re-raises it rather than warning.

    Deliberately narrow: raising it is a claim that continuing would
    produce a *wrong solid*, not merely an incomplete one. An
    unsupported decorative feature should still warn and skip.
    """

    def __init__(self, *args, faces=None, feature=None, seed=None,
                 extra_edges=None, sets=None, edge_ids=None, values=None,
                 stripe_status=None, mode=None, reason=None):
        super().__init__(*args)
        self.faces = faces
        self.feature = feature
        self.seed = seed
        self.extra_edges = extra_edges
        self.sets = sets
        self.edge_ids = edge_ids
        self.values = values
        self.stripe_status = stripe_status
        self.mode = mode
        self.reason = reason


class RebuildCancelledError(FeatureBuildError):
    """Raised when ``FeatureEvaluator`` observes a cooperative cancellation."""


class RibBuildError(FeatureBuildError):
    """The rib node failed to build.

    Pre-write validation refuses only this type (or a
    :class:`FeatureBuildError` whose ``feature`` is the rib). An
    earlier feature's error is not a rib refusal.

    ``reason`` is a stable code (``no_reach``, ``empty_clip``, …),
    not a message substring. Empty-fill retry matches that code.
    """


class SweepNoVolume(FeatureBuildError):
    """A general sweep whose solid has no volume.

    The pipe helper measures the solid and raises this when the
    volume is not strictly above 1e-6 mm³, including NaN, and it does
    that before ``BRepAlgoAPI_Check``. The comparison is
    ``not (volume > epsilon)``. A collapsed solid can fail both; the
    volume check comes first so the error stays ``SweepNoVolume``. The
    sentence is the one ``sweep_path.no_volume_message`` returns.
    The circle block keeps the sentence #2649 wrote on its own line.
    """


class SweepProfileNotClosed(FeatureBuildError):
    """``MakeSolid`` failed, or the profile wire is open."""


class SweepProfileFarFromPath(FeatureBuildError):
    """The profile face is farther than 1e-4 m from the path start."""


class SweepSelfIntersection(FeatureBuildError):
    """``BRepAlgoAPI_Check`` failed after ``MakeSolid``."""


class SweepProfileHasHole(FeatureBuildError):
    """The profile face has an inner wire."""

#: One retry on an imported-operand boolean that failed the first
#: ``Build``. Millimetres, the same unit as the OCC solid. ``1e-6`` mm
#: is ten times ``Precision::Confusion()`` (1e-7 mm), not a micrometre
#: and not OCC's default linear precision. Andrew approved this
#: fixed value; there is no adaptive bump.
_BOOLEAN_FUZZY_TOLERANCE_MM = 1e-6


#: ShapeFix ceiling on a healed *copy*. Stricter than the 1e-3 mm
#: OCC ask; never written onto the operand TShapes.
_HEAL_MAX_TOLERANCE_MM = 1e-4


#: Native ``_fuse`` / ``_cut`` / ``_common`` talk to
#: :meth:`FeatureEvaluator._validate_boolean_result` with these names.
#: ``_boolean_op`` uses the public boolean kinds.
_NATIVE_BOOLEAN_ALGO = {
    'fuse': 'union',
    'cut': 'difference',
    'common': 'intersection',
}


#: How close two imported-operand *faces* may sit and still count as
#: tangent or coplanar. This 1e-3 mm band is the classification
#: contact heuristic (STEP vertices often sit near 1e-4 mm), not
#: the fuzzy retry and not Andrew's 1e-6 mm approval. Unbounded
#: supporting surfaces are not enough — the face regions must also
#: be this close (``BRepExtrema_DistShapeShape``).
_BOOLEAN_CONTACT_TOL_MM = 1e-3


_BOOLEAN_BUILD_ERROR_TEMPLATE = (
    "'{name}': {op} of imported operands ({operands}) failed ({reason}). "
    "{hint}"
)

_BOOLEAN_BUILD_HINTS = {
    'tangent': (
        'Offset one body or change the profile so the faces are not '
        'tangent.'
    ),
    'coplanar': 'Offset one body so the faces are not coplanar.',
    'invalid_result': 'Check the imported B-rep, or offset one body.',
    'empty_result': (
        'The operands do not overlap, or the tool consumed the whole '
        'base.'
    ),
}


class BooleanBuildError(FeatureBuildError):
    """A boolean with an imported (S1) operand failed to build.

    Raised instead of writing STEP when Union, Difference, or
    Intersection of an imported body hits a BOPAlgo error, a
    ``BRepCheck``-invalid result, or a result with no solid.
    ``except FeatureBuildError`` still matches. Native
    (non-imported) booleans still raise ``FeatureBuildError``.

    Stable attributes: ``op`` (``union`` / ``difference`` /
    ``intersection``), ``operands`` (feature names, in tree order),
    ``reason`` (``tangent``, ``coplanar``, ``invalid_result``, or
    ``empty_result``). ``tangent`` / ``coplanar`` are a bounded-
    contact heuristic applied only when the Build came back
    ``empty_result``. ``invalid_result`` is kept whenever the
    Build failed, an operand fails ``BRepCheck``, or an imported
    Difference fails the cut volume bounds (result larger than
    the base, or more material removed than the tool). Precedence
    among empty results is tangent, then coplanar, then empty.
    The message is one line: what failed, and what to try.
    ``first_error`` and ``retry_error`` keep both attempts'
    causes (the exception, or the BOPAlgo report).

    One retry uses ``SetFuzzyValue(1e-6)`` millimetres before this
    is raised. That value rarely rescues a real mismatch (it is
    ten times ``Precision::Confusion()``, far below typical
    STEP-import vertex tolerances). A valid solid from that
    retry is kept and the export warns.
    """

    def __init__(
            self, message, *, op, operands, reason,
            first_error=None, retry_error=None):
        super().__init__(message)
        self.op = op
        self.operands = tuple(operands)
        self.reason = reason
        self.first_error = first_error
        self.retry_error = retry_error
        if first_error is not None:
            self.add_note(
                f'first attempt: {type(first_error).__name__}: '
                f'{first_error}')
        if retry_error is not None:
            self.add_note(
                f'retry: {type(retry_error).__name__}: {retry_error}')

    def __reduce__(self):
        return (
            _unpickle_boolean_build_error,
            (
                str(self),
                self.op,
                tuple(self.operands),
                self.reason,
                _cause_for_pickle(self.first_error),
                _cause_for_pickle(self.retry_error),
            ),
        )


def _unpickle_boolean_build_error(
        message, op, operands, reason, first_error, retry_error):
    """Rebuild ``BooleanBuildError`` across processes (xdist)."""
    return BooleanBuildError(
        message, op=op, operands=operands, reason=reason,
        first_error=first_error, retry_error=retry_error,
    )


def _boolean_build_error_message(name, op, operands, reason) -> str:
    """One-line ``BooleanBuildError`` text. Placeholders are stable."""
    hint = _BOOLEAN_BUILD_HINTS[reason]
    names = ', '.join(repr(item) for item in operands)
    return _BOOLEAN_BUILD_ERROR_TEMPLATE.format(
        name=name, op=op, operands=names, reason=reason, hint=hint,
    )


def _boolean_op_report(op) -> str:
    """BOPAlgo ``DumpErrors`` / ``GetReport`` text, or empty."""
    pieces = []
    dumper = getattr(op, 'DumpErrorsToString', None)
    if callable(dumper):
        try:
            text = str(dumper()).strip()
            if text:
                pieces.append(text)
        except Exception:
            pass
    getter = getattr(op, 'GetReport', None)
    if callable(getter):
        try:
            report = getter()
        except Exception:
            report = None
        if report is not None:
            for name in ('DumpJsonToString', 'DumpJson'):
                fn = getattr(report, name, None)
                if not callable(fn):
                    continue
                try:
                    text = str(fn()).strip()
                except Exception:
                    text = ''
                if text:
                    pieces.append(text)
                    break
    seen = []
    for item in pieces:
        if item not in seen:
            seen.append(item)
    return ' | '.join(seen)


def _boolean_op_warning_report(op) -> str:
    """BOPAlgo warning text, or empty."""
    pieces = []
    dumper = getattr(op, 'DumpWarningsToString', None)
    if callable(dumper):
        try:
            text = str(dumper()).strip()
            if text:
                pieces.append(text)
        except Exception:
            pass
    extra = _boolean_op_report(op)
    if extra and extra not in pieces:
        pieces.append(extra)
    return ' | '.join(pieces)


def _boolean_algo_makers():
    """``{kind: empty-constructor}`` for Fuse / Cut / Common."""
    from OCC.Core.BRepAlgoAPI import (
        BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse,
    )
    return {
        'union': BRepAlgoAPI_Fuse,
        'difference': BRepAlgoAPI_Cut,
        'intersection': BRepAlgoAPI_Common,
    }


def _forward_boolean_op_warnings(warnings, op, kind) -> None:
    """Append ``HasWarnings`` text onto ``warnings`` when the list is given."""
    if warnings is None:
        return
    if not (hasattr(op, 'HasWarnings') and op.HasWarnings()):
        return
    warn_text = _boolean_op_warning_report(op)
    warnings.append(
        f"BRepAlgoAPI {kind} reported warnings"
        + (f': {warn_text}' if warn_text else '')
    )


def _cause_for_pickle(exc):
    """Pickle ``exc``, or a ``RuntimeError`` stand-in when OCC cannot.

    ``first_error`` / ``retry_error`` travel with the exception
    across xdist. A SWIG/OCC cause that does not pickle becomes
    ``RuntimeError(f'{type(e).__name__}: {e}')`` so the named
    reason still round-trips. ``__cause__`` is not carried.
    """
    if exc is None:
        return None
    import pickle

    try:
        pickle.dumps(exc)
    except Exception:
        try:
            text = f'{type(exc).__name__}: {exc}'
        except Exception:
            text = type(exc).__name__
        return RuntimeError(text)
    return exc


def _as_boolean_tools(tools):
    """Normalize Cut tools to a tuple of shapes.

    A ``list`` / ``tuple`` — including ``shapes[1:]`` of length 1 —
    stays a sequence. Any other iterable (generator, custom
    sequence) is materialized. A single OCC shape is not walked:
    pythonocc iterates a ``TopoDS_Shape`` as sub-shapes.
    """
    if tools is None:
        return ()
    if isinstance(tools, (list, tuple)):
        return tuple(tools)
    if isinstance(tools, (str, bytes, bytearray)):
        return (tools,)
    if callable(getattr(tools, 'ShapeType', None)) or callable(
            getattr(tools, 'IsNull', None)):
        return (tools,)
    try:
        return tuple(tools)
    except TypeError:
        return (tools,)


def _classify_imported_boolean_reason(shapes, fallback: str) -> str:
    """``tangent`` / ``coplanar`` only override ``empty_result``.

    ``invalid_result`` is kept: a BOPAlgo / ``BRepCheck`` failure
    on the result, or an operand that itself fails ``BRepCheck``,
    is not relabelled because two faces happen to touch. Sharing
    an unbounded plane is not enough — two XY sketches do not
    become ``coplanar`` just because both sit on z=0.

    When the Build is empty, precedence is bounded tangent, then
    bounded coplanar, then ``empty_result``. That contact read is
    a heuristic, not a BOPAlgo report.
    """
    if fallback != 'empty_result':
        return fallback
    # Operand BRepCheck is error-path only (Build came back empty).
    # Every operand is classified — not only shapes[:2].
    if any(_operand_brep_invalid(shape) for shape in shapes):
        return 'invalid_result'
    if _imported_boolean_tangent(shapes):
        return 'tangent'
    if _imported_boolean_coplanar(shapes):
        return 'coplanar'
    return fallback


def _operand_brep_invalid(shape) -> bool:
    """True when ``shape`` is missing or ``BRepCheck`` rejects it."""
    if shape is None:
        return True
    try:
        if shape.IsNull():
            return True
    except Exception:
        return True
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    try:
        return not bool(BRepCheck_Analyzer(shape).IsValid())
    except Exception:
        return True


def _imported_boolean_tangent(shapes) -> bool:
    """True when the base is tangent to any tool (bounded contact)."""
    geom = [_boolean_operand_surfaces(shape) for shape in shapes]
    if len(geom) < 2:
        return False
    base = geom[0]
    return any(_boolean_surfaces_tangent(base, other) for other in geom[1:])


def _boolean_surfaces_tangent(geom_a, geom_b) -> bool:
    """True when contacting faces are a tangent cylinder pair or cyl/plane."""
    planes_a, cyls_a = geom_a
    planes_b, cyls_b = geom_b
    for cyl in cyls_a:
        if any(
                _cylinder_plane_tangent(cyl[:3], plane[:2])
                and _faces_in_bounded_contact(cyl[3], plane[2])
                for plane in planes_b):
            return True
        if any(
                _cylinders_tangent(cyl[:3], other[:3])
                and _faces_in_bounded_contact(cyl[3], other[3])
                for other in cyls_b):
            return True
    for cyl in cyls_b:
        if any(
                _cylinder_plane_tangent(cyl[:3], plane[:2])
                and _faces_in_bounded_contact(cyl[3], plane[2])
                for plane in planes_a):
            return True
    return False


def _imported_boolean_coplanar(shapes) -> bool:
    """True when the base shares a touching plane with any tool."""
    geom = [_boolean_operand_surfaces(shape) for shape in shapes]
    if len(geom) < 2:
        return False
    base = geom[0]
    return any(_boolean_surfaces_coplanar(base, other) for other in geom[1:])


def _boolean_surfaces_coplanar(geom_a, geom_b) -> bool:
    """True when two operands share a plane *and* those faces touch."""
    planes_a, _cyls_a = geom_a
    planes_b, _cyls_b = geom_b
    return any(
        _planes_coplanar(left[:2], right[:2])
        and _faces_in_bounded_contact(left[2], right[2])
        for left in planes_a
        for right in planes_b
    )


def _faces_in_bounded_contact(face_a, face_b) -> bool:
    """True when the face regions themselves are within contact tol."""
    if face_a is None or face_b is None:
        return False
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

    try:
        extrema = BRepExtrema_DistShapeShape(face_a, face_b)
        if hasattr(extrema, 'IsDone') and not extrema.IsDone():
            extrema.Perform()
        if not extrema.IsDone():
            return False
        return float(extrema.Value()) <= _BOOLEAN_CONTACT_TOL_MM
    except Exception:
        return False


def _boolean_operand_surfaces(shape):
    """``(planes, cylinders)`` of ``shape``. Empty on a missing body.

    Each plane is ``(normal, origin, face)``; each cylinder is
    ``(direction, origin, radius, face)``. The face is what
    bounded-contact uses; the first fields are the unbounded
    supporting surface.
    """
    planes = []
    cylinders = []
    if shape is None:
        return planes, cylinders
    try:
        if shape.IsNull():
            return planes, cylinders
    except Exception:
        return planes, cylinders
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        try:
            surf = BRepAdaptor_Surface(face)
            kind = surf.GetType()
        except Exception:
            continue
        if kind == GeomAbs_Plane:
            plane = surf.Plane()
            loc = plane.Location()
            normal = plane.Axis().Direction()
            planes.append((
                (normal.X(), normal.Y(), normal.Z()),
                (loc.X(), loc.Y(), loc.Z()),
                face,
            ))
        elif kind == GeomAbs_Cylinder:
            cyl = surf.Cylinder()
            axis = cyl.Axis()
            loc = axis.Location()
            direction = axis.Direction()
            cylinders.append((
                (direction.X(), direction.Y(), direction.Z()),
                (loc.X(), loc.Y(), loc.Z()),
                float(cyl.Radius()),
                face,
            ))
    return planes, cylinders


def _dot(a, b) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(a[2]) * float(b[2])


def _sub(a, b):
    return (float(a[0]) - float(b[0]), float(a[1]) - float(b[1]), float(a[2]) - float(b[2]))


def _length(a) -> float:
    return (_dot(a, a)) ** 0.5


def _planes_coplanar(left, right) -> bool:
    n1, p1 = left
    n2, p2 = right
    len1, len2 = _length(n1), _length(n2)
    if len1 < 1e-15 or len2 < 1e-15:
        return False
    if abs(_dot(n1, n2)) < len1 * len2 * (1.0 - 1e-9):
        return False
    unit = (n1[0] / len1, n1[1] / len1, n1[2] / len1)
    return abs(_dot(unit, _sub(p2, p1))) <= _BOOLEAN_CONTACT_TOL_MM


def _cylinder_plane_tangent(cyl, plane) -> bool:
    axis_dir, axis_pt, radius = cyl
    normal, origin = plane
    nlen = _length(normal)
    if nlen < 1e-15:
        return False
    if abs(_dot(axis_dir, normal)) > nlen * _length(axis_dir) * 1e-6:
        return False
    unit = (normal[0] / nlen, normal[1] / nlen, normal[2] / nlen)
    dist = abs(_dot(unit, _sub(axis_pt, origin)))
    return abs(dist - radius) <= _BOOLEAN_CONTACT_TOL_MM


def _cylinders_tangent(left, right) -> bool:
    d1, p1, r1 = left
    d2, p2, r2 = right
    len1, len2 = _length(d1), _length(d2)
    if len1 < 1e-15 or len2 < 1e-15:
        return False
    if abs(_dot(d1, d2)) < len1 * len2 * (1.0 - 1e-9):
        return False
    unit = (d1[0] / len1, d1[1] / len1, d1[2] / len1)
    offset = _sub(p2, p1)
    perp = _sub(offset, (
        unit[0] * _dot(offset, unit),
        unit[1] * _dot(offset, unit),
        unit[2] * _dot(offset, unit),
    ))
    dist = _length(perp)
    return (
        abs(dist - (r1 + r2)) <= _BOOLEAN_CONTACT_TOL_MM
        or abs(dist - abs(r1 - r2)) <= _BOOLEAN_CONTACT_TOL_MM
    )
