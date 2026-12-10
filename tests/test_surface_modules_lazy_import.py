"""F2: surface modules import without loading pythonocc."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

_CHILD = r"""
import sys
sys.modules["OCC"] = None
import kenforma
import kenforma.geometry.surface_ops
import kenforma.geometry.class_a
import kenforma.geometry.surface_diagnostics
assert "OCC.Core" not in sys.modules
assert "split_face_by_curves" in dir(kenforma)
"""


def test_surface_modules_import_without_occ():
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(REPO)] + [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
    )
    proc = subprocess.run(
        [sys.executable, "-c", _CHILD],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
