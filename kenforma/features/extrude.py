"""
kenforma.features.extrude
=========================
Self-registering plugin for ``kind='extrude'`` (Monolith Burn-Down Wave 22).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Optional, Union

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode
    from kenforma.sketch import Sketch


def extrude(
    self,
    sketch_or_func: Union['Sketch', Callable],
    depth: Union[float, object] = None,
    direction: str = '+Z',
    symmetric: bool = False,
    depth_1: Optional[object] = None,
    depth_2: Optional[object] = None,
    up_to: Optional[object] = None,
    up_to_vertex: Optional[object] = None,
    up_to_body: Optional[object] = None,
    offset: Optional[object] = None,
    draft: Optional[object] = None,
    draft_dir: str = 'outward',
    thin: bool = False,
    thickness: Optional[object] = None,
    thin_dir: str = 'both',
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Extrude a sketch profile into a solid.

    Supports blind ``depth``, ``symmetric``, asymmetric ``depth_1``/``depth_2``,
    ``up_to``/``up_to_vertex``/``up_to_body`` with optional ``offset``,
    ``draft``/``draft_dir``, and thin-walled ``thin``/``thickness``/``thin_dir``.
    """
    from kenforma.part import (
        EXTRUDE_DEPTH_WITH_DEPTH_1,
        EXTRUDE_DEPTH_WITH_DEPTH_2,
        EXTRUDE_NEGATIVE_DEPTH_1,
        EXTRUDE_NEGATIVE_DEPTH_2,
        EXTRUDE_NONPOSITIVE_TWO_SIDED,
        EXTRUDE_SYMMETRIC_WITH_DEPTH_1,
        EXTRUDE_SYMMETRIC_WITH_DEPTH_2,
        FeatureNode,
    )
    from kenforma.part._extrude_up_to import (
        refuse_up_to_combos,
        resolve_up_to,
    )

    refuse_up_to_combos(
        method='Part.extrude',
        depth=depth,
        depth_1=depth_1,
        depth_2=depth_2,
        up_to=up_to,
        up_to_vertex=up_to_vertex,
        up_to_body=up_to_body,
        offset=offset,
        symmetric=symmetric,
    )
    depth_1_si = (
        self._to_si_length(depth_1, _method='Part.extrude', _arg_name='depth_1')
        if depth_1 is not None else None
    )
    depth_2_si = (
        self._to_si_length(depth_2, _method='Part.extrude', _arg_name='depth_2')
        if depth_2 is not None else None
    )
    if depth_1 is not None or depth_2 is not None:
        if depth is not None and depth_1 is not None:
            raise ValueError(EXTRUDE_DEPTH_WITH_DEPTH_1)
        if depth is not None and depth_2 is not None:
            raise ValueError(EXTRUDE_DEPTH_WITH_DEPTH_2)
        if symmetric and depth_1 is not None:
            raise ValueError(EXTRUDE_SYMMETRIC_WITH_DEPTH_1)
        if symmetric and depth_2 is not None:
            raise ValueError(EXTRUDE_SYMMETRIC_WITH_DEPTH_2)
        if depth_1_si is not None and depth_1_si < 0.0:
            raise ValueError(EXTRUDE_NEGATIVE_DEPTH_1)
        if depth_2_si is not None and depth_2_si < 0.0:
            raise ValueError(EXTRUDE_NEGATIVE_DEPTH_2)
        if float(depth_1_si or 0.0) + float(depth_2_si or 0.0) <= 0.0:
            raise ValueError(EXTRUDE_NONPOSITIVE_TWO_SIDED)

    feature_name = self._name_planar_feature(
        name, 'Boss', sketch_or_func, refs=(sketch_or_func,), verb='extrude')

    sk = self._require_profile(
        self._resolve_sketch(sketch_or_func),
        _method='Part.extrude',
        _arg_name='sketch',
    )

    depth_si = (
        self._to_si_length(depth, _method='Part.extrude', _arg_name='depth')
        if depth is not None else None
    )
    if depth_si is None and (depth_1_si is not None or depth_2_si is not None):
        depth_si = float(depth_1_si or 0.0) + float(depth_2_si or 0.0)

    resolved = resolve_up_to(
        self,
        sk,
        method='Part.extrude',
        direction=direction,
        up_to=up_to,
        up_to_vertex=up_to_vertex,
        up_to_body=up_to_body,
        offset=offset,
    )
    if resolved:
        depth_si = resolved['depth_si']
        up_to = resolved.get('up_to', up_to)

    params = {
        'sketch': sk.name if sk else 'unknown',
        'depth_si': depth_si,
        'direction': direction,
        'symmetric': symmetric,
        'up_to': up_to if not hasattr(up_to, 'identifier') else up_to.identifier,
        'draft_si': (
            self._to_si_angle(draft, _method='Part.extrude', _arg_name='draft')
            if draft else None
        ),
        'draft_dir': draft_dir,
        'thin': thin,
        'thickness_si': (
            self._to_si_length(thickness, _method='Part.extrude', _arg_name='thickness')
            if thickness else None
        ),
        'thin_dir': thin_dir,
    }
    if resolved.get('up_to_vertex') is not None:
        params['up_to_vertex'] = resolved['up_to_vertex']
    if resolved.get('up_to_body') is not None:
        params['up_to_body'] = resolved['up_to_body']
    if 'offset_si' in resolved:
        params['offset_si'] = resolved['offset_si']

    node = FeatureNode(
        name=feature_name,
        kind='extrude',
        params=params,
    )
    if depth_1_si is not None:
        node.params['depth_1_si'] = float(depth_1_si)
    if depth_2_si is not None:
        node.params['depth_2_si'] = float(depth_2_si)
    return self._register_feature(node)


def propagate_extrude_plugin(reg, node, part):
    """Propagate named faces for ``kind='extrude'``."""
    from kenforma.geometry._propagation import propagate_extrude

    return propagate_extrude(reg, node, part)


def eval_extrude(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='extrude'``."""
    new_solid = evaluator._extrude(node, params)
    evaluator._cache_seed_shape(node.name, new_solid, additive=True, node=node)
    return evaluator._fuse(current_solid, new_solid)


EXTRUDE_SPEC = register_feature(FeatureSpec(
    kind='extrude',
    part_method='extrude',
    part_builder=extrude,
    propagate=propagate_extrude_plugin,
    occ_eval='kenforma.features.extrude:eval_extrude',
    format_spec_shipped=True,
    modifies_faces=False,
))
