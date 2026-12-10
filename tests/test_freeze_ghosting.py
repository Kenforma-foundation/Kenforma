"""Tests for Freeze-Bar snapshot cache & missing-reference ghosting (Sprint 106 Track 1)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from kenforma.part.freeze_ghosting import (
    FaceDescriptor,
    FreezeGhostingManager,
    FrozenFeatureEditError,
)


def test_freeze_bar_cache_and_edit_guard() -> None:
    mgr = FreezeGhostingManager()
    order = ['Base', 'Boss', 'Fillet', 'Hole']
    params = {'Base': {'d': 10}, 'Boss': {'h': 20}, 'Fillet': {'r': 2}, 'Hole': {'dia': 6}}
    faces = [
        FaceDescriptor('Base.top', 'Base', 'plane', (0.0, 0.0, 10.0), (0.0, 0.0, 1.0), 1000.0),
        FaceDescriptor('Boss.top', 'Boss', 'plane', (0.0, 0.0, 30.0), (0.0, 0.0, 1.0), 400.0),
    ]

    snap = mgr.freeze(order, 'Boss', params, faces)
    assert snap.frozen_features == ('Base', 'Boss')

    # Frozen prefix skips rebuild on unchanged params
    plan = mgr.plan_rebuild(order, params)
    assert plan.prefix_cache_hit is True
    assert plan.frozen_skipped == ('Base', 'Boss')
    assert plan.active_to_rebuild == ('Fillet', 'Hole')

    # Edits above/at freeze bar refused; edits below allowed
    with pytest.raises(FrozenFeatureEditError):
        mgr.guard_edit('Boss')
    mgr.guard_edit('Hole')

    mgr.unfreeze()
    mgr.guard_edit('Boss')


def test_missing_reference_ghosting_and_reattachment_suggestions() -> None:
    mgr = FreezeGhostingManager()
    old_faces = [
        FaceDescriptor('Boss.top', 'Boss', 'plane', (10.0, 10.0, 30.0), (0.0, 0.0, 1.0), 400.0),
        FaceDescriptor('Base.side_0', 'Base', 'plane', (50.0, 0.0, 5.0), (1.0, 0.0, 0.0), 500.0),
    ]
    mgr.record_active_faces(old_faces)

    # Upstream edit replaced Boss.top with NewBoss.top at nearly the same pose/area
    new_faces = [
        FaceDescriptor('NewBoss.top', 'NewBoss', 'plane', (10.5, 10.0, 31.0), (0.0, 0.0, 1.0), 410.0),
        FaceDescriptor('Base.side_0', 'Base', 'plane', (50.0, 0.0, 5.0), (1.0, 0.0, 0.0), 500.0),
    ]
    ghosts = mgr.audit_references({'Sketch_Hole': ['Boss.top']}, new_faces)
    assert len(ghosts) == 1
    assert ghosts[0].missing_face_id == 'Boss.top'

    cands = mgr.suggest_reattachments(ghosts[0], new_faces, top_k=2)
    assert cands[0].candidate_face_id == 'NewBoss.top'
    assert cands[0].score > 0.90
    assert cands[0].score > cands[1].score


def test_freeze_ghosting_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.part.freeze_ghosting import FreezeGhostingManager\n'
        'm = FreezeGhostingManager()\n'
        'assert m.snapshot is None\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
