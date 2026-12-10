"""
kenforma.sketch.convert_and_nested_blocks
=========================================
Live-linked Convert Entities and Nested/Editable Sketch Blocks.
Pure Python + NumPy — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np
import pint

from kenforma.units import meter, mm


def _require_length_m(value, context: str) -> float:
    """Strictly require a finite Pint length Quantity and return SI metres."""
    if not isinstance(value, pint.Quantity):
        raise TypeError(
            f'{context} requires a Pint length Quantity (e.g. 10.0 * mm), '
            f'got {type(value).__name__}.'
        )
    try:
        mag = float(value.to(meter).magnitude)
    except pint.DimensionalityError as exc:
        raise TypeError(f'{context} requires a length Quantity, got {value.dimensionality}.') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{context} must be finite, got {value!r}.')
    return mag


def _point3_to_m(pt, context: str) -> np.ndarray:
    if isinstance(pt, (str, bytes)) or not hasattr(pt, '__iter__'):
        raise TypeError(f'{context} must be a 3-tuple of Pint length Quantities.')
    coords = list(pt)
    if len(coords) != 3:
        raise ValueError(f'{context} must have 3 coordinates, got {len(coords)}.')
    return np.array([_require_length_m(coords[i], f'{context}[{i}]') for i in range(3)], dtype=float)


def _point2_to_m(pt, context: str) -> tuple[float, float]:
    if isinstance(pt, (str, bytes)) or not hasattr(pt, '__iter__'):
        raise TypeError(f'{context} must be a 2-tuple of Pint length Quantities.')
    coords = list(pt)
    if len(coords) != 2:
        raise ValueError(f'{context} must have 2 coordinates, got {len(coords)}.')
    return (_require_length_m(coords[0], f'{context}[0]'), _require_length_m(coords[1], f'{context}[1]'))


@dataclass(frozen=True)
class PlaneFrame:
    """Orthonormal 3D frame of a target sketch plane in SI metres."""

    origin_m: tuple[float, float, float]
    u_axis: tuple[float, float, float]
    v_axis: tuple[float, float, float]
    normal: tuple[float, float, float]


def plane_frame_from_ref(plane) -> PlaneFrame:
    """Build a ``PlaneFrame`` from a ``ReferencePlane`` or ``PlaneFrame``."""
    if isinstance(plane, PlaneFrame):
        return plane
    plane_enum = getattr(plane, 'plane', None)
    if plane_enum is not None:
        pname = getattr(plane_enum, 'name', str(plane_enum)).upper()
        offset_m = float(getattr(plane, 'offset', 0.0) or 0.0)
        sign = -1.0 if getattr(plane, 'flipped', False) else 1.0
        if pname == 'XZ':
            return PlaneFrame((0.0, sign * offset_m, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, sign, 0.0))
        if pname == 'YZ':
            return PlaneFrame((sign * offset_m, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (sign, 0.0, 0.0))
        return PlaneFrame((0.0, 0.0, sign * offset_m), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, sign))
    raise TypeError(f'Expected PlaneFrame or ReferencePlane, got {type(plane).__name__}.')


def project_point_to_plane(point_3d, plane, *, unit=None) -> tuple[pint.Quantity, pint.Quantity]:
    """Orthogonally project a 3D Pint point onto ``plane`` in local ``(u, v)``."""
    frame = plane_frame_from_ref(plane)
    rel = _point3_to_m(point_3d, 'project_point_to_plane.point_3d') - np.asarray(frame.origin_m, dtype=float)
    u_m = float(np.dot(rel, np.asarray(frame.u_axis, dtype=float)))
    v_m = float(np.dot(rel, np.asarray(frame.v_axis, dtype=float)))
    out_unit = mm if unit is None else unit
    return ((u_m * meter).to(out_unit), (v_m * meter).to(out_unit))


def project_segment_to_plane(
    start_3d,
    end_3d,
    plane,
    *,
    unit=None,
) -> tuple[tuple[pint.Quantity, pint.Quantity], tuple[pint.Quantity, pint.Quantity]]:
    """Orthogonally project a 3D Pint segment onto ``plane``."""
    p0 = project_point_to_plane(start_3d, plane, unit=unit)
    p1 = project_point_to_plane(end_3d, plane, unit=unit)
    du = float(p1[0].to(meter).magnitude) - float(p0[0].to(meter).magnitude)
    dv = float(p1[1].to(meter).magnitude) - float(p0[1].to(meter).magnitude)
    if math.hypot(du, dv) <= 1e-12:
        raise ValueError('project_segment_to_plane: projected segment is degenerate (zero length).')
    return p0, p1


@dataclass
class ConvertedEntityRef:
    """Associative live-linked reference to a converted upstream entity."""

    ref_id: str
    source_kind: str
    source_id: str
    target_plane: PlaneFrame
    projected_start: tuple[pint.Quantity, pint.Quantity]
    projected_end: tuple[pint.Quantity, pint.Quantity]
    version: int = 1
    sketch_points: Optional[tuple] = None


class ConvertEntitiesManager:
    """Manages live-linked Convert Entities projections onto a target plane."""

    def __init__(self, target_plane, *, unit=None) -> None:
        self.target_plane: PlaneFrame = plane_frame_from_ref(target_plane)
        self.unit = mm if unit is None else unit
        self._refs: dict[str, ConvertedEntityRef] = {}
        self._providers: dict[str, Callable[[], tuple]] = {}
        self._counter: int = 0

    @property
    def refs(self) -> dict[str, ConvertedEntityRef]:
        return dict(self._refs)

    def convert_segment(
        self, source_id: str, start_3d=None, end_3d=None, *,
        source_kind: str = 'sketch_segment', source_provider: Optional[Callable[[], tuple]] = None,
        target_sketch=None, ref_id: Optional[str] = None,
    ) -> ConvertedEntityRef:
        """Project a 3D segment or live provider onto ``self.target_plane``."""
        if not isinstance(source_id, str) or not source_id.strip():
            raise ValueError('convert_segment: source_id must be a non-empty string.')
        if source_provider is not None:
            s3, e3 = source_provider()
        elif start_3d is not None and end_3d is not None:
            s3, e3 = start_3d, end_3d
        else:
            raise ValueError('convert_segment: provide (start_3d, end_3d) or source_provider.')
        p0, p1 = project_segment_to_plane(s3, e3, self.target_plane, unit=self.unit)
        self._counter += 1
        rid = ref_id or f'conv_{self._counter}'
        if rid in self._refs:
            raise ValueError(f'convert_segment: duplicate ref_id {rid!r}.')
        sk_pts = None
        if target_sketch is not None:
            sp0, sp1 = target_sketch.point(p0[0], p0[1]), target_sketch.point(p1[0], p1[1])
            target_sketch.line(sp0, sp1)
            sk_pts = (sp0, sp1)
        ref = ConvertedEntityRef(rid, source_kind, source_id.strip(), self.target_plane, p0, p1, 1, sk_pts)
        self._refs[rid] = ref
        if source_provider is not None:
            self._providers[rid] = source_provider
        return ref

    def convert_face_edge(
        self, face_edge_id: str, edge_provider: Callable[[], tuple], *,
        target_sketch=None, ref_id: Optional[str] = None,
    ) -> ConvertedEntityRef:
        """Convert a named-face boundary edge via a live ``edge_provider``."""
        return self.convert_segment(
            face_edge_id, source_kind='face_edge', source_provider=edge_provider,
            target_sketch=target_sketch, ref_id=ref_id,
        )

    def refresh(self, ref_id: Optional[str] = None) -> list[ConvertedEntityRef]:
        """Re-project linked entities from their upstream providers."""
        targets = [ref_id] if ref_id is not None else list(self._refs.keys())
        updated: list[ConvertedEntityRef] = []
        for rid in targets:
            if rid not in self._refs:
                raise KeyError(f'ConvertEntitiesManager.refresh: unknown ref_id {rid!r}.')
            provider = self._providers.get(rid)
            if provider is None:
                continue
            ref = self._refs[rid]
            s3, e3 = provider()
            p0, p1 = project_segment_to_plane(s3, e3, ref.target_plane, unit=self.unit)
            ref.projected_start, ref.projected_end = p0, p1
            ref.version += 1
            if ref.sketch_points is not None:
                sp0, sp1 = ref.sketch_points
                sp0._x_si, sp0._y_si = float(p0[0].to(meter).magnitude), float(p0[1].to(meter).magnitude)
                sp1._x_si, sp1._y_si = float(p1[0].to(meter).magnitude), float(p1[1].to(meter).magnitude)
            updated.append(ref)
        return updated


@dataclass(frozen=True)
class BlockSegment2D:
    """2D line segment inside a sketch block definition (Pint length coords)."""

    start: tuple[pint.Quantity, pint.Quantity]
    end: tuple[pint.Quantity, pint.Quantity]
    construction: bool = False

    def __post_init__(self) -> None:
        _point2_to_m(self.start, 'BlockSegment2D.start')
        _point2_to_m(self.end, 'BlockSegment2D.end')


@dataclass(frozen=True)
class BlockCircle2D:
    """2D circle inside a sketch block definition (Pint length coords)."""

    center: tuple[pint.Quantity, pint.Quantity]
    radius: pint.Quantity
    construction: bool = False

    def __post_init__(self) -> None:
        _point2_to_m(self.center, 'BlockCircle2D.center')
        if _require_length_m(self.radius, 'BlockCircle2D.radius') <= 0.0:
            raise ValueError(f'BlockCircle2D.radius must be > 0, got {self.radius!r}.')


@dataclass(frozen=True)
class ChildBlockPlacement:
    """Rigid + uniform-scale placement of a nested child block definition."""

    child_name: str
    tx: pint.Quantity
    ty: pint.Quantity
    rotation_deg: float = 0.0
    scale: float = 1.0

    def __post_init__(self) -> None:
        if not isinstance(self.child_name, str) or not self.child_name.strip():
            raise ValueError('ChildBlockPlacement.child_name must be non-empty.')
        _require_length_m(self.tx, 'ChildBlockPlacement.tx')
        _require_length_m(self.ty, 'ChildBlockPlacement.ty')
        if not math.isfinite(float(self.rotation_deg)):
            raise ValueError('ChildBlockPlacement.rotation_deg must be finite.')
        if not math.isfinite(float(self.scale)) or float(self.scale) <= 0.0:
            raise ValueError('ChildBlockPlacement.scale must be finite and > 0.')


@dataclass
class NestedBlockDefinition:
    """Hierarchical sketch block definition supporting nested children & edits."""

    name: str
    segments: list[BlockSegment2D] = field(default_factory=list)
    circles: list[BlockCircle2D] = field(default_factory=list)
    children: list[ChildBlockPlacement] = field(default_factory=list)
    revision: int = 1


@dataclass
class NestedBlockInstance:
    """Placed instance of a ``NestedBlockDefinition`` in world 2D space."""

    instance_id: str
    definition_name: str
    tx: pint.Quantity
    ty: pint.Quantity
    rotation_deg: float = 0.0
    scale: float = 1.0
    synced_revision: int = 1
    world_segments: tuple[BlockSegment2D, ...] = ()
    world_circles: tuple[BlockCircle2D, ...] = ()


def _affine_2d(tx_m: float, ty_m: float, rot_deg: float, scale: float) -> np.ndarray:
    """3x3 homogeneous 2D similarity transform matrix ``T @ R @ S``."""
    rad = math.radians(float(rot_deg))
    c, s = math.cos(rad) * float(scale), math.sin(rad) * float(scale)
    return np.array([[c, -s, float(tx_m)], [s, c, float(ty_m)], [0.0, 0.0, 1.0]], dtype=float)


class BlockLibrary:
    """Registry for nested, editable, and recursively explodable sketch blocks."""

    def __init__(self, *, unit=None) -> None:
        self.unit = mm if unit is None else unit
        self._defs: dict[str, NestedBlockDefinition] = {}
        self._instances: dict[str, NestedBlockInstance] = {}
        self._inst_counter: int = 0

    @property
    def definitions(self) -> dict[str, NestedBlockDefinition]:
        return dict(self._defs)

    @property
    def instances(self) -> dict[str, NestedBlockInstance]:
        return dict(self._instances)

    def _validate_acyclic(self, root_name: str, child_names: list[str]) -> None:
        """DFS cycle check across block hierarchy; raises ``ValueError`` on cycle."""
        for cname in child_names:
            if cname == root_name:
                raise ValueError(f'BlockLibrary: circular block reference: {root_name} -> {root_name}.')
            if cname not in self._defs:
                raise KeyError(f'BlockLibrary: child block {cname!r} is not defined.')
        visited: set[str] = set()

        def _dfs(curr: str, trail: list[str]) -> None:
            if curr == root_name:
                raise ValueError('BlockLibrary: circular block reference: ' + ' -> '.join(trail + [curr]))
            if curr in visited:
                return
            visited.add(curr)
            defn = self._defs.get(curr)
            if defn is not None:
                for ch in defn.children:
                    _dfs(ch.child_name, trail + [curr])

        for cname in child_names:
            _dfs(cname, [root_name])

    def define_block(
        self, name: str, *,
        segments: tuple[BlockSegment2D, ...] | list[BlockSegment2D] = (),
        circles: tuple[BlockCircle2D, ...] | list[BlockCircle2D] = (),
        children: tuple[ChildBlockPlacement, ...] | list[ChildBlockPlacement] = (),
    ) -> NestedBlockDefinition:
        if not isinstance(name, str) or not name.strip():
            raise ValueError('BlockLibrary.define_block: name must be non-empty.')
        key = name.strip()
        if key in self._defs:
            raise ValueError(f'BlockLibrary.define_block: block {key!r} already exists.')
        child_list = list(children)
        self._validate_acyclic(key, [c.child_name for c in child_list])
        defn = NestedBlockDefinition(key, list(segments), list(circles), child_list, revision=1)
        self._defs[key] = defn
        return defn

    def _flatten_into(
        self,
        defn_name: str,
        mat: np.ndarray,
        cum_scale: float,
        out_segs: list[BlockSegment2D],
        out_circs: list[BlockCircle2D],
    ) -> None:
        defn, u = self._defs[defn_name], self.unit
        for seg in defn.segments:
            x0, y0 = _point2_to_m(seg.start, 'segment.start')
            x1, y1 = _point2_to_m(seg.end, 'segment.end')
            p0, p1 = mat @ np.array([x0, y0, 1.0]), mat @ np.array([x1, y1, 1.0])
            out_segs.append(BlockSegment2D(
                ((float(p0[0]) * meter).to(u), (float(p0[1]) * meter).to(u)),
                ((float(p1[0]) * meter).to(u), (float(p1[1]) * meter).to(u)),
                construction=seg.construction,
            ))
        for circ in defn.circles:
            cx, cy = _point2_to_m(circ.center, 'circle.center')
            r_m = _require_length_m(circ.radius, 'circle.radius')
            pc = mat @ np.array([cx, cy, 1.0])
            out_circs.append(BlockCircle2D(
                ((float(pc[0]) * meter).to(u), (float(pc[1]) * meter).to(u)),
                (float(r_m * cum_scale) * meter).to(u),
                construction=circ.construction,
            ))
        for ch in defn.children:
            child_mat = mat @ _affine_2d(
                _require_length_m(ch.tx, 'child.tx'), _require_length_m(ch.ty, 'child.ty'), ch.rotation_deg, ch.scale
            )
            self._flatten_into(ch.child_name, child_mat, cum_scale * float(ch.scale), out_segs, out_circs)

    def _sync_instance(self, inst: NestedBlockInstance) -> None:
        root_mat = _affine_2d(
            _require_length_m(inst.tx, 'instance.tx'),
            _require_length_m(inst.ty, 'instance.ty'),
            inst.rotation_deg,
            inst.scale,
        )
        segs: list[BlockSegment2D] = []
        circs: list[BlockCircle2D] = []
        self._flatten_into(inst.definition_name, root_mat, float(inst.scale), segs, circs)
        inst.world_segments, inst.world_circles = tuple(segs), tuple(circs)
        inst.synced_revision = self._defs[inst.definition_name].revision

    def place_instance(
        self, definition_name: str, *, tx=None, ty=None,
        rotation_deg: float = 0.0, scale: float = 1.0, instance_id: Optional[str] = None,
    ) -> NestedBlockInstance:
        if definition_name not in self._defs:
            raise KeyError(f'BlockLibrary.place_instance: unknown block {definition_name!r}.')
        tx_q, ty_q = ((0.0 * self.unit) if tx is None else tx), ((0.0 * self.unit) if ty is None else ty)
        _require_length_m(tx_q, 'place_instance.tx')
        _require_length_m(ty_q, 'place_instance.ty')
        if not math.isfinite(float(scale)) or float(scale) <= 0.0:
            raise ValueError('place_instance.scale must be finite and > 0.')
        self._inst_counter += 1
        iid = instance_id or f'{definition_name}_{self._inst_counter}'
        if iid in self._instances:
            raise ValueError(f'place_instance: duplicate instance_id {iid!r}.')
        inst = NestedBlockInstance(iid, definition_name, tx_q, ty_q, float(rotation_deg), float(scale))
        self._sync_instance(inst)
        self._instances[iid] = inst
        return inst

    def edit_definition(
        self,
        name: str,
        *,
        segments: Optional[list[BlockSegment2D]] = None,
        circles: Optional[list[BlockCircle2D]] = None,
        children: Optional[list[ChildBlockPlacement]] = None,
    ) -> NestedBlockDefinition:
        """Edit a block definition in place and propagate to all instances."""
        if name not in self._defs:
            raise KeyError(f'BlockLibrary.edit_definition: unknown block {name!r}.')
        defn = self._defs[name]
        if children is not None:
            child_list = list(children)
            self._validate_acyclic(name, [c.child_name for c in child_list])
            defn.children = child_list
        if segments is not None:
            defn.segments = list(segments)
        if circles is not None:
            defn.circles = list(circles)
        defn.revision += 1
        for inst in self._instances.values():
            self._sync_instance(inst)
        return defn

    def explode_recursive(self, instance_id: str, *, target_sketch=None) -> dict[str, list]:
        """Flatten a nested block instance into world-space primitives and remove it."""
        if instance_id not in self._instances:
            raise KeyError(f'BlockLibrary.explode_recursive: unknown instance {instance_id!r}.')
        inst = self._instances.pop(instance_id)
        self._sync_instance(inst)
        segs, circs = list(inst.world_segments), list(inst.world_circles)
        if target_sketch is not None:
            for seg in segs:
                target_sketch.line(
                    target_sketch.point(seg.start[0], seg.start[1]),
                    target_sketch.point(seg.end[0], seg.end[1]),
                )
            for circ in circs:
                target_sketch.circle(target_sketch.point(circ.center[0], circ.center[1]), circ.radius)
        return {'segments': segs, 'circles': circs}
