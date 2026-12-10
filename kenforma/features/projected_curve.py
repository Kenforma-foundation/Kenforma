"""
kenforma.features.projected_curve
=================================
Self-registering plugin for ``Part.projected_curve`` (sketch-on-face
projection and two-sketch bi-projection).

Pure Python at module load — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from typing import Optional, Sequence

from kenforma.features.registry import FeatureSpec, register_feature


def _norm_dir3(direction: Optional[Sequence[float]]) -> Optional[list[float]]:
    if direction is None:
        return None
    seq = tuple(float(c) for c in direction)
    if len(seq) != 3 or not all(math.isfinite(c) for c in seq):
        raise ValueError('Part.projected_curve(direction=...) must be a finite 3-vector')
    mag = math.sqrt(seq[0] ** 2 + seq[1] ** 2 + seq[2] ** 2)
    if mag <= 1e-12:
        raise ValueError('Part.projected_curve(direction=...) must be non-zero')
    return [seq[0] / mag, seq[1] / mag, seq[2] / mag]


def projected_curve(
    self,
    sketch,
    target,
    *,
    direction: Optional[Sequence[float]] = None,
    name: Optional[str] = None,
):
    """Project a sketch onto a named face or intersect two extruded sketches.

    Parameters
    ----------
    sketch : Sketch or callable
        Source 2D sketch profile.
    target : NamedFace, str, Sketch, or callable
        Target face identifier (sketch-on-face mode) or second sketch
        (sketch-on-sketch bi-projection mode).
    direction : 3-tuple of float, optional
        Projection direction vector (defaults to the sketch plane normal).
    name : str, optional
        Feature name (defaults to ``ProjectedCurve1``, ...).
    """
    from kenforma.geometry.face import NamedFace
    from kenforma.part import FeatureNode

    sk = self._resolve_sketch(sketch)
    if sk is None:
        raise ValueError('Part.projected_curve requires a valid sketch')
    dir_vec = _norm_dir3(direction)

    mode = 'sketch_on_face'
    target_face_id: Optional[str] = None
    target_sketch_name: Optional[str] = None
    if isinstance(target, NamedFace):
        target_face_id = target.identifier
    elif isinstance(target, str):
        if not target.strip():
            raise ValueError('Part.projected_curve(target=...) must be non-empty')
        target_face_id = target
    else:
        sk2 = self._resolve_sketch(target)
        if sk2 is None:
            raise TypeError(
                'Part.projected_curve(target=...) expects a NamedFace, face '
                'identifier str, or second Sketch'
            )
        mode = 'sketch_on_sketch'
        target_sketch_name = sk2.name

    if name is None:
        existing = sum(1 for f in self._features if f.kind == 'projected_curve')
        feature_name = f'ProjectedCurve{existing + 1}'
    else:
        feature_name = str(name)

    node = FeatureNode(
        name=feature_name,
        kind='projected_curve',
        params={
            'mode': mode,
            'sketch': sk.name,
            'target_face': target_face_id,
            'target_sketch': target_sketch_name,
            'direction': dir_vec,
        },
    )
    return self._register_feature(node)


def propagate_projected_curve(reg, node, part) -> None:
    """Curve feature — does not create solid faces."""
    pass


def _sketch_wire_occ(evaluator, sketch_name: str, node):
    """Build an OCC wire (open or closed) and its plane normal for *sketch_name*."""
    from kenforma.export._step.errors import FeatureBuildError

    sk, plane_obj = evaluator._resolve_sketch({'sketch': sketch_name})
    if sk is None:
        raise FeatureBuildError(
            f"'{node.name}': sketch {sketch_name!r} was not found.",
            feature=node.name,
        )
    normal = getattr(plane_obj, 'normal', None)
    if normal is None:
        plane_enum = getattr(plane_obj, 'plane', None)
        key = getattr(plane_enum, 'value', str(plane_enum))
        normal = {'XY': (0.0, 0.0, 1.0), 'XZ': (0.0, 1.0, 0.0), 'YZ': (1.0, 0.0, 0.0)}.get(
            key, (0.0, 0.0, 1.0)
        )
    else:
        normal = tuple(float(c) for c in normal)
    try:
        wire = evaluator._open_wire(sk, plane_obj, node, role='projected curve')
    except Exception:
        wire = evaluator._sketch_wire(sk, plane_obj, node)
    return wire, normal


def eval_projected_curve(evaluator, node, params, current_solid):
    """Lazy-OCC evaluator for ``kind='projected_curve'``."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.BRepProj import BRepProj_Projection
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Compound, topods
    from OCC.Core.gp import gp_Dir, gp_Trsf, gp_Vec
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform

    from kenforma.export._step.errors import FeatureBuildError

    mode = params.get('mode', 'sketch_on_face')
    wire_a, norm_a = _sketch_wire_occ(evaluator, params['sketch'], node)

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    edge_count = 0

    if mode == 'sketch_on_face':
        if current_solid is None:
            raise FeatureBuildError(
                f"'{node.name}': projected_curve onto a face requires an existing solid.",
                feature=node.name,
            )
        face_id = params['target_face']
        named = evaluator._part.named_face(face_id)
        occ_faces = evaluator._matched_faces_on(
            current_solid, named, node, 'projected_curve')
        d = params.get('direction') or norm_a
        gdir = gp_Dir(float(d[0]), float(d[1]), float(d[2]))
        for face in occ_faces:
            proj = BRepProj_Projection(wire_a, face, gdir)
            if proj.IsDone():
                exp = TopExp_Explorer(proj.Shape(), TopAbs_EDGE)
                while exp.More():
                    builder.Add(compound, topods.Edge(exp.Current()))
                    edge_count += 1
                    exp.Next()
    else:
        wire_b, norm_b = _sketch_wire_occ(evaluator, params['target_sketch'], node)
        span_mm = 1.0e4
        # Center each extrusion symmetrically across the sketch plane
        def _extrude_sym(wire, n):
            trsf = gp_Trsf()
            trsf.SetTranslation(gp_Vec(-0.5 * span_mm * n[0],
                                       -0.5 * span_mm * n[1],
                                       -0.5 * span_mm * n[2]))
            shifted = BRepBuilderAPI_Transform(wire, trsf, True).Shape()
            return BRepPrimAPI_MakePrism(
                shifted, gp_Vec(span_mm * n[0], span_mm * n[1], span_mm * n[2])
            ).Shape()

        surf_a = _extrude_sym(wire_a, norm_a)
        surf_b = _extrude_sym(wire_b, norm_b)
        sec = BRepAlgoAPI_Section(surf_a, surf_b)
        sec.Build()
        if not sec.IsDone():
            raise FeatureBuildError(
                f"'{node.name}': sketch-on-sketch bi-projection failed.",
                feature=node.name,
            )
        exp = TopExp_Explorer(sec.Shape(), TopAbs_EDGE)
        while exp.More():
            builder.Add(compound, topods.Edge(exp.Current()))
            edge_count += 1
            exp.Next()

    if edge_count == 0:
        raise FeatureBuildError(
            f"'{node.name}': projected_curve produced no curve edges on target.",
            feature=node.name,
        )

    curves = getattr(evaluator, '_curve_shapes', None)
    if curves is None:
        curves = {}
        evaluator._curve_shapes = curves
    curves[node.name] = compound
    return current_solid


PROJECTED_CURVE_SPEC = register_feature(FeatureSpec(
    kind='projected_curve',
    part_method='projected_curve',
    part_builder=projected_curve,
    propagate=propagate_projected_curve,
    occ_eval='kenforma.features.projected_curve:eval_projected_curve',
    format_spec_shipped=True,
))
