"""Feature Parity Rescore v13 (92.0% Shipped) & v0.3.0 Milestone Audit tests (Sprint 100 T4)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

SPRINT_91_100_MODULES = (
    'kenforma.sheet_metal.swept_flange',
    'kenforma.sheet_metal.cross_break',
    'kenforma.sheet_metal.insert_bends_rip',
    'kenforma.sheet_metal.sm_vents',
    'kenforma.sheet_metal.multibody_sheet_metal',
    'kenforma.sheet_metal.band_parameters',
    'kenforma.sheet_metal.unfold_fold_roundtrip',
    'kenforma.export.parasolid_bridge',
    'kenforma.routing.library_wizard',
    'kenforma.routing.connection_points',
    'kenforma.routing.route_assembly',
    'kenforma.sketch.segments',
    'kenforma.sketch.shaded_contours',
    'kenforma.sketch.nosolve_move',
    'kenforma.sketch.continuity_relations',
    'kenforma.sketch.conic_solver',
    'kenforma.geometry.boolean_healing',
    'kenforma.geometry.tnp_fuzz_harness',
    'kenforma.features.multibody_ops',
    'kenforma.features.intersect_cavity',
    'kenforma.features.multiguide_loft_sweep',
    'kenforma.features.advanced_fillet_surface',
    'kenforma.analysis.geom_engine_bridge',
    'kenforma.export.mbd_pmi_roundtrip',
    'kenforma.gpu.hiz_mdi_culler',
    'kenforma.geometry.incremental_tess_cache',
    'kenforma.solver.sparse_lm_solver',
    'kenforma.assembly.sparse_se3_solver',
    'kenforma.drawing.parallel_hlr',
    'kenforma.export._step.dag_parallel_eval',
    'kenforma.export._step.kernel_ops',
    'kenforma.analysis.perf_suite_v2',
    'kenforma.analysis.canonical_registry',
)


def test_competitive_matrix_v13_recount_92pct_shipped():
    matrix_path = REPO_ROOT / 'docs' / 'competitive-feature-matrix.md'
    text = matrix_path.read_text(encoding='utf-8')
    assert 'v13 rescore at main `49a747077`' in text
    assert '399 merged swarm PRs' in text
    assert '240 shipped / 11 Partial / 6 missing / 4 other over 261 rows — 92.0% shipped' in text
    assert '140 tools' in text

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
    assert shipped >= 240
    assert partial <= 11
    assert missing <= 6
    assert other == 4


def test_release_checklist_v13_and_sprints_91_100_deliverables():
    checklist = (REPO_ROOT / 'docs' / 'v0.2.0-release-checklist.md').read_text(encoding='utf-8')
    for token in (
        '49a747077',
        '90/90 = 100.0%',
        'v0.3.0',
    ):
        assert token in checklist, f'Missing token in v0.2.0 checklist: {token}'

    for rel_path in (
        'tests/test_regression_gate_v14.py',
        'tests/test_regression_gate_v15.py',
        'kenforma/ai/bench_v15.py',
        'kenforma/mcp/tools_v23.py',
        'kenforma/analysis/canonical_registry.py',
    ):
        assert (REPO_ROOT / rel_path).is_file(), f'Missing deliverable: {rel_path}'


def test_sprint_91_100_all_33_modules_zero_eager_occ_imports():
    mods = ', '.join(SPRINT_91_100_MODULES)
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
