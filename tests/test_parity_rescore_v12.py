"""Feature Parity Rescore v12 & v0.2.0/v0.3.0 Milestone Audit tests (Sprint 90 T4)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

SPRINT_81_90_OCC_MODULES = (
    'kenforma.features.occ_vapor_chamber',
    'kenforma.features.occ_truss_node',
    'kenforma.features.occ_planetary_carrier',
    'kenforma.features.occ_axial_compressor',
    'kenforma.features.occ_cryo_valve',
    'kenforma.features.occ_harmonic_flexspline',
    'kenforma.features.occ_hero_rocket_engine',
)

SPRINT_81_90_EXPORT_MODULES = (
    'kenforma.export.erp_bom_exporter',
    'kenforma.export.as9102_fair_export',
    'kenforma.export.design_review_pack',
)


def test_competitive_matrix_v12_counts_and_header():
    matrix_path = REPO_ROOT / 'docs' / 'competitive-feature-matrix.md'
    text = matrix_path.read_text(encoding='utf-8')
    assert 'v12 rescore at main `e48b997aa`' in text
    assert '358 merged swarm PRs' in text
    assert '128 deterministic tools' in text
    assert '65/65 (100.0%)' in text
    assert 'Hero Assembly v7 5-solid liquid rocket engine (`#5061`)' in text

    # Programmatically recount all rows in the competitive matrix tables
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
    assert shipped >= 216
    assert partial <= 22
    assert missing <= 19
    assert other == 4


def test_release_checklist_v12_and_deliverables_present():
    checklist = (REPO_ROOT / 'docs' / 'v0.2.0-release-checklist.md').read_text(encoding='utf-8')
    for token in (
        'e48b997aa',
        '90/90 = 100.0%',
        'v0.3.0',
    ):
        assert token in checklist, f'Missing token in v0.2.0 checklist: {token}'

    for rel_path in (
        'tests/test_regression_gate_v12.py',
        'tests/test_regression_gate_v13.py',
        'kenforma/ai/bench_v13.py',
        'kenforma/mcp/tools_v20.py',
        'kenforma/mcp/tools_v21.py',
    ):
        assert (REPO_ROOT / rel_path).is_file(), f'Missing deliverable: {rel_path}'


def test_sprint_81_90_occ_and_export_modules_zero_eager_occ_imports():
    mods = ', '.join(SPRINT_81_90_OCC_MODULES + SPRINT_81_90_EXPORT_MODULES)
    code = (
        f'import sys, {mods}; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_public_export_check_passes(tmp_path: Path):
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
