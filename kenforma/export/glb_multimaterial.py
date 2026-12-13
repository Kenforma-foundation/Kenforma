"""Multi-material glTF 2.0 / GLB exporter for semantically tagged Sub-D hulls.

Groups subdivided hull faces by semantic ``material_tag`` (e.g. ``glass_lens``,
``obsidian_armor``, ``copper_brass``, ``grille_mesh``) into distinct glTF PBR
material primitives, and transparently falls back to the standard part envelope
GLB export for non-SubD parts.

Zero OCC, PyQt6, or OpenGL imports.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from kenforma.export.gltf_pbr_assembly import (
    AssemblyNodeSpec,
    GltfAssemblyExportResult,
    MeshPrimitiveSpec,
    PBRMaterialSpec,
    export_gltf_pbr_assembly,
)

# Curated automotive/industrial PBR material presets keyed by semantic face tag
_MATERIAL_PRESETS: dict[str, tuple[tuple[float, float, float, float], float, float]] = {
    'glass_lens': ((0.06, 0.08, 0.10, 0.45), 0.10, 0.05),
    'smoked_glass': ((0.05, 0.06, 0.08, 0.40), 0.10, 0.06),
    'headlight_lens': ((0.88, 0.94, 1.00, 0.55), 0.05, 0.04),
    'headlight_pocket': ((0.08, 0.08, 0.10, 1.00), 0.65, 0.35),
    'obsidian_armor': ((0.07, 0.08, 0.09, 1.00), 0.75, 0.28),
    'copper_brass': ((0.80, 0.50, 0.25, 1.00), 0.92, 0.22),
    'grille_mesh': ((0.12, 0.13, 0.14, 1.00), 0.80, 0.42),
    'grille_pocket': ((0.10, 0.11, 0.12, 1.00), 0.78, 0.45),
    'chrome': ((0.92, 0.93, 0.95, 1.00), 0.98, 0.08),
    'carbon_fiber': ((0.14, 0.14, 0.15, 1.00), 0.35, 0.32),
}


def material_pbr_for_tag(tag: str) -> PBRMaterialSpec:
    """Resolve a deterministic ``PBRMaterialSpec`` for a semantic face tag."""
    key = str(tag).strip()
    preset = _MATERIAL_PRESETS.get(key.lower())
    if preset is not None:
        rgba, metallic, roughness = preset
        return PBRMaterialSpec(
            name=key,
            base_color_rgba=rgba,
            metallic_factor=metallic,
            roughness_factor=roughness,
        )
    digest = hashlib.sha256(key.encode('utf-8')).digest()
    r = 0.20 + (digest[0] / 255.0) * 0.65
    g = 0.20 + (digest[1] / 255.0) * 0.65
    b = 0.20 + (digest[2] / 255.0) * 0.65
    return PBRMaterialSpec(
        name=key,
        base_color_rgba=(round(r, 3), round(g, 3), round(b, 3), 1.0),
        metallic_factor=0.60,
        roughness_factor=0.35,
    )


def material_rgb_for_tag(tag: str) -> tuple[float, float, float]:
    """Return ``(r, g, b)`` in ``[0, 1]`` for XCAF / STEP face color registration."""
    rgba = material_pbr_for_tag(tag).base_color_rgba
    return (float(rgba[0]), float(rgba[1]), float(rgba[2]))


def export_subd_multimaterial_glb(
    subd_result: Any,
    *,
    part_name: str = 'SubDHull',
    default_material: str = 'Al-6061-T6',
    scene_name: str | None = None,
    path: str | Path | None = None,
) -> GltfAssemblyExportResult:
    """Export a ``SubDMeshResult`` as a multi-material glTF 2.0 / GLB 2.0 asset."""
    verts_mm = subd_result.vertices * 1000.0
    face_tags: dict[int, str] = dict(getattr(subd_result, 'face_tags', None) or {})

    grouped_tris: dict[str, list[tuple[int, int, int]]] = {}
    for fi, face in enumerate(subd_result.faces):
        if len(face) < 3:
            continue
        tag = str(face_tags.get(fi, default_material))
        bucket = grouped_tris.setdefault(tag, [])
        v0 = int(face[0])
        for i in range(1, len(face) - 1):
            bucket.append((v0, int(face[i]), int(face[i + 1])))

    nodes: list[AssemblyNodeSpec] = []
    meshes: list[MeshPrimitiveSpec] = []
    materials: list[PBRMaterialSpec] = []

    for tag in sorted(grouped_tris.keys()):
        tris = grouped_tris[tag]
        if not tris:
            continue
        remap: dict[int, int] = {}
        local_verts: list[tuple[float, float, float]] = []
        local_indices: list[int] = []
        for a, b, c in tris:
            for gidx in (a, b, c):
                lidx = remap.get(gidx)
                if lidx is None:
                    lidx = len(local_verts)
                    remap[gidx] = lidx
                    p = verts_mm[gidx]
                    local_verts.append((float(p[0]), float(p[1]), float(p[2])))
                local_indices.append(lidx)

        mesh_id = f'{part_name}_{tag}_mesh'
        node_id = f'{part_name}_{tag}'
        nodes.append(AssemblyNodeSpec(node_id=node_id, mesh_id=mesh_id))
        meshes.append(
            MeshPrimitiveSpec(
                mesh_id=mesh_id,
                vertices=tuple(local_verts),
                indices=tuple(local_indices),
                material_name=tag,
            )
        )
        materials.append(material_pbr_for_tag(tag))

    res = export_gltf_pbr_assembly(
        nodes=nodes,
        meshes=meshes,
        materials=materials,
        scene_name=scene_name or part_name,
    )
    if path is not None:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(res.glb_bytes)
    return res


def export_part_glb(
    part: Any,
    path: str | Path | None = None,
    *,
    scene_name: str | None = None,
) -> GltfAssemblyExportResult:
    """Export ``part`` to GLB 2.0, using multi-material Sub-D meshes when present."""
    part_name = str(getattr(part, 'name', 'Part'))
    mat_name = str(getattr(getattr(part, 'material', None), 'name', 'Al-6061-T6'))

    # Prefer live Sub-D hull mesh with semantic material tags when present
    for feat in reversed(list(getattr(part, '_features', ()) or ())):
        if getattr(feat, 'kind', None) == 'subd_hull':
            subd_res = (getattr(feat, 'params', None) or {}).get('subd_result')
            if subd_res is not None and getattr(subd_res, 'faces', None):
                return export_subd_multimaterial_glb(
                    subd_res,
                    part_name=part_name,
                    default_material=mat_name,
                    scene_name=scene_name or part_name,
                    path=path,
                )

    from kenforma.part._part_convenience_api import _box_mesh_mm, _part_envelope_mm

    lx, ly, lz = _part_envelope_mm(part)
    verts, tris = _box_mesh_mm(lx, ly, lz)
    indices = tuple(i for tri in tris for i in tri)
    res = export_gltf_pbr_assembly(
        nodes=[AssemblyNodeSpec(node_id=part_name, mesh_id=f'{part_name}_mesh')],
        meshes=[
            MeshPrimitiveSpec(
                mesh_id=f'{part_name}_mesh',
                vertices=verts,
                indices=indices,
                material_name=mat_name,
            )
        ],
        materials=[PBRMaterialSpec(name=mat_name)],
        scene_name=scene_name or part_name,
    )
    if path is not None:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(res.glb_bytes)
    return res


__all__ = [
    'export_part_glb',
    'export_subd_multimaterial_glb',
    'material_pbr_for_tag',
    'material_rgb_for_tag',
]
