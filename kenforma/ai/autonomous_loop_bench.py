"""
kenforma.ai.autonomous_loop_bench
=================================
End-to-end 7-stage autonomous AI CAD closed-loop benchmark driven over
JSON-RPC 2.0 against an in-process ``KenformaMCPServer``.

Zero ``OCC``, LLM, HTTP, or Qt imports at module load time.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import tempfile
from typing import Any, Optional, Sequence


@dataclass(frozen=True)
class AutonomousTaskSpec:
    """Benchmark task specification for the 7-stage autonomous MCP loop."""

    task_id: str
    title: str
    source: str
    expected_volume_mm3: float
    volume_rel_tol: float = 0.05
    fault_good: Optional[str] = None
    fault_bad: Optional[str] = None
    datum_face: str = ''

    def as_dict(self) -> dict[str, Any]:
        return {
            'task_id': self.task_id, 'title': self.title,
            'expected_volume_mm3': self.expected_volume_mm3,
            'volume_rel_tol': self.volume_rel_tol,
            'has_fault_injection': bool(self.fault_good and self.fault_bad),
        }


@dataclass(frozen=True)
class StageOutcome:
    """Outcome of one stage in the 7-stage autonomous MCP loop."""

    stage: str
    passed: bool
    skipped: bool = False
    detail: str = ''

    def as_dict(self) -> dict[str, Any]:
        return {'stage': self.stage, 'passed': self.passed, 'skipped': self.skipped, 'detail': self.detail}


@dataclass(frozen=True)
class AutonomousTaskResult:
    """Per-part 7-stage benchmark result."""

    task_id: str
    title: str
    passed: bool
    stages: tuple[StageOutcome, ...]
    volume_mm3: Optional[float] = None
    volume_rel_error: Optional[float] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            'task_id': self.task_id, 'title': self.title, 'passed': self.passed,
            'volume_mm3': None if self.volume_mm3 is None else round(self.volume_mm3, 4),
            'volume_rel_error': None if self.volume_rel_error is None else round(self.volume_rel_error, 6),
            'stages': [s.as_dict() for s in self.stages],
        }


@dataclass(frozen=True)
class AutonomousBenchReport:
    """Aggregate scorecard across all autonomous MCP benchmark tasks."""

    allow_occ: bool
    n_tasks: int
    n_passed: int
    pass_rate: float
    results: tuple[AutonomousTaskResult, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'allow_occ': self.allow_occ, 'n_tasks': self.n_tasks,
            'n_passed': self.n_passed, 'pass_rate': round(self.pass_rate, 6),
            'results': [r.to_dict() for r in self.results],
        }

    def to_markdown(self) -> str:
        lines = [
            f'# Kenforma Autonomous MCP Benchmark (allow_occ={self.allow_occ})',
            '',
            f'**Pass Rate:** {self.n_passed}/{self.n_tasks} ({self.pass_rate * 100.0:.1f}%)',
            '',
            '| Task | Status | Stages Passed | Volume (mm³) | Rel Err |',
            '| --- | --- | --- | --- | --- |',
        ]
        for r in self.results:
            n_ok = sum(1 for s in r.stages if s.passed or s.skipped)
            vol_s = '-' if r.volume_mm3 is None else f'{r.volume_mm3:.1f}'
            err_s = '-' if r.volume_rel_error is None else f'{r.volume_rel_error * 100.0:.2f}%'
            lines.append(f"| `{r.task_id}` | {'PASS' if r.passed else 'FAIL'} | {n_ok}/{len(r.stages)} | {vol_s} | {err_s} |")
        lines.append('')
        return '\n'.join(lines)


def _rpc_call(server: Any, req_id: int, tool_name: str, arguments: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    resp = server.handle_request({
        'jsonrpc': '2.0', 'id': req_id, 'method': 'tools/call',
        'params': {'name': tool_name, 'arguments': arguments},
    })
    if 'error' in resp:
        return False, {'error': resp['error']}
    res = resp.get('result', {})
    is_err = bool(res.get('isError', False))
    content = res.get('content', [])
    text = content[0].get('text', '{}') if content else '{}'
    try:
        payload = json.loads(text)
    except Exception:
        payload = {'raw': text}
    return (not is_err) and bool(payload.get('ok', True)), payload


def _part_src(name: str, body: str) -> str:
    return (
        '# Classification: UNCONTROLLED\n'
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, mm\n\n'
        f"part = Part(name={name!r}, units=UnitSystem('mm', 'degree'), "
        'material=Material.aluminum(), registry=ColorRegistry())\n'
        f'{body}\n'
    )


DEFAULT_AUTONOMOUS_TASKS: tuple[AutonomousTaskSpec, ...] = (
    AutonomousTaskSpec(
        task_id='filleted_bracket',
        title='Filleted L-Bracket',
        source=_part_src(
            'filleted_bracket',
            '@part.sketch(part.XY_plane)\n'
            'def sk(s):\n'
            "    s.polyline([(0*mm,0*mm),(50*mm,0*mm),(50*mm,10*mm),(10*mm,10*mm),(10*mm,40*mm),(0*mm,40*mm)], name='p')\n"
            '    return s\n'
            "part.extrude(sk, depth=20*mm, name='Bracket')\n",
        ),
        expected_volume_mm3=(50 * 10 + 10 * 30) * 20.0,
        fault_good='depth=20*mm', fault_bad='depth=20', datum_face='Bracket.bottom',
    ),
    AutonomousTaskSpec(
        task_id='stepped_shaft',
        title='Stepped Cylindrical Shaft',
        source=_part_src(
            'stepped_shaft',
            '@part.sketch(part.XY_plane)\n'
            'def base_sk(s):\n'
            "    c = s.circle(s.point(0*mm,0*mm), 15*mm, name='c0')\n"
            '    s.constrain(s.coincident(c.center, s.origin), s.radius(c) == 15*mm)\n'
            '    return s\n'
            "part.extrude(base_sk, depth=40*mm, name='Shaft')\n",
        ),
        expected_volume_mm3=math.pi * (15.0 ** 2) * 40.0,
        fault_good='depth=40*mm', fault_bad='depth=40', datum_face='Shaft.bottom',
    ),
    AutonomousTaskSpec(
        task_id='mounting_flange',
        title='Circular Mounting Flange with Bore',
        source=_part_src(
            'mounting_flange',
            '@part.sketch(part.XY_plane)\n'
            'def od_sk(s):\n'
            "    c = s.circle(s.point(0*mm,0*mm), 25*mm, name='od')\n"
            '    s.constrain(s.coincident(c.center, s.origin), s.radius(c) == 25*mm)\n'
            '    return s\n'
            "part.extrude(od_sk, depth=10*mm, name='Flange')\n"
            '@part.sketch(part.XY_plane)\n'
            'def id_sk(s):\n'
            "    c = s.circle(s.point(0*mm,0*mm), 10*mm, name='id')\n"
            '    s.constrain(s.coincident(c.center, s.origin), s.radius(c) == 10*mm)\n'
            '    return s\n'
            "part.cut_extrude(id_sk, depth=10*mm, direction='+Z', name='Bore')\n",
        ),
        expected_volume_mm3=math.pi * (25.0 ** 2 - 10.0 ** 2) * 10.0,
        fault_good='depth=10*mm', fault_bad='depth=10', datum_face='Flange.bottom',
    ),
    AutonomousTaskSpec(
        task_id='enclosure_block',
        title='Electronics Enclosure Pocket',
        source=_part_src(
            'enclosure_block',
            '@part.sketch(part.XY_plane)\n'
            'def outer_sk(s):\n'
            "    s.polyline([(0*mm,0*mm),(40*mm,0*mm),(40*mm,30*mm),(0*mm,30*mm)], name='o')\n"
            '    return s\n'
            "part.extrude(outer_sk, depth=16*mm, name='Box')\n"
            '@part.sketch(part.XY_plane)\n'
            'def cav_sk(s):\n'
            "    s.polyline([(4*mm,4*mm),(36*mm,4*mm),(36*mm,26*mm),(4*mm,26*mm)], name='c')\n"
            '    return s\n'
            "part.cut_extrude(cav_sk, depth=12*mm, direction='+Z', name='Cavity')\n",
        ),
        expected_volume_mm3=40 * 30 * 16 - 32 * 22 * 12,
        fault_good='depth=16*mm', fault_bad='depth=16', datum_face='Box.bottom',
    ),
    AutonomousTaskSpec(
        task_id='mounting_boss',
        title='Pad with Raised Boss',
        source=_part_src(
            'mounting_boss',
            '@part.sketch(part.XY_plane)\n'
            'def pad_sk(s):\n'
            "    s.polyline([(0*mm,0*mm),(40*mm,0*mm),(40*mm,40*mm),(0*mm,40*mm)], name='p')\n"
            '    return s\n'
            "part.extrude(pad_sk, depth=8*mm, name='Pad')\n"
            '@part.sketch(part.plane_from_face("Pad.top"))\n'
            'def boss_sk(s):\n'
            "    s.polyline([(10*mm,10*mm),(30*mm,10*mm),(30*mm,30*mm),(10*mm,30*mm)], name='b')\n"
            '    return s\n'
            "part.extrude(boss_sk, depth=12*mm, name='Boss')\n",
        ),
        expected_volume_mm3=40 * 40 * 8 + 20 * 20 * 12.0,
        fault_good='depth=8*mm', fault_bad='depth=8', datum_face='Pad.bottom',
    ),
)


def run_autonomous_task(task: AutonomousTaskSpec, *, allow_occ: bool = True) -> AutonomousTaskResult:
    """Execute the 7-stage autonomous MCP closed loop on a single CAD task."""
    from kenforma.mcp.server import KenformaMCPServer

    stages: list[StageOutcome] = []
    vol_mm3: Optional[float] = None
    vol_err: Optional[float] = None

    with tempfile.TemporaryDirectory(prefix=f'kf_auto_{task.task_id}_') as td:
        ws = Path(td)
        rel_part = f'{task.task_id}.kenforma'
        part_path = ws / rel_part
        has_fault = bool(task.fault_good and task.fault_bad and task.fault_good in task.source)
        initial_src = task.source.replace(task.fault_good, task.fault_bad, 1) if has_fault else task.source
        part_path.write_text(initial_src, encoding='utf-8')
        stages.append(StageOutcome('1_author_part', True, detail=f'wrote {rel_part} (fault={has_fault})'))

        srv = KenformaMCPServer(ws, allow_occ=allow_occ)
        req = 1

        # Stage 2: kenforma_check + fault detection + atomic rollback + auto-repair
        ok_chk, chk_data = _rpc_call(srv, req, 'kenforma_check', {'path': rel_part}); req += 1
        if has_fault:
            detected_fault = (not ok_chk) or (chk_data.get('exit_code', 0) != 0)
            _rpc_call(srv, req, 'kenforma_patch_source', {
                'path': rel_part, 'target': task.fault_bad, 'replacement': 'depth=SYNTAX_ERR(', 'check': True,
            }); req += 1
            rollback_ok = part_path.read_text(encoding='utf-8') == initial_src
            ok_rep, _ = _rpc_call(srv, req, 'kenforma_patch_source', {
                'path': rel_part, 'target': task.fault_bad, 'replacement': task.fault_good, 'check': True,
            }); req += 1
            ok_chk2, chk2 = _rpc_call(srv, req, 'kenforma_check', {'path': rel_part}); req += 1
            s2_ok = detected_fault and rollback_ok and ok_rep and ok_chk2 and chk2.get('exit_code') == 0
            stages.append(StageOutcome('2_check_and_repair', s2_ok, detail=f'fault={detected_fault},rollback={rollback_ok},repaired={ok_rep},exit={chk2.get("exit_code")}'))
        else:
            s2_ok = ok_chk and chk_data.get('exit_code') == 0
            stages.append(StageOutcome('2_check_and_repair', s2_ok, detail=f"exit={chk_data.get('exit_code')}"))

        # Stage 3: kenforma_semantic_graph
        ok_sg, sg = _rpc_call(srv, req, 'kenforma_semantic_graph', {
            'path': rel_part, 'with_occ': allow_occ, 'track_history': allow_occ,
        }); req += 1
        graph = sg.get('graph', sg) if isinstance(sg, dict) else {}
        n_nodes = len(graph.get('nodes', graph.get('features', [])))
        stages.append(StageOutcome('3_semantic_graph', ok_sg and n_nodes >= 2, detail=f'nodes={n_nodes}'))

        # Stage 4: kenforma_verify_brep
        if allow_occ:
            ok_vb, vb = _rpc_call(srv, req, 'kenforma_verify_brep', {'path': rel_part}); req += 1
            raw_vol = vb.get('volume_mm3')
            if raw_vol is not None:
                vol_mm3 = float(raw_vol)
                vol_err = abs(vol_mm3 - task.expected_volume_mm3) / task.expected_volume_mm3
            s4_ok = ok_vb and bool(vb.get('valid', vb.get('brep_valid', False))) and (vol_err is not None and vol_err <= task.volume_rel_tol)
            stages.append(StageOutcome('4_verify_brep', s4_ok, detail=f'vol={vol_mm3},err={vol_err}'))
        else:
            stages.append(StageOutcome('4_verify_brep', True, skipped=True, detail='occ disabled'))

        # Stage 5: kenforma_dfm_report
        if allow_occ:
            ok_dfm, dfm = _rpc_call(srv, req, 'kenforma_dfm_report', {'path': rel_part}); req += 1
            stages.append(StageOutcome('5_dfm_report', ok_dfm and isinstance(dfm, dict), detail='dfm ok' if ok_dfm else str(dfm)))
        else:
            stages.append(StageOutcome('5_dfm_report', True, skipped=True, detail='occ disabled'))

        # Stage 6: kenforma_auto_drawing + kenforma_drawing_report
        rel_draw = f'{task.task_id}.kendraw'
        ok_ad, _ = _rpc_call(srv, req, 'kenforma_auto_drawing', {
            'path': rel_part, 'out_path': rel_draw, 'title': task.title, 'scale': '1:1',
        }); req += 1
        ok_dr, _ = _rpc_call(srv, req, 'kenforma_drawing_report', {'path': rel_draw}); req += 1
        stages.append(StageOutcome('6_auto_drawing', ok_ad and ok_dr and (ws / rel_draw).exists(), detail=rel_draw))

        # Stage 7: STEP AP242DIS PMI round-trip + allow_itar=False export gate
        itar_rel = 'itar_blocked.kenforma'
        (ws / itar_rel).write_text('# Classification: ITAR\n' + task.source.split('\n', 1)[1], encoding='utf-8')
        ok_itar_exp, _ = _rpc_call(srv, req, 'kenforma_pmi_export', {
            'path': itar_rel, 'out_path': 'itar_blocked.step',
        }); req += 1
        itar_blocked = not ok_itar_exp
        if allow_occ:
            rel_step = f'{task.task_id}_pmi.step'
            datums = [{'letter': 'A', 'face': task.datum_face}] if task.datum_face else []
            ok_pe, _ = _rpc_call(srv, req, 'kenforma_pmi_export', {
                'path': rel_part, 'out_path': rel_step, 'datums': datums, 'emit_json_sidecar': True,
            }); req += 1
            ok_pr, pr = _rpc_call(srv, req, 'kenforma_pmi_read', {'path': rel_step}); req += 1
            s7_ok = itar_blocked and ok_pe and ok_pr and isinstance(pr, dict)
            stages.append(StageOutcome('7_pmi_and_itar_gate', s7_ok, detail=f'itar_blocked={itar_blocked},pmi_ok={ok_pe and ok_pr}'))
        else:
            stages.append(StageOutcome('7_pmi_and_itar_gate', itar_blocked, detail=f'itar_blocked={itar_blocked} (pmi skipped)'))

    return AutonomousTaskResult(
        task_id=task.task_id, title=task.title,
        passed=all(s.passed for s in stages), stages=tuple(stages),
        volume_mm3=vol_mm3, volume_rel_error=vol_err,
    )


def run_autonomous_benchmark(
    tasks: Sequence[AutonomousTaskSpec] = DEFAULT_AUTONOMOUS_TASKS,
    *,
    allow_occ: bool = True,
) -> AutonomousBenchReport:
    """Run the full autonomous MCP closed-loop benchmark suite."""
    results = tuple(run_autonomous_task(t, allow_occ=allow_occ) for t in tasks)
    n = len(results)
    n_passed = sum(1 for r in results if r.passed)
    return AutonomousBenchReport(
        allow_occ=allow_occ, n_tasks=n, n_passed=n_passed,
        pass_rate=(n_passed / n) if n else 1.0, results=results,
    )
