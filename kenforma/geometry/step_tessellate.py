"""
kenforma.geometry.step_tessellate
=================================
View-only tessellation of an imported STEP body.

The viewport is a sphere tracer and has no triangle path of its own
(``docs/phase-s1-step-import-outline.md`` §3). S1's answer is: mesh
the foreign body with ``BRepMesh_IncrementalMesh``, draw those
triangles, and leave the ray-marcher alone. A bounding-box proxy
would draw a box where the part is; a mesh SDF would stake the
phase on inside/outside of a file that may have gaps.

This module extracts the mesh. The GL overlay that paints it lives
in ``kenforma.ui.gl.imported_mesh``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from kenforma.geometry.step_import import (
    StepImportError,
    import_has_native_edits,
    imported_feature_nodes,
    iter_faces,
    occ_available,
    read_step_for_node,
    shape_bbox_si,
)

#: Linear deflection in millimetres. Coarse enough for a viewport
#: silhouette, fine enough that a 20 mm box is not a handful of
#: triangles. Not a dimensional argument of the authoring API.
DEFAULT_DEFLECTION_MM: float = 0.1

#: OCC millimetres → SI metres. Same factor ``step_import`` uses
#: for the imported bbox the camera frames.
_MM_TO_M: float = 1e-3


@dataclass
class TessellationMesh:
    """One imported body's triangles, in SI metres, world/local frame.

    ``positions`` is a flat ``(N, 3)`` array of unique vertices.
    ``indices`` is ``(M, 3)`` into ``positions``. ``normals`` is
    one unit normal per triangle (face-averaged, orientation-honouring).
    """

    feature_name: str
    positions: Any
    indices: Any
    normals: Any
    bbox_si: Optional[tuple] = None
    n_roots: int = 1
    albedo: Optional[tuple] = None
    prototype_key: Optional[str] = None
    instance_transform: Optional[Any] = None
    prototype_positions: Optional[Any] = None
    prototype_normals: Optional[Any] = None
    instance_name: Optional[str] = None
    hidden: bool = False
    alpha: float = 1.0

    @property
    def n_triangles(self) -> int:
        return len(self.indices)

    @property
    def n_vertices(self) -> int:
        return len(self.positions)

    def is_empty(self) -> bool:
        return self.n_triangles == 0


@dataclass
class ImportedMeshSet:
    """Every active ``import_step`` mesh on a part."""

    meshes: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    visibility_version: int = 0

    def sync_visibility_from_assembly(self, assembly: Any) -> bool:
        """Update per-mesh ``hidden`` and ``alpha`` from ``assembly`` without re-tessellating."""
        from kenforma.ui.gl._instanced_mesh_drawer import sync_visibility_from_assembly

        return sync_visibility_from_assembly(self, assembly)

    def __iter__(self):
        return iter(self.meshes)

    def __len__(self) -> int:
        return len(self.meshes)

    @property
    def n_triangles(self) -> int:
        return sum(mesh.n_triangles for mesh in self.meshes)

    def is_empty(self) -> bool:
        return self.n_triangles == 0


def tessellate_shape(shape, *, deflection_mm: float = DEFAULT_DEFLECTION_MM
                     ) -> TessellationMesh:
    """Mesh one OCC shape. Returns SI-metre triangles.

    The triangulation is written onto ``shape``. A caller that holds
    a cached solid copies it first. The raw STEP path does not: that
    body was read from disk for this mesh.
    """
    if not occ_available():
        raise StepImportError(
            "pythonocc-core is required to tessellate a STEP body. "
            "Install with: conda install -c conda-forge pythonocc-core"
        )
    try:
        from kenforma._native.occ_bridge import tessellate_shape_native

        native_mesh = tessellate_shape_native(
            shape, linear_deflection=float(deflection_mm),
        )
        if native_mesh is not None:
            return native_mesh
    except Exception:
        pass
    _run_incremental_mesh(shape, deflection_mm)
    positions, indices, normals = _extract_triangles(shape)
    return TessellationMesh(
        feature_name='',
        positions=positions,
        indices=indices,
        normals=normals,
        bbox_si=shape_bbox_si(shape),
    )


def tessellate_imported_bodies(
    part,
    *,
    deflection_mm: float = DEFAULT_DEFLECTION_MM,
) -> ImportedMeshSet:
    """Tessellate every active ``import_step`` node on ``part``.

    Missing OCC or an unreadable file yields an empty set rather
    than raising — the viewport already degrades when a part has
    no SDF field. A caller that needs the loud failure uses
    :func:`tessellate_shape` on a shape it already holds.
    """
    if not occ_available():
        return ImportedMeshSet()

    if import_has_native_edits(part):
        return _tessellate_evaluated_imports(
            part, deflection_mm=deflection_mm)

    meshes = []
    for node in imported_feature_nodes(part):
        try:
            shape, n_roots, _path, _digest = read_step_for_node(part, node)
        except StepImportError:
            continue
        mesh = tessellate_shape(shape, deflection_mm=deflection_mm)
        mesh.feature_name = node.name
        mesh.n_roots = n_roots
        meshes.append(mesh)
    from kenforma.geometry.iges_import import (
        IgesImportError,
        IgesImportWarning,
        imported_iges_feature_nodes,
        read_iges_for_node,
    )
    iges_errors: list[str] = []
    for node in imported_iges_feature_nodes(part):
        try:
            result = read_iges_for_node(part, node)
        except IgesImportError as exc:
            message = (
                f'IGES import {node.name!r} could not be tessellated: {exc}'
            )
            iges_errors.append(message)
            import warnings
            warnings.warn(message, IgesImportWarning, stacklevel=2)
            continue
        mesh = tessellate_shape(result.shape, deflection_mm=deflection_mm)
        mesh.feature_name = node.name
        mesh.n_roots = result.n_roots
        meshes.append(mesh)
    return ImportedMeshSet(
        meshes=_apply_overlay_pose(part, meshes),
        errors=iges_errors,
    )


def _tessellate_evaluated_imports(
    part,
    *,
    deflection_mm: float,
) -> ImportedMeshSet:
    """Mesh the live imported solids after a native fillet, chamfer, or cut.

    The original STEP bytes no longer describe the body. Evaluate
    so ``_imported_shapes`` carries the edited solid, then mesh
    that. A failed evaluate degrades the same way a missing file
    does — empty overlay, no raise.
    """
    try:
        from kenforma.export.step import FeatureEvaluator
        evaluator = FeatureEvaluator(part, posed=False)
        evaluator.evaluate()
    except Exception:
        return ImportedMeshSet()

    shapes = getattr(evaluator, '_imported_shapes', None) or []
    nodes = _evaluated_import_nodes(part)
    meshes = []
    # These shapes may be the cached solids. Meshing writes a
    # triangulation onto the TShape. Copy first; the raw STEP path
    # in :func:`tessellate_imported_bodies` does not, because that
    # shape was read from disk and is not shared.
    from kenforma.geometry.brep_cache import copy_solid
    # strict: a slot-count drift must raise, not rename a mesh.
    for node, shape in zip(nodes, shapes, strict=True):
        if shape is None:
            continue
        try:
            mesh = tessellate_shape(
                copy_solid(shape), deflection_mm=deflection_mm)
        except StepImportError:
            continue
        mesh.feature_name = node.name
        meshes.append(mesh)
    return ImportedMeshSet(meshes=_apply_overlay_pose(part, meshes))


def _evaluated_import_nodes(part) -> list:
    """Import features that own an ``_imported_shapes`` slot.

    ``FeatureEvaluator`` appends ``import_step`` and ``import_iges``
    in tree order. Pair each slot with that feature's identity and
    kind. Zipping the STEP-only ``imported_feature_nodes`` list
    against the mixed shape list names a mesh after the wrong
    feature and drops the last body.
    """
    from kenforma.geometry.iges_import import IMPORT_IGES_KIND
    from kenforma.geometry.step_import import IMPORT_STEP_KIND
    from kenforma.part.active import active_feature_nodes

    kinds = frozenset({IMPORT_STEP_KIND, IMPORT_IGES_KIND})
    return [
        node for node in active_feature_nodes(part)
        if getattr(node, 'kind', None) in kinds
    ]


def _apply_overlay_pose(part, meshes, instance_transform=None):
    """Compose ``T_instance @ T_part_pose`` onto imported-body meshes.

    Meshes are SI metres. The part document uses ``T_instance = I``.
    Identity is a no-op and returns the input meshes unchanged.
    A non-identity transform returns **new** :class:`TessellationMesh`
    objects so a shared or cached mesh is never mutated and two
    instances with different poses cannot keep only the first pose.
    """
    import numpy as np
    T_inst = (
        np.eye(4, dtype=float) if instance_transform is None
        else np.asarray(instance_transform, dtype=float)
    )
    T_pose = getattr(part, '_pose', None)
    if T_pose is None or np.array_equal(
            np.asarray(T_pose, dtype=float), np.eye(4)):
        T = T_inst
    else:
        T = T_inst @ np.asarray(T_pose, dtype=float)
    if np.array_equal(T, np.eye(4)):
        return list(meshes)
    R = T[:3, :3]
    t = T[:3, 3]
    return [_transformed_overlay_mesh(mesh, R, t) for mesh in meshes]


def _transformed_overlay_mesh(mesh, R, t) -> TessellationMesh:
    """A new mesh with ``R @ p + t`` applied. ``mesh`` is not written."""
    import numpy as np
    pos_in = np.asarray(mesh.positions, dtype=np.float64).reshape(-1, 3)
    if pos_in.shape[0] > 0:
        positions = np.ascontiguousarray(pos_in @ R.T + t, dtype=np.float32)
    else:
        positions = np.empty((0, 3), dtype=np.float32)
    nrm_in = np.asarray(mesh.normals, dtype=np.float64).reshape(-1, 3)
    if nrm_in.shape[0] > 0:
        nrm_rot = nrm_in @ R.T
        lens = np.linalg.norm(nrm_rot, axis=1, keepdims=True)
        safe = np.where(lens > 1e-12, lens, 1.0)
        normals = np.ascontiguousarray(
            np.where(lens > 1e-12, nrm_rot / safe, np.array([[0.0, 0.0, 1.0]])),
            dtype=np.float32,
        )
    else:
        normals = np.empty((0, 3), dtype=np.float32)
    idx_raw = mesh.indices
    indices = (
        idx_raw if isinstance(idx_raw, np.ndarray) and idx_raw.dtype == np.int32
        else np.ascontiguousarray(idx_raw, dtype=np.int32).reshape(-1, 3)
    )
    bbox = None
    if mesh.bbox_si is not None:
        lo, hi = mesh.bbox_si
        xs, ys, zs = (lo[0], hi[0]), (lo[1], hi[1]), (lo[2], hi[2])
        corners = np.array(
            [(x, y, z) for x in xs for y in ys for z in zs], dtype=np.float64,
        )
        pts = corners @ R.T + t
        bbox = (
            (float(pts[:, 0].min()), float(pts[:, 1].min()),
             float(pts[:, 2].min())),
            (float(pts[:, 0].max()), float(pts[:, 1].max()),
             float(pts[:, 2].max())),
        )
    return TessellationMesh(
        feature_name=mesh.feature_name,
        positions=positions,
        indices=indices,
        normals=normals,
        bbox_si=bbox,
        n_roots=mesh.n_roots,
        albedo=mesh.albedo,
    )


def _unit_normal_vec(vec) -> tuple:
    length = float((vec[0] * vec[0] + vec[1] * vec[1] + vec[2] * vec[2]) ** 0.5)
    if length == 0.0:
        return (0.0, 0.0, 1.0)
    return (float(vec[0] / length), float(vec[1] / length),
            float(vec[2] / length))


def _run_incremental_mesh(shape, deflection_mm: float) -> None:
    from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh

    # Relative=False: deflection is millimetres, the same unit the
    # evaluator already speaks. Angular 0.5 rad is OCC's usual default.
    mesher = BRepMesh_IncrementalMesh(
        shape, float(deflection_mm), False, 0.5, True)
    if hasattr(mesher, 'Perform'):
        mesher.Perform()


def _extract_triangles(shape) -> tuple:
    """Collect unique vertices and oriented triangles from ``shape``."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_REVERSED
    from OCC.Core.TopLoc import TopLoc_Location

    positions: list = []
    indices: list = []
    normals: list = []
    vertex_index: dict = {}

    def _add_vertex(xyz: tuple) -> int:
        existing = vertex_index.get(xyz)
        if existing is not None:
            return existing
        index = len(positions)
        vertex_index[xyz] = index
        positions.append(xyz)
        return index

    for face in iter_faces(shape):
        location = TopLoc_Location()
        triangulation = BRep_Tool.Triangulation(face, location)
        if triangulation is None:
            continue
        if hasattr(triangulation, 'IsNull') and triangulation.IsNull():
            continue
        transform = location.Transformation()
        reversed_face = face.Orientation() == TopAbs_REVERSED
        nodes = _triangulation_nodes(triangulation, transform)
        if not nodes:
            continue
        for i1, i2, i3 in _triangulation_triangles(triangulation):
            if reversed_face:
                i1, i2, i3 = i1, i3, i2
            p1, p2, p3 = nodes[i1], nodes[i2], nodes[i3]
            a = _add_vertex(p1)
            b = _add_vertex(p2)
            c = _add_vertex(p3)
            indices.append((a, b, c))
            normals.append(_unit_normal(p1, p2, p3))

    import numpy as np
    pos_arr = (
        np.ascontiguousarray(positions, dtype=np.float32).reshape(-1, 3)
        if positions else np.empty((0, 3), dtype=np.float32)
    )
    idx_arr = (
        np.ascontiguousarray(indices, dtype=np.int32).reshape(-1, 3)
        if indices else np.empty((0, 3), dtype=np.int32)
    )
    nrm_arr = (
        np.ascontiguousarray(normals, dtype=np.float32).reshape(-1, 3)
        if normals else np.empty((0, 3), dtype=np.float32)
    )
    return pos_arr, idx_arr, nrm_arr


