"""
kenforma.features.indent
========================
Self-registering plugin for ``kind='indent'`` (``Part.indent``).

SolidWorks-style solid indent (or cut-indent) of the active body around a
tool solid/feature via OCCT ``BRepOffsetAPI_MakeOffsetShape`` + boolean
``Fuse`` / ``Cut``.

Pure Python at module load time — zero OCC, PyQt6, or OpenGL imports.
``eval_indent`` lazily imports ``OCC.Core`` only when the STEP/B-Rep
evaluator runs.
"""

from __future__ import annotations

import math
from typing import Optional

from kenforma.features.registry import FeatureSpec, register_feature


def indent(
    self,
    tool,
    *,
    thickness,
    clearance=None,
    cut: bool = False,
    name: Optional[str] = None,
):
    """Indent (or cut-indent) the active body around a tool solid or feature.

    Parameters
    ----------
    tool : FeatureNode, str, or Part
        Indenting tool body — either a feature (or feature name) already on
        this part, or a separate ``Part`` whose solid acts as the tool.
    thickness : Quantity
        Positive indent wall thickness (explicit Pint length Quantity,
        e.g. ``2.5 * mm``).
    clearance : Quantity, optional
        Non-negative clearance gap between the tool body and the inner
        indent wall (explicit Pint length Quantity, default ``0 * mm``).
    cut : bool, default False
        When ``False``, adds a pocket wall of ``thickness`` around the
        clearance-offset tool and removes the inner cavity. When ``True``,
        subtracts the clearance-offset tool directly from the target body.
    name : str, optional
        Feature name. Auto-generated as ``Indent1`` if omitted.
    """
    from kenforma.part import FeatureNode, Part

    thickness_si = self._to_si_length(
        thickness, _method='Part.indent', _arg_name='thickness'
    )
    if (
        thickness_si is None
        or not math.isfinite(float(thickness_si))
        or float(thickness_si) <= 0.0
    ):
        raise ValueError(
            f'Part.indent: thickness must be finite and > 0, got {thickness!r}.'
        )

    if clearance is None:
        clearance_si = 0.0
    else:
        cval = self._to_si_length(
            clearance, _method='Part.indent', _arg_name='clearance'
        )
        if cval is None or not math.isfinite(float(cval)) or float(cval) < 0.0:
            raise ValueError(
                f'Part.indent: clearance must be finite and >= 0, got {clearance!r}.'
            )
        clearance_si = float(cval)

    params: dict = {
        'thickness_si': float(thickness_si),
        'clearance_si': clearance_si,
        'cut': bool(cut),
    }

    if isinstance(tool, Part):
        params['tool_kind'] = 'part'
        params['tool_part'] = tool
        params['tool'] = tool.name
    elif isinstance(tool, str):
        feat = self.get_feature(tool)
        if feat is None:
            raise ValueError(
                f'Part.indent: tool feature {tool!r} was not found on this part.'
            )
        params['tool_kind'] = 'feature'
        params['tool'] = feat.name
    elif hasattr(tool, 'name') and isinstance(tool.name, str):
        feat = self.get_feature(tool.name)
        if feat is None:
            raise ValueError(
                f'Part.indent: tool feature {tool.name!r} was not found on this part.'
            )
        params['tool_kind'] = 'feature'
        params['tool'] = feat.name
    else:
        raise TypeError(
            'Part.indent: tool must be a FeatureNode, feature name string, or Part.'
        )

    feature_name = name or self._next_name('Indent')
    node = FeatureNode(
        name=feature_name,
        kind='indent',
        params=params,
    )
    return self._register_feature(node)


def propagate_indent(reg, node, part) -> None:
    """Indent names ``<stem>.inner`` (and ``<stem>.outer`` when ``cut=False``)."""
    from kenforma.geometry._propagation import _add, _stem

    stem = _stem(node)
    _add(reg, f'{stem}.inner', node.name)
    if not bool((node.params or {}).get('cut', False)):
        _add(reg, f'{stem}.outer', node.name)


