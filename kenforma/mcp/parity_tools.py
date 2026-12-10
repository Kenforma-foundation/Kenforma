"""Pure-Python sandboxed MCP parity tools (Sprint 16 Track 3).

Exposes three deterministic, zero-OCC MCP tools to external AI agents:
1. ``kenforma_solve_sketch3d`` — runs :class:`Sketch3DConstraintSolver`
2. ``kenforma_run_motion_study`` — runs :class:`MotionStudyEngine`
3. ``kenforma_dfm_audit`` — pure-Python feature-tree DFM audit enforcing
   ``WorkspaceJail`` and ``allow_itar=False``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

PARITY_TOOL_NAMES = (
    'kenforma_solve_sketch3d',
    'kenforma_run_motion_study',
    'kenforma_dfm_audit',
)


def parity_tool_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 3 Sprint 16 parity tools."""
    return [
        {
            'name': 'kenforma_solve_sketch3d',
            'description': (
                'Solve a 3D variational sketch using Sketch3DConstraintSolver '
                'and return converged point coordinates (mm), status, DOF, '
                'residual_norm, and iteration count.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'points': {
                        'type': 'array',
                        'items': {'type': 'object'},
                        'description': 'List of {name, xyz_mm: [x, y, z]} initial 3D points.',
                    },
                    'constraints': {
                        'type': 'array',
                        'items': {'type': 'object'},
                        'description': 'List of 3D constraints (fixed_3d, distance_3d, etc.).',
                    },
                    'max_iter': {'type': 'integer', 'default': 100},
                },
                'required': ['points', 'constraints'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_run_motion_study',
            'description': (
                'Run a pure-Python SE(3) kinematic motion study (MotorDriver + '
                'KinematicCoupling) and return swept envelopes (mm), '
                'min_clearance_mm, has_collision, first_collision_time_s, and sample frames.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'components': {'type': 'array', 'items': {'type': 'object'}},
                    'drivers': {'type': 'array', 'items': {'type': 'object'}},
                    'couplings': {'type': 'array', 'items': {'type': 'object'}},
                    'duration_s': {'type': 'number'},
                    'dt_s': {'type': 'number'},
                    'n_steps': {'type': 'integer', 'default': 21},
                    'ignore_pairs': {'type': 'array', 'items': {'type': 'array'}},
                },
                'required': ['components', 'drivers', 'duration_s'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_dfm_audit',
            'description': (
                'Run a pure-Python DFM feature-tree audit on a workspace-jailed '
                '.kenforma file (enforces WorkspaceJail and allow_itar=False).'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string', 'description': 'Workspace-relative .kenforma path.'},
                    'min_wall_mm': {'type': 'number', 'default': 1.0},
                    'min_fillet_mm': {'type': 'number', 'default': 0.5},
                    'min_hole_diameter_mm': {'type': 'number', 'default': 1.0},
                    'max_aspect_ratio': {'type': 'number', 'default': 10.0},
                },
                'required': ['path'],
                'additionalProperties': False,
            },
        },
    ]


# ---------------------------------------------------------------------------
# 1. kenforma_solve_sketch3d
# ---------------------------------------------------------------------------


