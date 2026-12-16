"""Feature Parity Rescore v16 (95.8% Shipped) & v0.3.0 Architecture Audit tests (Sprint 130 T4)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

SPRINT_121_130_MODULES = (
    'kenforma.features.subd_to_nurbs',
    'kenforma.features.implicit_tpms_hybrid',
    'kenforma.sheet_metal.forming_die_tools',
    'kenforma.assembly.gear_train_synthesizer',
    'kenforma.routing.harness_emc_shielding',
    'kenforma.drawing.datum_scheme_validator',
    'kenforma.export.gltf_pbr_assembly',
    'kenforma.export.threemf_am_export',
    'kenforma.export._step.eval_context',
    'kenforma.export._step.eval_sketch_wires',
    'kenforma.geometry.tnp_edge_vertex_tracker',
    'kenforma.part.part_ir_serializer',
    'kenforma.assembly.mate_graph_analyzer',
    'kenforma.solver.solver_convergence_trace',
    'kenforma.geometry.fillet_recovery',
    'kenforma.geometry.iges_import_healer',
    'kenforma.fem.coupled_fatigue_brep',
    'kenforma.fem.coupled_buckling_brep',
    'kenforma.fem.coupled_thermoelastic_brep',
    'kenforma.tolerance.coupled_cmm_planner',
    'kenforma.cam.coupled_fixture_planner',
    'kenforma.physics.coupled_vibroacoustics_brep',
    'kenforma.plm.coupled_digital_thread',
    'kenforma.features.occ_hero_rotor_hub',
    'kenforma.gpu.two_phase_occlusion',
    'kenforma.geometry.parallel_csg_tree',
    'kenforma.solver.cluster_memo_cache',
    'kenforma.gpu.ray_triangle_simd',
    'kenforma.export.step_fast_tokenizer',
    'kenforma.analysis.pipeline_profiler',
    'kenforma.geometry.adaptive_tess_budget',
    'kenforma.analysis.perf_suite_v5',
    'kenforma.ai.design_optimizer_loop',
)


def test_competitive_matrix_v16_recount_95_8pct_shipped() -> None:
    matrix_path = REPO_ROOT / 'docs' / 'competitive-feature-matrix.md'
    text = matrix_path.read_text(encoding='utf-8')
    assert 'v16 rescore at main `e9bef13a2`' in text
    assert '524 merged swarm PRs' in text
    assert '250 shipped / 1 Partial / 6 missing / 4 other over 261 rows — 95.8% shipped' in text
    assert '176 tools' in text
    assert '105/105' in text

    shipped = partial = missing = other = 0
    in_feature_table = False
    for line in text.splitlines():
        if line.startswith('| Capability |') or line.startswith('| Op family |'):
            in_feature_table = True
            continue
        if in_feature_table:
            if not line.startswith('|'):
                in_feature_table = False
                continue
            if line.startswith('|---'):
                continue
            cells = [c.strip() for c in line.strip('|').split('|')]
            if len(cells) < 5:
                continue
            status_cell = cells[4].lower()
            if status_cell.startswith('shipped'):
                shipped += 1
            elif status_cell.startswith('partial'):
                partial += 1
            elif status_cell.startswith('missing'):
                missing += 1
            else:
                other += 1
    total = shipped + partial + missing + other
    assert total == 261
    assert shipped >= 250
    assert partial <= 1
    assert missing <= 6
    assert other == 4


def test_release_checklist_v16_and_sprints_121_130_deliverables() -> None:
    checklist = (REPO_ROOT / 'docs' / 'v0.2.0-release-checklist.md').read_text(encoding='utf-8')
    for token in (
        'e9bef13a2',
        '524 merged swarm PRs',
        '250/261 = 95.8%',
        '176 MCP tools',
        '105/105 Benchmark v21',
        'Regression Gates v1–v21',
        'Hero Assembly v10',
        'AI Design-Optimization Closed-Loop Agent',
        'v0.3.0',
    ):
        assert token in checklist, f'Missing token in v0.2.0 checklist: {token}'

    for rel_path in (
        'tests/test_regression_gate_v20.py',
        'tests/test_regression_gate_v21.py',
        'kenforma/ai/bench_v21.py',
        'kenforma/mcp/tools_v29.py',
        'kenforma/ai/design_optimizer_loop.py',
        'kenforma/features/occ_hero_rotor_hub.py',
    ):
        assert (REPO_ROOT / rel_path).is_file(), f'Missing deliverable: {rel_path}'


def test_sprint_121_130_all_33_modules_zero_eager_occ_imports() -> None:
    mods = ', '.join(SPRINT_121_130_MODULES)
    code = (
        f'import sys, {mods}; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_public_export_check_passes_on_rescore_docs(tmp_path: Path) -> None:
    docs_dir = tmp_path / 'docs'
    docs_dir.mkdir(parents=True, exist_ok=True)
    for name in ('competitive-feature-matrix.md', 'v0.2.0-release-checklist.md'):
        src = REPO_ROOT / 'docs' / name
        (docs_dir / name).write_text(src.read_text(encoding='utf-8'), encoding='utf-8')
    script = REPO_ROOT / 'scripts' / 'public_export_check.py'
    proc = subprocess.run(
        [
            sys.executable,
            str(script),
            '--tree',
            str(tmp_path),
            '--exclude',
            str(REPO_ROOT / '.public-exclude'),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert 'Result: PASS' in proc.stdout
