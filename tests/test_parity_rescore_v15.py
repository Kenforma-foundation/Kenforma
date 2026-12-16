"""Feature Parity Rescore v15 (95.8% Shipped) & v0.3.0 Architecture Audit tests (Sprint 120 T4)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

SPRINT_111_120_MODULES = (
    'kenforma.features.nurbs_class_a',
    'kenforma.mold.core_cavity_splitter',
    'kenforma.features.weldment_structural_3d',
    'kenforma.routing.harness_3d_router',
    'kenforma.routing.pid_autorouter',
    'kenforma.assembly.rigid_body_dynamics',
    'kenforma.drawing.section_detail_composer',
    'kenforma.export.step_ap242_assembly',
    'kenforma.export._step.eval_patterns_mirrors',
    'kenforma.export._step.eval_holes_threads',
    'kenforma.export._step.eval_surfaces_sheet',
    'kenforma.drawing.binding.tnp_binding_v2',
    'kenforma.part.param_equations_engine',
    'kenforma.solver.conflict_explainer',
    'kenforma.geometry.boolean_torture_suite',
    'kenforma.geometry.brep_semantic_diff',
    'kenforma.fem.coupled_structural_brep',
    'kenforma.fem.coupled_modal_brep',
    'kenforma.physics.coupled_internal_flow_brep',
    'kenforma.mold.coupled_casting_dfm_brep',
    'kenforma.additive.coupled_am_orient_brep',
    'kenforma.sheet_metal.coupled_nest_cost_brep',
    'kenforma.plm.coupled_eco_impact',
    'kenforma.features.occ_hero_turbofan',
    'kenforma.gpu.meshlet_cluster_culler',
    'kenforma.solver.vectorized_sketch_batch',
    'kenforma.part.async_rebuild_scheduler',
    'kenforma.gpu.mesh_quantizer',
    'kenforma.assembly.spatial_hash_broadphase',
    'kenforma.drawing.hlr_visibility_cache',
    'kenforma.export.step_stream_index',
    'kenforma.analysis.perf_suite_v4',
    'kenforma.ai.cad_session_replay',
)


def test_competitive_matrix_v15_recount_95_8pct_shipped():
    matrix_path = REPO_ROOT / 'docs' / 'competitive-feature-matrix.md'
    text = matrix_path.read_text(encoding='utf-8')
    assert 'v15 rescore at main `8dc286e11`' in text
    assert '479 merged swarm PRs' in text
    assert '250 shipped / 1 Partial / 6 missing / 4 other over 261 rows — 95.8% shipped' in text
    assert '164 tools' in text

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


def test_release_checklist_v15_and_sprints_111_120_deliverables():
    checklist = (REPO_ROOT / 'docs' / 'v0.2.0-release-checklist.md').read_text(encoding='utf-8')
    for token in (
        '8dc286e11',
        '479 merged swarm PRs',
        '250/261 = 95.8%',
        '164 MCP tools',
        '95/95 Benchmark v19',
        'Regression Gates v1–v19',
        'Hero Assembly v9',
        'Multi-Agent CAD Session Replay',
        'v0.3.0',
    ):
        assert token in checklist, f'Missing token in v0.2.0 checklist: {token}'

    for rel_path in (
        'tests/test_regression_gate_v18.py',
        'tests/test_regression_gate_v19.py',
        'kenforma/ai/bench_v19.py',
        'kenforma/mcp/tools_v27.py',
        'kenforma/ai/cad_session_replay.py',
        'kenforma/features/occ_hero_turbofan.py',
    ):
        assert (REPO_ROOT / rel_path).is_file(), f'Missing deliverable: {rel_path}'


def test_sprint_111_120_all_33_modules_zero_eager_occ_imports():
    mods = ', '.join(SPRINT_111_120_MODULES)
    code = (
        f'import sys, {mods}; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_public_export_check_passes_on_rescore_docs(tmp_path: Path):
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
