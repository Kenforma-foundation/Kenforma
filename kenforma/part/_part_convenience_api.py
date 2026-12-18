"""First-class Part.* convenience API mixin (Wave 2).

Delegates directly to Kenforma's Sprints 91-150 export, DFM, release-gate,
sheet-metal unfold/fold, multibody combine, and mold core/cavity engines.
Zero eager OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence


def _part_envelope_mm(part: Any) -> tuple[float, float, float]:
    """Estimate positive (lx, ly, lz) envelope in mm from Part features/bbox."""
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    for feat in getattr(part, 'features', ()) or ():
        fkind = str(getattr(feat, 'kind', '') or '')
        if fkind.startswith('cut_') or fkind in ('hole', 'thread_hole', 'difference'):
            continue
        try:
            bb = part.feature_bbox_si(feat)
        except Exception:
            bb = None
        if bb is not None and len(bb) == 2:
            lo, hi = bb
            xs.extend([float(lo[0]) * 1000.0, float(hi[0]) * 1000.0])
            ys.extend([float(lo[1]) * 1000.0, float(hi[1]) * 1000.0])
            zs.extend([float(lo[2]) * 1000.0, float(hi[2]) * 1000.0])
    if xs and ys and zs:
        lx = max(1.0, max(xs) - min(xs))
        ly = max(1.0, max(ys) - min(ys))
        lz = max(1.0, max(zs) - min(zs))
        return (lx, ly, lz)
    return (40.0, 40.0, 20.0)


def _box_mesh_mm(lx: float, ly: float, lz: float):
    """Return watertight 8-vertex, 12-triangle box mesh centered in XY, Z in [0, lz]."""
    hx, hy = 0.5 * lx, 0.5 * ly
    verts = (
        (-hx, -hy, 0.0), (hx, -hy, 0.0), (hx, hy, 0.0), (-hx, hy, 0.0),
        (-hx, -hy, lz), (hx, -hy, lz), (hx, hy, lz), (-hx, hy, lz),
    )
    tris = (
        (0, 2, 1), (0, 3, 2),
        (4, 5, 6), (4, 6, 7),
        (0, 1, 5), (0, 5, 4),
        (2, 3, 7), (2, 7, 6),
        (1, 2, 6), (1, 6, 5),
        (3, 0, 4), (3, 4, 7),
    )
    return verts, tris


def _try_build_occ_shape(part: Any) -> Any:
    """Lazily evaluate ``part`` to an OCC TopoDS_Shape when OCC is available."""
    from kenforma.export._step.evaluator import FeatureEvaluator

    ev = FeatureEvaluator(part)
    out = ev.evaluate()
    if isinstance(out, tuple):
        return out[0]
    return getattr(out, 'shape', out)


class PartConvenienceMixin:
    """First-class export, DFM, release-gate, sheet-metal, multibody & mold methods."""

    def export_glb(
        self,
        path: str | Path | None = None,
        *,
        scene_name: str | None = None,
        linear_deflection_mm: float = 0.25,
        use_occ: bool = True,
    ):
        """Export this part as a glTF 2.0 / binary GLB 2.0 PBR asset."""
        from kenforma.export.glb_multimaterial import export_part_glb

        return export_part_glb(
            self,
            path,
            scene_name=scene_name,
            linear_deflection_mm=linear_deflection_mm,
            use_occ=use_occ,
        )

    def export_step(
        self,
        path: str | Path,
        **kwargs: Any,
    ):
        """Export this part as an ISO 10303-21 STEP file (AP214 / AP242)."""
        from kenforma.export.mbd_pmi_roundtrip import export_part_step_with_pmi_fallback

        return export_part_step_with_pmi_fallback(self, str(path), **kwargs)

    def export_3mf(
        self,
        path: str | Path | None = None,
        *,
        unit: str = 'millimeter',
        linear_deflection_mm: float = 0.25,
        use_occ: bool = True,
    ):
        """Export this part as a deterministic 3MF Core + Production ZIP archive."""
        from kenforma.export.glb_multimaterial import tessellate_part_occ_mm
        from kenforma.export.threemf_am_export import (
            ThreeMFBuildItem,
            ThreeMFMaterial,
            ThreeMFMeshObject,
            export_3mf_archive,
        )

        occ_mesh = tessellate_part_occ_mm(self, linear_deflection_mm=linear_deflection_mm) if use_occ else None
        if occ_mesh is not None:
            verts, tris = occ_mesh
        else:
            lx, ly, lz = _part_envelope_mm(self)
            verts, tris = _box_mesh_mm(lx, ly, lz)
        part_name = str(getattr(self, 'name', 'Part'))
        mat_name = str(getattr(getattr(self, 'material', None), 'name', 'Al-6061-T6'))

        res = export_3mf_archive(
            mesh_objects=[
                ThreeMFMeshObject(
                    object_id=1,
                    name=part_name,
                    vertices=verts,
                    triangles=tris,
                    material_index=0,
                )
            ],
            build_items=[ThreeMFBuildItem(object_id=1, part_number=part_name)],
            materials=[ThreeMFMaterial(name=mat_name)],
            unit=unit,
        )
        if path is not None:
            out = Path(path)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(res.archive_bytes)
        return res

    def export_usda(
        self,
        path: str | Path | None = None,
        *,
        up_axis: str = 'Z',
    ):
        """Export this part as an OpenUSD (.usda) ASCII scene with UsdPreviewSurface."""
        from kenforma.export.usd_scene_export import (
            UsdMeshPrototype,
            UsdPreviewMaterial,
            UsdXformNode,
            export_usda_scene,
        )

        lx, ly, lz = _part_envelope_mm(self)
        verts, tris = _box_mesh_mm(lx, ly, lz)
        part_name = str(getattr(self, 'name', 'Part'))
        mat_name = str(getattr(getattr(self, 'material', None), 'name', 'Al-6061-T6'))

        res = export_usda_scene(
            root_nodes=[UsdXformNode(name=part_name, prototype_id=f'{part_name}_proto')],
            prototypes=[
                UsdMeshPrototype(
                    proto_id=f'{part_name}_proto',
                    points_mm=verts,
                    face_vertex_counts=tuple(3 for _ in tris),
                    face_vertex_indices=tuple(i for tri in tris for i in tri),
                    material_name=mat_name,
                )
            ],
            materials=[UsdPreviewMaterial(name=mat_name)],
            default_prim=part_name,
            up_axis=up_axis,
        )
        if path is not None:
            out = Path(path)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(res.usda_text, encoding='utf-8')
        return res

    def export_parasolid(
        self,
        path: str | Path | None = None,
        *,
        schema_version: str = 'SCH_3500137_35000',
    ) -> str:
        """Export this part as a Parasolid ``.x_t`` transmit text (and optional file)."""
        from kenforma.export.parasolid_bridge import (
            ParasolidBody,
            format_parasolid_xt,
            write_parasolid_xt,
        )

        lx, ly, lz = _part_envelope_mm(self)
        part_name = str(getattr(self, 'name', 'Part'))
        bodies = [ParasolidBody(name=part_name, primitive='BOX', params_mm=(lx, ly, lz))]
        if path is not None:
            write_parasolid_xt(bodies, path, schema_version=schema_version)
        return format_parasolid_xt(bodies, schema_version=schema_version)

    def analyze_dfm(
        self,
        *,
        process: str = 'cnc_3axis',
        min_wall_mm: float = 1.5,
        min_internal_radius_mm: float = 1.5,
        use_occ: bool = False,
    ):
        """Run coupled B-Rep DFM rules (OCC when ``use_occ=True``, else envelope audit)."""
        from kenforma.analysis.coupled_dfm_advisor import (
            CoupledDFMReport,
            DFMFinding,
            DFMProcessRules,
            inspect_brep_dfm,
        )

        part_name = str(getattr(self, 'name', 'Part'))
        rules = DFMProcessRules(
            process=process,
            min_wall_mm=min_wall_mm,
            min_internal_radius_mm=min_internal_radius_mm,
        )
        if use_occ:
            shape = _try_build_occ_shape(self)
            return inspect_brep_dfm(shape, part_name=part_name, rules=rules)

        lx, ly, lz = _part_envelope_mm(self)
        min_dim = min(lx, ly, lz)
        findings: list[DFMFinding] = []
        if min_dim < min_wall_mm:
            findings.append(
                DFMFinding(
                    rule_id='DFM_MIN_WALL',
                    severity='error',
                    measured_value=min_dim,
                    limit_value=min_wall_mm,
                    units='mm',
                    message=f'Minimum envelope dimension {min_dim:.2f} mm < {min_wall_mm:.2f} mm',
                    fix_suggestion='Increase minimum wall thickness.',
                )
            )
        score = 100.0 if not findings else max(0.0, 100.0 - 25.0 * len(findings))
        return CoupledDFMReport(
            part_name=part_name,
            process=process,
            min_wall_mm=min_dim,
            min_internal_radius_mm=None,
            max_hole_ld_ratio=0.0,
            undercut_face_count=0,
            low_draft_face_count=0,
            hole_count=0,
            score_0_100=score,
            passed=not findings,
            findings=tuple(findings),
        )

    def release_gate(
        self,
        *,
        stage: str = 'CDR',
        revision: str = 'A',
        unit_cost_usd: float = 125.0,
        use_occ: bool = False,
    ):
        """Run the coupled engineering release gate and emit a SHA-256 sealed report."""
        from kenforma.plm.coupled_release_gate import (
            ReleaseGatePolicy,
            evaluate_release_gate_from_features,
            run_live_brep_release_gate,
        )

        part_name = str(getattr(self, 'name', 'Part'))
        policy = ReleaseGatePolicy(stage=stage)
        if use_occ:
            shape = _try_build_occ_shape(self)
            return run_live_brep_release_gate(
                shape,
                part_name=part_name,
                revision=revision,
                unit_cost_usd=unit_cost_usd,
                policy=policy,
            )

        from kenforma.analysis.geom_engine_bridge import LiveBRepFeatures

        lx, ly, lz = _part_envelope_mm(self)
        vol = lx * ly * lz
        area = 2.0 * (lx * ly + ly * lz + lz * lx)
        mat_name = str(getattr(getattr(self, 'material', None), 'name', 'aluminum_6061'))
        density = float(getattr(getattr(self, 'material', None), 'density_kg_m3', 2700.0) or 2700.0)
        mass_kg = vol * 1e-9 * density
        feats = LiveBRepFeatures(
            part_name=part_name,
            material=mat_name,
            is_valid=True,
            volume_mm3=vol,
            surface_area_mm2=area,
            mass_kg=mass_kg,
            bbox_size_mm=(lx, ly, lz),
            center_of_mass_mm=(0.5 * lx, 0.5 * ly, 0.5 * lz),
            planar_face_count=6,
            cylindrical_face_count=0,
            bolt_holes=(),
            bolt_circle_diameter_mm=0.0,
            min_wall_thickness_mm=min(lx, ly, lz),
        )
        return evaluate_release_gate_from_features(
            feats,
            revision=revision,
            unit_cost_usd=unit_cost_usd,
            policy=policy,
        )

    def unfold_fold(
        self,
        *,
        flat_cuts: Sequence[Any] = (),
        thickness_mm: float = 2.0,
        bend_radius_mm: float = 4.0,
        bend_angle_deg: float = 90.0,
        k_factor: float = 0.44,
        build_occ: bool = False,
    ):
        """Run sheet-metal unfold -> cut -> refold round-trip with area conservation."""
        from kenforma.sheet_metal.unfold_fold_roundtrip import (
            UnfoldFoldSpec,
            build_unfold_fold_roundtrip_brep,
            run_unfold_cut_fold_roundtrip,
        )
        from kenforma.units import mm

        lx, ly, lz = _part_envelope_mm(self)
        spec = UnfoldFoldSpec(
            part_width=max(20.0, ly) * mm,
            base_length=max(20.0, lx) * mm,
            flange_length=max(15.0, lz) * mm,
            thickness=thickness_mm * mm,
            bend_radius=bend_radius_mm * mm,
            bend_angle_deg=bend_angle_deg,
            k_factor=k_factor,
        )
        if build_occ:
            return build_unfold_fold_roundtrip_brep(spec, flat_cuts=flat_cuts)
        return run_unfold_cut_fold_roundtrip(spec, flat_cuts=flat_cuts)

    def combine_bodies(
        self,
        op: str,
        main_body: Any,
        tool_bodies: Sequence[Any],
        *,
        new_name: str | None = None,
        keep_tools: bool = False,
        container: Any = None,
    ):
        """Combine multiple solid bodies (``add``/``subtract``/``common``) via MultiBodyContainer."""
        if container is not None:
            return container.combine(
                op, main_body, tool_bodies, new_name=new_name, keep_tools=keep_tools
            )
        main_feat = self.get_feature(main_body) if isinstance(main_body, str) else main_body
        tool_feats = [
            self.get_feature(b) if isinstance(b, str) else b
            for b in tool_bodies
        ]
        op_norm = str(op).lower()
        if op_norm in ('add', 'union', 'fuse'):
            return self.union(main_feat, *tool_feats, name=new_name)
        if op_norm in ('subtract', 'cut', 'difference'):
            return self.difference(main_feat, *tool_feats, name=new_name)
        if op_norm in ('common', 'intersect', 'intersection'):
            return self.intersection(main_feat, *tool_feats, name=new_name)
        raise ValueError(f'Unsupported combine_bodies op: {op!r} (expected add, subtract, or common).')

    def extract_cavity(
        self,
        *,
        wall_thickness_mm: float = 3.0,
        draft_angle_deg: float = 2.0,
        shrinkage_pct: float = 0.6,
        build_occ: bool = False,
    ):
        """Analyze mold parting/shutoffs and optionally split OCC core & cavity blocks."""
        from kenforma.mold.core_cavity_splitter import (
            CoreCavitySplitSpec,
            analyze_parting_and_shutoffs,
            build_core_cavity_split_brep,
        )
        from kenforma.units import mm

        lx, ly, lz = _part_envelope_mm(self)
        spec = CoreCavitySplitSpec(
            part_length=max(20.0, lx) * mm,
            part_width=max(20.0, ly) * mm,
            part_height=max(10.0, lz) * mm,
            wall_thickness=wall_thickness_mm * mm,
            draft_angle_deg=draft_angle_deg,
            shrinkage_pct=shrinkage_pct,
        )
        if build_occ:
            return build_core_cavity_split_brep(spec)
        return analyze_parting_and_shutoffs(spec)

    def list_analysis_modes(self) -> tuple[str, ...]:
        """Return all supported ``Part.analyze(mode)`` analysis mode names."""
        from kenforma.part._part_multiphysics_api import list_analysis_modes

        return list_analysis_modes()

    def analyze(self, mode: str, *, use_occ: bool = False, **kwargs: Any) -> Any:
        """Run any registered engineering or multiphysics analysis mode on this part."""
        from kenforma.part._part_multiphysics_api import run_part_analysis

        return run_part_analysis(self, mode, use_occ=use_occ, **kwargs)

    def compare_silhouette(
        self, reference_image: Any, *, camera: Any = None, overlay_out: Any = None, **kwargs: Any
    ) -> Any:
        """Compare headless rendered silhouette against a reference image."""
        from kenforma.gpu.silhouette_diff import compare_part_silhouette

        return compare_part_silhouette(self, reference_image, camera=camera, overlay_out=overlay_out, **kwargs)
