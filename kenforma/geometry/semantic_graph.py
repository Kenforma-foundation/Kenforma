"""
kenforma.geometry.semantic_graph
================================
Versioned semantic graph representation of a Kenforma ``Part`` for
external AI agents (RFC-3 / ``kenforma mcp``).

Extends the pure-Python inspect shape in ``kenforma.ai._inspect`` with:

- ``schema_version: 1``
- Feature DAG nodes (``name``, ``kind``, ``suppressed``, ``frozen``,
  ``parents``, ``params_si``)
- Sketches with entity/constraint summaries plus Jacobian-rank DOF,
  system status, warnings, and conflict errors
- ``FaceRegistry`` lineage (``ACTIVE`` / ``REMOVED`` / ``INTERIOR``,
  aliases, ``created_by``, ``retired_by``, provenance)
- Geometry bounding box and volume, plus optional OCC B-Rep invariant
  checks when ``with_occ=True``

OpenCASCADE is imported lazily inside the ``with_occ=True`` branch only;
importing this module never loads ``OCC``.
"""

from __future__ import annotations

from typing import Any

SCHEMA_VERSION = 1


def _to_si_value(val: Any) -> Any:
    """Convert a feature parameter value into a JSON-safe SI representation."""
    if val is None or isinstance(val, (bool, int, float, str)):
        return val
    # Pint Quantity: duck-type to avoid importing pint on every call.
    if hasattr(val, 'to_base_units') and hasattr(val, 'magnitude'):
        try:
            return float(val.to_base_units().magnitude)
        except Exception:
            return str(val)
    if isinstance(val, (list, tuple)):
        if len(val) > 64:
            return f'<{type(val).__name__} len={len(val)}>'
        return [_to_si_value(x) for x in val]
    if isinstance(val, dict):
        if len(val) > 64:
            return f'<dict len={len(val)}>'
        return {str(k): _to_si_value(v) for k, v in val.items()}
    # NamedFace / FeatureNode / ReferencePlane / etc.
    for attr in ('identifier', 'name'):
        found = getattr(val, attr, None)
        if isinstance(found, str) and found:
            return found
    return str(val)


def _feature_parents(node: Any, known_names: set[str]) -> list[str]:
    """Collect deduplicated parent feature names for a feature DAG node."""
    parents: list[str] = []

    def _add(candidate: Any) -> None:
        if isinstance(candidate, str):
            stem = candidate.split('.', 1)[0]
            if stem in known_names and stem != node.name and stem not in parents:
                parents.append(stem)
        else:
            name = getattr(candidate, 'name', None)
            if isinstance(name, str) and name in known_names and name != node.name:
                if name not in parents:
                    parents.append(name)

    _add(getattr(node, 'parent', None))
    _add(getattr(node, 'plane_source_face', None))

    params = getattr(node, 'params', None) or {}
    for key in (
        'sketch',
        'sketch_start',
        'sketch_end',
        'path_feature',
        'spine',
        'base',
        'tool',
        'feature',
        'selector',
        'plane',
        'source_face',
    ):
        val = params.get(key)
        if val is not None:
            if isinstance(val, (list, tuple)):
                for item in val:
                    _add(item)
            else:
                _add(val)

    for key in ('sketches', 'bodies', 'features', 'tools', 'openings', 'edges'):
        vals = params.get(key)
        if isinstance(vals, (list, tuple)):
            for item in vals:
                _add(item)
        elif isinstance(vals, str):
            _add(vals)

    return parents


def _feature_params_si(node: Any) -> dict[str, Any]:
    """Extract JSON-safe SI parameters from a feature node."""
    params = getattr(node, 'params', None) or {}
    out: dict[str, Any] = {}
    for k, v in params.items():
        # Skip raw Sketch objects (represented in the ``sketches`` section).
        if k == 'sketch' and hasattr(v, 'entities'):
            out[k] = getattr(v, 'name', node.name)
            continue
        out[str(k)] = _to_si_value(v)
    return out


