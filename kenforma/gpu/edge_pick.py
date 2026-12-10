"""
kenforma.gpu.edge_pick
======================
Turning a hit point into a named edge, from the **OCC solid**.

Face picking (``FaceResolver``) matches a reconstructed hit against
``expected_attrs`` — an unbounded surface the feature tree can predict.
Edges are the opposite fact. A plate welded to another plate keeps the
same plane; only its *boundary* moves. Route 2 of #397, a CPU-only
``expected_edges`` predictor mirroring ``expected_attrs``, was measured
against the shipped solids (PR #433,
``docs/gpu-edge-pick-route2-2026-09-09.md``) and got 26 of 214
extrude-side faces right; the other 188 named an edge the solid does
not have. The 404 circular-seam misses were all on revolved surfaces.

Decision 2026-09-13: on the OCC-having tier, pick from the solid. The
identifiers are the ones ``NamedFace.edges`` already numbers
(``<face>.edge_<N>``), so a later UI can store what a fillet or a
context menu would store. No-OCC behaviour is not decided — this
module returns "no edge" there and does not call Route 2.

Units
-----
Callers pass a point in **local metres**, same as ``FaceResolver``.
OCC edges speak millimetres; the conversion is at the one boundary.
The 0.1 mm window is ``DEFAULT_TOLERANCE_M`` from the face pick, taken
rather than re-derived: a click on a face interior must not name an
edge, and a click on a vertex shared by three edges is a refusal, not
a coin toss.

Occlusion at a pixel
--------------------
:func:`pick_edge_at_pixel` is the click that has a camera. It returns
an edge only when that edge is visible in the pixel. For each
candidate the ray goes through that edge's own closest projected
point, and the edge is kept when its depth along that ray is not
farther than the front surface by more than the depth window
(one-sided). The pixel radius is ``EDGE_PICK_PIXEL_RADIUS`` (1 — the
3×3 neighbourhood; pixel ``i`` spans ``[i, i+1)``). The depth
tolerance is ``EDGE_PICK_DEPTH_TOLERANCE_M`` (0.1 mm), widened to two
pixel footprints, each ``2 * t * tan(fov/2) / height`` metres. A back
edge seen through the front face is farther than that window and is
not returned. Faces must be convex or triangles. ``include_hidden=True``
keeps the old answer for X-ray and transparency. The arithmetic lives
in :mod:`kenforma.gpu.edge_occlusion`; it does not read a framebuffer
and it does not call OpenCASCADE.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from kenforma.gpu.edge_occlusion import (
    EDGE_PICK_DEPTH_TOLERANCE_M,
    EDGE_PICK_PIXEL_RADIUS,
    pick_edge_at_pixel,
)
from kenforma.gpu.face_pick import DEFAULT_TOLERANCE_M, MM_PER_M

__all__ = [
    'DEFAULT_TOLERANCE_M',
    'EDGE_PICK_DEPTH_TOLERANCE_M',
    'EDGE_PICK_PIXEL_RADIUS',
    'EdgePick',
    'EdgeResolver',
    'OCC_UNAVAILABLE',
    'pick_edge_at',
    'pick_edge_at_pixel',
]


#: Why a pick names no edge on a tier that has no OpenCASCADE.
#:
#: Loud on purpose: ``NamedFace.edges`` returns ``[]`` here, and the
#: wrong reading of that is "this face has no edges". Same sentence
#: ``edges_unavailable_reason`` uses, so the two cannot drift.
OCC_UNAVAILABLE = (
    'OpenCASCADE is not available in this environment, so '
    'edges cannot be picked from the solid — the same part will '
    'name edges on a tier that has it'
)

#: Two distances this close, in millimetres, are the same hit. A
#: vertex is within the 0.1 mm window of every edge that meets there;
#: this is what tells "the same curve twice" (a seam, kept
#: deliberately) from "three different edges at a corner".
_DISTANCE_TIE_MM = 1.0e-6


@dataclass(frozen=True)
class EdgePick:
    """A click the solid could name.

    ``identifier`` is ``<face>.edge_<N>`` — the string
    ``Part.named_edge`` accepts and a later UI can store. Face and
    index are the same fact split, so a caller that already has the
    face from ``FaceResolver`` does not have to parse.
    """

    identifier:      str
    face_identifier: str
    index:           int


def _occ_available() -> bool:
    try:
        from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape  # noqa: F401
    except ImportError:
        return False
    return True


def _distance_to_occ_edge_mm(occ_edge, p_mm) -> Optional[float]:
    """Minimum distance from a point to a bounded OCC edge, in mm.

    ``BRepExtrema_DistShapeShape`` is the solid's own answer — the
    same call the clash probe and the SDF-vs-B-rep tests already
    trust — so a line, a circle and a trimmed weld remnant are one
    code path. ``None`` when OCC will not score the pair, never a
    guessed length.
    """
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
    from OCC.Core.gp import gp_Pnt

    try:
        vertex = BRepBuilderAPI_MakeVertex(
            gp_Pnt(float(p_mm[0]), float(p_mm[1]), float(p_mm[2]))
        ).Vertex()
        extrema = BRepExtrema_DistShapeShape(occ_edge, vertex)
        extrema.Perform()
    except Exception:
        return None
    if not extrema.IsDone() or extrema.NbSolution() == 0:
        return None
    return max(0.0, float(extrema.Value()))


class EdgeResolver:
    """Matches local points to a part's named edges on the built solid.

    ``NamedFace.edges`` is cached per face; this caches the walk across
    ACTIVE faces so a click does not re-enumerate 4 000 edges. Empty
    on a tier without OCC — and the reason says so, rather than
    "no edges".
    """

    def __init__(self, part, tolerance_m: float = DEFAULT_TOLERANCE_M):
        self._part = part
        self._tolerance_mm = float(tolerance_m) * MM_PER_M
        self._edges = None          # list of (ident, face_id, index, occ, key)
        self._unavailable = None    # str reason, or None once edges exist

    def _ensure(self):
        if self._edges is not None:
            return
        if not _occ_available():
            self._edges = []
            self._unavailable = OCC_UNAVAILABLE
            return

        from kenforma.geometry.face import edge_geom_key

        built = []
        for face in self._part.named_faces():
            try:
                edges = face.edges
            except Exception:
                continue
            for edge in edges:
                occ = getattr(edge, '_occ_edge', None)
                if occ is None:
                    continue
                try:
                    key = edge_geom_key(occ)
                except Exception:
                    key = None
                built.append(
                    (edge.identifier, face.identifier, edge.index, occ, key)
                )
        self._edges = built
        self._unavailable = None if built else (
            'part has no named edges on the built solid'
        )

    @property
    def solid_edge_count(self) -> int:
        self._ensure()
        return len(self._edges)

    def resolve(self, local_point_m, face: Optional[str] = None) -> tuple:
        """``(identifier, reason)`` for a point in local metres.

        ``face``, when given, restricts the search to that face's
        edges — the viewport already has a ``FaceResolver`` answer
        for the same click, and a weld shared with a host should
        keep the face the user clicked. Without it, every ACTIVE
        named edge is a candidate.

        Returns the nearest edge within tolerance. Two *different*
        curves inside the window is a refusal; two names for the
        same curve (a seam walked twice, or one edge seen from two
        faces) take the lexicographically first identifier, which
        is stable and not a guess at the geometry.
        """
        self._ensure()
        if self._unavailable:
            return None, self._unavailable

        candidates = self._edges
        if face is not None:
            candidates = [row for row in candidates if row[1] == face]
            if not candidates:
                return None, (
                    f'no named edges on {face!r} could be read from the solid'
                )

        scored = []
        for ident, _face_id, _index, occ, key in candidates:
            distance = _distance_to_occ_edge_mm(occ, _as_mm(local_point_m))
            if distance is not None:
                scored.append((distance, ident, key))
        if not scored:
            return None, 'no named edge could be placed'

        scored.sort()
        best_d, best, best_key = scored[0]
        if best_d > self._tolerance_mm:
            return None, (
                f'nearest named edge {best!r} is {best_d:.3f} mm '
                f'away, over the {self._tolerance_mm:.3f} mm '
                f'tolerance'
            )

        close = [
            (distance, ident, key)
            for distance, ident, key in scored
            if distance <= self._tolerance_mm
            and abs(distance - best_d) <= _DISTANCE_TIE_MM
        ]
        keys = {key for _d, _ident, key in close if key is not None}
        if len(keys) > 1 or (not keys and len({i for _d, i, _k in close}) > 1):
            names = ', '.join(sorted(ident for _d, ident, _k in close))
            return None, (
                'ambiguous: ' + names +
                ' are indistinguishable from the solid at this point'
            )
        same = [
            ident for _d, ident, key in close
            if best_key is None or key == best_key
        ]
        return (min(same) if same else best), None

    def resolve_pick(self, local_point_m,
                     face: Optional[str] = None) -> Optional[EdgePick]:
        """:class:`EdgePick` for a point, or ``None``.

        The identifier half of :meth:`resolve`, packed so a later UI
        does not have to split ``.edge_<N>`` itself.
        """
        ident, _reason = self.resolve(local_point_m, face=face)
        if ident is None:
            return None
        for cached_ident, face_id, index, _occ, _key in self._edges:
            if cached_ident == ident:
                return EdgePick(identifier=ident,
                                face_identifier=face_id,
                                index=index)
        face_id, sep, tail = ident.rpartition('.edge_')
        if not sep:
            return EdgePick(identifier=ident, face_identifier='', index=-1)
        try:
            index = int(tail)
        except ValueError:
            index = -1
        return EdgePick(identifier=ident, face_identifier=face_id, index=index)


def pick_edge_at(part, local_point_m, *,
                 face: Optional[str] = None,
                 tolerance_m: float = DEFAULT_TOLERANCE_M) -> tuple:
    """``(identifier, reason)`` — :class:`EdgeResolver` for one call.

    Public name for the one-shot the UI will want before it keeps a
    resolver of its own. Same contract as ``EdgeResolver.resolve``.
    """
    return EdgeResolver(part, tolerance_m=tolerance_m).resolve(
        local_point_m, face=face)


def _as_mm(local_point_m):
    return (
        float(local_point_m[0]) * MM_PER_M,
        float(local_point_m[1]) * MM_PER_M,
        float(local_point_m[2]) * MM_PER_M,
    )
