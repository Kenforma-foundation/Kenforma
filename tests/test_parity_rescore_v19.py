"""Feature Parity Rescore v19 (253/261 = 96.9% Shipped) tests (Wave 11A)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

V19_STYLING_AND_HULL_MODULES = (
    'kenforma.geometry.subd_cage',
    'kenforma.gpu.silhouette_diff',
    'kenforma.gpu._silhouette_interior_edges',
    'kenforma.sheet_metal.from_hull',
    'kenforma.sheet_metal.hull_panel_export',
    'kenforma.export.glb_multimaterial',
    'kenforma.drawing.tables',
    'kenforma.assembly.sparse_se3_solver',
)


def test_competitive_matrix_v19_recount_96_9pct_shipped() -> None:
    matrix_path = REPO_ROOT / 'docs' / 'competitive-feature-matrix.md'
    text = matrix_path.read_text(encoding='utf-8')
    assert 'v19 rescore at main `e50184d7c`' in text
    assert '253 shipped / 1 Partial / 3 missing / 4 other over 261 rows — 96.9% shipped' in text
    assert '654 cumulative merged swarm PRs' in text

    shipped = partial = missing = other = 0
    must_have_total = must_have_shipped = 0
    in_feature_table = False
    flipped_seen: set[str] = set()
    targets = {
        'Freeform / T-spline / Realize Shape',
        'Freeform face push/pull',
        'Mesh / scan repair modeling',
    }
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
            cap = cells[0]
            status_cell = cells[4].lower()
            prio_cell = cells[5].lower() if len(cells) >= 6 else ''
            if status_cell.startswith('shipped'):
                shipped += 1
                if cap in targets:
                    flipped_seen.add(cap)
            elif status_cell.startswith('partial'):
                partial += 1
            elif status_cell.startswith('missing'):
                missing += 1
            else:
                other += 1
            if prio_cell == 'must-have':
                must_have_total += 1
                if status_cell.startswith('shipped'):
                    must_have_shipped += 1

    total = shipped + partial + missing + other
    assert total == 261
    assert (shipped, partial, missing, other) == (253, 1, 3, 4)
    assert (must_have_shipped, must_have_total) == (102, 102)
    assert flipped_seen == targets


def test_v19_styling_and_hull_modules_zero_eager_occ_imports() -> None:
    mods = ', '.join(V19_STYLING_AND_HULL_MODULES)
    code = (
        f'import sys, {mods}; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_readme_showcase_and_public_export_check(tmp_path: Path) -> None:
    readme = (REPO_ROOT / 'README.md').read_text(encoding='utf-8')
    for token in (
        '96.9%',
        '253/261',
        '60-Second Docker/OCC Quickstart',
        'docs/performance-benchmarks.md',
        'docker build -t kenforma .',
    ):
        assert token in readme, f'Missing README showcase token: {token}'

    docs_dir = tmp_path / 'docs'
    docs_dir.mkdir(parents=True, exist_ok=True)
    for rel in ('README.md', 'docs/competitive-feature-matrix.md'):
        dest = tmp_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text((REPO_ROOT / rel).read_text(encoding='utf-8'), encoding='utf-8')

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
