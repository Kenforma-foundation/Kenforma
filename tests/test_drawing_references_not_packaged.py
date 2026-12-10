"""Third-party drawing scans stay out of the installed package."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def test_sdist_file_list_omits_drawing_references(tmp_path):
    repo_info = REPO / 'kenforma.egg-info'
    before = repo_info.stat().st_mtime if repo_info.exists() else None
    subprocess.run(
        [sys.executable, 'setup.py', 'egg_info', '--egg-base', str(tmp_path)],
        cwd=REPO,
        check=True,
        capture_output=True,
        text=True,
    )
    sources = next(tmp_path.glob('*.egg-info/SOURCES.txt'))
    text = sources.read_text(encoding='utf-8')
    assert 'docs/drawing-references/' not in text
    after = repo_info.stat().st_mtime if repo_info.exists() else None
    assert after == before
