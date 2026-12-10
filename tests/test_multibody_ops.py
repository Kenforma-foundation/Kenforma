"""Tests for Multi-Body Solid Container & Combine Operations."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.features.multibody_ops import MultiBodyContainer, VALID_COMBINE_OPS


def test_multibody_validation_and_zero_occ_import_hygiene():
    assert VALID_COMBINE_OPS == ('add', 'subtract', 'common')
    mb = MultiBodyContainer()
    assert len(mb) == 0
    with pytest.raises(ValueError, match='Body name'):
        mb.add_body('', None)
    with pytest.raises(KeyError, match='not found'):
        mb.get('missing')
    with pytest.raises(ValueError, match='op must be one of'):
        mb.combine('xor', 'a', ['b'])

    code = (
        'import sys, kenforma.features.multibody_ops; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_multibody_merge_false_copy_combine_keep_delete_and_step(tmp_path: Path):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    mb = MultiBodyContainer()
    base = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 40.0, 30.0, 10.0).Shape()
    boss = BRepPrimAPI_MakeBox(gp_Pnt(10.0, 10.0, 10.0), 10.0, 10.0, 10.0).Shape()
    pin = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(15.0, 15.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 3.0, 22.0).Shape()

    mb.add_body('Base', base, merge=False)
    mb.add_body('Boss', boss, merge=False)
    mb.add_body('Pin', pin, merge=False)
    assert len(mb) == 3

    # Copy body with translation
    mb.copy_body('Boss', 'BossCopy', translate_mm=(50.0, 0.0, 0.0))
    assert len(mb) == 4
    assert mb.get('BossCopy').volume_mm3 == pytest.approx(1000.0, rel=1e-4)

    # Combine add: Base + Boss -> Housing
    housing = mb.combine('add', 'Base', ['Boss'], new_name='Housing')
    assert housing.is_valid is True
    assert housing.volume_mm3 == pytest.approx(13000.0, rel=1e-4)

    # Combine subtract: Housing - Pin
    drilled = mb.combine('subtract', 'Housing', ['Pin'], keep_tools=False)
    assert drilled.is_valid is True
    assert drilled.volume_mm3 < 13000.0

    # Keep only Housing
    removed = mb.keep_bodies(['Housing'])
    assert removed == ('BossCopy',)
    assert mb.names == ('Housing',)

    snap = mb.snapshot()
    assert snap.body_count == 1
    assert json.dumps(snap.to_dict())

    step_path = mb.export_step(tmp_path / 'multibody.step')
    assert 'ISO-10303-21' in step_path.read_text(encoding='utf-8', errors='ignore')