def _entity_kind(entity: Any) -> str:
    name = type(entity).__name__
    if name.startswith('Sketch'):
        name = name[len('Sketch'):]
    return name.lower() or 'entity'


def _sketch_diagnostics(sketch: Any) -> dict[str, Any]:
    """Compute DOF, ConstraintSystemStatus, warnings, and errors for a sketch."""
    user_points = [n for n in getattr(sketch, '_points', {}) if n != 'origin']
    has_poly = bool(getattr(sketch, '_polylines', {}))
    has_curves = bool(getattr(sketch, '_curves', {}))
    if (
        (has_poly or has_curves)
        and not (has_poly and has_curves)
        and not user_points
        and not getattr(sketch, '_circles', {})
        and not getattr(sketch, '_lines', {})
    ):
        return {
            'dof': 0,
            'system_status': 'well_constrained',
            'fully_defined': True,
            'solved': True,
            'residual': 0.0,
            'warnings': [],
            'errors': [],
        }

    try:
        from kenforma.solver import ConstraintSolver, ConstraintSystemStatus
        from kenforma.solver.solver import entity_dof

        solver = ConstraintSolver()
        result = solver.solve(sketch)
        dof = int(result.dof_after)
        if (
            result.system_status is ConstraintSystemStatus.UNDERCONSTRAINED
            and dof <= 0
        ):
            try:
                report = entity_dof(sketch)
                total = getattr(report, 'total_dof', None)
                if isinstance(total, int) and total >= 0:
                    dof = total
            except Exception:
                pass
        status_val = getattr(result.system_status, 'value', str(result.system_status))
        return {
            'dof': dof,
            'system_status': str(status_val),
            'fully_defined': bool(getattr(result, 'fully_defined', dof == 0)),
            'solved': bool(result.converged),
            'residual': float(result.residual),
            'warnings': list(result.warnings),
            'errors': list(result.errors),
        }
    except Exception as exc:
        return {
            'dof': None,
            'system_status': 'unknown',
            'fully_defined': False,
            'solved': False,
            'residual': None,
            'warnings': [],
            'errors': [f'{type(exc).__name__}: {exc}'],
        }


def _sketch_entry(node: Any) -> dict[str, Any]:
    params = getattr(node, 'params', None) or {}
    sketch = params.get('sketch')
    plane = params.get('plane')
    plane_repr = _to_si_value(plane)
    if sketch is None:
        return {
            'name': node.name,
            'plane': plane_repr,
            'n_entities': 0,
            'entities': [],
            'n_constraints': 0,
            'constraints': [],
            'dof': 0,
            'system_status': 'unknown',
            'fully_defined': False,
            'solved': False,
            'residual': 0.0,
            'warnings': [],
            'errors': [],
        }
    entities = list(getattr(sketch, 'entities', ()))
    constraints = list(getattr(sketch, 'constraints', ()))
    diag = _sketch_diagnostics(sketch)
    return {
        'name': node.name,
        'plane': plane_repr,
        'n_entities': len(entities),
        'entities': [
            {'name': str(getattr(e, 'name', '') or ''), 'kind': _entity_kind(e)}
            for e in entities
        ],
        'n_constraints': len(constraints),
        'constraints': [
            {
                'kind': str(getattr(c, 'kind', '') or ''),
                'entity_a': str(getattr(getattr(c, 'lhs', None), 'name', '') or ''),
                'entity_b': str(getattr(getattr(c, 'rhs', None), 'name', '') or ''),
            }
            for c in constraints
        ],
        **diag,
    }


def _face_entry(face: Any) -> dict[str, Any]:
    status_obj = getattr(face, 'status', None)
    status_str = str(getattr(status_obj, 'value', status_obj) or 'unknown')
    provenance = list(getattr(face, 'provenance', ()) or ())
    retired_by = (
        provenance[-1]
        if status_str != 'active' and len(provenance) > 1
        else None
    )
    return {
        'identifier': str(getattr(face, 'identifier', '')),
        'alias': getattr(face, 'alias', None),
        'display_name': str(getattr(face, 'display_name', '')),
        'status': status_str,
        'created_by': getattr(face, 'created_by', None),
        'retired_by': retired_by,
        'provenance': provenance,
    }


