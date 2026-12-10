"""Two-layer ``BRepTools_History`` topological naming (RFC-2).

Tracks exact OpenCASCADE face provenance during :class:`FeatureEvaluator`
execution so native features bind in O(1) without geometric guessing:

- :class:`FaceLineageTracker` records seed faces from feature makers
  (e.g. ``BRepPrimAPI_MakePrism``) and advances face identities across
  booleans (``BRepAlgoAPI_Fuse`` / ``Cut`` / ``Common`` via
  ``BRepTools_History``) and rounding (``BRepFilletAPI_MakeFillet`` /
  ``MakeChamfer`` via ``Modified`` / ``Generated`` / ``IsDeleted``).
- :class:`FaceLineageMap` is the read-only snapshot consumed by Layer 1
  of :func:`kenforma.drawing.binding.match.assign_matches_multi`.

All ``OCC.Core`` imports are deferred so plain-tier imports never fail
when ``pythonocc-core`` is absent.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from kenforma.geometry.face import FaceStatus

#: Feature kinds whose removed/welded faces become ``INTERIOR`` rather
#: than ``REMOVED`` (material was added around them, not cut away).
_ADDITIVE_RETIRE_KINDS = frozenset({'extrude', 'union', 'revolve', 'rib'})


def _occ_indexed_map() -> Any:
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape
    return TopTools_IndexedMapOfShape()


def _iter_occ_faces(shape: Any) -> list[Any]:
    """Return unique ``TopAbs_FACE`` sub-shapes of ``shape``."""
    if shape is None:
        return []
    if hasattr(shape, 'IsNull') and shape.IsNull():
        return []
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    seen = _occ_indexed_map()
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return [seen.FindKey(i) for i in range(1, seen.Size() + 1)]


def _face_index_map(shape: Any) -> Any:
    """Build a ``TopTools_IndexedMapOfShape`` over all faces of ``shape``."""
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    fmap = _occ_indexed_map()
    if shape is None or (hasattr(shape, 'IsNull') and shape.IsNull()):
        return fmap
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        fmap.Add(walk.Current())
        walk.Next()
    return fmap


def _iter_shape_list(shape_list: Any) -> list[Any]:
    """Extract shapes from an OCC ``TopTools_ListOfShape`` or Python iterable."""
    if shape_list is None:
        return []
    try:
        return list(shape_list)
    except TypeError:
        return []


def _extract_faces_from_shapes(shapes: Iterable[Any]) -> list[Any]:
    """Filter or expand ``shapes`` into ``TopAbs_FACE`` objects."""
    from OCC.Core.TopAbs import TopAbs_FACE

    out: list[Any] = []
    for shp in shapes:
        if shp is None or (hasattr(shp, 'IsNull') and shp.IsNull()):
            continue
        if shp.ShapeType() == TopAbs_FACE:
            out.append(shp)
        else:
            out.extend(_iter_occ_faces(shp))
    return out


class _FaceKeyTable:
    """Map OCC faces (by ``IsSame``) to sets of ``NamedFace`` identifiers.

    Uses ``TopTools_IndexedMapOfShape`` when OCC shapes are stored so
    lookup is O(1) by C++ ``IsSame`` identity rather than Python object
    ``id()``. Falls back to Python identity for non-OCC stub objects in
    plain-tier unit tests.
    """

    def __init__(self, *, use_occ: bool = True) -> None:
        self._use_occ = use_occ
        self._occ_map = _occ_indexed_map() if use_occ else None
        self._occ_ids: dict[int, set[str]] = {}
        self._py_faces: list[tuple[Any, set[str]]] = []

    def add(self, face: Any, face_ids: Iterable[str]) -> None:
        ids = {fid for fid in face_ids if fid}
        if not ids or face is None:
            return
        if self._occ_map is not None:
            try:
                idx = int(self._occ_map.Add(face))
                self._occ_ids.setdefault(idx, set()).update(ids)
                return
            except TypeError:
                pass
        for existing, existing_ids in self._py_faces:
            if existing is face or existing == face:
                existing_ids.update(ids)
                return
        self._py_faces.append((face, set(ids)))

    def get(self, face: Any) -> frozenset[str]:
        if face is None:
            return frozenset()
        if self._occ_map is not None:
            try:
                idx = int(self._occ_map.FindIndex(face))
                if idx > 0:
                    return frozenset(self._occ_ids.get(idx, ()))
                return frozenset()
            except TypeError:
                pass
        for existing, existing_ids in self._py_faces:
            if existing is face or existing == face:
                return frozenset(existing_ids)
        return frozenset()

    def items(self) -> list[tuple[Any, frozenset[str]]]:
        out: list[tuple[Any, frozenset[str]]] = []
        if self._occ_map is not None:
            for idx in range(1, int(self._occ_map.Size()) + 1):
                ids = self._occ_ids.get(idx)
                if ids:
                    out.append((self._occ_map.FindKey(idx), frozenset(ids)))
        for face, ids in self._py_faces:
            if ids:
                out.append((face, frozenset(ids)))
        return out

    def copy(self) -> _FaceKeyTable:
        clone = _FaceKeyTable(use_occ=self._use_occ)
        for face, ids in self.items():
            clone.add(face, ids)
        return clone


class FaceLineageMap:
    """Read-only snapshot of exact ``NamedFace`` <-> OCC face lineage.

    Consumed by Layer 1 of :func:`kenforma.drawing.binding.match.assign_matches_multi`.
    """

    def __init__(
        self,
        face_table: _FaceKeyTable,
        retired: dict[str, tuple[FaceStatus, str]],
    ) -> None:
        self._face_table = face_table
        self._retired: dict[str, tuple[FaceStatus, str]] = dict(retired)
        self._id_to_faces: dict[str, list[Any]] = {}
        for face, ids in face_table.items():
            for fid in ids:
                self._id_to_faces.setdefault(fid, []).append(face)

    @classmethod
    def from_mapping(
        cls,
        id_to_faces: dict[str, Sequence[Any]],
        retired: dict[str, tuple[FaceStatus, str]] | None = None,
        *,
        use_occ: bool = False,
    ) -> FaceLineageMap:
        """Build a ``FaceLineageMap`` directly from a Python mapping (for tests)."""
        table = _FaceKeyTable(use_occ=use_occ)
        for fid, faces in id_to_faces.items():
            for face in faces:
                table.add(face, (fid,))
        return cls(table, retired or {})

    def faces_for_id(self, face_id: str) -> tuple[Any, ...]:
        """Surviving OCC face(s) bound to ``face_id``."""
        return tuple(self._id_to_faces.get(face_id, ()))

    def ids_for_face(self, occ_face: Any) -> frozenset[str]:
        """All ``NamedFace`` identifiers bound to ``occ_face``."""
        return self._face_table.get(occ_face)

    def is_retired(self, face_id: str) -> bool:
        return face_id in self._retired

    def retirement(self, face_id: str) -> tuple[FaceStatus, str] | None:
        return self._retired.get(face_id)

    def has_id(self, face_id: str) -> bool:
        return face_id in self._id_to_faces or face_id in self._retired

    def active_ids(self) -> frozenset[str]:
        return frozenset(self._id_to_faces.keys())

    def retired_ids(self) -> dict[str, tuple[FaceStatus, str]]:
        return dict(self._retired)

    def resolve_in_candidates(
        self,
        face_id: str,
        occ_faces: Sequence[Any],
        *,
        candidate_index: Any = None,
    ) -> tuple[Any, ...]:
        """Resolve ``face_id`` to the exact object(s) in ``occ_faces``.

        Matches by OCC ``IsSame`` via ``TopTools_IndexedMapOfShape`` when
        available, falling back to Python identity / equality for stub
        objects in plain-tier tests.
        """
        tracked = self._id_to_faces.get(face_id)
        if not tracked:
            return ()

        matched: list[Any] = []
        seen_py_ids: set[int] = set()

        if candidate_index is not None:
            occ_map, idx_to_cand = candidate_index
            for face in tracked:
                try:
                    idx = int(occ_map.FindIndex(face))
                except TypeError:
                    idx = 0
                if idx > 0:
                    cand = idx_to_cand[idx]
                    if id(cand) not in seen_py_ids:
                        seen_py_ids.add(id(cand))
                        matched.append(cand)
            if matched:
                return tuple(matched)

        for face in tracked:
            is_same = getattr(face, 'IsSame', None)
            for cand in occ_faces:
                if id(cand) in seen_py_ids:
                    continue
                same = False
                if callable(is_same):
                    try:
                        same = bool(is_same(cand))
                    except TypeError:
                        same = False
                elif cand is face or cand == face:
                    same = True
                if same:
                    seen_py_ids.add(id(cand))
                    matched.append(cand)
        return tuple(matched)


def build_candidate_index(occ_faces: Sequence[Any]) -> Any:
    """Pre-index ``occ_faces`` into a ``TopTools_IndexedMapOfShape`` for O(1) lookup."""
    try:
        occ_map = _occ_indexed_map()
    except ImportError:
        return None
    idx_to_cand: dict[int, Any] = {}
    for cand in occ_faces:
        try:
            idx = int(occ_map.Add(cand))
        except TypeError:
            return None
        idx_to_cand[idx] = cand
    return occ_map, idx_to_cand


def _history_adapter(op_or_history: Any) -> Any:
    """Return an object supporting ``Modified``, ``Generated``, and removal checks."""
    if op_or_history is None:
        return None
    hist_fn = getattr(op_or_history, 'History', None)
    if callable(hist_fn):
        hist = hist_fn()
        if hist is not None:
            return hist
    return op_or_history


def _is_removed(hist: Any, shape: Any) -> bool:
    for method in ('IsRemoved', 'IsDeleted'):
        fn = getattr(hist, method, None)
        if callable(fn):
            try:
                return bool(fn(shape))
            except Exception:
                return False
    return False


def _modified_faces(hist: Any, face: Any) -> list[Any]:
    fn = getattr(hist, 'Modified', None)
    if not callable(fn):
        return []
    try:
        return _extract_faces_from_shapes(_iter_shape_list(fn(face)))
    except Exception:
        return []


def _generated_faces(hist: Any, entity: Any) -> list[Any]:
    fn = getattr(hist, 'Generated', None)
    if not callable(fn):
        return []
    try:
        return _extract_faces_from_shapes(_iter_shape_list(fn(entity)))
    except Exception:
        return []


class FaceLineageTracker:
    """Mutable tracker maintained by :class:`FeatureEvaluator` when ``track_history=True``."""

    def __init__(self) -> None:
        self._live = _FaceKeyTable(use_occ=True)
        self._seeds = _FaceKeyTable(use_occ=True)
        self._retired: dict[str, tuple[FaceStatus, str]] = {}

    def snapshot(self) -> FaceLineageMap:
        """Return an immutable :class:`FaceLineageMap` of the current state."""
        return FaceLineageMap(self._live.copy(), self._retired)

    def _register_face(
        self, face: Any, face_id: str, *, also_live: bool = True
    ) -> None:
        if face is None or (hasattr(face, 'IsNull') and face.IsNull()):
            return
        self._seeds.add(face, (face_id,))
        if also_live:
            self._live.add(face, (face_id,))

    def register_prism_seed(
        self,
        node: Any,
        maker: Any,
        profile_face: Any,
        solid: Any,
        *,
        is_cut: bool = False,
    ) -> None:
        """Tag ``BRepPrimAPI_MakePrism`` faces on ``solid`` using ``maker``."""
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer
        from kenforma.part.feature_names import face_stem

        stem = face_stem(node)
        first_fn = getattr(maker, 'FirstShape', None)
        last_fn = getattr(maker, 'LastShape', None)

        if not is_cut:
            if callable(first_fn):
                for face in _extract_faces_from_shapes((first_fn(),)):
                    self._register_face(face, f'{stem}.bottom')
            if callable(last_fn):
                for face in _extract_faces_from_shapes((last_fn(),)):
                    self._register_face(face, f'{stem}.top')
        else:
            # For a cut_extrude, LastShape is the inner floor (.bottom).
            if callable(last_fn):
                for face in _extract_faces_from_shapes((last_fn(),)):
                    self._register_face(face, f'{stem}.bottom', also_live=False)

        # Collect profile wire edges in order to tag Generated() lateral faces.
        edges: list[Any] = []
        edge_map = _occ_indexed_map()
        walk = TopExp_Explorer(profile_face, TopAbs_EDGE)
        while walk.More():
            e = walk.Current()
            if edge_map.FindIndex(e) == 0:
                edge_map.Add(e)
                edges.append(e)
            walk.Next()

        gen_fn = getattr(maker, 'Generated', None)
        if not callable(gen_fn):
            return

        if len(edges) == 1:
            suffix = 'wall' if is_cut else 'lateral'
            for face in _extract_faces_from_shapes(_iter_shape_list(gen_fn(edges[0]))):
                self._register_face(face, f'{stem}.{suffix}', also_live=not is_cut)
        else:
            prefix = 'wall' if is_cut else 'side'
            for idx, edge in enumerate(edges):
                for face in _extract_faces_from_shapes(_iter_shape_list(gen_fn(edge))):
                    self._register_face(
                        face, f'{stem}.{prefix}_{idx}', also_live=not is_cut
                    )

    def propagate_transform(self, transform_op: Any, source_shape: Any) -> None:
        """Carry seed/live face lineage across ``BRepBuilderAPI_Transform``."""
        mod_shape_fn = getattr(transform_op, 'ModifiedShape', None)
        if not callable(mod_shape_fn):
            return
        for face in _iter_occ_faces(source_shape):
            ids = self._live.get(face) or self._seeds.get(face)
            if not ids:
                continue
            try:
                copied = mod_shape_fn(face)
            except Exception:
                continue
            for new_face in _extract_faces_from_shapes((copied,)):
                self._seeds.add(new_face, ids)

    def _lookup_operand_faces(
        self, operand_shapes: Sequence[Any]
    ) -> list[tuple[Any, frozenset[str]]]:
        """Collect ``(face, ids)`` for every tracked face in ``operand_shapes``."""
        seen = _occ_indexed_map()
        tracked: list[tuple[Any, frozenset[str]]] = []
        for shape in operand_shapes:
            for face in _iter_occ_faces(shape):
                if seen.FindIndex(face) > 0:
                    continue
                seen.Add(face)
                ids = self._live.get(face) or self._seeds.get(face)
                if ids:
                    tracked.append((face, ids))
        return tracked

    def advance(
        self,
        op_or_history: Any,
        node: Any,
        result_solid: Any,
        *,
        operand_shapes: Sequence[Any] | None = None,
    ) -> None:
        """Advance lineage through a boolean or shape-modifying operation."""
        hist = _history_adapter(op_or_history)
        if hist is None or result_solid is None:
            return

        result_faces = _face_index_map(result_solid)
        source_entries = (
            self._lookup_operand_faces(operand_shapes)
            if operand_shapes is not None
            else self._live.items()
        )

        next_live = _FaceKeyTable(use_occ=True)
        surviving_ids: set[str] = set()
        candidate_retire: set[str] = set()

        for face, ids in source_entries:
            mod_faces = [
                mf for mf in _modified_faces(hist, face)
                if result_faces.FindIndex(mf) > 0
            ]
            if mod_faces:
                for mf in mod_faces:
                    next_live.add(mf, ids)
                surviving_ids.update(ids)
                continue

            if _is_removed(hist, face):
                candidate_retire.update(ids)
                continue

            if result_faces.FindIndex(face) > 0:
                next_live.add(face, ids)
                surviving_ids.update(ids)
            else:
                candidate_retire.update(ids)

        retire_status = (
            FaceStatus.INTERIOR
            if getattr(node, 'kind', None) in _ADDITIVE_RETIRE_KINDS
            else FaceStatus.REMOVED
        )
        by_feature = str(getattr(node, 'name', '') or '')
        for fid in surviving_ids:
            self._retired.pop(fid, None)
        for fid in candidate_retire - surviving_ids:
            self._retired[fid] = (retire_status, by_feature)

        self._live = next_live
        for face, ids in next_live.items():
            self._seeds.add(face, ids)

    def advance_rounding(
        self,
        builder: Any,
        node: Any,
        source_solid: Any,
        edges: Sequence[Any],
        result_solid: Any,
        *,
        selector: str = '',
    ) -> None:
        """Advance existing faces and tag newly generated fillet/chamfer faces."""
        from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

        pre_live = self._live.copy()
        self.advance(builder, node, result_solid, operand_shapes=(source_solid,))

        result_faces = _face_index_map(result_solid)
        e2f = TopTools_IndexedDataMapOfShapeListOfShape()
        topexp.MapShapesAndAncestors(source_solid, TopAbs_EDGE, TopAbs_FACE, e2f)

        kind = str(getattr(node, 'kind', 'fillet') or 'fillet')
        suffix = 'chamfer' if 'chamfer' in kind else 'fillet'
        base_tag = f'{selector}.{suffix}' if selector else f'{node.name}.{suffix}'

        for edge in edges:
            gen_faces = [
                gf for gf in _generated_faces(builder, edge)
                if result_faces.FindIndex(gf) > 0
            ]
            if not gen_faces:
                continue

            tags: set[str] = {base_tag}
            idx = int(e2f.FindIndex(edge))
            if idx > 0 and selector:
                for adj_face in _iter_shape_list(e2f.FindFromIndex(idx)):
                    for fid in pre_live.get(adj_face):
                        if fid == selector:
                            continue
                        parts = fid.rsplit('.', 1)
                        if len(parts) == 2 and parts[1].startswith('side_'):
                            tags.add(f'{selector}.{parts[1]}.{suffix}')

            for gf in gen_faces:
                self._live.add(gf, tags)
                self._seeds.add(gf, tags)
                for tag in tags:
                    self._retired.pop(tag, None)
