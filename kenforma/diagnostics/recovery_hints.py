"""Actionable JSON recovery hints for CAD agents.

Provides structured diagnostic analyzers for fillet radius bounds, boolean/cut
failures, assembly clash penetration + mate residuals, and sketch/unit errors.
All OpenCASCADE imports are strictly lazy.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
import re
from typing import Any

import numpy as np


@dataclass(frozen=True)
class RecoveryHint:
    """One structured, machine-actionable recovery hint for a CAD agent."""

    code: str
    severity: str
    feature: str
    message: str
    suggested_fix: str
    metrics: dict[str, Any] = field(default_factory=dict)
    patch_snippet: str = ''

    def to_dict(self) -> dict[str, Any]:
        return {
            'code': self.code, 'severity': self.severity, 'feature': self.feature,
            'message': self.message, 'suggested_fix': self.suggested_fix,
            'metrics': dict(self.metrics), 'patch_snippet': self.patch_snippet,
        }


@dataclass(frozen=True)
class DiagnosticReport:
    """Aggregated JSON-serializable diagnostic report for a part or assembly."""

    target: str
    ok: bool
    hints: tuple[RecoveryHint, ...] = ()
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            'target': self.target, 'ok': self.ok, 'n_hints': len(self.hints),
            'hints': [h.to_dict() for h in self.hints], 'summary': dict(self.summary),
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, sort_keys=True)


def _qty_to_mm(val: Any) -> float | None:
    if val is None:
        return None
    if hasattr(val, 'to'):
        try:
            return float(val.to('mm').magnitude)
        except Exception:
            pass
    try:
        return float(val) * 1000.0
    except (TypeError, ValueError):
        return None


def _analytic_min_span_mm(part: Any) -> float:
    spans: list[float] = []
    if hasattr(part, 'bbox_si'):
        try:
            lo, hi = part.bbox_si()
            spans.extend(abs(float(hi[i]) - float(lo[i])) * 1000.0 for i in range(3) if abs(float(hi[i]) - float(lo[i])) > 1e-9)
        except Exception:
            pass
    for feat in getattr(part, 'features', ()) or ():
        params = getattr(feat, 'params', {}) or {}
        if getattr(feat, 'kind', None) == 'extrude' and params.get('depth_si') is not None:
            d_mm = abs(float(params['depth_si'])) * 1000.0
            if d_mm > 1e-6:
                spans.append(d_mm)
    return min(spans) if spans else 10.0


def _try_occ_max_fillet_radius_mm(part: Any, feat: Any, hi_mm: float) -> float | None:
    """Binary-search maximum valid fillet radius via live OCC when available."""
    try:
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from kenforma.export._step.evaluator import FeatureEvaluator
    except Exception:
        return None
    params = getattr(feat, 'params', None)
    if not isinstance(params, dict) or 'radius_si' not in params:
        return None
    orig_si = float(params['radius_si'])
    lo, hi, best = 0.05, max(hi_mm, 0.1), None
    try:
        for _ in range(10):
            mid = 0.5 * (lo + hi)
            params['radius_si'] = mid * 1e-3
            try:
                comp, shapes = FeatureEvaluator(part).evaluate()
                target = comp if comp is not None else (shapes[0] if shapes else None)
                if target is not None and bool(BRepCheck_Analyzer(target).IsValid()):
                    best, lo = mid, mid
                else:
                    hi = mid
            except Exception:
                hi = mid
    finally:
        params['radius_si'] = orig_si
    return round(best, 4) if best is not None else None


def probe_max_fillet_radius(
    part: Any, *, feature_name: str | None = None,
    requested_radius_mm: float | None = None, use_occ: bool = False,
) -> RecoveryHint:
    """Estimate maximum safe fillet radius (analytic + optional OCC binary search)."""
    target_feat = next(
        (f for f in (getattr(part, 'features', ()) or ())
         if getattr(f, 'kind', None) in ('fillet', 'fillet_variable', 'fillet_faces')
         and (feature_name is None or getattr(f, 'name', None) == feature_name)),
        None,
    )
    fname = str(getattr(target_feat, 'name', None) or feature_name or 'Fillet')
    params = getattr(target_feat, 'params', {}) or {}
    selector = params.get('selector', 'Block.top')
    if requested_radius_mm is None:
        requested_radius_mm = float(params['radius_si']) * 1000.0 if 'radius_si' in params else (_qty_to_mm(params.get('radius')) or 0.0)

    min_span_mm = _analytic_min_span_mm(part)
    max_valid_mm, probe_mode = round(0.45 * min_span_mm, 4), 'analytic'
    if use_occ and target_feat is not None:
        occ_max = _try_occ_max_fillet_radius_mm(part, target_feat, max(float(requested_radius_mm), min_span_mm))
        if occ_max is not None:
            max_valid_mm, probe_mode = occ_max, 'occ'

    rec_mm = round(max_valid_mm * 0.9, 3)
    sel_expr = f'part.named_face({selector!r})' if isinstance(selector, str) else repr(selector)
    snippet = f'part.fillet({sel_expr}, radius={rec_mm:.3f} * mm, name={fname!r})'
    metrics = {
        'requested_radius_mm': round(float(requested_radius_mm), 4),
        'max_valid_radius_mm': round(float(max_valid_mm), 4),
        'recommended_radius_mm': rec_mm, 'min_span_mm': round(float(min_span_mm), 4), 'probe_mode': probe_mode,
    }
    if float(requested_radius_mm) > max_valid_mm + 1e-6:
        return RecoveryHint(
            code='FILLET_RADIUS_EXCEEDS_MAX', severity='error', feature=fname,
            message=f"Fillet '{fname}' radius {requested_radius_mm:.3f} mm exceeds max valid {max_valid_mm:.3f} mm ({probe_mode}).",
            suggested_fix=f'Reduce fillet radius to <= {rec_mm:.3f} mm.',
            metrics=metrics, patch_snippet=snippet,
        )
    return RecoveryHint(
        code='FILLET_RADIUS_OK', severity='info', feature=fname,
        message=f"Fillet '{fname}' radius {requested_radius_mm:.3f} mm is within max valid {max_valid_mm:.3f} mm ({probe_mode}).",
        suggested_fix='No radius reduction required.',
        metrics=metrics, patch_snippet=snippet,
    )


def _sketch_plane_z_mm(part: Any, sketch_ref: Any) -> float | None:
    if isinstance(sketch_ref, str) and hasattr(part, 'get_feature'):
        try:
            sk_node = part.get_feature(sketch_ref)
            if sk_node is not None and 'plane_offset' in (sk_node.params or {}):
                return float(sk_node.params['plane_offset']) * 1000.0
        except Exception:
            pass
    plane = getattr(sketch_ref, 'plane', None)
    origin = getattr(plane, 'origin', None)
    return float(origin[2]) * 1000.0 if origin is not None else None


def diagnose_boolean_failure(
    part: Any | None = None,
    *,
    error_message: str = '',
    feature_name: str | None = None,
) -> list[RecoveryHint]:
    """Diagnose boolean/cut failures (tangent/coplanar faces or non-overlapping cuts)."""
    hints: list[RecoveryHint] = []
    msg = str(error_message or '')
    low = msg.lower()
    fname = feature_name or ''
    if not fname:
        m = re.search(r"['\"]([A-Za-z0-9_.-]+)['\"]", msg)
        fname = m.group(1) if m else 'Boolean'

    if any(tok in low for tok in ('tangent', 'coplanar', 'bopalgo', 'booleanbuilderror', 'invalid_result')):
        hints.append(RecoveryHint(
            code='BOOLEAN_TANGENT_COPLANAR', severity='error', feature=fname,
            message=f"Boolean '{fname}' failed due to tangent/coplanar operand faces or BOPAlgo invalidity.",
            suggested_fix='Offset one operand or extend the cut profile by 0.10 mm so faces cross cleanly.',
            metrics={'suggested_offset_mm': 0.1},
            patch_snippet='# Extend tool past coplanar face by 0.10 * mm',
        ))

    if any(tok in low for tok in ('removed no material', 'no solid volume', 'empty_result', 'does not reach')):
        hints.append(RecoveryHint(
            code='BOOLEAN_NON_OVERLAPPING_CUT', severity='error', feature=fname,
            message=f"Feature '{fname}' did not intersect the target solid (no material removed or empty volume).",
            suggested_fix='Check sketch plane offset, flip cut direction, or increase cut depth.',
            metrics={'flip_direction': True},
            patch_snippet=f"part.cut_extrude(<sketch>, depth=<depth_mm> * mm, direction='-Z', name={fname!r})",
        ))

    if part is not None and hasattr(part, 'bbox_si'):
        try:
            lo, hi = part.bbox_si()
            z0_mm, z1_mm = float(lo[2]) * 1000.0, float(hi[2]) * 1000.0
        except Exception:
            return hints
        for feat in getattr(part, 'features', ()) or ():
            if getattr(feat, 'kind', None) != 'cut_extrude':
                continue
            params = getattr(feat, 'params', {}) or {}
            depth_si = params.get('depth_si')
            z_plane_mm = _sketch_plane_z_mm(part, params.get('sketch'))
            if depth_si is None or z_plane_mm is None:
                continue
            f_name = str(getattr(feat, 'name', 'Cut'))
            d_mm = abs(float(depth_si)) * 1000.0
            direction = str(params.get('direction', '+Z') or '+Z')
            cut_lo = z_plane_mm - d_mm if direction.startswith('-') else z_plane_mm
            cut_hi = z_plane_mm if direction.startswith('-') else z_plane_mm + d_mm
            if cut_hi < z0_mm - 1e-6 or cut_lo > z1_mm + 1e-6:
                gap_mm = round(max(z0_mm - cut_hi, cut_lo - z1_mm, 0.0), 3)
                need_depth = round(d_mm + gap_mm + 1.0, 3)
                flip_dir = '-Z' if z_plane_mm >= z1_mm else '+Z'
                hints.append(RecoveryHint(
                    code='BOOLEAN_NON_OVERLAPPING_CUT', severity='warning', feature=f_name,
                    message=f"Cut '{f_name}' spans Z=[{cut_lo:.2f}, {cut_hi:.2f}] mm, missing solid Z=[{z0_mm:.2f}, {z1_mm:.2f}] mm by {gap_mm:.3f} mm.",
                    suggested_fix=f'Use direction={flip_dir!r} and depth >= {need_depth:.3f} mm.',
                    metrics={'gap_mm': gap_mm, 'suggested_depth_mm': need_depth, 'suggested_direction': flip_dir},
                    patch_snippet=f'part.cut_extrude(<sketch>, depth={need_depth:.3f} * mm, direction={flip_dir!r}, name={f_name!r})',
                ))
    return hints


def _instance_world_aabb_mm(inst: Any) -> tuple[np.ndarray, np.ndarray] | None:
    part = getattr(inst, 'part', None)
    if part is None or not hasattr(part, 'bbox_si'):
        return None
    try:
        lo, hi = part.bbox_si()
    except Exception:
        return None
    mat = getattr(inst, 'transform', None)
    T = np.eye(4, dtype=np.float64) if mat is None else np.asarray(mat, dtype=np.float64)
    corners = np.array(
        [[x, y, z, 1.0] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])],
        dtype=np.float64,
    )
    world = (corners @ T.T)[:, :3] * 1000.0
    return world.min(axis=0), world.max(axis=0)


def diagnose_assembly_issues(
    assembly: Any,
    *,
    clearance_tol_mm: float = 0.0,
    residual_tol_mm: float = 1e-3,
) -> list[RecoveryHint]:
    """Detect assembly clashes (penetration depth + MTV vector) and mate residuals."""
    hints: list[RecoveryHint] = []
    insts = [i for i in (getattr(assembly, 'instances', ()) or ()) if i is not None and not bool(getattr(i, 'suppressed', False))]
    boxes = [(inst, _instance_world_aabb_mm(inst)) for inst in insts]

    for i in range(len(boxes)):
        inst_a, box_a = boxes[i]
        if box_a is None:
            continue
        for j in range(i + 1, len(boxes)):
            inst_b, box_b = boxes[j]
            if box_b is None:
                continue
            ov = np.minimum(box_a[1], box_b[1]) - np.maximum(box_a[0], box_b[0])
            if np.all(ov > clearance_tol_mm + 1e-6):
                axis = int(np.argmin(ov))
                pen_mm = float(ov[axis])
                sign = 1.0 if (0.5 * (box_b[0][axis] + box_b[1][axis])) >= (0.5 * (box_a[0][axis] + box_a[1][axis])) else -1.0
                sep_dir = [sign if k == axis else 0.0 for k in range(3)]
                shift = [round(sep_dir[k] * pen_mm, 4) for k in range(3)]
                na, nb = str(getattr(inst_a, 'name', f'inst_{i}')), str(getattr(inst_b, 'name', f'inst_{j}'))
                hints.append(RecoveryHint(
                    code='ASSEMBLY_CLASH_PENETRATION', severity='error', feature=f'{na} <-> {nb}',
                    message=f"Instances '{na}' and '{nb}' overlap by {pen_mm:.3f} mm along {('X', 'Y', 'Z')[axis]}.",
                    suggested_fix=f"Translate '{nb}' by ({shift[0]:.3f}, {shift[1]:.3f}, {shift[2]:.3f}) mm.",
                    metrics={'instance_a': na, 'instance_b': nb, 'penetration_mm': round(pen_mm, 4), 'separation_dir': sep_dir, 'translate_mm': shift},
                    patch_snippet=f'{nb}.translate({shift[0]:.3f} * mm, {shift[1]:.3f} * mm, {shift[2]:.3f} * mm)',
                ))

    if hasattr(assembly, 'mate_residuals'):
        try:
            residuals = assembly.mate_residuals() or {}
        except Exception:
            residuals = {}
        for mname, res_m in residuals.items():
            res_mm = abs(float(res_m)) * 1000.0
            if math.isfinite(res_mm) and res_mm > residual_tol_mm:
                hints.append(RecoveryHint(
                    code='ASSEMBLY_MATE_RESIDUAL',
                    severity='error' if res_mm > 0.1 else 'warning',
                    feature=str(mname),
                    message=f"Mate '{mname}' has unresolved residual {res_mm:.4f} mm.",
                    suggested_fix='Verify mate face normals/offsets or add a closer set_pose() seed before solve().',
                    metrics={'residual_mm': round(res_mm, 6), 'residual_m': float(res_m)},
                    patch_snippet=f"# Inspect mate '{mname}' residual ({res_mm:.4f} mm)",
                ))
    return hints


def diagnose_sketch_errors(target: Any = None, *, error_message: str = '') -> list[RecoveryHint]:
    """Identify bare-float unit errors and over/under-constrained sketch diagnostics."""
    hints: list[RecoveryHint] = []
    messages: list[str] = [str(error_message)] if error_message else []
    if target is not None:
        messages.extend(str(e) for e in (getattr(target, 'errors', ()) or ()))
        messages.extend(str(w) for w in (getattr(target, 'warnings', ()) or ()))
        for sr in getattr(target, 'sketch_results', ()) or ():
            sk_name = str(getattr(sr, 'name', 'sketch'))
            messages.extend(f'{sk_name}: {e}' for e in (getattr(sr, 'errors', ()) or ()))
            messages.extend(f'{sk_name}: {w}' for w in (getattr(sr, 'warnings', ()) or ()))

    seen: set[tuple[str, str]] = set()
    unit_tokens = ('requires length quantities', 'requires a length quantity', 'expected quantity', 'bare number', 'pint.quantity')
    for msg in messages:
        low = msg.lower()
        if any(tok in low for tok in unit_tokens) and ('BARE_FLOAT_UNIT_ERROR', msg) not in seen:
            seen.add(('BARE_FLOAT_UNIT_ERROR', msg))
            hints.append(RecoveryHint(
                code='BARE_FLOAT_UNIT_ERROR', severity='error', feature='units', message=msg,
                suggested_fix='Multiply every length/angle literal by a Pint unit (e.g. `10.0 * mm` or `45 * degree`).',
                metrics={'requires_pint_unit': True},
                patch_snippet='from kenforma.units import mm, degree  # use e.g. 10.0 * mm',
            ))
        elif ('overconstrained' in low or 'conflicting constraints' in low) and ('SKETCH_OVERCONSTRAINED', msg) not in seen:
            seen.add(('SKETCH_OVERCONSTRAINED', msg))
            m_red = re.search(r'estimated\s+(\d+)\s+redundant', low)
            n_red = int(m_red.group(1)) if m_red else 1
            hints.append(RecoveryHint(
                code='SKETCH_OVERCONSTRAINED', severity='error', feature='sketch', message=msg,
                suggested_fix=f'Remove {n_red} redundant or conflicting constraint(s) from sk.constrain(...).',
                metrics={'estimated_redundant': n_red},
                patch_snippet='# Delete the conflicting length/distance/horizontal/vertical constraint',
            ))
        elif ('degree(s) of freedom remaining' in low or 'underconstrained' in low) and ('SKETCH_UNDERCONSTRAINED', msg) not in seen:
            seen.add(('SKETCH_UNDERCONSTRAINED', msg))
            m_dof = re.search(r'(\d+)\s+degree', low)
            dof = int(m_dof.group(1)) if m_dof else 1
            hints.append(RecoveryHint(
                code='SKETCH_UNDERCONSTRAINED', severity='warning', feature='sketch', message=msg,
                suggested_fix=f'Add {dof} constraint(s) (e.g. sk.coincident(p0, sk.origin), sk.length(...) == ...) or use sk.polyline(...).',
                metrics={'dof': dof},
                patch_snippet='sk.constrain(sk.coincident(p0, sk.origin), sk.length(l1) == width)',
            ))
    return hints


def diagnose_part_source(source: str, *, use_occ: bool = False) -> DiagnosticReport:
    """Run a .kenforma part source string and return structured recovery hints."""
    from kenforma.runner import KenformaRunner

    res = KenformaRunner().run_source(source)
    hints = diagnose_sketch_errors(res)
    joined_err = '\n'.join(str(e) for e in (res.errors or ()))
    if joined_err:
        hints.extend(diagnose_boolean_failure(res.part, error_message=joined_err))
    if res.part is not None:
        hints.extend(diagnose_boolean_failure(res.part))
        for feat in getattr(res.part, 'features', ()) or ():
            if getattr(feat, 'kind', None) in ('fillet', 'fillet_variable', 'fillet_faces'):
                fh = probe_max_fillet_radius(res.part, feature_name=feat.name, use_occ=use_occ)
                if fh.severity != 'info':
                    hints.append(fh)
    if not res.success and not hints:
        hints.append(RecoveryHint(
            code='PART_RUN_ERROR', severity='error', feature='part',
            message=joined_err or 'Part failed to execute.',
            suggested_fix='Inspect the reported traceback and verify unit quantities and feature references.',
            metrics={'n_errors': len(res.errors or ())},
        ))
    ok = bool(res.success) and not any(h.severity == 'error' for h in hints)
    return DiagnosticReport(
        target=getattr(res.part, 'name', 'part') if res.part is not None else 'part',
        ok=ok, hints=tuple(hints),
        summary={'success': bool(res.success), 'n_errors': len(res.errors or ()), 'n_warnings': len(res.warnings or ())},
    )


def diagnose_assembly_source(source: str) -> DiagnosticReport:
    """Run a .kenforma assembly source string and return clash/mate recovery hints."""
    from kenforma.runner import KenformaRunner

    res = KenformaRunner().run_source(source)
    hints = diagnose_sketch_errors(res)
    if res.assembly is not None:
        hints.extend(diagnose_assembly_issues(res.assembly))
    joined_err = '\n'.join(str(e) for e in (res.errors or ()))
    if not res.success and not hints:
        hints.append(RecoveryHint(
            code='ASSEMBLY_RUN_ERROR', severity='error', feature='assembly',
            message=joined_err or 'Assembly failed to execute.',
            suggested_fix='Verify child part paths, named face references, and mate definitions.',
            metrics={'n_errors': len(res.errors or ())},
        ))
    ok = bool(res.success) and not any(h.severity == 'error' for h in hints)
    return DiagnosticReport(
        target=getattr(res.assembly, 'name', 'assembly') if res.assembly is not None else 'assembly',
        ok=ok, hints=tuple(hints),
        summary={
            'success': bool(res.success),
            'n_instances': len(getattr(res.assembly, 'instances', ()) or ()) if res.assembly else 0,
            'n_errors': len(res.errors or ()),
        },
    )