def tool_solve_sketch3d(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.color import ColorRegistry
    from kenforma.sketch3d import Sketch3DConstraintSolver, Sketch3DLine, Sketch3DPoint
    from kenforma.units import UnitSystem, mm

    raw_points = args.get('points')
    raw_constraints = args.get('constraints')
    if not isinstance(raw_points, list) or not raw_points:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'points must be a non-empty list.'}
    if not isinstance(raw_constraints, list):
        return {'ok': False, 'error_type': 'ValueError', 'error': 'constraints must be a list.'}

    registry = ColorRegistry()
    units = UnitSystem('mm', 'degree')
    solver = Sketch3DConstraintSolver()
    pts: dict[str, Sketch3DPoint] = {}
    for item in raw_points:
        name = str(item['name'])
        xyz = item['xyz_mm']
        pt = Sketch3DPoint((float(xyz[0]) * mm, float(xyz[1]) * mm, float(xyz[2]) * mm), name, registry, units)
        solver.add_point(pt)
        pts[name] = pt

    def _pt(key: str) -> Sketch3DPoint:
        if key not in pts:
            raise KeyError(f'Unknown 3D point {key!r}')
        return pts[key]

    line_idx = 0

    def _line(pair: Any) -> Sketch3DLine:
        nonlocal line_idx
        line_idx += 1
        return Sketch3DLine(_pt(str(pair[0])), _pt(str(pair[1])), f'line_{line_idx}', registry, units)

    for c in raw_constraints:
        kind = str(c['kind'])
        if kind == 'fixed_3d':
            tgt = c.get('target_xyz_mm')
            tgt_q = None if tgt is None else (float(tgt[0]) * mm, float(tgt[1]) * mm, float(tgt[2]) * mm)
            solver.fixed_3d(_pt(str(c['point'])), tgt_q)
        elif kind == 'coincident_3d':
            solver.coincident_3d(_pt(str(c['p1'])), _pt(str(c['p2'])))
        elif kind == 'distance_3d':
            solver.distance_3d(_pt(str(c['p1'])), _pt(str(c['p2'])), float(c['distance_mm']) * mm)
        elif kind == 'along_x':
            solver.along_x(_pt(str(c['p1'])), _pt(str(c['p2'])))
        elif kind == 'along_y':
            solver.along_y(_pt(str(c['p1'])), _pt(str(c['p2'])))
        elif kind == 'along_z':
            solver.along_z(_pt(str(c['p1'])), _pt(str(c['p2'])))
        elif kind == 'parallel_3d':
            solver.parallel_3d(_line(c['line1']), _line(c['line2']))
        elif kind == 'perpendicular_3d':
            solver.perpendicular_3d(_line(c['line1']), _line(c['line2']))
        elif kind == 'equal_length_3d':
            solver.equal_length_3d(_line(c['line1']), _line(c['line2']))
        elif kind == 'on_plane':
            orig = c['origin_mm']
            orig_q = (float(orig[0]) * mm, float(orig[1]) * mm, float(orig[2]) * mm)
            solver.on_plane(_pt(str(c['point'])), orig_q, [float(v) for v in c['normal']])
        else:
            raise ValueError(f'Unsupported 3D constraint kind {kind!r}')

    res = solver.solve(max_iter=int(args.get('max_iter', 100)))
    points_mm = {
        name: [round(v * 1000.0, 6) for v in xyz]
        for name, xyz in res.solved_points_si.items()
    }
    return {
        'ok': bool(res.converged),
        'converged': bool(res.converged),
        'status': res.status,
        'dof': int(res.dof),
        'residual_norm': float(res.rms_residual),
        'max_residual': float(res.max_residual),
        'iterations': int(res.iterations),
        'points_mm': points_mm,
    }


# ---------------------------------------------------------------------------
# 2. kenforma_run_motion_study
# ---------------------------------------------------------------------------


class _StubBoxPart:
    def __init__(self, lo_mm: list[float], hi_mm: list[float]) -> None:
        self._lo = tuple(float(v) * 1e-3 for v in lo_mm)
        self._hi = tuple(float(v) * 1e-3 for v in hi_mm)

    def bbox_si(self) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        return self._lo, self._hi


