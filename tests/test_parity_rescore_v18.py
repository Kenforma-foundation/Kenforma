"""Feature Parity Rescore v18 (95.8% Shipped) & v0.3.0 Architecture Audit tests (Sprint 150 T4)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

SPRINT_141_150_MODULES = (
    'kenforma.features.nurbs_g2_patch_network',
    'kenforma.sheet_metal.progressive_strip_planner',
    'kenforma.assembly.fourbar_linkage_synth',
    'kenforma.routing.pipe_spool_isometric',
    'kenforma.drawing.bom_balloon_sync',
    'kenforma.export.mesh_repair_pipeline',
    'kenforma.export.lightweight_plmxml',
    'kenforma.part.family_table_generator',
    'kenforma.export._step.eval_pipeline_driver',
    'kenforma.geometry.tnp_persistent_store',
    'kenforma.sketch.tangent_chain_solver',
    'kenforma.geometry.sliver_face_cleaner',
    'kenforma.assembly.kinematic_tolerance_chain',
    'kenforma.drawing.binding.view_clip_engine',
    'kenforma.part.unit_dimensional_auditor',
    'kenforma.geometry.brep_property_fuzzer',
    'kenforma.fem.coupled_creep_brep',
    'kenforma.fem.coupled_bolted_joint_brep',
    'kenforma.toolbox.coupled_gear_stress_brep',
    'kenforma.fem.coupled_composite_shell_brep',
    'kenforma.cam.coupled_cnc_cycle_brep',
    'kenforma.physics.coupled_radiation_brep',
    'kenforma.plm.coupled_reliability_brep',
    'kenforma.features.occ_hero_rov_thruster',
    'kenforma.gpu.morton_radix_sorter',
    'kenforma.assembly.simd_aabb_sweeper',
    'kenforma.export.async_artifact_writer',
    'kenforma.gpu.rle_voxel_codec',
    'kenforma.solver.warmstart_basis_cache',
    'kenforma.drawing.parallel_sheet_renderer',
    'kenforma.analysis.memory_budget_guard',
    'kenforma.analysis.perf_suite_v7',
    'kenforma.ai.trade_study_runner',
)


def test_competitive_matrix_v18_recount_95_8pct_shipped() -> None:
    matrix_path = REPO_ROOT / 'docs' / 'competitive-feature-matrix.md'
    text = matrix_path.read_text(encoding='utf-8')
    assert 'v18 rescore at main `ca62c2682`' in text
    assert '605 cumulative merged swarm PRs' in text
    assert '250 shipped / 1 Partial / 6 missing / 4 other over 261 rows — 95.8% shipped' in text
    assert '200 tools' in text
    assert '125/125' in text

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


def test_release_checklist_v18_and_sprints_141_150_deliverables() -> None:
    checklist = (REPO_ROOT / 'docs' / 'v0.2.0-release-checklist.md').read_text(encoding='utf-8')
    for token in (
        'ca62c2682',
        '605 cumulative merged swarm PRs',
        '250/261 = 95.8%',
        '200 MCP tools',
        '125/125 Benchmark v25',
        'Regression Gates v1–v25',
        'Hero Assembly v12',
        'AI Automated Engineering Trade-Study Runner',
        'v0.3.0',
    ):
        assert token in checklist, f'Missing token in v0.2.0 checklist: {token}'

    for rel_path in (
        'tests/test_regression_gate_v24.py',
        'tests/test_regression_gate_v25.py',
        'kenforma/ai/bench_v25.py',
        'kenforma/mcp/tools_v33.py',
        'kenforma/ai/trade_study_runner.py',
        'kenforma/features/occ_hero_rov_thruster.py',
    ):
        assert (REPO_ROOT / rel_path).is_file(), f'Missing deliverable: {rel_path}'


def test_sprint_141_150_all_33_modules_zero_eager_occ_imports() -> None:
    mods = ', '.join(SPRINT_141_150_MODULES)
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