def _triangulation_nodes(triangulation, transform) -> list:
    """SI-metre xyz triples, 0-based, after the face location."""
    n_nodes = int(triangulation.NbNodes())
    identity = transform.IsIdentity() if hasattr(transform, 'IsIdentity') else False
    nodes = []
    for i in range(1, n_nodes + 1):
        point = _triangulation_node(triangulation, i)
        if point is None:
            return []
        if not identity:
            point = point.Transformed(transform)
        nodes.append((
            float(point.X()) * _MM_TO_M,
            float(point.Y()) * _MM_TO_M,
            float(point.Z()) * _MM_TO_M,
        ))
    return nodes


def _triangulation_node(triangulation, index: int):
    """One mesh node. pythonocc 7.6+ uses ``Node``; older wraps ``Nodes``."""
    if hasattr(triangulation, 'Node'):
        try:
            return triangulation.Node(index)
        except Exception:
            pass
    nodes = triangulation.Nodes() if hasattr(triangulation, 'Nodes') else None
    if nodes is None:
        return None
    if hasattr(nodes, 'Value'):
        return nodes.Value(index)
    return nodes[index]


def _triangulation_triangles(triangulation):
    """0-based node index triples."""
    n_tris = int(triangulation.NbTriangles())
    for i in range(1, n_tris + 1):
        triangle = triangulation.Triangle(i)
        if hasattr(triangle, 'Get'):
            n1, n2, n3 = triangle.Get()
        else:
            n1, n2, n3 = triangle.Value(1), triangle.Value(2), triangle.Value(3)
        yield (int(n1) - 1, int(n2) - 1, int(n3) - 1)


def _unit_normal(p1, p2, p3) -> tuple:
    ux, uy, uz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
    vx, vy, vz = p3[0] - p1[0], p3[1] - p1[1], p3[2] - p1[2]
    nx = uy * vz - uz * vy
    ny = uz * vx - ux * vz
    nz = ux * vy - uy * vx
    length = (nx * nx + ny * ny + nz * nz) ** 0.5
    if length == 0.0:
        return (0.0, 0.0, 1.0)
    return (nx / length, ny / length, nz / length)
