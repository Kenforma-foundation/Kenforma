"""
kenforma.features.scale
=======================
Self-registering plugin for ``kind='scale'`` (``Part.scale``).

Pure Python at module load time — zero OCC, PyQt6, or OpenGL imports.
``eval_scale`` lazily imports ``OCC.Core`` only when the STEP/B-Rep
evaluator runs.
"""

from __future__ import annotations

import math
from typing import Optional

from kenforma.features.registry import FeatureSpec, register_feature


def _positive_factor(value, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(
            f'Part.scale: {label} must be a positive number, '
            f'got {type(value).__name__}.'
        )
    fval = float(value)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(
            f'Part.scale: {label} must be finite and > 0, got {value!r}.'
        )
    return fval


def scale(
    self,
    factor: float | None = None,
    *,
    fx: float | None = None,
    fy: float | None = None,
    fz: float | None = None,
    origin: tuple | None = None,
    name: Optional[str] = None,
):
    """Scale the current solid uniformly or non-uniformly about an origin.

    Parameters
    ----------
    factor : float, optional
        Uniform positive scale factor along X, Y, and Z. Mutually
        exclusive with ``fx`` / ``fy`` / ``fz``.
    fx, fy, fz : float, optional
        Per-axis positive scale factors for non-uniform scaling. Any
        omitted axis defaults to ``1.0``.
    origin : tuple[Quantity, Quantity, Quantity], optional
        3-D fixed point for scaling, as explicit length Quantities
        (e.g. ``(0 * mm, 0 * mm, 0 * mm)``). Defaults to the part origin.
    name : str, optional
        Feature name. Auto-generated as ``Scale1`` if omitted.
    """
    from kenforma.part import FeatureNode

    has_axis = any(v is not None for v in (fx, fy, fz))
    if factor is not None and has_axis:
        raise ValueError(
            'Part.scale: pass either uniform factor or per-axis fx/fy/fz, '
            'not both.'
        )
    if factor is None and not has_axis:
        raise ValueError(
            'Part.scale: pass a uniform factor or at least one of fx, fy, fz.'
        )

    if factor is not None:
        s = _positive_factor(factor, 'factor')
        sx = sy = sz = s
        uniform = True
    else:
        sx = 1.0 if fx is None else _positive_factor(fx, 'fx')
        sy = 1.0 if fy is None else _positive_factor(fy, 'fy')
        sz = 1.0 if fz is None else _positive_factor(fz, 'fz')
        uniform = (sx == sy == sz)

    if origin is None:
        origin_si = (0.0, 0.0, 0.0)
    else:
        if not isinstance(origin, (tuple, list)) or len(origin) != 3:
            raise TypeError(
                'Part.scale: origin must be a 3-tuple of length Quantities.'
            )
        origin_si = tuple(
            float(self._to_si_length(c, _method='Part.scale', _arg_name='origin'))
            for c in origin
        )

    feature_name = name or self._next_name('Scale')
    node = FeatureNode(
        name=feature_name,
        kind='scale',
        params={
            'sx': sx,
            'sy': sy,
            'sz': sz,
            'uniform': uniform,
            'origin_si': origin_si,
        },
    )
    return self._register_feature(node)


def propagate_scale(reg, node, part) -> None:
    """Scaling transforms the existing body without adding or removing faces."""
    return None


def eval_scale(evaluator, node, params, current_solid):
    """FeatureSpec ``occ_eval`` entry point for ``kind='scale'``."""
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_GTransform,
        BRepBuilderAPI_Transform,
    )
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.gp import gp_GTrsf, gp_Mat, gp_Pnt, gp_Trsf, gp_XYZ

    from kenforma.export._step.errors import FeatureBuildError

    feat_name = getattr(node, 'name', 'scale')
    if current_solid is None:
        raise FeatureBuildError(
            f"'{feat_name}': scale requires an existing solid body."
        )

    sx = float(params.get('sx', 1.0))
    sy = float(params.get('sy', 1.0))
    sz = float(params.get('sz', 1.0))
    if sx <= 0.0 or sy <= 0.0 or sz <= 0.0:
        raise FeatureBuildError(
            f"'{feat_name}': scale factors must be positive, got ({sx}, {sy}, {sz})."
        )

    ox_si, oy_si, oz_si = params.get('origin_si', (0.0, 0.0, 0.0))
    ox_mm = float(ox_si) * 1000.0
    oy_mm = float(oy_si) * 1000.0
    oz_mm = float(oz_si) * 1000.0

    if bool(params.get('uniform', sx == sy == sz)) and sx == sy == sz:
        trsf = gp_Trsf()
        trsf.SetScale(gp_Pnt(ox_mm, oy_mm, oz_mm), sx)
        builder = BRepBuilderAPI_Transform(current_solid, trsf, True)
        if not builder.IsDone():
            raise FeatureBuildError(
                f"'{feat_name}': uniform scale transform failed."
            )
        result = builder.Shape()
    else:
        gtrsf = gp_GTrsf()
        gtrsf.SetVectorialPart(gp_Mat(
            sx, 0.0, 0.0,
            0.0, sy, 0.0,
            0.0, 0.0, sz,
        ))
        gtrsf.SetTranslationPart(gp_XYZ(
            (1.0 - sx) * ox_mm,
            (1.0 - sy) * oy_mm,
            (1.0 - sz) * oz_mm,
        ))
        builder = BRepBuilderAPI_GTransform(current_solid, gtrsf, True)
        if not builder.IsDone():
            raise FeatureBuildError(
                f"'{feat_name}': non-uniform scale transform failed."
            )
        result = builder.Shape()

    if not BRepCheck_Analyzer(result).IsValid():
        raise FeatureBuildError(
            f"'{feat_name}': scaled solid failed BRepCheck_Analyzer."
        )
    return result


SCALE_SPEC = register_feature(FeatureSpec(
    kind='scale',
    part_method='scale',
    part_builder=scale,
    propagate=propagate_scale,
    occ_eval='kenforma.features.scale:eval_scale',
    format_spec_shipped=True,
    is_body_op=True,
))
