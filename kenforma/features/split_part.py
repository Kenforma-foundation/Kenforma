"""
kenforma.features.split_part
============================
Self-registering plugin for ``Part.split_part`` — splits the active solid
along a plane into ``keep='both'|'positive'|'negative'`` child bodies.

Pure Python at module load — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from typing import Optional

import pint

from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.units import meter


_VALID_KEEP = frozenset({'both', 'positive', 'negative'})


def extract_plane_frame_si(plane, *, method: str) -> tuple[list[float], list[float]]:
    """Return ``(origin_si, unit_normal)`` for a ReferencePlane or ``(origin, normal)``."""
    if hasattr(plane, 'origin') and hasattr(plane, 'normal'):
        orig = [float(c) for c in plane.origin]
        n = [float(c) for c in plane.normal]
    elif getattr(plane, 'plane', None) is not None and hasattr(plane, 'offset'):
        key = getattr(plane.plane, 'value', str(plane.plane))
        nmap = {'XY': [0.0, 0.0, 1.0], 'XZ': [0.0, 1.0, 0.0], 'YZ': [1.0, 0.0, 0.0]}
        if key not in nmap:
            raise ValueError(f'{method}: unsupported plane {key!r}')
        n = list(nmap[key])
        if getattr(plane, 'flipped', False):
            n = [-c for c in n]
        off = float(getattr(plane, 'offset', 0.0) or 0.0)
        orig = [off * c for c in n]
    elif isinstance(plane, (tuple, list)) and len(plane) == 2:
        orig_raw, norm_raw = plane
        if len(orig_raw) != 3 or len(norm_raw) != 3:
            raise ValueError(f'{method}: plane tuple must be ((x,y,z), (nx,ny,nz))')
        orig = []
        for i, c in enumerate(orig_raw):
            if not isinstance(c, pint.Quantity):
                raise TypeError(
                    f'{method}: plane origin[{i}] requires a length Quantity, '
                    f'got {type(c).__name__}'
                )
            try:
                orig.append(float(c.to(meter).magnitude))
            except pint.DimensionalityError as exc:
                raise TypeError(
                    f'{method}: plane origin[{i}] requires length dimensionality'
                ) from exc
        n = [float(c) for c in norm_raw]
    else:
        raise TypeError(
            f'{method}: plane must be a ReferencePlane or (origin_qty_3, normal_3)'
        )

    if not all(math.isfinite(c) for c in orig + n):
        raise ValueError(f'{method}: plane origin and normal must be finite')
    mag = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
    if mag <= 1e-12:
        raise ValueError(f'{method}: plane normal must be non-zero')
    return orig, [n[0] / mag, n[1] / mag, n[2] / mag]


def split_part(
    self,
    plane,
    *,
    keep: str = 'both',
    name: Optional[str] = None,
):
    """Split the active solid along *plane* into child bodies.

    Parameters
    ----------
    plane : ReferencePlane or (origin_qty_3, normal_3)
        Splitting plane.
    keep : {'both', 'positive', 'negative'}
        Which half(ves) to retain relative to the plane normal.
    name : str, optional
        Feature name (defaults to ``SplitPart1``, ...).
    """
    from kenforma.part import FeatureNode

    if keep not in _VALID_KEEP:
        raise ValueError(
            f"Part.split_part(keep=...) must be one of {sorted(_VALID_KEEP)}, "
            f"got {keep!r}"
        )
    origin_si, normal = extract_plane_frame_si(plane, method='Part.split_part')

    if name is None:
        existing = sum(1 for f in self._features if f.kind == 'split_part')
        feature_name = f'SplitPart{existing + 1}'
    else:
        feature_name = str(name)

    node = FeatureNode(
        name=feature_name,
        kind='split_part',
        params={
            'plane_origin_si': origin_si,
            'plane_normal': normal,
            'keep': str(keep),
        },
    )
    return self._register_feature(node)


def propagate_split_part(reg, node, part) -> None:
    """Register split child body anchors ``<stem>.body_0`` (and ``.body_1``)."""
    from kenforma.geometry._propagation import _add, _stem

    stem = _stem(node)
    keep = (node.params or {}).get('keep', 'both')
    _add(reg, f'{stem}.body_0', node.name)
    if keep == 'both':
        _add(reg, f'{stem}.body_1', node.name)


def _shape_volume_mm3(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def eval_split_part(evaluator, node, params, current_solid):
    """Lazy-OCC evaluator splitting *current_solid* by half-space intersection."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt, gp_Trsf

    from kenforma.export._step.errors import FeatureBuildError

    if current_solid is None:
        raise FeatureBuildError(
            f"'{node.name}': split_part requires an existing solid.",
            feature=node.name,
        )

    bbox = Bnd_Box()
    brepbndlib.Add(current_solid, bbox)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    diag = math.sqrt((xmax - xmin) ** 2 + (ymax - ymin) ** 2 + (zmax - zmin) ** 2)
    span = max(diag * 4.0, 1000.0)

    orig = params['plane_origin_si']
    norm = params['plane_normal']
    ax3 = gp_Ax3(
        gp_Pnt(orig[0] * 1000.0, orig[1] * 1000.0, orig[2] * 1000.0),
        gp_Dir(norm[0], norm[1], norm[2]),
    )
    trsf = gp_Trsf()
    trsf.SetTransformation(ax3)
    trsf.Invert()

    pos_box_local = BRepPrimAPI_MakeBox(
        gp_Pnt(-span, -span, 0.0), gp_Pnt(span, span, span)
    ).Shape()
    neg_box_local = BRepPrimAPI_MakeBox(
        gp_Pnt(-span, -span, -span), gp_Pnt(span, span, 0.0)
    ).Shape()
    pos_box = BRepBuilderAPI_Transform(pos_box_local, trsf, True).Shape()
    neg_box = BRepBuilderAPI_Transform(neg_box_local, trsf, True).Shape()

    keep = params.get('keep', 'both')

    def _clip(box, label):
        op = BRepAlgoAPI_Common(current_solid, box)
        op.Build()
        if not op.IsDone():
            raise FeatureBuildError(
                f"'{node.name}': split_part boolean failed for {label} half.",
                feature=node.name,
            )
        shp = op.Shape()
        if _shape_volume_mm3(shp) <= 1e-6:
            raise FeatureBuildError(
                f"'{node.name}': split plane does not intersect solid on {label} side.",
                feature=node.name,
            )
        if not BRepCheck_Analyzer(shp).IsValid():
            raise FeatureBuildError(
                f"'{node.name}': split_part produced an invalid {label} solid.",
                feature=node.name,
            )
        return shp

    if keep == 'positive':
        return _clip(pos_box, 'positive')
    if keep == 'negative':
        return _clip(neg_box, 'negative')

    pos_s = _clip(pos_box, 'positive')
    neg_s = _clip(neg_box, 'negative')
    builder = BRep_Builder()
    comp = TopoDS_Compound()
    builder.MakeCompound(comp)
    builder.Add(comp, pos_s)
    builder.Add(comp, neg_s)

    split_store = getattr(evaluator, '_split_bodies', None)
    if split_store is None:
        split_store = {}
        evaluator._split_bodies = split_store
    split_store[node.name] = {'body_0': pos_s, 'body_1': neg_s}
    return comp


SPLIT_PART_SPEC = register_feature(FeatureSpec(
    kind='split_part',
    part_method='split_part',
    part_builder=split_part,
    propagate=propagate_split_part,
    occ_eval='kenforma.features.split_part:eval_split_part',
    format_spec_shipped=True,
))