def verify_part_brep(
    part: Any,
    *,
    track_history: bool = False,
    should_cancel: Any = None,
    subdag_cache: Any = True,
) -> dict[str, Any]:
    """Evaluate ``part`` with OpenCASCADE and return B-Rep invariant metrics.

    Lazily imports ``OCC.Core`` and ``FeatureEvaluator``. Never raises for
    missing OCC or build failures — returns ``ok: False`` with a structured
    error code and message. Uses :func:`default_subdag_cache` by default when
    ``track_history=False`` so interactive and MCP rebuilds reuse matching
    feature prefixes in O(1).
    """
    try:
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.ShapeAnalysis import ShapeAnalysis_FreeBounds
        from OCC.Core.TopAbs import (
            TopAbs_EDGE,
            TopAbs_FACE,
            TopAbs_SHELL,
            TopAbs_SOLID,
            TopAbs_VERTEX,
        )
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape
        from OCC.Core.TopExp import topexp
    except ImportError as exc:
        return {
            'ok': False,
            'error_type': 'ExportUnavailableError',
            'error': f'pythonocc-core is required for B-Rep verification: {exc}',
        }

    try:
        from kenforma.export._step.evaluator import FeatureEvaluator

        cache_arg = False if track_history else subdag_cache
        evaluator = FeatureEvaluator(
            part,
            track_history=track_history,
            should_cancel=should_cancel,
            subdag_cache=cache_arg,
        )
        shape, warnings = evaluator.evaluate()
        subdag_resumed_at = int(getattr(evaluator, '_last_subdag_resume_index', -1))
    except Exception as exc:
        return {
            'ok': False,
            'error_type': type(exc).__name__,
            'error': str(exc),
        }

    def _count(shape_obj: Any, shape_type: Any) -> int:
        imap = TopTools_IndexedMapOfShape()
        topexp.MapShapes(shape_obj, shape_type, imap)
        return int(imap.Extent())

    analyzer = BRepCheck_Analyzer(shape)
    is_valid = bool(analyzer.IsValid())

    fb = ShapeAnalysis_FreeBounds(shape)
    free_edges = 0
    exp = TopExp_Explorer(fb.GetOpenWires(), TopAbs_EDGE)
    while exp.More():
        free_edges += 1
        exp.Next()

    vol_props = GProp_GProps()
    brepgprop.VolumeProperties(shape, vol_props)
    volume_mm3 = float(vol_props.Mass())

    area_props = GProp_GProps()
    brepgprop.SurfaceProperties(shape, area_props)
    surface_area_mm2 = float(area_props.Mass())

    n_solids = _count(shape, TopAbs_SOLID)
    n_shells = _count(shape, TopAbs_SHELL)
    n_faces = _count(shape, TopAbs_FACE)
    n_edges = _count(shape, TopAbs_EDGE)
    n_vertices = _count(shape, TopAbs_VERTEX)
    euler_characteristic = n_vertices - n_edges + n_faces

    watertight = free_edges == 0
    ok = is_valid and watertight and n_solids > 0 and volume_mm3 > 0.0

    out: dict[str, Any] = {
        'ok': ok,
        'valid': is_valid,
        'watertight': watertight,
        'free_edges': free_edges,
        'n_solids': n_solids,
        'n_shells': n_shells,
        'n_faces': n_faces,
        'n_edges': n_edges,
        'n_vertices': n_vertices,
        'euler_characteristic': euler_characteristic,
        'volume_mm3': volume_mm3,
        'surface_area_mm2': surface_area_mm2,
        'subdag_resumed_at': subdag_resumed_at,
        'warnings': [str(w) for w in (warnings or ())],
    }

    if track_history and getattr(evaluator, 'lineage', None) is not None:
        lineage = evaluator.lineage
        active_ids = sorted(lineage.active_ids())
        retired_ids = sorted(lineage.retired_ids())
        out['history_lineage'] = {
            'n_active_ids': len(active_ids),
            'n_retired_ids': len(retired_ids),
            'active_ids': active_ids,
            'retired_ids': retired_ids,
        }

    return out


