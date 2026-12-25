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

_MM_TO_M: float = 0.001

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
    """Export a ``SubDMeshResult`` as a multi-material glTF 2.0 / GLB 2.0 asset (metres, Y-up)."""
    verts_m = subd_result.vertices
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
                    p = verts_m[gidx]
                    local_verts.append((float(p[0]), float(p[2]), -float(p[1])))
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


_NON_SOLID_KINDS = frozenset({
    'sketch', 'wrapped_section', 'helix', 'polyline_path', 'sketch_3d',
    'reference_axis', 'reference_point', 'coordinate_system', 'derived_sketch',
    'center_of_mass',
})


def _has_post_subd_solid_ops(part: Any) -> bool:
    """Return True if any solid-modifying feature follows the last ``subd_hull``."""
    feats = list(getattr(part, '_features', ()) or ())
    last_subd_idx = -1
    for i, f in enumerate(feats):
        if getattr(f, 'kind', None) == 'subd_hull':
            last_subd_idx = i
    if last_subd_idx < 0:
        return False
    for f in feats[last_subd_idx + 1 :]:
        if getattr(f, 'kind', None) not in _NON_SOLID_KINDS:
            return True
    return False


def export_occ_brep_multimaterial_glb(
    shape: Any,
    part: Any,
    *,
    part_name: str = 'SubDHull',
    default_material: str = 'Al-6061-T6',
    scene_name: str | None = None,
    path: str | Path | None = None,
    linear_deflection_mm: float = 0.5,
    match_subd_tags: bool = True,
) -> GltfAssemblyExportResult | None:
    """Tessellate a live OCC B-Rep solid/compound into a (multi-material) GLB."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.TopoDS import topods

    BRepMesh_IncrementalMesh(shape, float(linear_deflection_mm), False, 0.5, True)
    if match_subd_tags:
        from kenforma.export._step._eval_subd_hull import match_occ_faces_to_subd_tags

        face_matches = match_occ_faces_to_subd_tags(shape, part)
    else:
        face_matches = []
        exp = TopExp_Explorer(shape, TopAbs_FACE)
        while exp.More():
            face_matches.append((topods.Face(exp.Current()), None, None))
            exp.Next()

    grouped_verts: dict[str, list[tuple[float, float, float]]] = {}
    grouped_indices: dict[str, list[int]] = {}

    for occ_face, _ident, tag in face_matches:
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation(occ_face, loc)
        if tri is None:
            continue
        trsf = loc.Transformation()
        is_rev = occ_face.Orientation() == TopAbs_REVERSED
        mat_tag = str(tag) if tag is not None else default_material
        v_list = grouped_verts.setdefault(mat_tag, [])
        i_list = grouped_indices.setdefault(mat_tag, [])
        base_v = len(v_list)

        n_nodes = tri.NbNodes()
        for ni in range(1, n_nodes + 1):
            p = tri.Node(ni).Transformed(trsf)
            v_list.append((
                float(p.X()) * _MM_TO_M,
                float(p.Z()) * _MM_TO_M,
                -float(p.Y()) * _MM_TO_M,
            ))

        n_tris = tri.NbTriangles()
        for ti in range(1, n_tris + 1):
            t = tri.Triangle(ti)
            n1, n2, n3 = t.Get()
            if is_rev:
                i_list.extend((base_v + n1 - 1, base_v + n3 - 1, base_v + n2 - 1))
            else:
                i_list.extend((base_v + n1 - 1, base_v + n2 - 1, base_v + n3 - 1))

    nodes: list[AssemblyNodeSpec] = []
    meshes: list[MeshPrimitiveSpec] = []
    materials: list[PBRMaterialSpec] = []
    for tag in sorted(grouped_indices.keys()):
        idxs = grouped_indices[tag]
        verts = grouped_verts[tag]
        if not idxs or not verts:
            continue
        mesh_id = f'{part_name}_{tag}_mesh'
        node_id = f'{part_name}_{tag}'
        nodes.append(AssemblyNodeSpec(node_id=node_id, mesh_id=mesh_id))
        meshes.append(
            MeshPrimitiveSpec(
                mesh_id=mesh_id,
                vertices=tuple(verts),
                indices=tuple(idxs),
                material_name=tag,
            )
        )
        materials.append(material_pbr_for_tag(tag))

    if not meshes:
        return None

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


def tessellate_part_occ_mm(
    part: Any,
    *,
    linear_deflection_mm: float = 0.25,
    propagate_build_errors: bool = False,
) -> tuple[tuple[tuple[float, float, float], ...], tuple[tuple[int, int, int], ...]] | None:
    """Tessellate ``part`` via live OCC B-Rep into ``(verts_mm, tris)``, or ``None`` if unavailable."""
    features = list(getattr(part, '_features', ()) or getattr(part, 'features', ()) or ())
    if not features:
        return None
    try:
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopLoc import TopLoc_Location
        from OCC.Core.TopoDS import topods
        from kenforma.export._step.evaluator import FeatureEvaluator

        comp, shapes = FeatureEvaluator(part).evaluate()
        target = comp if comp is not None else (shapes[0] if shapes else None)
        if target is None:
            return None
        BRepMesh_IncrementalMesh(target, float(linear_deflection_mm), False, 0.5, True).Perform()
        verts: list[tuple[float, float, float]] = []
        tris: list[tuple[int, int, int]] = []
        exp = TopExp_Explorer(target, TopAbs_FACE)
        while exp.More():
            face = topods.Face(exp.Current())
            loc = TopLoc_Location()
            tri = BRep_Tool.Triangulation(face, loc)
            if tri is not None and tri.NbNodes() >= 3 and tri.NbTriangles() >= 1:
                trsf = loc.Transformation()
                base = len(verts)
                for i in range(1, tri.NbNodes() + 1):
                    p = tri.Node(i).Transformed(trsf)
                    verts.append((float(p.X()), float(p.Y()), float(p.Z())))
                rev = face.Orientation() == TopAbs_REVERSED
                for t_i in range(1, tri.NbTriangles() + 1):
                    n1, n2, n3 = tri.Triangle(t_i).Get()
                    a, b, c = base + n1 - 1, base + n2 - 1, base + n3 - 1
                    tris.append((a, c, b) if rev else (a, b, c))
            exp.Next()
        return (tuple(verts), tuple(tris)) if verts and tris else None
    except ImportError:
        return None
    except Exception as exc:
        if propagate_build_errors:
            from kenforma.export._step.errors import FeatureBuildError

            if isinstance(exc, FeatureBuildError):
                raise
        return None


def export_part_glb(
    part: Any,
    path: str | Path | None = None,
    *,
    scene_name: str | None = None,
    linear_deflection_mm: float = 0.25,
    use_occ: bool = True,
) -> GltfAssemblyExportResult:
    """Export ``part`` to GLB 2.0, tessellating live OCC B-Rep or Sub-D meshes."""
    part_name = str(getattr(part, 'name', 'Part'))
    mat_name = str(getattr(getattr(part, 'material', None), 'name', 'Al-6061-T6'))
    features = list(getattr(part, '_features', ()) or getattr(part, 'features', ()) or ())

    # Prefer live Sub-D hull mesh (or post-boolean OCC B-Rep when downstream ops exist)
    for feat in reversed(features):
        if getattr(feat, 'kind', None) == 'subd_hull':
            subd_res = (getattr(feat, 'params', None) or {}).get('subd_result')
            if subd_res is not None and getattr(subd_res, 'faces', None):
                if use_occ and _has_post_subd_solid_ops(part):
                    try:
                        from kenforma.export._step.evaluator import FeatureEvaluator

                        _comp, shapes = FeatureEvaluator(part).evaluate()
                        if shapes:
                            brep_res = export_occ_brep_multimaterial_glb(
                                shapes[0],
                                part,
                                part_name=part_name,
                                default_material=mat_name,
                                scene_name=scene_name or part_name,
                                path=path,
                                linear_deflection_mm=linear_deflection_mm,
                                match_subd_tags=True,
                            )
                            if brep_res is not None:
                                return brep_res
                    except ImportError:
                        pass
                return export_subd_multimaterial_glb(
                    subd_res,
                    part_name=part_name,
                    default_material=mat_name,
                    scene_name=scene_name or part_name,
                    path=path,
                )

    # General solid parts (extrude, cut_extrude, revolve, fillet, etc.): tessellate live OCC B-Rep
    if use_occ and features:
        try:
            from kenforma.export._step.evaluator import FeatureEvaluator

            comp, shapes = FeatureEvaluator(part).evaluate()
            target_shape = comp if comp is not None else (shapes[0] if shapes else None)
            if target_shape is not None:
                brep_res = export_occ_brep_multimaterial_glb(
                    target_shape,
                    part,
                    part_name=part_name,
                    default_material=mat_name,
                    scene_name=scene_name or part_name,
                    path=path,
                    linear_deflection_mm=linear_deflection_mm,
                    match_subd_tags=False,
                )
                if brep_res is not None:
                    return brep_res
        except Exception:
            pass

    from kenforma.part._part_convenience_api import _box_mesh_mm, _part_envelope_mm

    lx, ly, lz = _part_envelope_mm(part)
    verts_mm, tris = _box_mesh_mm(lx, ly, lz)
    verts = tuple((x * _MM_TO_M, z * _MM_TO_M, -y * _MM_TO_M) for x, y, z in verts_mm)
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
