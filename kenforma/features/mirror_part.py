"""
kenforma.features.mirror_part
=============================
Self-registering plugin for ``Part.mirror_part`` — mirrors the active
solid across a plane via OCCT ``gp_Trsf.SetMirror`` with optional boolean
merge (``merge=True``) or multi-body compound output (``merge=False``).

Pure Python at module load — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from typing import Optional

from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.features.split_part import extract_plane_frame_si


def mirror_part(
    self,
    plane,
    *,
    merge: bool = True,
    name: Optional[str] = None,
):
    """Mirror the active solid across *plane*.

    Parameters
    ----------
    plane : ReferencePlane or (origin_qty_3, normal_3)
        Symmetry mirror plane.
    merge : bool
        When True (default), fuse the mirrored body with the original solid.
        When False, return a compound containing both bodies.
    name : str, optional
        Feature name (defaults to ``MirrorPart1``, ...).
    """
    from kenforma.part import FeatureNode

    origin_si, normal = extract_plane_frame_si(plane, method='Part.mirror_part')
    if name is None:
        existing = sum(1 for f in self._features if f.kind == 'mirror_part')
        feature_name = f'MirrorPart{existing + 1}'
    else:
        feature_name = str(name)

    node = FeatureNode(
        name=feature_name,
        kind='mirror_part',
        params={
            'plane_origin_si': origin_si,
            'plane_normal': normal,
            'merge': bool(merge),
        },
    )
    return self._register_feature(node)


def propagate_mirror_part(reg, node, part) -> None:
    """Mirror body operation — host face names survive."""
    pass


def eval_mirror_part(evaluator, node, params, current_solid):
    """Lazy-OCC evaluator mirroring *current_solid* across the plane."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf

    from kenforma.export._step.errors import FeatureBuildError

    if current_solid is None:
        raise FeatureBuildError(
            f"'{node.name}': mirror_part requires an existing solid.",
            feature=node.name,
        )

    orig = params['plane_origin_si']
    norm = params['plane_normal']
    trsf = gp_Trsf()
    trsf.SetMirror(gp_Ax2(
        gp_Pnt(orig[0] * 1000.0, orig[1] * 1000.0, orig[2] * 1000.0),
        gp_Dir(norm[0], norm[1], norm[2]),
    ))
    mirrored = BRepBuilderAPI_Transform(current_solid, trsf, True).Shape()

    if params.get('merge', True):
        fuse = BRepAlgoAPI_Fuse(current_solid, mirrored)
        fuse.Build()
        if not fuse.IsDone():
            raise FeatureBuildError(
                f"'{node.name}': OpenCASCADE fuse failed in mirror_part.",
                feature=node.name,
            )
        result = fuse.Shape()
    else:
        builder = BRep_Builder()
        comp = TopoDS_Compound()
        builder.MakeCompound(comp)
        builder.Add(comp, current_solid)
        builder.Add(comp, mirrored)
        result = comp

    if not BRepCheck_Analyzer(result).IsValid():
        raise FeatureBuildError(
            f"'{node.name}': mirror_part produced an invalid solid.",
            feature=node.name,
        )
    return result


MIRROR_PART_SPEC = register_feature(FeatureSpec(
    kind='mirror_part',
    part_method='mirror_part',
    part_builder=mirror_part,
    propagate=propagate_mirror_part,
    occ_eval='kenforma.features.mirror_part:eval_mirror_part',
    format_spec_shipped=True,
))
