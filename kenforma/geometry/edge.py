"""
kenforma.geometry.edge
======================
``NamedEdge`` — a stable, identifier-anchored reference to a bounding
edge of a ``NamedFace``.

NamedEdges are derived from NamedFaces lazily: when a user accesses
``face.edges``, the registry's part back-reference is consulted to
build the OCC compound (cached), the OCC face matching that NamedFace
is found via the attribute matcher, that face's edges are enumerated
and sorted into a stable order, and each is wrapped in a NamedEdge.

The order is **lexicographic by 3D start point** (rounded to 1 µm to
absorb floating-point noise). This is stable across part edits as
long as the face's edge set doesn't change — adding a fillet to one
corner reorders one or two indices but leaves the rest alone.

The identifier convention is::

    <face_identifier>.edge_<N>

where N is the position in the sorted-by-lex-3D order. Example::

    Boss1.top.edge_0
    Boss1.top.edge_1
    Boss1.top.edge_2
    Boss1.top.edge_3

For circular edges (a hole boundary, a cylinder's start cap), N is
still well-defined: the circle's start point is whatever OCC reports
as the parameter 0 point on the gp_Circ.

Geometric properties (``start``, ``end``, ``midpoint``, ``length``)
are lazy properties — they go through ``parent_face._registry._part``
to find the OCC edge and compute the value. Each is independently
cached on first access.

This module is OCC-aware via function-local imports inside the
property bodies. The dataclass itself constructs fine without OCC,
so pure-Python tests can construct NamedEdges and check identifier
behavior, equality, hashability, sorting, etc.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional, Tuple

if TYPE_CHECKING:
    from kenforma.geometry.face import NamedFace


_PointXYZ = Tuple[float, float, float]

#: Millimetres to metres. ``NamedEdge.start`` / OCC curves speak mm;
#: ``EdgeFrame`` speaks SI, the same trap ``FaceFrame`` exists to close.
_MM_TO_M = 1e-3


@dataclass(frozen=True)
class EdgeFrame:
    """Where a named edge is, in its part's local coordinates.

    Derived from the bound OCC curve, not predicted from the feature
    tree — there is no ``expected_attrs`` for an edge, and inventing
    one would be a second answer. ``None`` from :meth:`NamedEdge.frame`
    when the curve is not a line or a circle, or when there is no
    bound edge to read.

    Attributes
    ----------
    kind
        ``'line'`` or ``'circle'``.
    point
        **SI metres.** For a line, the bounded-edge start. For a
        circle, the centre.
    direction
        Unit direction along the line. Lines only; ``None`` for a
        circle.
    axis
        Unit axis of the circle. Circles only; ``None`` for a line.
    radius
        **SI metres.** Circles only; ``None`` for a line.
    """
    kind:      str
    point:     _PointXYZ
    direction: Optional[_PointXYZ] = None
    axis:      Optional[_PointXYZ] = None
    radius:    Optional[float]     = None

    @property
    def is_line(self) -> bool:
        return self.kind == 'line'

    @property
    def is_circle(self) -> bool:
        return self.kind == 'circle'


def _to_metres(triple) -> Optional[_PointXYZ]:
    if triple is None:
        return None
    return tuple(float(v) * _MM_TO_M for v in triple)


def _unit(triple) -> Optional[_PointXYZ]:
    if triple is None:
        return None
    values = [float(v) for v in triple]
    length = sum(v * v for v in values) ** 0.5
    if length == 0.0:
        return None
    return tuple(v / length for v in values)


def edge_frame_from_occ(occ_edge) -> Optional[EdgeFrame]:
    """An :class:`EdgeFrame` from a ``TopoDS_Edge``, or ``None``.

    Lines and circles only — the two kinds a mate or a dimension can
    consume the way ``FaceFrame`` consumes a plane or a cylinder.
    Everything else (ellipse, B-spline, a curve OCC will not name)
    is ``None`` rather than a guessed kind.
    """
    try:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.GeomAbs import GeomAbs_Circle, GeomAbs_Line
    except ImportError:
        return None

    try:
        curve = BRepAdaptor_Curve(occ_edge)
        kind = curve.GetType()
    except Exception:
        return None

    if kind == GeomAbs_Line:
        try:
            start = curve.Value(curve.FirstParameter())
            direction = curve.Line().Direction()
        except Exception:
            return None
        point = _to_metres((start.X(), start.Y(), start.Z()))
        unit = _unit((direction.X(), direction.Y(), direction.Z()))
        if point is None or unit is None:
            return None
        return EdgeFrame(kind='line', point=point, direction=unit)

    if kind == GeomAbs_Circle:
        try:
            circ = curve.Circle()
            loc = circ.Location()
            axis = circ.Axis().Direction()
            radius = float(circ.Radius())
        except Exception:
            return None
        if radius <= 0.0:
            return None
        point = _to_metres((loc.X(), loc.Y(), loc.Z()))
        unit = _unit((axis.X(), axis.Y(), axis.Z()))
        if point is None or unit is None:
            return None
        return EdgeFrame(kind='circle', point=point, axis=unit,
                         radius=radius * _MM_TO_M)

    return None


@dataclass
class NamedEdge:
    """A stable identifier-anchored reference to a face-bounding edge.

    Fields
    ------
    identifier : str
        ``<face_identifier>.edge_<N>``. Stable across part edits as
        long as the face's edge set doesn't change.

    parent_face : NamedFace
        The face this edge bounds. ``parent_face._registry._part``
        is the path back to the owning Part, used by the geometric
        properties to access the OCC compound.

    index : int
        ``N`` — the edge's position in the parent face's
        lex-sorted edge list. Identifier and index agree:
        ``identifier == f'{parent_face.identifier}.edge_{index}'``.

    _occ_edge : Optional[Any]
        Cached OCC ``TopoDS_Edge`` for this edge, set by
        ``NamedFace.edges`` at construction time. May be ``None`` if
        the NamedEdge was constructed in a non-OCC context (tests
        that just want to check identifier behavior). Geometric
        properties raise a clear ``RuntimeError`` in that case.

    _cached_start, _cached_end, _cached_midpoint, _cached_length :
        Internal lazy-evaluation caches. Computed on first access of
        the corresponding property and reused thereafter. Mutating
        the underlying OCC compound after a property has been
        accessed will return stale values — but Parts are built once
        and read many times, so this is fine for normal use.

    Identity
    --------
    Two NamedEdges with the same identifier are the same edge
    semantically. Equality and hashability follow this, same pattern
    as NamedFace.
    """

    identifier:   str
    parent_face:  'NamedFace'
    index:        int
    _occ_edge:    Optional[object] = field(default=None, repr=False, compare=False)

    # Lazy caches
    _cached_start:     Optional[_PointXYZ] = field(default=None, repr=False, compare=False)
    _cached_end:       Optional[_PointXYZ] = field(default=None, repr=False, compare=False)
    _cached_midpoint:  Optional[_PointXYZ] = field(default=None, repr=False, compare=False)
    _cached_length:    Optional[float]     = field(default=None, repr=False, compare=False)

    # ── Identity (mirrors NamedFace) ─────────────────────────────────────────

    def __eq__(self, other) -> bool:
        if not isinstance(other, NamedEdge):
            return NotImplemented
        return self.identifier == other.identifier

    def __hash__(self) -> int:
        return hash(self.identifier)

    # ── Bound OCC edge + frame (the #569 face path's edge half) ───────────────

    def occ_edge(self):
        """The OCC ``TopoDS_Edge`` this NamedEdge binds to, or None.

        Public name for ``_occ_edge``. Pattern-instance callers go
        through :meth:`kenforma.geometry.pattern_ref.InstanceRef.occ_edge`
        so they never assemble the identifier; this is the same edge
        ``NamedFace.edges`` already numbered.

        Returns None rather than raising for every ordinary reason it
        can fail — constructed without a bound edge, OCC absent, the
        parent face unmatched — so callers can degrade instead of
        crashing. The geometric properties (``start`` / ``end`` /
        ``length``) still raise: those exist for a fillet that must
        not silently build empty.
        """
        if self._occ_edge is not None:
            return self._occ_edge

        parent = self.parent_face
        if parent is None:
            return None
        try:
            edges = parent.edges
        except Exception:
            return None
        if not (0 <= self.index < len(edges)):
            return None
        found = edges[self.index]._occ_edge
        self._occ_edge = found
        return found

    def frame(self) -> Optional[EdgeFrame]:
        """The :class:`EdgeFrame` of this edge, in SI metres, or None.

        Read off the bound OCC curve — a line's start and direction,
        a circle's centre / axis / radius. Not a feature-tree
        prediction: ``expected_attrs`` answers faces, and a second
        derivation here would drift from the one the binder already
        owns. ``None`` when there is no bound edge, or the curve is
        not a line or a circle.
        """
        occ = self.occ_edge()
        if occ is None:
            return None
        return edge_frame_from_occ(occ)

    # ── Lazy geometric properties ────────────────────────────────────────────

    @property
    def start(self) -> _PointXYZ:
        """3D start point of the edge in millimetres.

        For a line, this is the from-vertex. For a closed circle
        (e.g. a hole boundary), it's whatever OCC reports as the
        parameter-0 point — well-defined for ordering purposes but
        not geometrically meaningful for a closed curve.
        """
        if self._cached_start is None:
            self._cached_start = self._resolve_endpoint('start')
        return self._cached_start

    @property
    def end(self) -> _PointXYZ:
        """3D end point of the edge in millimetres.

        For a closed circle, this equals ``start`` (same point at
        both ends). Callers that want the geometric center of a
        circular edge should use a future ``at='center'`` selector
        once it exists; today, only ``start``/``end``/``midpoint``
        are supported.
        """
        if self._cached_end is None:
            self._cached_end = self._resolve_endpoint('end')
        return self._cached_end

    @property
    def midpoint(self) -> _PointXYZ:
        """3D midpoint of the edge in millimetres.

        For a line, this is the geometric midpoint. For a circle,
        this is the point halfway around the parameter range —
        diametrically opposite ``start`` for a full circle, halfway
        along an arc for a partial.
        """
        if self._cached_midpoint is None:
            self._cached_midpoint = self._resolve_endpoint('midpoint')
        return self._cached_midpoint

    @property
    def length(self) -> float:
        """Arc length of the edge in millimetres."""
        if self._cached_length is None:
            self._cached_length = self._resolve_length()
        return self._cached_length

    # ── Resolution against the OCC edge ──────────────────────────────────────

    def _resolve_endpoint(self, which: str) -> _PointXYZ:
        """Resolve start/end/midpoint to a 3D point in millimetres.

        Raises ``RuntimeError`` if the NamedEdge was constructed
        without an OCC edge (e.g. in a pure-Python test context).
        Use the OCC-aware ``NamedFace.edges`` to get fully-formed
        NamedEdges.
        """
        if self._occ_edge is None:
            raise RuntimeError(
                f"NamedEdge {self.identifier!r} has no OCC edge attached. "
                f"This NamedEdge was constructed in a non-OCC context "
                f"(e.g. directly in a test). Use NamedFace.edges to get "
                f"NamedEdges with full geometric resolution."
            )
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

        curve = BRepAdaptor_Curve(self._occ_edge)
        u0 = curve.FirstParameter()
        u1 = curve.LastParameter()
        if which == 'start':
            u = u0
        elif which == 'end':
            u = u1
        elif which == 'midpoint':
            u = 0.5 * (u0 + u1)
        else:
            raise ValueError(
                f"Unknown endpoint selector {which!r}. "
                f"Expected one of: 'start', 'end', 'midpoint'."
            )
        p = curve.Value(u)
        return (p.X(), p.Y(), p.Z())

    def _resolve_length(self) -> float:
        """Compute the arc length via OCC."""
        if self._occ_edge is None:
            raise RuntimeError(
                f"NamedEdge {self.identifier!r} has no OCC edge attached. "
                f"Use NamedFace.edges to get NamedEdges with full "
                f"geometric resolution."
            )
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.GCPnts import GCPnts_AbscissaPoint

        curve = BRepAdaptor_Curve(self._occ_edge)
        return GCPnts_AbscissaPoint.Length(curve)