def to_semantic_graph(
    part: Any,
    *,
    with_occ: bool = False,
    track_history: bool = False,
    subdag_cache: Any = True,
) -> dict[str, Any]:
    """Build a versioned semantic graph dictionary for ``part``.

    Parameters
    ----------
    part : Part
        The Kenforma ``Part`` to introspect.
    with_occ : bool, default False
        When True, evaluate the B-Rep via OpenCASCADE and attach
        ``geometry['brep_invariants']``.
    track_history : bool, default False
        Forwarded to :func:`verify_part_brep` when ``with_occ=True``.
    subdag_cache : Any, default True
        Forwarded to :func:`verify_part_brep` (defaults to the process-wide
        :func:`default_subdag_cache` when ``track_history=False``).
    """
    features_list = list(getattr(part, 'features', ()) or ())
    known_names = {f.name for f in features_list}

    freeze_idx = -1
    freeze_after = getattr(part, 'freeze_after', None)
    if freeze_after is not None and hasattr(part, '_freeze_through_index'):
        try:
            idx = part._freeze_through_index()
            if idx is not None:
                freeze_idx = int(idx)
        except Exception:
            freeze_idx = -1

    features = [
        {
            'name': node.name,
            'kind': node.kind,
            'suppressed': bool(getattr(node, 'suppressed', False)),
            'frozen': i <= freeze_idx,
            'parents': _feature_parents(node, known_names),
            'params_si': _feature_params_si(node),
        }
        for i, node in enumerate(features_list)
    ]

    sketches = [
        _sketch_entry(node)
        for node in features_list
        if node.kind == 'sketch'
    ]

    registry = getattr(part, 'face_registry', None)
    all_faces = list(registry.all_faces()) if registry is not None else []
    faces = [_face_entry(f) for f in all_faces]

    lo, hi = part._unposed_bbox_si()
    dx = float(hi[0] - lo[0])
    dy = float(hi[1] - lo[1])
    dz = float(hi[2] - lo[2])
    aabb_volume_si = dx * dy * dz if (dx > 0.0 and dy > 0.0 and dz > 0.0) else 0.0

    geometry: dict[str, Any] = {
        'bbox_min_si': [float(lo[0]), float(lo[1]), float(lo[2])],
        'bbox_max_si': [float(hi[0]), float(hi[1]), float(hi[2])],
        'aabb_volume_si': aabb_volume_si,
        'volume_kind': 'aabb',
    }
    if with_occ:
        brep = verify_part_brep(
            part,
            track_history=track_history,
            subdag_cache=subdag_cache,
        )
        geometry['brep_invariants'] = brep
        if brep.get('ok'):
            geometry['volume_kind'] = 'brep'
            geometry['brep_volume_mm3'] = brep['volume_mm3']
        if 'history_lineage' in brep:
            geometry['history_lineage'] = brep['history_lineage']

    classification = getattr(part, '_classification', None)
    cls_str = str(getattr(classification, 'value', classification) or 'UNCONTROLLED')
    material = getattr(part, 'material', None) or getattr(part, '_material', None)
    units = getattr(part, 'units', None) or getattr(part, '_units', None)

    return {
        'schema_version': SCHEMA_VERSION,
        'target_kind': 'part',
        'part': {
            'name': str(getattr(part, 'name', '') or getattr(part, '_name', '')),
            'units': str(units) if units is not None else '',
            'material': str(getattr(material, 'name', material or '')),
            'classification': cls_str,
            'freeze_after': freeze_after,
        },
        'n_features': len(features),
        'features': features,
        'sketches': sketches,
        'n_faces': len(faces),
        'faces': faces,
        'geometry': geometry,
    }
