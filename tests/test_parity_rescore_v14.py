"""Feature Parity Rescore v14 (95.8% Shipped) & v0.3.0 Milestone Audit tests (Sprint 110 T4)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

SPRINT_101_110_MODULES = (
    'kenforma.features.boundary_cut_surface',
    'kenforma.features.wrap_scribe',
    'kenforma.features.pattern_vary_sketch',
    'kenforma.features.surface_controls_suite',
    'kenforma.part.display_state_engine',
    'kenforma.part.freeze_ghosting',
    'kenforma.features.featureworks_meshbrep',
    'kenforma.sketch3d.sketch_workflow_parity',
    'kenforma.export._step.eval_booleans',
    'kenforma.export._step.eval_sweeps_lofts',
    'kenforma.export._step.eval_dressup',
    'kenforma.geometry.tnp_unified_graph',
    'kenforma.part.feature_dag',
    'kenforma.solver.aidl_ir',
    'kenforma.geometry.step_import_healer',
    'kenforma.geometry.brep_invariants_v2',
    'kenforma.analysis.coupled_dfm_advisor',
    'kenforma.fem.coupled_thermal_brep',
    'kenforma.cam.coupled_cam_recognizer',
    'kenforma.tolerance.coupled_brep_stackup',
    'kenforma.assembly.coupled_clash_kinematics',
    'kenforma.drawing.coupled_auto_sheet',
    'kenforma.plm.coupled_release_gate',
    'kenforma.features.occ_hero_robot_actuator',
    'kenforma.gpu.lod_streaming_manager',
    'kenforma.gpu.gpu_pick_bvh',
    'kenforma.geometry.persistent_brep_cache',
    'kenforma.geometry.parallel_tessellator',
    'kenforma.solver.block_preconditioner',
    'kenforma.gpu.sdf_live_preview',
    'kenforma.gpu.mesh_memory_arena',
    'kenforma.analysis.perf_suite_v3',
    'kenforma.ai.live_cad_loop',
)


def test_competitive_matrix_v14_recount_95_8pct_shipped():
    matrix_path = REPO_ROOT / 'docs' / 'competitive-feature-matrix.md'
    text = matrix_path.read_text(encoding='utf-8')
    assert 'v14 rescore at main `a93287813`' in text
    assert '439 merged swarm PRs' in text
    assert '250 shipped / 1 Partial / 6 missing / 4 other over 261 rows — 95.8% shipped' in text
    assert '152 tools' in text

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


def test_release_checklist_v14_and_sprints_101_110_deliverables():
    checklist = (REPO_ROOT / 'docs' / 'v0.2.0-release-checklist.md').read_text(encoding='utf-8')
    for token in (
        'a93287813',
        '250/261 = 95.8%',
        'v0.3.0',
    ):
        assert token in checklist, f'Missing token in v0.2.0 checklist: {token}'

    for rel_path in (
        'tests/test_regression_gate_v16.py',
        'tests/test_regression_gate_v17.py',
        'kenforma/ai/bench_v17.py',
        'kenforma/mcp/tools_v25.py',
        'kenforma/ai/live_cad_loop.py',
        'kenforma/features/occ_hero_robot_actuator.py',
    ):
        assert (REPO_ROOT / rel_path).is_file(), f'Missing deliverable: {rel_path}'


def test_sprint_101_110_all_33_modules_zero_eager_occ_imports():
    mods = ', '.join(SPRINT_101_110_MODULES)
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
