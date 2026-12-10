"""
kenforma.features.split_line
============================
Self-registering plugin for ``Part.split_line`` — splits a named face
along a projected sketch or datum plane using OCCT ``BRepFeat_SplitShape``.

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
        raise ValueError('Part.split_line(direction=...) must be a finite 3-vector')
    mag = math.sqrt(seq[0] ** 2 + seq[1] ** 2 + seq[2] ** 2)
    if mag <= 1e-12:
        raise ValueError('Part.split_line(direction=...) must be non-zero')
    return [seq[0] / mag, seq[1] / mag, seq[2] / mag]


def _extract_plane_origin_normal(obj) -> Optional[tuple[list[float], list[float]]]:
    """Return ``(origin_si, unit_normal)`` if *obj* is a ReferencePlane or plane."""
    if hasattr(obj, 'normal') and hasattr(obj, 'origin'):
        return [float(c) for c in obj.origin], _norm_dir3(obj.normal)
    plane_enum = getattr(obj, 'plane', None)
    if plane_enum is not None and hasattr(obj, 'offset'):
        key = getattr(plane_enum, 'value', str(plane_enum))
        normal_map = {
            'XY': [0.0, 0.0, 1.0],
            'XZ': [0.0, 1.0, 0.0],
            'YZ': [1.0, 0.0, 0.0],
        }
        if key in normal_map:
            n = list(normal_map[key])
            if getattr(obj, 'flipped', False):
                n = [-c for c in n]
            off = float(getattr(obj, 'offset', 0.0) or 0.0)
            return [off * c for c in n], n
    return None


def split_line(
    self,
    sketch_or_plane,
    target_face,
    *,
    direction: Optional[Sequence[float]] = None,
    name: Optional[str] = None,
):
    """Split *target_face* along a projected sketch or intersecting plane.

    Parameters
    ----------
    sketch_or_plane : Sketch, callable, or Plane
        Sketch whose profile is projected onto *target_face*, or a datum
        plane intersecting *target_face*.
    target_face : NamedFace or str
        Face to split (e.g. ``'Box.top'``).
    direction : 3-tuple of float, optional
        Projection direction when splitting with a sketch (defaults to
        the sketch plane normal).
    name : str, optional
        Feature name (defaults to ``SplitLine1``, ...).
    """
    from kenforma.geometry.face import NamedFace
    from kenforma.part import FeatureNode

    if isinstance(target_face, NamedFace):
        face_id = target_face.identifier
    elif isinstance(target_face, str) and target_face.strip():
        face_id = target_face
    else:
        raise TypeError('Part.split_line(target_face=...) expects a NamedFace or str')

    dir_vec = _norm_dir3(direction)
    tool_kind = 'sketch'
    sketch_name: Optional[str] = None
    plane_origin_si: Optional[list[float]] = None
    plane_normal: Optional[list[float]] = None

    plane_info = _extract_plane_origin_normal(sketch_or_plane)
    if plane_info is not None:
        tool_kind = 'plane'
        plane_origin_si, plane_normal = plane_info
    else:
        sk = self._resolve_sketch(sketch_or_plane)
        if sk is None:
            raise TypeError(
                'Part.split_line(sketch_or_plane=...) expects a Sketch, '
                'sketch callable, or Plane'
            )
        sketch_name = sk.name

    if name is None:
        existing = sum(1 for f in self._features if f.kind == 'split_line')
        feature_name = f'SplitLine{existing + 1}'
    else:
        feature_name = str(name)

    node = FeatureNode(
        name=feature_name,
        kind='split_line',
        params={
            'tool_kind': tool_kind,
            'sketch': sketch_name,
            'plane_origin_si': plane_origin_si,
            'plane_normal': plane_normal,
            'target_face': face_id,
            'direction': dir_vec,
        },
    )
    return self._register_feature(node)


def propagate_split_line(reg, node, part) -> None:
    """Register the two split child faces ``<stem>.split_0`` and ``<stem>.split_1``."""
    from kenforma.geometry._propagation import _add, _stem

    stem = _stem(node)
    _add(reg, f'{stem}.split_0', node.name)
    _add(reg, f'{stem}.split_1', node.name)


def eval_split_line(evaluator, node, params, current_solid):
    """Lazy-OCC evaluator for ``kind='split_line'``."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepFeat import BRepFeat_SplitShape
    from OCC.Core.BRepProj import BRepProj_Projection
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    from kenforma.export._step.errors import FeatureBuildError

    if current_solid is None:
        raise FeatureBuildError(
            f"'{node.name}': split_line requires an existing solid.",
            feature=node.name,
        )

    face_id = params['target_face']
    named = evaluator._part.named_face(face_id)
    occ_faces = evaluator._matched_faces_on(
        current_solid, named, node, 'split_line')

    tool_kind = params.get('tool_kind', 'sketch')
    splitter = BRepFeat_SplitShape(current_solid)
    added_edges = 0

    if tool_kind == 'plane':
        orig = params['plane_origin_si']
        norm = params['plane_normal']
        pln = gp_Pln(
            gp_Pnt(orig[0] * 1000.0, orig[1] * 1000.0, orig[2] * 1000.0),
            gp_Dir(norm[0], norm[1], norm[2]),
        )
        plane_face = BRepBuilderAPI_MakeFace(pln, -1e4, 1e4, -1e4, 1e4).Face()
        for face in occ_faces:
            sec = BRepAlgoAPI_Section(face, plane_face)
            sec.Build()
            if not sec.IsDone():
                continue
            exp = TopExp_Explorer(sec.Shape(), TopAbs_EDGE)
            while exp.More():
                splitter.Add(topods.Edge(exp.Current()), face)
                added_edges += 1
                exp.Next()
    else:
        from kenforma.features.projected_curve import _sketch_wire_occ

        wire, sk_norm = _sketch_wire_occ(evaluator, params['sketch'], node)
        d = params.get('direction') or sk_norm
        gdir = gp_Dir(float(d[0]), float(d[1]), float(d[2]))
        for face in occ_faces:
            proj = BRepProj_Projection(wire, face, gdir)
            if not proj.IsDone():
                continue
            exp = TopExp_Explorer(proj.Shape(), TopAbs_EDGE)
            while exp.More():
                splitter.Add(topods.Edge(exp.Current()), face)
                added_edges += 1
                exp.Next()

    if added_edges == 0:
        raise FeatureBuildError(
            f"'{node.name}': split_line did not intersect target face {face_id!r}.",
            feature=node.name,
        )

    splitter.Build()
    if not splitter.IsDone():
        raise FeatureBuildError(
            f"'{node.name}': OpenCASCADE BRepFeat_SplitShape failed on {face_id!r}.",
            feature=node.name,
        )
    result = splitter.Shape()
    if not BRepCheck_Analyzer(result).IsValid():
        raise FeatureBuildError(
            f"'{node.name}': split_line produced an invalid solid.",
            feature=node.name,
        )
    return result


SPLIT_LINE_SPEC = register_feature(FeatureSpec(
    kind='split_line',
    part_method='split_line',
    part_builder=split_line,
    propagate=propagate_split_line,
    occ_eval='kenforma.features.split_line:eval_split_line',
    format_spec_shipped=True,
))
