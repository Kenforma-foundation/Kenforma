"""Exploded Assembly -> Multi-Node glTF/GLB & Wavefront OBJ Exporter Bridge.

Combines :mod:`kenforma.assembly.exploded_view` with
:mod:`kenforma.export.gltf` and :mod:`kenforma.export.obj_ply` to export
collision-free exploded assemblies at any ``progress in [0.0, 1.0]``.

Zero OCC, PyQt6, or OpenGL imports at module load (OCC is imported lazily only
when tessellating a Kenforma ``Part`` or ``Assembly``).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from kenforma.assembly.exploded_view import (
    ExplodeStep,
    ExplosionTrail,
    evaluate_exploded_poses,
    generate_auto_explosion,
)
from kenforma.export.gltf import (
    GltfMeshInstance,
    _collect_instances,
    _validate_mesh,
    export_glb,
)
from kenforma.export.obj_ply import export_obj

__all__ = [
    'ExplodedExportResult',
    'VALID_EXPLODED_FORMATS',
    'export_exploded_assembly',
]

VALID_EXPLODED_FORMATS = ('glb', 'obj')


@dataclass(frozen=True)
class ExplodedExportResult:
    """Summary of an exploded assembly ``.glb`` or ``.obj`` export."""

    format: str
    out_path: str
    progress: float
    instance_count: int
    separated_all_pairs: bool
    min_gap_mm: float
    trails: tuple[ExplosionTrail, ...]
    byte_length: int

    def to_dict(self) -> dict[str, Any]:
        return {
            'format': self.format,
            'out_path': self.out_path,
            'progress': round(self.progress, 6),
            'instance_count': self.instance_count,
            'separated_all_pairs': self.separated_all_pairs,
            'min_gap_mm': round(self.min_gap_mm, 4),
            'trails': [t.to_dict() for t in self.trails],
            'byte_length': self.byte_length,
        }


def _coerce_mat4(t: Any) -> np.ndarray:
    if t is None:
        return np.eye(4, dtype=np.float64)
    mat = np.asarray(t, dtype=np.float64)
    if mat.shape != (4, 4) or not np.all(np.isfinite(mat)):
        raise ValueError(f'transform_4x4 must be a finite 4x4 matrix, got {mat.shape}.')
    return mat.copy()


def _world_bbox_mm(verts: np.ndarray, transform_4x4: np.ndarray, coord_to_mm: float) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    v_w = verts.astype(np.float64) @ transform_4x4[:3, :3].T + transform_4x4[:3, 3][None, :]
    v_mm = v_w * coord_to_mm
    lo = np.min(v_mm, axis=0)
    hi = np.max(v_mm, axis=0)
    return (
        (float(lo[0]), float(lo[1]), float(lo[2])),
        (float(hi[0]), float(hi[1]), float(hi[2])),
    )


def export_exploded_assembly(
    target: Any,
    out_path: str | Path,
    fmt: str = 'glb',
    steps: Sequence[ExplodeStep] | None = None,
    progress: float = 1.0,
    primary_axis: Sequence[float] = (0.0, 0.0, 1.0),
    gap_mm: float = 20.0,
    linear_deflection_mm: float = 0.1,
    *,
    allow_itar: bool = False,
) -> ExplodedExportResult:
    """Explode a Kenforma ``Assembly`` or ``GltfMeshInstance`` sequence and export."""
    fmt_norm = str(fmt).strip().lower()
    if fmt_norm not in VALID_EXPLODED_FORMATS:
        raise ValueError(
            f'fmt must be one of {VALID_EXPLODED_FORMATS}, got {fmt!r}.'
        )
    if isinstance(progress, bool) or not isinstance(progress, (int, float)):
        raise TypeError(f'progress must be a float in [0.0, 1.0], got {type(progress).__name__}.')
    prog = float(progress)
    if not math.isfinite(prog) or not (0.0 <= prog <= 1.0):
        raise ValueError(f'progress must lie in [0.0, 1.0], got {progress!r}.')

    is_kenforma_cad = hasattr(target, 'instances') or hasattr(target, 'features')
    export_units = 'm' if (fmt_norm == 'glb' and is_kenforma_cad) else 'mm'
    coord_to_mm = 1000.0 if export_units == 'm' else 1.0

    instances = _collect_instances(
        target,
        deflection_mm=float(linear_deflection_mm),
        units=export_units,
        allow_itar=allow_itar,
    )
    if not instances:
        raise ValueError('target produced zero mesh instances to explode.')

    # Build unique instance names, SI-meter base transforms, and world AABBs (mm)
    seen: dict[str, int] = {}
    unique_names: list[str] = []
    base_transforms_coord: dict[str, np.ndarray] = {}
    base_transforms_m: dict[str, np.ndarray] = {}
    bboxes_mm: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {}

    for inst in instances:
        raw_name = str(inst.name)
        count = seen.get(raw_name, 0)
        seen[raw_name] = count + 1
        uname = raw_name if count == 0 else f'{raw_name}_{count}'
        unique_names.append(uname)

        verts, _ = _validate_mesh(inst.vertices, inst.triangles)
        T_coord = _coerce_mat4(inst.transform_4x4)
        base_transforms_coord[uname] = T_coord
        T_m = T_coord.copy()
        T_m[:3, 3] = T_m[:3, 3] * (coord_to_mm * 1e-3)
        base_transforms_m[uname] = T_m
        bboxes_mm[uname] = _world_bbox_mm(verts, T_coord, coord_to_mm)

    explode_steps: Sequence[ExplodeStep]
    if steps is None:
        explode_steps = generate_auto_explosion(
            bboxes_mm,
            primary_axis=tuple(float(c) for c in primary_axis),
            gap_mm=float(gap_mm),
        )
    else:
        explode_steps = tuple(steps)

    exploded_view = evaluate_exploded_poses(
        base_transforms=base_transforms_m,
        steps=explode_steps,
        progress=prog,
        instance_bboxes_mm=bboxes_mm,
    )

    exploded_instances: list[GltfMeshInstance] = []
    for uname, inst in zip(unique_names, instances):
        delta_m = exploded_view.transforms[uname][:3, 3] - base_transforms_m[uname][:3, 3]
        T_new = base_transforms_coord[uname].copy()
        T_new[:3, 3] = T_new[:3, 3] + delta_m * (1000.0 / coord_to_mm)
        exploded_instances.append(
            GltfMeshInstance(
                name=uname,
                vertices=inst.vertices,
                triangles=inst.triangles,
                color_rgba=inst.color_rgba,
                metallic=inst.metallic,
                roughness=inst.roughness,
                transform_4x4=T_new,
                material_name=inst.material_name,
            )
        )

    out = Path(out_path)
    if fmt_norm == 'glb':
        glb_res = export_glb(exploded_instances, out, allow_itar=allow_itar)
        byte_len = glb_res.byte_count
    else:
        obj_res = export_obj(exploded_instances, out, write_mtl=True, allow_itar=allow_itar)
        byte_len = obj_res.obj_byte_count

    return ExplodedExportResult(
        format=fmt_norm,
        out_path=str(out),
        progress=prog,
        instance_count=len(exploded_instances),
        separated_all_pairs=exploded_view.separated_all_pairs,
        min_gap_mm=exploded_view.min_gap_mm,
        trails=exploded_view.trails,
        byte_length=byte_len,
    )