def tool_run_motion_study(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.assembly import (
        Assembly,
        KinematicCoupling,
        MotionStudyEngine,
        MotorDriver,
        PartInstance,
    )
    from kenforma.units import UnitSystem, degree, mm, second

    units = UnitSystem('mm', 'degree')
    asm = Assembly('mcp_motion', units, base_path=Path('/tmp'))

    for comp in args['components']:
        name = str(comp['name'])
        lo = comp.get('bbox_min_mm', [0.0, 0.0, 0.0])
        hi = comp.get('bbox_max_mm', [10.0, 10.0, 10.0])
        inst = PartInstance(name=name, source_path=Path(f'{name}.kenforma'), part=_StubBoxPart(lo, hi), units=units)
        tr = comp.get('translation_mm')
        if tr is not None:
            inst.translate(float(tr[0]) * mm, float(tr[1]) * mm, float(tr[2]) * mm)
        asm._instances.append(inst)

    eng = MotionStudyEngine(asm)
    for d in args['drivers']:
        kind = str(d['kind'])
        inst_name = str(d['instance'])
        axis = tuple(float(v) for v in d.get('axis', [0.0, 0.0, 1.0]))
        piv = d.get('pivot_mm')
        piv_q = None if piv is None else (float(piv[0]) * mm, float(piv[1]) * mm, float(piv[2]) * mm)
        if kind == 'rotary_rpm':
            eng.add_driver(MotorDriver.rotary_rpm(inst_name, float(d['rpm']), axis=axis, pivot=piv_q))
        elif kind == 'linear_velocity':
            eng.add_driver(MotorDriver.linear_velocity(inst_name, float(d['velocity_mm_s']) * mm / second, axis=axis))
        elif kind == 'oscillating':
            if 'amplitude_deg' in d:
                amp_q = float(d['amplitude_deg']) * degree
            else:
                amp_q = float(d['amplitude_mm']) * mm
            ph = float(d.get('phase_deg', 0.0)) * degree
            eng.add_driver(
                MotorDriver.oscillating(inst_name, amp_q, float(d['frequency_hz']), axis=axis, phase=ph, pivot=piv_q)
            )
        else:
            raise ValueError(f'Unsupported MotorDriver kind {kind!r}')

    for c in args.get('couplings') or ():
        kind = str(c['kind'])
        drv, drvn = str(c['driver']), str(c['driven'])
        axis = tuple(float(v) for v in c.get('axis', [0.0, 0.0, 1.0]))
        piv = c.get('pivot_mm')
        piv_q = None if piv is None else (float(piv[0]) * mm, float(piv[1]) * mm, float(piv[2]) * mm)
        if kind == 'gear':
            eng.add_coupling(
                KinematicCoupling.gear(
                    drv, drvn,
                    driver_teeth=int(c['driver_teeth']),
                    driven_teeth=int(c['driven_teeth']),
                    axis=axis, pivot=piv_q, internal=bool(c.get('internal', False)),
                )
            )
        elif kind == 'rack_and_pinion':
            eng.add_coupling(
                KinematicCoupling.rack_and_pinion(
                    drv, drvn,
                    pitch_radius=float(c['pitch_radius_mm']) * mm,
                    axis=axis, direction=float(c.get('direction', 1.0)),
                )
            )
        elif kind == 'cam_follower':
            eng.add_coupling(
                KinematicCoupling.cam_follower(
                    drv, drvn,
                    lift=float(c['lift_mm']) * mm,
                    axis=axis, lobes=int(c.get('lobes', 1)),
                )
            )
        else:
            raise ValueError(f'Unsupported KinematicCoupling kind {kind!r}')

    dur_s = float(args['duration_s'])
    dt_s = args.get('dt_s')
    if dt_s is not None and float(dt_s) > 0.0:
        n_steps = max(2, int(round(dur_s / float(dt_s))) + 1)
    else:
        n_steps = int(args.get('n_steps', 21))
    ignore = [(str(p[0]), str(p[1])) for p in (args.get('ignore_pairs') or ())]

    res = eng.run(dur_s * second, n_steps=n_steps, ignore_pairs=ignore)
    swept_mm = {
        name: {
            'min_corner_mm': [round(v * 1000.0, 4) for v in env.min_corner_m],
            'max_corner_mm': [round(v * 1000.0, 4) for v in env.max_corner_m],
            'size_mm': [round(v * 1000.0, 4) for v in env.size_m],
            'volume_mm3': round(env.volume_m3 * 1e9, 4),
        }
        for name, env in res.swept_envelopes.items()
    }
    sample_indices = sorted({0, len(res.times_s) // 2, len(res.times_s) - 1})
    sample_frames = [
        {
            'time_s': round(res.times_s[idx], 6),
            'translations_mm': {
                name: [round(float(res.trajectories[name][idx][k, 3]) * 1000.0, 4) for k in range(3)]
                for name in res.trajectories
            },
        }
        for idx in sample_indices
    ]
    min_c_mm = round(res.min_clearance_m * 1000.0, 6) if math.isfinite(res.min_clearance_m) else None
    return {
        'ok': True,
        'n_steps': len(res.times_s),
        'duration_s': round(dur_s, 6),
        'min_clearance_mm': min_c_mm,
        'has_collision': len(res.collisions) > 0,
        'first_collision_time_s': round(res.first_collision_time_s, 6) if res.first_collision_time_s is not None else None,
        'n_collisions': len(res.collisions),
        'swept_envelopes_mm': swept_mm,
        'sample_frames': sample_frames,
    }


# ---------------------------------------------------------------------------
# 3. kenforma_dfm_audit (pure-Python, WorkspaceJail + allow_itar=False)
# ---------------------------------------------------------------------------


def tool_dfm_audit(server: Any, args: dict[str, Any]) -> dict[str, Any]:
    path = server.jail.resolve(args['path'])
    if not path.is_file():
        return {'ok': False, 'error_type': 'FileNotFoundError', 'error': f'File not found: {path.name}'}

    result = server._run_file(path)
    if not result.success or result.part is None:
        return {'ok': False, 'error_type': 'PartBuildError', 'error': 'File did not build a Part', 'errors': list(result.errors)}

    part = result.part
    cls_raw = getattr(part, '_classification', None)
    cls_str = str(getattr(cls_raw, 'value', cls_raw) or 'UNCONTROLLED').upper()
    if cls_str != 'UNCONTROLLED':
        return {
            'ok': False,
            'error_type': 'ITARRefusedError',
            'error': f'Refused: classification {cls_str!r} is blocked (allow_itar=False).',
        }

    min_wall = float(args.get('min_wall_mm', 1.0))
    min_fillet = float(args.get('min_fillet_mm', 0.5))
    min_hole_d = float(args.get('min_hole_diameter_mm', 1.0))
    max_ar = float(args.get('max_aspect_ratio', 10.0))

    issues: list[dict[str, Any]] = []
    graph = part.to_semantic_graph(with_occ=False)

    for sk in graph.get('sketches', ()):
        if sk.get('errors'):
            issues.append({'severity': 'error', 'code': 'sketch_error', 'feature': sk['name'], 'message': '; '.join(sk['errors'])})
        elif sk.get('dof', 0) and int(sk['dof']) > 0:
            issues.append({'severity': 'warning', 'code': 'underconstrained_sketch', 'feature': sk['name'], 'message': f"Sketch has {sk['dof']} remaining DOF."})

    for feat in graph.get('features', ()):
        if feat.get('suppressed'):
            continue
        kind = feat['kind']
        fname = feat['name']
        p = feat.get('params_si') or {}
        if kind == 'shell':
            th = p.get('thickness_si', p.get('thickness'))
            if isinstance(th, (int, float)) and th * 1000.0 < min_wall:
                issues.append({'severity': 'error', 'code': 'thin_wall', 'feature': fname, 'message': f'Shell thickness {th*1000.0:.3f} mm < min_wall_mm ({min_wall} mm).'})
        elif kind == 'fillet':
            rad = p.get('radius_si', p.get('radius'))
            if isinstance(rad, (int, float)) and rad * 1000.0 < min_fillet:
                issues.append({'severity': 'warning', 'code': 'small_fillet', 'feature': fname, 'message': f'Fillet radius {rad*1000.0:.3f} mm < min_fillet_mm ({min_fillet} mm).'})
        elif kind == 'hole':
            dia = p.get('diameter_si', p.get('diameter'))
            if isinstance(dia, (int, float)) and dia * 1000.0 < min_hole_d:
                issues.append({'severity': 'error', 'code': 'small_hole', 'feature': fname, 'message': f'Hole diameter {dia*1000.0:.3f} mm < min_hole_diameter_mm ({min_hole_d} mm).'})

    geom = graph.get('geometry') or {}
    lo = geom.get('bbox_min_si') or [0.0, 0.0, 0.0]
    hi = geom.get('bbox_max_si') or [0.0, 0.0, 0.0]
    dims = sorted(max(0.0, float(hi[i]) - float(lo[i])) * 1000.0 for i in range(3))
    if dims[0] > 1e-6 and (dims[2] / dims[0]) > max_ar:
        issues.append({'severity': 'warning', 'code': 'high_aspect_ratio', 'feature': part.name, 'message': f'Bounding-box aspect ratio {dims[2]/dims[0]:.2f} exceeds max_aspect_ratio ({max_ar}).'})

    n_errors = sum(1 for i in issues if i['severity'] == 'error')
    return {
        'ok': True,
        'path': str(path.relative_to(server.jail.root)),
        'passed': len(issues) == 0,
        'n_issues': len(issues),
        'n_errors': n_errors,
        'issues': issues,
        'summary': {
            'part_name': graph['part']['name'],
            'n_features': graph['n_features'],
            'bbox_mm': [round(d, 4) for d in dims],
        },
    }
