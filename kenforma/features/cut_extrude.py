"""
kenforma.features.cut_extrude
=============================
Self-registering plugin for ``kind='cut_extrude'`` (Monolith Burn-Down Wave 22).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Optional, Union

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode
    from kenforma.sketch import Sketch


def _normalize_cut_direction(direction: object) -> str:
    """Validate and normalize ``Part.cut_extrude(direction=...)``.

    Accepts axis strings (``'+Z'``, ``'-Z'``, ``'+X'``, ``'-X'``, ``'+Y'``,
    ``'-Y'``), plane-normal sign strings (``'+normal'``, ``'-normal'``,
    ``'normal'``, ``'+1'``, ``'-1'``, ``'1'``), or numeric signs ``1`` / ``-1``.
    Refuses booleans, zero, or unrecognized values with ``ValueError``.
    """
    from kenforma.geometry._propagation import parse_axis_string

    if isinstance(direction, bool):
        raise ValueError(
            f"Part.cut_extrude(direction=...) got invalid direction {direction!r}; "
            "expected an axis string ('+Z', '-Z', '+X', '-X', '+Y', '-Y'), "
            "'+normal'/'-normal', or 1/-1."
        )
    if isinstance(direction, (int, float)):
        if direction == 1:
            return '+normal'
        if direction == -1:
            return '-normal'
        raise ValueError(
            f"Part.cut_extrude(direction=...) got invalid numeric direction {direction!r}; "
            "expected 1 or -1 (or an axis string like '-Z')."
        )
    if isinstance(direction, str):
        key = direction.strip().lower()
        if key in ('+1', '1', '+normal', 'normal'):
            return '+normal'
        if key in ('-1', '-normal'):
            return '-normal'
        try:
            parse_axis_string(direction)
        except ValueError as exc:
            raise ValueError(
                f"Part.cut_extrude(direction=...) got invalid direction {direction!r}; "
                "expected an axis string ('+Z', '-Z', '+X', '-X', '+Y', '-Y'), "
                "'+normal'/'-normal', or 1/-1."
            ) from exc
        return direction
    raise ValueError(
        f"Part.cut_extrude(direction=...) got invalid direction {direction!r}; "
        "expected an axis string ('+Z', '-Z', '+X', '-X', '+Y', '-Y'), "
        "'+normal'/'-normal', or 1/-1."
    )


def cut_extrude(
    self,
    sketch_or_func: Union['Sketch', Callable],
    depth: Union[float, object] = None,
    direction: Union[str, int] = '-Z',
    symmetric: bool = False,
    up_to: Optional[object] = None,
    name: Optional[str] = None,
    up_to_vertex: Optional[object] = None,
    up_to_body: Optional[object] = None,
    offset: Optional[object] = None,
    *,
    thin=None,
    draft=None,
    thin_dir: str = 'inward',
    draft_dir: str = 'outward',
) -> 'FeatureNode':
    """Cut (subtractive) extrude. Sugar for extrude + difference.

    Supports blind ``depth``, ``symmetric``, ``up_to``/``up_to_vertex``/
    ``up_to_body`` with optional ``offset``, ``thin`` wall thickness, and
    ``draft`` taper.
    """
    from kenforma.part import CUT_EXTRUDE_THIN_WITH_UP_TO, FeatureNode
    from kenforma.part._cut_extrude import (
        normalize_draft_dir,
        normalize_thin_dir,
        refuse_draft_collapse,
        refuse_draft_ge_90,
        refuse_multi_loop_thin_draft,
        refuse_nonpositive_thin,
        refuse_open_profile_without_thin,
        refuse_thin_draft_needs_closed,
        refuse_thin_ge_half_width,
    )
    from kenforma.part._extrude_up_to import (
        refuse_up_to_combos,
        refuse_zero_depth,
        resolve_up_to,
    )

    direction = _normalize_cut_direction(direction)
    refuse_up_to_combos(
        method='Part.cut_extrude',
        depth=depth,
        up_to=up_to,
        up_to_vertex=up_to_vertex,
        up_to_body=up_to_body,
        offset=offset,
        symmetric=symmetric,
    )
    if thin is not None and (
        up_to is not None
        or up_to_vertex is not None
        or up_to_body is not None
    ):
        raise ValueError(CUT_EXTRUDE_THIN_WITH_UP_TO)
    sk = self._require_profile(
        self._resolve_sketch(sketch_or_func),
        _method='Part.cut_extrude',
        _arg_name='sketch',
    )
    self._refuse_wrapped(
        sketch_or_func,
        feature=name or self._next_auto_name('Cut', sketch_or_func),
        verb='cut_extrude',
    )
    if sk is not None:
        refuse_open_profile_without_thin(sk, thin)
        refuse_multi_loop_thin_draft(sk, thin, draft)
        refuse_thin_draft_needs_closed(sk, thin, draft)
    thin_si = (
        self._to_si_length(thin, _method='Part.cut_extrude', _arg_name='thin')
        if thin is not None else None
    )
    draft_si = (
        self._to_si_angle(draft, _method='Part.cut_extrude', _arg_name='draft')
        if draft is not None else None
    )
    depth_si = (
        self._to_si_length(depth, _method='Part.cut_extrude', _arg_name='depth')
        if depth is not None else None
    )
    refuse_zero_depth(depth_si, method='Part.cut_extrude')
    refuse_nonpositive_thin(thin_si)
    refuse_draft_ge_90(draft_si)
    thin_side = normalize_thin_dir(thin_dir) if thin is not None else None
    draft_side = normalize_draft_dir(draft_dir) if draft is not None else None
    if sk is not None and thin_side is not None:
        refuse_thin_ge_half_width(sk, thin_si, thin_side)
    resolved = resolve_up_to(
        self,
        sk,
        method='Part.cut_extrude',
        direction=direction,
        up_to=up_to,
        up_to_vertex=up_to_vertex,
        up_to_body=up_to_body,
        offset=offset,
    )
    if resolved:
        depth_si = resolved['depth_si']
        up_to = resolved.get('up_to', up_to)
    if sk is not None:
        refuse_draft_collapse(
            sk,
            depth_si,
            draft_si,
            draft_side or 'outward',
            thin_si,
            thin_side or 'inward',
        )

    feature_name = self._name_planar_feature(
        name, 'Cut', sketch_or_func, refs=(sketch_or_func,), verb='cut_extrude')

    params = {
        'sketch': sk.name if sk else 'unknown',
        'depth_si': depth_si,
        'direction': direction,
        'symmetric': bool(symmetric),
        'up_to': up_to if not hasattr(up_to, 'identifier') else up_to.identifier,
    }
    if resolved.get('up_to_vertex') is not None:
        params['up_to_vertex'] = resolved['up_to_vertex']
    if resolved.get('up_to_body') is not None:
        params['up_to_body'] = resolved['up_to_body']
    if 'offset_si' in resolved:
        params['offset_si'] = resolved['offset_si']
    node = FeatureNode(
        name=feature_name,
        kind='cut_extrude',
        params=params,
    )
    if thin_si is not None:
        node.params['thin'] = True
        node.params['thickness_si'] = float(thin_si)
        node.params['thin_dir'] = thin_side
    if draft_si is not None:
        node.params['draft_si'] = float(draft_si)
        node.params['draft_dir'] = draft_side
    return self._register_feature(node)


def propagate_cut_extrude_plugin(reg, node, part):
    """Propagate named faces for ``kind='cut_extrude'``."""
    from kenforma.geometry._propagation import propagate_cut_extrude

    return propagate_cut_extrude(reg, node, part)


def eval_cut_extrude(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='cut_extrude'``."""
    from kenforma.export._step.errors import FeatureBuildError

    if params.get('hole_role') == 'countersink':
        if params.get('symmetric'):
            raise FeatureBuildError(
                f"'{node.name}': a countersink is a one-sided "
                f"cone from the sketch plane. symmetric=True "
                f"is not applied. Drop symmetric, or cut a "
                f"prism instead of a countersink."
            )
        new_solid = evaluator._countersink_cone(node, params)
    else:
        new_solid = evaluator._extrude(node, params)
    evaluator._cache_seed_shape(node.name, new_solid, additive=False, node=node)
    if current_solid is None and evaluator._imported_shapes:
        return evaluator._cut_imported_bodies(node, new_solid)
    cut = evaluator._cut(current_solid, new_solid)
    evaluator._warn_if_cut_removed_nothing(node, current_solid, cut)
    return cut


CUT_EXTRUDE_SPEC = register_feature(FeatureSpec(
    kind='cut_extrude',
    part_method='cut_extrude',
    part_builder=cut_extrude,
    propagate=propagate_cut_extrude_plugin,
    occ_eval='kenforma.features.cut_extrude:eval_cut_extrude',
    format_spec_shipped=True,
    modifies_faces=False,
))
