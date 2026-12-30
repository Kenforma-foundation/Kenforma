"""Persistent on-disk cache and complexity routing for desktop viewport OCC meshes.

Stores tessellated ``ViewportOccMesh`` payloads as compressed ``.npz`` files under
``${XDG_CACHE_HOME:-~/.cache}/kenforma/viewport_mesh/<sha256>.npz`` using atomic
writes (temp file + ``os.replace``) so reopening large assemblies loads in seconds.

Zero eager OCC, PyQt6, or OpenGL imports at module load.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any
import uuid

import numpy as np

#: Opaque assembly leaves with more than this many solid features route to OCC mesh
#: (and are skipped by GlslSdfCompiler via #191) to keep desktop orbit at 60+ FPS.
ASSEMBLY_OCC_COMPLEXITY_THRESHOLD: int = 16

_NON_SOLID_KINDS = frozenset((
    'sketch', 'sketch_3d', 'datum_plane', 'reference_plane',
    'reference_axis', 'reference_point', 'coordinate_system',
    'center_of_mass', 'split_line', 'projected_curve',
))

_OCC_AVAILABLE_CACHE: bool | None = None


def viewport_mesh_cache_enabled() -> bool:
    """Return False when ``KENFORMA_DISABLE_VIEWPORT_CACHE`` disables disk caching."""
    raw = os.environ.get('KENFORMA_DISABLE_VIEWPORT_CACHE', '').strip().lower()
    return raw not in ('1', 'true', 'yes', 'on')


def viewport_mesh_cache_dir() -> Path:
    """Return directory for persistent viewport mesh ``.npz`` entries."""
    override = os.environ.get('KENFORMA_VIEWPORT_CACHE_DIR', '').strip()
    if override:
        return Path(override)
    xdg = os.environ.get('XDG_CACHE_HOME', '').strip()
    base = Path(xdg) if xdg else (Path.home() / '.cache')
    return base / 'kenforma' / 'viewport_mesh'


def _disk_cache_path(content_key: str, deflection_mm: float) -> Path:
    token = f'v1|{content_key}|{round(float(deflection_mm), 3):.3f}'
    digest = hashlib.sha256(token.encode('utf-8')).hexdigest()
    return viewport_mesh_cache_dir() / f'{digest}.npz'


def load_viewport_mesh_from_disk(
    content_key: str,
    deflection_mm: float,
    *,
    mesh_cls: type,
    part_name: str = 'Part',
    albedo: tuple[float, float, float] | None = None,
) -> Any | None:
    """Load a cached ``ViewportOccMesh`` from disk, or return ``None`` on miss."""
    if not viewport_mesh_cache_enabled():
        return None
    path = _disk_cache_path(content_key, deflection_mm)
    if not path.is_file():
        return None
    try:
        with np.load(path, allow_pickle=False) as data:
            verts = np.asarray(data['vertices_m'], dtype=np.float32).reshape(-1, 3)
            tris = np.asarray(data['indices'], dtype=np.int32).reshape(-1, 3)
            nrms = np.asarray(data['normals'], dtype=np.float32).reshape(-1, 3)
            bbox_arr = np.asarray(data['bbox_si'], dtype=np.float64).reshape(2, 3)
            source = str(data['source'].item()) if 'source' in data else 'occ'
            stored_name = str(data['part_name'].item()) if 'part_name' in data else part_name
            stored_albedo = albedo
            if 'albedo' in data and data['albedo'].size == 3:
                a = data['albedo']
                stored_albedo = (float(a[0]), float(a[1]), float(a[2]))
        if verts.shape[0] == 0 or tris.shape[0] == 0:
            return None
        bmin = (float(bbox_arr[0, 0]), float(bbox_arr[0, 1]), float(bbox_arr[0, 2]))
        bmax = (float(bbox_arr[1, 0]), float(bbox_arr[1, 1]), float(bbox_arr[1, 2]))
        return mesh_cls(
            part_name=stored_name or part_name,
            content_key=content_key,
            vertices_m=verts,
            indices=tris,
            normals=nrms,
            bbox_si=(bmin, bmax),
            source=source,
            albedo=stored_albedo,
        )
    except Exception:
        return None


def save_viewport_mesh_to_disk(mesh: Any, deflection_mm: float) -> Path | None:
    """Atomically write ``mesh`` to the persistent viewport mesh disk cache."""
    if not viewport_mesh_cache_enabled() or mesh is None or mesh.n_triangles == 0:
        return None
    target = _disk_cache_path(mesh.content_key, deflection_mm)
    tmp_path = target.with_name(f'{target.stem}.tmp.{os.getpid()}.{uuid.uuid4().hex}.npz')
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        bbox_arr = np.asarray(mesh.bbox_si, dtype=np.float64).reshape(2, 3)
        albedo_arr = (
            np.asarray(mesh.albedo, dtype=np.float64).reshape(3)
            if mesh.albedo is not None else np.empty((0,), dtype=np.float64)
        )
        np.savez_compressed(
            tmp_path,
            vertices_m=np.asarray(mesh.vertices_m, dtype=np.float32),
            indices=np.asarray(mesh.indices, dtype=np.int32),
            normals=np.asarray(mesh.normals, dtype=np.float32),
            bbox_si=bbox_arr,
            source=np.asarray(str(mesh.source)),
            part_name=np.asarray(str(mesh.part_name)),
            albedo=albedo_arr,
        )
        os.replace(tmp_path, target)
        return target
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        return None


def _occ_available_cached() -> bool:
    global _OCC_AVAILABLE_CACHE
    if _OCC_AVAILABLE_CACHE is None:
        try:
            from kenforma.geometry.step_import import occ_available

            _OCC_AVAILABLE_CACHE = bool(occ_available())
        except Exception:
            _OCC_AVAILABLE_CACHE = False
    return _OCC_AVAILABLE_CACHE


def part_solid_feature_count(part: Any) -> int:
    """Count active solid-modifying features on ``part`` (excluding sketches/datums)."""
    count = 0
    for feat in getattr(part, 'features', ()) or ():
        if bool(getattr(feat, 'suppressed', False)):
            continue
        if str(getattr(feat, 'kind', '') or '') in _NON_SOLID_KINDS:
            continue
        count += 1
    return count


def should_route_complex_leaf_to_occ(inst: Any, part: Any) -> bool:
    """True when an opaque assembly leaf exceeds ``ASSEMBLY_OCC_COMPLEXITY_THRESHOLD``."""
    try:
        if float(getattr(inst, 'transparency', 1.0)) < 0.999:
            return False
    except (TypeError, ValueError):
        pass
    if part_solid_feature_count(part) <= ASSEMBLY_OCC_COMPLEXITY_THRESHOLD:
        return False
    return _occ_available_cached()


def has_angled_datum_cut_extrude(part: Any) -> bool:
    """True when ``part`` has an active ``cut_extrude`` on an angled datum plane."""
    features = list(getattr(part, '_features', None) or getattr(part, 'features', ()) or ())
    angled_sketches: set[str] = set()
    for feat in features:
        if bool(getattr(feat, 'suppressed', False)):
            continue
        if str(getattr(feat, 'kind', '') or '') in ('sketch', 'derived_sketch'):
            params = getattr(feat, 'params', None) or {}
            plane = params.get('plane_obj') or params.get('plane')
            if getattr(plane, 'placement', None) is not None:
                sname = str(params.get('name') or getattr(feat, 'name', '') or '')
                if sname:
                    angled_sketches.add(sname)
    if not angled_sketches:
        return False
    for feat in features:
        if bool(getattr(feat, 'suppressed', False)):
            continue
        if str(getattr(feat, 'kind', '') or '') == 'cut_extrude':
            params = getattr(feat, 'params', None) or {}
            if str(params.get('sketch') or '') in angled_sketches:
                return True
    return False


def is_preserved_undrawn_row(
    kind: Any,
    reason: Any,
    *,
    assembly_mode: bool = False,
) -> bool:
    """True for legacy undrawn notices kept even after OCC fallback succeeds.

    In single-part mode (``assembly_mode=False``), preserves
    ``'lines mixed with circles or arcs'`` (``test_gl_extrude_undrawn_profiles``,
    ``test_issue192_stale_occ_notices``) and ``'angled datum plane'`` for
    non-``cut_extrude`` features (``test_ui_datum_plane``).

    In assembly mode (``assembly_mode=True``), once an assembly leaf is
    OCC-tessellated (``n_triangles > 0``), ``'lines mixed with circles or arcs'``
    notices for both ``extrude`` and ``cut_extrude`` are cleared (#206).
    """
    txt = str(reason)
    kind_s = str(kind).strip().lower()
    if not assembly_mode and 'lines mixed with circles or arcs' in txt:
        return True
    if 'angled datum plane' in txt and kind_s != 'cut_extrude':
        return True
    return False
