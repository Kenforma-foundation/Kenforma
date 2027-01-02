"""Live-OCC B-Rep tessellation fallback for desktop 3D viewport compilation.

When ``GlslSdfCompiler`` skips features that the pure-Python SDF emitter cannot
express (e.g. ``import_step``, ``subd_hull``, YZ/XZ circle/ellipse extrudes,
multi-loop sketches with bolt-hole patterns), this module tessellates the live
OCC B-Rep via ``tessellate_part_occ_mm`` (with content-key LRU caching so
repeated assembly instances only tessellate once) and converts the mesh to SI
metres with per-triangle normals and AABB bounds.

Zero eager OCC, PyQt6, or OpenGL imports at module load.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import math
import os
import threading
from typing import Any, Sequence

import numpy as np

from kenforma.geometry._mesh_disk_cache import load_viewport_occ_mesh, save_tessellation_mesh
from kenforma.ui.gl._viewport_mesh_disk_cache import (
    ASSEMBLY_OCC_COMPLEXITY_THRESHOLD,
    has_angled_datum_cut_extrude,
    is_preserved_undrawn_row,
    load_viewport_mesh_from_disk,
    save_viewport_mesh_to_disk,
    should_route_complex_leaf_to_occ,
)

_MM_TO_M: float = 1e-3
_CACHE_MAX_ENTRIES: int = 128

_OCC_RESOLVABLE_KINDS = frozenset((
    'extrude', 'cut_extrude', 'import_step', 'subd_hull',
    'revolve', 'cut_revolve', 'sweep', 'cut_sweep',
    'pattern_linear', 'pattern_circular', 'mirror',
    'chamfer', 'fillet',
))


def adaptive_viewport_deflection_mm(part: Any) -> float:
    """Compute adaptive tessellation deflection: clamp(bbox_diag_mm * 0.0025, 0.4, 2.0)."""
    try:
        bb = part.bbox_si() if hasattr(part, 'bbox_si') else None
        if bb is not None and len(bb) == 2:
            diag_mm = math.dist(bb[0], bb[1]) * 1000.0
            if diag_mm > 0.0 and math.isfinite(diag_mm):
                return max(0.4, min(2.0, diag_mm * 0.0025))
    except Exception:
        pass
    return 0.5


@dataclass(frozen=True)
class ViewportOccMesh:
    """Tessellated B-Rep / Sub-D mesh ready for the desktop 3D viewport (SI metres)."""

    part_name: str
    content_key: str
    vertices_m: np.ndarray   # (N, 3) float32 in SI metres
    indices: np.ndarray      # (M, 3) int32
    normals: np.ndarray      # (M, 3) float32 per-triangle unit normals
    bbox_si: tuple[tuple[float, float, float], tuple[float, float, float]]
    source: str              # 'occ' | 'subd'
    albedo: tuple[float, float, float] | None = None

    @property
    def n_vertices(self) -> int: return int(self.vertices_m.shape[0])
    @property
    def n_triangles(self) -> int: return int(self.indices.shape[0])

    def to_tessellation_mesh(self):
        """Convert to ``TessellationMesh`` (zero-copy NumPy arrays)."""
        from kenforma.geometry.step_tessellate import TessellationMesh
        pos = np.ascontiguousarray(self.vertices_m, dtype=np.float32)
        nrm = np.ascontiguousarray(self.normals, dtype=np.float32)
        return TessellationMesh(
            feature_name=self.part_name, positions=pos,
            indices=np.ascontiguousarray(self.indices, dtype=np.int32), normals=nrm,
            bbox_si=self.bbox_si, albedo=self.albedo, prototype_key=self.content_key,
            instance_transform=np.eye(4, dtype=np.float32), prototype_positions=pos, prototype_normals=nrm)


_VIEWPORT_MESH_CACHE: OrderedDict[tuple[str, float], ViewportOccMesh] = OrderedDict()
_CONTENT_KEY_MEMO: dict[tuple[int, int, str], str] = {}
_CACHE_LOCK = threading.Lock()


def clear_viewport_occ_cache() -> None:
    with _CACHE_LOCK: _VIEWPORT_MESH_CACHE.clear(); _CONTENT_KEY_MEMO.clear()


def viewport_occ_cache_size() -> int:
    with _CACHE_LOCK:
        return len(_VIEWPORT_MESH_CACHE)


def _content_key_for_part(part: Any) -> str:
    feats = getattr(part, '_features', None)
    nf = len(feats) if feats is not None else -1
    ps = str(getattr(part, '_kenforma_pose', None))
    st = getattr(part, '_cached_viewport_content_key', None)
    if isinstance(st, tuple) and len(st) == 3 and st[0] == nf and st[1] == ps:
        return str(st[2])
    mkey = (id(feats), nf, ps) if feats is not None else None
    if mkey is not None and mkey in _CONTENT_KEY_MEMO:
        return _CONTENT_KEY_MEMO[mkey]
    try:
        from kenforma.assembly._part_eval_cache import part_content_key
        ck = str(part_content_key(part))
    except Exception:
        ck = f'{getattr(part, "name", "part")}:{id(part)}'
    if mkey is not None:
        if len(_CONTENT_KEY_MEMO) > 2048: _CONTENT_KEY_MEMO.clear()
        _CONTENT_KEY_MEMO[mkey] = ck
    return ck


def _compute_tri_normals(verts: np.ndarray, tris: np.ndarray) -> np.ndarray:
    v0, v1, v2 = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    cross = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(cross, axis=1, keepdims=True)
    safe = np.where(norms > 1e-12, norms, 1.0)
    return np.where(norms > 1e-12, cross / safe, np.array([[0.0, 0.0, 1.0]], dtype=np.float32)).astype(np.float32)


def _part_albedo_rgb(part: Any) -> tuple[float, float, float] | None:
    try:
        from kenforma.ui.gl.shaders import _part_material
        rgb = _part_material(part)[0]
        return (float(rgb[0]), float(rgb[1]), float(rgb[2]))
    except Exception:
        return None


def _subd_fallback_mesh(part: Any, key: str) -> ViewportOccMesh | None:
    """Pure-Python Sub-D mesh fallback when OCC is absent."""
    for feat in reversed(list(getattr(part, 'features', ()) or ())):
        if getattr(feat, 'kind', None) != 'subd_hull':
            continue
        sr = (getattr(feat, 'params', None) or {}).get('subd_result')
        if sr is None:
            continue
        try:
            from kenforma.gpu._silhouette_interior_edges import subd_result_to_triangles_mm
            tri = subd_result_to_triangles_mm(sr)
        except Exception:
            tri = None
        if tri is None or tri[0].size == 0 or tri[1].size == 0:
            continue
        verts_m = (np.asarray(tri[0], dtype=np.float32) * _MM_TO_M).reshape(-1, 3)
        tris = np.asarray(tri[1], dtype=np.int32).reshape(-1, 3)
        return ViewportOccMesh(
            part_name=str(getattr(part, 'name', 'Part')), content_key=key,
            vertices_m=verts_m, indices=tris, normals=_compute_tri_normals(verts_m, tris),
            bbox_si=(tuple(float(x) for x in np.min(verts_m, axis=0)), tuple(float(x) for x in np.max(verts_m, axis=0))),
            source='subd', albedo=_part_albedo_rgb(part),
        )
    return None


def tessellate_part_for_viewport(part: Any, *, linear_deflection_mm: float | None = None) -> ViewportOccMesh | None:
    """Tessellate ``part`` via live OCC (cached in memory + on disk) or Sub-D fallback."""
    defl = adaptive_viewport_deflection_mm(part) if linear_deflection_mm is None else float(linear_deflection_mm)
    key = _content_key_for_part(part)
    cache_key = (key, round(defl, 4))
    with _CACHE_LOCK:
        cached = _VIEWPORT_MESH_CACHE.get(cache_key)
        if cached is not None:
            _VIEWPORT_MESH_CACHE.move_to_end(cache_key)
            return cached
    pname, palb = str(getattr(part, 'name', 'Part')), _part_albedo_rgb(part)
    use_kfmesh = (not os.environ.get('KENFORMA_VIEWPORT_CACHE_DIR') or bool(os.environ.get('KENFORMA_MESH_CACHE_DIR'))) and (os.environ.get('KENFORMA_DISABLE_VIEWPORT_CACHE', '').strip().lower() not in ('1', 'true', 'yes', 'on'))
    disk_mesh = load_viewport_occ_mesh(key, defl, mesh_cls=ViewportOccMesh, part_name=pname, albedo=palb) if use_kfmesh else None
    if disk_mesh is None:
        disk_mesh = load_viewport_mesh_from_disk(key, defl, mesh_cls=ViewportOccMesh, part_name=pname, albedo=palb)
        if disk_mesh is not None and use_kfmesh: save_tessellation_mesh(disk_mesh, defl)
    if disk_mesh is not None:
        with _CACHE_LOCK: _VIEWPORT_MESH_CACHE[cache_key] = disk_mesh
        return disk_mesh

    mesh: ViewportOccMesh | None = None
    try:
        from kenforma.export.glb_multimaterial import tessellate_part_occ_mm
        occ_res = tessellate_part_occ_mm(part, linear_deflection_mm=defl)
    except Exception:
        occ_res = None

    if occ_res is not None:
        raw_v, raw_t = occ_res
        verts_m = (np.asarray(raw_v, dtype=np.float32) * _MM_TO_M).reshape(-1, 3)
        tris = np.asarray(raw_t, dtype=np.int32).reshape(-1, 3)
        if verts_m.shape[0] > 0 and tris.shape[0] > 0:
            normals = _compute_tri_normals(verts_m, tris)
            bmin = tuple(float(x) for x in np.min(verts_m, axis=0))
            bmax = tuple(float(x) for x in np.max(verts_m, axis=0))
            mesh = ViewportOccMesh(
                part_name=str(getattr(part, 'name', 'Part')), content_key=key,
                vertices_m=verts_m, indices=tris, normals=normals,
                bbox_si=(bmin, bmax), source='occ', albedo=_part_albedo_rgb(part),
            )
    if mesh is None: mesh = _subd_fallback_mesh(part, key)
    if mesh is not None:
        if use_kfmesh: save_tessellation_mesh(mesh, defl)
        save_viewport_mesh_to_disk(mesh, defl)
        with _CACHE_LOCK:
            _VIEWPORT_MESH_CACHE[cache_key] = mesh
            while len(_VIEWPORT_MESH_CACHE) > _CACHE_MAX_ENTRIES: _VIEWPORT_MESH_CACHE.popitem(last=False)
    return mesh


def has_occ_resolvable_undrawn(
    part: Any,
    undrawn: Sequence[tuple[str, str, str]],
) -> bool:
    """True when ``undrawn`` or ``part`` contains features resolvable by OCC tessellation."""
    if any(kind in _OCC_RESOLVABLE_KINDS for _name, kind, _reason in (undrawn or ())):
        return True
    for feat in getattr(part, 'features', ()) or ():
        if getattr(feat, 'kind', None) in ('import_step', 'subd_hull'):
            return True
    return has_angled_datum_cut_extrude(part)


def resolve_part_occ_fallback(
    part: Any,
    undrawn: Sequence[tuple[str, str, str]],
    *,
    linear_deflection_mm: float | None = None,
) -> tuple[ViewportOccMesh | None, list[tuple[str, str, str]]]:
    """Tessellate ``part`` via OCC when resolvable features were skipped and clear their notices."""
    undrawn_list = list(undrawn or ())
    if not has_occ_resolvable_undrawn(part, undrawn_list):
        return None, undrawn_list
    mesh = tessellate_part_for_viewport(part, linear_deflection_mm=linear_deflection_mm)
    if mesh is None:
        return None, undrawn_list
    remaining = [
        item for item in undrawn_list
        if item[1] not in _OCC_RESOLVABLE_KINDS or is_preserved_undrawn_row(item[1], item[2])
    ]
    return mesh, remaining


def filter_resolved_part_undrawn(
    part: Any,
    undrawn: Sequence[tuple[str, str, str]],
    meshes: Any,
) -> list[tuple[str, str, str]]:
    """Drop OCC-resolvable undrawn notices once ``meshes`` carries a fallback tessellation."""
    undrawn_list = list(undrawn or ())
    if not undrawn_list or meshes is None or meshes.is_empty():
        return undrawn_list
    if not has_occ_resolvable_undrawn(part, undrawn_list):
        return undrawn_list
    return [
        item for item in undrawn_list
        if item[1] not in _OCC_RESOLVABLE_KINDS
        or is_preserved_undrawn_row(item[1], item[2])
    ]


def transform_occ_mesh(mesh: ViewportOccMesh, transform_si: Any, *, feature_name: str | None = None):
    """Place ``mesh`` into world space via a 4x4 SI transform (zero-copy shared indices)."""
    from kenforma.geometry.step_tessellate import TessellationMesh
    mat = np.asarray(transform_si, dtype=np.float64)
    mat = np.eye(4, dtype=np.float64) if mat.shape != (4, 4) else mat
    mat_f32 = np.ascontiguousarray(mat, dtype=np.float32)
    ppos, pnrm = np.ascontiguousarray(mesh.vertices_m, dtype=np.float32), np.ascontiguousarray(mesh.normals, dtype=np.float32)
    if np.array_equal(mat, np.eye(4, dtype=np.float64)):
        return TessellationMesh(
            feature_name=feature_name or mesh.part_name, positions=ppos, indices=mesh.indices, normals=pnrm,
            bbox_si=mesh.bbox_si, albedo=mesh.albedo, prototype_key=mesh.content_key,
            instance_transform=mat_f32, prototype_positions=ppos, prototype_normals=pnrm)
    rot, trans = mat[:3, :3], mat[:3, 3]
    verts_w = np.ascontiguousarray(mesh.vertices_m.astype(np.float64) @ rot.T + trans, dtype=np.float32)
    try: nrm_mat = np.linalg.inv(rot).T
    except np.linalg.LinAlgError: nrm_mat = rot
    nrm_w = mesh.normals.astype(np.float64) @ nrm_mat.T
    norms = np.linalg.norm(nrm_w, axis=1, keepdims=True)
    nrm_w = np.ascontiguousarray(np.where(norms > 1e-12, nrm_w / np.where(norms > 1e-12, norms, 1.0), [[0.0, 0.0, 1.0]]), dtype=np.float32)
    bmin, bmax = tuple(float(x) for x in np.min(verts_w, axis=0)), tuple(float(x) for x in np.max(verts_w, axis=0))
    return TessellationMesh(
        feature_name=feature_name or mesh.part_name, positions=verts_w, indices=mesh.indices, normals=nrm_w,
        bbox_si=(bmin, bmax), albedo=mesh.albedo, prototype_key=mesh.content_key,
        instance_transform=mat_f32, prototype_positions=ppos, prototype_normals=pnrm)


def _instance_world_xform(inst: Any) -> np.ndarray:
    """Return the solved 4x4 SI world transform for an OCC fallback instance."""
    world_leaf = getattr(inst, '_world_leaf_transform', None)
    if world_leaf is not None:
        raw = world_leaf
    else:
        raw = getattr(inst, 'transform', None)
        if raw is None:
            raw = getattr(inst, '_initial_transform', None)
    try:
        from kenforma.assembly.explode import apply_explode_translation
        from kenforma.ui.gl.compiler import compose_part_pose

        return np.asarray(
            apply_explode_translation(inst, compose_part_pose(raw, getattr(inst, 'part', None))),
            dtype=np.float64,
        )
    except Exception:
        if raw is not None:
            arr = np.asarray(raw, dtype=np.float64)
            if arr.shape == (4, 4):
                return arr
        return np.eye(4, dtype=np.float64)


from kenforma.ui.gl._occ_assembly_parallel import (
    iter_all_assembly_leaves_with_visibility as _iter_all_leaves_vis,
    iter_visible_assembly_leaves as _iter_visible_assembly_leaves,
)


def filter_resolved_assembly_undrawn(
    undrawn: Sequence[tuple[str, str, str]], meshes: Any, *, assembly: Any = None,
) -> list[tuple[str, str, str]]:
    """Drop OCC-resolvable undrawn rows for assembly instances present in ``meshes``."""
    undrawn_list = list(undrawn or ())
    if not undrawn_list or meshes is None or meshes.is_empty():
        return undrawn_list
    resolved_prefixes: set[str] = set()
    for mesh in getattr(meshes, 'meshes', ()) or ():
        fname = str(getattr(mesh, 'feature_name', '') or '')
        if '.' in fname:
            prefix = fname.rsplit('.', 1)[0]
            resolved_prefixes.update((prefix, prefix.rsplit('.', 1)[-1]))
        elif fname:
            resolved_prefixes.add(fname)
    if not resolved_prefixes:
        return undrawn_list
    resolved_unqual: set[str] = set()
    if assembly is not None:
        for qual_name, inst in _iter_visible_assembly_leaves(assembly):
            if qual_name in resolved_prefixes or str(getattr(inst, 'name', '') or '') in resolved_prefixes:
                resolved_unqual.update(
                    str(f.name) for f in (getattr(inst.part, 'features', ()) or ()) if getattr(f, 'name', None)
                )
    return [
        row for row in undrawn_list
        if not (
            not is_preserved_undrawn_row(row[1], row[2], assembly_mode=True)
            and (
                (
                    '.' in str(row[0])
                    and (
                        str(row[0]).rsplit('.', 1)[0] in resolved_prefixes
                        or str(row[0]).rsplit('.', 1)[0].rsplit('.', 1)[-1] in resolved_prefixes
                    )
                )
                or str(row[0]) in resolved_unqual
            )
        )
    ]


def collect_assembly_occ_fallback(
    assembly: Any, undrawn: Sequence[tuple[str, str, str]] = (), *, linear_deflection_mm: float | None = None,
):
    """Tessellate assembly leaves needing OCC/Sub-D fallback and clear resolved undrawn rows."""
    from kenforma.geometry.step_tessellate import ImportedMeshSet

    undrawn_list = list(undrawn or ())
    by_prefix: dict[str, list[tuple[str, str, str]]] = {}
    unqualified: list[tuple[str, str, str]] = []
    for row in undrawn_list:
        name = str(row[0])
        (by_prefix.setdefault(name.rsplit('.', 1)[0], []) if '.' in name else unqualified).append(row)

    from kenforma.ui.gl._occ_assembly_parallel import tessellate_unique_parts_parallel

    work_items: list[tuple[str, Any, Any, str, float]] = []
    vis_by_inst: dict[str, tuple[bool, float]] = {}
    direct_ids = {id(i) for i in (getattr(assembly, 'instances', ()) or ())}
    nested_probe_cache: dict[str, list[tuple[str, str, str]]] = {}
    leaves = list(_iter_all_leaves_vis(assembly))
    for idx, (qual_name, inst, eff_hidden, eff_alpha) in enumerate(leaves):
        part = inst.part
        raw_name = str(getattr(inst, 'name', None) or f'instance{idx}')
        inst_name = qual_name or raw_name
        vis_by_inst[inst_name] = (eff_hidden, eff_alpha)
        inst_rows = list(by_prefix.get(inst_name, ()))
        if raw_name != inst_name: inst_rows.extend(by_prefix.get(raw_name, ()))
        feat_names = {str(getattr(f, 'name', '')) for f in (getattr(part, 'features', ()) or ()) if getattr(f, 'name', None)}
        candidate_rows = inst_rows + [r for r in unqualified if str(r[0]) in feat_names]
        ck = _content_key_for_part(part)
        if not candidate_rows and id(inst) not in direct_ids:
            if ck not in nested_probe_cache:
                try:
                    from kenforma.ui.gl.compiler import GlslSdfCompiler
                    probe = GlslSdfCompiler(occ_fallback=False); probe.compile(part)
                    nested_probe_cache[ck] = list(probe.last_undrawn)
                except Exception: nested_probe_cache[ck] = []
            candidate_rows = nested_probe_cache[ck]
        if not (has_occ_resolvable_undrawn(part, candidate_rows) or any(r[1] == 'loft' for r in candidate_rows)
                or (len(leaves) > 1 and should_route_complex_leaf_to_occ(inst, part))):
            continue
        defl = adaptive_viewport_deflection_mm(part) if linear_deflection_mm is None else float(linear_deflection_mm)
        work_items.append((inst_name, inst, part, ck, defl))
    occ_by_key = tessellate_unique_parts_parallel(work_items, tessellate_fn=tessellate_part_for_viewport)
    meshes = []
    for inst_name, inst, _part, ck, defl in work_items:
        occ_mesh = occ_by_key.get((ck, round(defl, 4)))
        if occ_mesh is None or occ_mesh.n_triangles == 0: continue
        tmesh = transform_occ_mesh(occ_mesh, _instance_world_xform(inst), feature_name=f'{inst_name}.{occ_mesh.part_name.replace(".", "_")}')
        tmesh.instance_name = inst_name
        tmesh.hidden, tmesh.alpha = vis_by_inst.get(inst_name, (False, 1.0))
        meshes.append(tmesh)
    if not meshes: return ImportedMeshSet(), undrawn_list
    mesh_set = ImportedMeshSet(meshes=meshes)
    return mesh_set, filter_resolved_assembly_undrawn(undrawn_list, mesh_set, assembly=assembly)
