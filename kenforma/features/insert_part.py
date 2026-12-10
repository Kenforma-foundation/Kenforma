"""
kenforma.features.insert_part
=============================
Self-registering plugin for ``kind='insert_part'``
(``Part.insert_part``).

Inserts a derived base solid from another in-memory ``Part`` or
``.kenforma`` file path, with an optional Pint ``(dx, dy, dz)`` offset
and boolean fuse (``merge=True``) or multi-body compound
(``merge=False``). Pure Python at module load time — zero OCC, PyQt6, or
OpenGL imports.
"""

from __future__ import annotations

import math
from os import PathLike
from typing import Optional

from kenforma.features.registry import FeatureSpec, register_feature


def _parse_offset(part, offset) -> tuple[float, float, float]:
    if offset is None:
        return (0.0, 0.0, 0.0)
    if isinstance(offset, (str, bytes)) or not hasattr(offset, '__iter__'):
        raise TypeError(
            'Part.insert_part: offset must be a 3-tuple of Pint length '
            f'Quantities, got {type(offset).__name__}.'
        )
    elems = list(offset)
    if len(elems) != 3:
        raise ValueError(
            f'Part.insert_part: offset must have 3 elements (dx, dy, dz), got {len(elems)}.'
        )
    dx = part._to_si_length(elems[0], _method='Part.insert_part', _arg_name='offset.x')
    dy = part._to_si_length(elems[1], _method='Part.insert_part', _arg_name='offset.y')
    dz = part._to_si_length(elems[2], _method='Part.insert_part', _arg_name='offset.z')
    vals = (float(dx), float(dy), float(dz))
    if not all(math.isfinite(v) for v in vals):
        raise ValueError('Part.insert_part: offset components must be finite.')
    return vals


def insert_part(
    self,
    source_part_or_path,
    *,
    offset=None,
    merge: bool = False,
    name: Optional[str] = None,
):
    """Insert a derived solid from another ``Part`` or ``.kenforma`` file.

    Parameters
    ----------
    source_part_or_path : Part, str, or os.PathLike
        Source ``Part`` instance or path to a ``.kenforma`` file.
    offset : tuple[Quantity, Quantity, Quantity], optional
        Optional ``(dx, dy, dz)`` translation as explicit Pint length
        Quantities. Bare floats raise ``TypeError``.
    merge : bool, default False
        When ``True`` and an active solid already exists, boolean-fuses
        the inserted solid into it. When ``False``, creates a multi-body
        compound (or becomes the base solid if none exists yet).
    name : str, optional
        Feature name. Auto-generated as ``InsertPart1`` if omitted.
    """
    from kenforma.part import FeatureNode, Part

    if isinstance(source_part_or_path, Part):
        if source_part_or_path is self:
            raise ValueError('Part.insert_part: cannot insert a Part into itself.')
        source_kind = 'part'
        source_part = source_part_or_path
        source_path = None
        source_label = getattr(source_part_or_path, 'name', 'part')
    elif isinstance(source_part_or_path, (str, PathLike)):
        path_str = str(source_part_or_path).strip()
        if not path_str:
            raise ValueError('Part.insert_part: source path cannot be empty.')
        source_kind = 'path'
        source_part = None
        source_path = path_str
        source_label = path_str
    else:
        raise TypeError(
            'Part.insert_part: source_part_or_path must be a Part instance or '
            f'path to a .kenforma file, got {type(source_part_or_path).__name__}.'
        )

    offset_si = _parse_offset(self, offset)
    feature_name = name or self._next_name('InsertPart')
    node = FeatureNode(
        name=feature_name,
        kind='insert_part',
        params={
            'source_kind': source_kind,
            'source_part': source_part,
            'source_path': source_path,
            'source_label': source_label,
            'offset_si': offset_si,
            'merge': bool(merge),
        },
    )
    return self._register_feature(node)


def propagate_insert_part(reg, node, part) -> None:
    """Register ``<stem>.body`` anchor for the inserted derived solid."""
    from kenforma.geometry._propagation import _add, _stem

    _add(reg, f'{_stem(node)}.body', node.name)


def eval_insert_part(evaluator, node, params, current_solid):
    """FeatureSpec ``occ_eval`` entry point for ``kind='insert_part'``."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Trsf, gp_Vec

    from kenforma.export._step.errors import FeatureBuildError
    from kenforma.export._step.evaluator import FeatureEvaluator

    feat_name = getattr(node, 'name', 'insert_part')
    source_kind = params.get('source_kind')
    if source_kind == 'part':
        src_part = params.get('source_part')
        if src_part is None:
            raise FeatureBuildError(
                f"'{feat_name}': insert_part has no source Part reference."
            )
    elif source_kind == 'path':
        from kenforma.runner import KenformaRunner

        src_path = params.get('source_path')
        run_res = KenformaRunner().run(src_path)
        if not run_res.success or run_res.part is None:
            err_msg = '; '.join(run_res.errors) if run_res.errors else 'build failed'
            raise FeatureBuildError(
                f"'{feat_name}': failed to load source part {src_path!r}: {err_msg}"
            )
        src_part = run_res.part
    else:
        raise FeatureBuildError(
            f"'{feat_name}': unknown insert_part source_kind {source_kind!r}."
        )

    src_solid, _warnings = FeatureEvaluator(src_part).evaluate()
    if src_solid is None:
        raise FeatureBuildError(
            f"'{feat_name}': source part produced no solid."
        )

    dx_m, dy_m, dz_m = params.get('offset_si', (0.0, 0.0, 0.0))
    if abs(dx_m) > 1e-12 or abs(dy_m) > 1e-12 or abs(dz_m) > 1e-12:
        trsf = gp_Trsf()
        trsf.SetTranslation(gp_Vec(dx_m * 1000.0, dy_m * 1000.0, dz_m * 1000.0))
        src_solid = BRepBuilderAPI_Transform(src_solid, trsf, True).Shape()

    merge = bool(params.get('merge', False))
    if current_solid is None:
        result = src_solid
    elif merge:
        fuse = BRepAlgoAPI_Fuse(current_solid, src_solid)
        fuse.Build()
        if not fuse.IsDone():
            raise FeatureBuildError(
                f"'{feat_name}': failed to fuse inserted part onto active solid."
            )
        result = fuse.Shape()
    else:
        comp = TopoDS_Compound()
        builder = BRep_Builder()
        builder.MakeCompound(comp)
        builder.Add(comp, current_solid)
        builder.Add(comp, src_solid)
        result = comp

    if not BRepCheck_Analyzer(result).IsValid():
        raise FeatureBuildError(
            f"'{feat_name}': insert_part result failed BRepCheck_Analyzer."
        )
    return result


INSERT_PART_SPEC = register_feature(
    FeatureSpec(
        kind='insert_part',
        part_method='insert_part',
        part_builder=insert_part,
        propagate=propagate_insert_part,
        occ_eval='kenforma.features.insert_part:eval_insert_part',
        format_spec_shipped=True,
        is_body_op=True,
        modifies_faces=True,
    )
)