def _offset_solid_mm(solid, offset_mm: float, feat_name: str):
    """Offset ``solid`` outward by ``offset_mm`` (> 0) via OCCT."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakeOffsetShape

    from kenforma.export._step.errors import FeatureBuildError

    if offset_mm <= 0.0:
        return solid

    off = BRepOffsetAPI_MakeOffsetShape()
    off.PerformBySimple(solid, float(offset_mm))
    if not off.IsDone():
        raise FeatureBuildError(
            f"'{feat_name}': offset of tool body by {offset_mm:.3f} mm failed."
        )
    shape = off.Shape()
    if shape.IsNull() or not BRepCheck_Analyzer(shape).IsValid():
        raise FeatureBuildError(
            f"'{feat_name}': offset tool body failed BRepCheck_Analyzer."
        )
    return shape


def eval_indent(evaluator, node, params, current_solid):
    """FeatureSpec ``occ_eval`` entry point for ``kind='indent'``."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    from kenforma.export._step.errors import FeatureBuildError
    from kenforma.export._step.evaluator import FeatureEvaluator

    feat_name = getattr(node, 'name', 'indent')
    if current_solid is None:
        raise FeatureBuildError(
            f"'{feat_name}': indent requires an existing target solid body."
        )

    thickness_mm = float(params.get('thickness_si', 0.0)) * 1000.0
    clearance_mm = float(params.get('clearance_si', 0.0)) * 1000.0
    cut_mode = bool(params.get('cut', False))
    if thickness_mm <= 0.0:
        raise FeatureBuildError(
            f"'{feat_name}': indent thickness must be positive."
        )

    tool_kind = str(params.get('tool_kind') or 'feature')
    if tool_kind == 'part':
        tool_part = params.get('tool_part')
        if tool_part is None:
            raise FeatureBuildError(
                f"'{feat_name}': tool_part is missing."
            )
        tool_solid, _ = FeatureEvaluator(tool_part).evaluate()
    else:
        tool_name = str(params.get('tool') or '')
        tool_node = evaluator._part.get_feature(tool_name)
        looked = evaluator._lookup_seed(tool_name, tool_node)
        if looked is None:
            raise FeatureBuildError(
                f"'{feat_name}': tool feature {tool_name!r} has no built solid."
            )
        tool_solid, _ = looked

    inner_tool = _offset_solid_mm(tool_solid, clearance_mm, feat_name)

    if cut_mode:
        op = BRepAlgoAPI_Cut(current_solid, inner_tool)
        op.Build()
        if not op.IsDone():
            raise FeatureBuildError(
                f"'{feat_name}': cut-indent boolean subtraction failed."
            )
        result = op.Shape()
    else:
        outer_tool = _offset_solid_mm(
            tool_solid, clearance_mm + thickness_mm, feat_name
        )
        fuse_op = BRepAlgoAPI_Fuse(current_solid, outer_tool)
        fuse_op.Build()
        if not fuse_op.IsDone():
            raise FeatureBuildError(
                f"'{feat_name}': indent outer-wall fuse failed."
            )
        cut_op = BRepAlgoAPI_Cut(fuse_op.Shape(), inner_tool)
        cut_op.Build()
        if not cut_op.IsDone():
            raise FeatureBuildError(
                f"'{feat_name}': indent inner-cavity cut failed."
            )
        result = cut_op.Shape()

    if result.IsNull() or not BRepCheck_Analyzer(result).IsValid():
        raise FeatureBuildError(
            f"'{feat_name}': indented solid failed BRepCheck_Analyzer."
        )

    props = GProp_GProps()
    brepgprop.VolumeProperties(result, props)
    if float(props.Mass()) <= 0.0:
        raise FeatureBuildError(
            f"'{feat_name}': indent produced zero solid volume."
        )
    return result


INDENT_SPEC = register_feature(FeatureSpec(
    kind='indent',
    part_method='indent',
    part_builder=indent,
    propagate=propagate_indent,
    occ_eval='kenforma.features.indent:eval_indent',
    format_spec_shipped=True,
    is_body_op=True,
))
