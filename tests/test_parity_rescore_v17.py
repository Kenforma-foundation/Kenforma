"""Feature Parity Rescore v17 (95.8% Shipped) & v0.3.0 Architecture Audit tests (Sprint 140 T4)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

SPRINT_131_140_MODULES = (
    'kenforma.features.nurbs_blend_fillet',
    'kenforma.features.direct_sync_edit',
    'kenforma.sheet_metal.lofted_transition_dev',
    'kenforma.assembly.exploded_step_planner',
    'kenforma.routing.flexible_hose_catenary',
    'kenforma.drawing.hole_bend_table_svg',
    'kenforma.export.usd_scene_export',
    'kenforma.export.dxf_cam_layers',
    'kenforma.export._step.eval_body_ops',
    'kenforma.export._step.eval_datum_refs',
    'kenforma.geometry.tnp_split_merge_lineage',
    'kenforma.sketch.constraint_graph_decomp',
    'kenforma.assembly.config_variant_resolver',
    'kenforma.geometry.watertight_stitcher',
    'kenforma.drawing.binding.dim_associativity_engine',
    'kenforma.geometry.canonical_brep_hash',
    'kenforma.fem.coupled_contact_brep',
    'kenforma.fem.coupled_fracture_brep',
    'kenforma.physics.coupled_conjugate_ht_brep',
    'kenforma.cam.coupled_five_axis_collision',
    'kenforma.fem.coupled_weld_distortion_brep',
    'kenforma.routing.coupled_enclosure_emc_brep',
    'kenforma.plm.coupled_rfq_package_brep',
    'kenforma.features.occ_hero_cryo_turbopump',
    'kenforma.gpu.incremental_bvh_refit',
    'kenforma.gpu.tiled_frustum_binner',
    'kenforma.export.parallel_step_writer',
    'kenforma.fem.sparse_coo_assembler',
    'kenforma.geometry.shape_object_pool',
    'kenforma.gpu.sparse_octree_sdf',
    'kenforma.part.delta_state_patcher',
    'kenforma.analysis.perf_suite_v6',
    'kenforma.ai.req_to_cad_synthesizer',
)


def test_competitive_matrix_v17_recount_95_8pct_shipped() -> None:
    matrix_path = REPO_ROOT / 'docs' / 'competitive-feature-matrix.md'
    text = matrix_path.read_text(encoding='utf-8')
    assert 'v17 rescore at main `a8278453e`' in text
    assert '564 merged swarm PRs' in text
    assert '250 shipped / 1 Partial / 6 missing / 4 other over 261 rows — 95.8% shipped' in text
    assert '188 tools' in text
    assert '115/115' in text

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


def test_release_checklist_v17_and_sprints_131_140_deliverables() -> None:
    checklist = (REPO_ROOT / 'docs' / 'v0.2.0-release-checklist.md').read_text(encoding='utf-8')
    for token in (
        'a8278453e',
        '564 merged swarm PRs',
        '250/261 = 95.8%',
        '188 MCP tools',
        '115/115 Benchmark v23',
        'Regression Gates v1–v23',
        'Hero Assembly v11',
        'AI Requirement-to-CAD Synthesizer',
        'v0.3.0',
    ):
        assert token in checklist, f'Missing token in v0.2.0 checklist: {token}'

    for rel_path in (
        'tests/test_regression_gate_v22.py',
        'tests/test_regression_gate_v23.py',
        'kenforma/ai/bench_v23.py',
        'kenforma/mcp/tools_v31.py',
        'kenforma/ai/req_to_cad_synthesizer.py',
        'kenforma/features/occ_hero_cryo_turbopump.py',
    ):
        assert (REPO_ROOT / rel_path).is_file(), f'Missing deliverable: {rel_path}'


def test_sprint_131_140_all_33_modules_zero_eager_occ_imports() -> None:
    mods = ', '.join(SPRINT_131_140_MODULES)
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
