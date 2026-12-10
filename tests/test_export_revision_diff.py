"""Tests for Export v7 parametric revision diff & ECO change-impact analyzer."""

from __future__ import annotations

import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from kenforma.export.revision_diff import (
    BOMItemSnapshot,
    FeatureSnapshot,
    RevisionSnapshot,
    diff_revisions,
    snapshot_from_part,
)


def _base_rev() -> RevisionSnapshot:
    return RevisionSnapshot(
        part_number='BRK-100',
        revision='A',
        material='Al 6061-T6',
        mass_kg=1.200,
        cg_mm=(50.0, 20.0, 10.0),
        features=(
            FeatureSnapshot('Pad', 'extrude', {'depth_si': 0.010}, False, ('Pad.top', 'Pad.bottom')),
            FeatureSnapshot('Fillet1', 'fillet', {'radius_si': 0.003}, False, ('Fillet1.face_0',)),
        ),
        bom=(
            BOMItemSnapshot('BRK-100', 'Main Bracket', 1, 1.2, 42.0, 'Al 6061-T6', 'A'),
            BOMItemSnapshot('M6-SHCS', 'Socket Head Cap Screw', 4, 0.012, 0.35, '316SS', '1'),
        ),
    )


def test_cosmetic_and_minor_revision_diffs() -> None:
    rev_a = _base_rev()
    rev_same = RevisionSnapshot(
        part_number=rev_a.part_number,
        revision='A1',
        material=rev_a.material,
        mass_kg=rev_a.mass_kg,
        cg_mm=rev_a.cg_mm,
        features=rev_a.features,
        bom=rev_a.bom,
        metadata={'note': 'titleblock typo fix'},
    )
    res_cos = diff_revisions(rev_a, rev_same)
    assert res_cos.severity == 'COSMETIC'
    assert not res_cos.feature_deltas
    assert not res_cos.bom_deltas
    assert not res_cos.impacted_checks

    # Small 2% fillet tweak + BOM unit-cost update -> MINOR
    rev_minor = RevisionSnapshot(
        part_number='BRK-100',
        revision='B',
        material='Al 6061-T6',
        mass_kg=1.205,
        cg_mm=(50.2, 20.0, 10.0),
        features=(
            FeatureSnapshot('Pad', 'extrude', {'depth_si': 0.010}, False, ('Pad.top', 'Pad.bottom')),
            FeatureSnapshot('Fillet1', 'fillet', {'radius_si': 0.00306}, False, ('Fillet1.face_0',)),
        ),
        bom=(
            BOMItemSnapshot('BRK-100', 'Main Bracket', 1, 1.205, 44.0, 'Al 6061-T6', 'B'),
            BOMItemSnapshot('M6-SHCS', 'Socket Head Cap Screw', 4, 0.012, 0.35, '316SS', '1'),
        ),
    )
    res_min = diff_revisions(rev_a, rev_minor)
    assert res_min.severity == 'MINOR'
    assert len(res_min.feature_deltas) == 1
    assert res_min.feature_deltas[0].name == 'Fillet1'
    assert 'BOM_PROCUREMENT' in res_min.impacted_checks
    assert 'TOOLPATH_REGEN' in res_min.impacted_checks


def test_major_and_breaking_revision_diffs_and_eco_report() -> None:
    rev_a = _base_rev()
    # MAJOR: added rib, +10% mass, 3 mm CG shift, BOM qty increased
    rev_major = RevisionSnapshot(
        part_number='BRK-100',
        revision='B',
        material='Al 6061-T6',
        mass_kg=1.320,
        cg_mm=(53.0, 20.0, 10.0),
        features=(
            FeatureSnapshot('Pad', 'extrude', {'depth_si': 0.010}, False, ('Pad.top', 'Pad.bottom')),
            FeatureSnapshot('Fillet1', 'fillet', {'radius_si': 0.003}, False, ('Fillet1.face_0',)),
            FeatureSnapshot('Rib1', 'rib', {'thickness_si': 0.004}, False, ('Rib1.side_0',)),
        ),
        bom=(
            BOMItemSnapshot('BRK-100', 'Main Bracket', 1, 1.32, 48.0, 'Al 6061-T6', 'B'),
            BOMItemSnapshot('M6-SHCS', 'Socket Head Cap Screw', 6, 0.012, 0.35, '316SS', '1'),
        ),
    )
    res_maj = diff_revisions(rev_a, rev_major)
    assert res_maj.severity == 'MAJOR'
    assert res_maj.mass_delta_pct == pytest.approx(10.0, rel=1e-9)
    assert res_maj.cg_shift_mm == pytest.approx(3.0, rel=1e-9)
    assert res_maj.bom_cost_delta_usd == pytest.approx(6.70, rel=1e-9)
    assert 'ASSEMBLY_MATING' in res_maj.impacted_checks
    assert 'ECO Revision Diff: BRK-100 (A -> B)' in res_maj.markdown

    # BREAKING: removed feature + named face + material switch to 7075-T6
    rev_break = RevisionSnapshot(
        part_number='BRK-100',
        revision='C',
        material='Al 7075-T6',
        mass_kg=1.250,
        cg_mm=(50.0, 20.0, 10.0),
        features=(
            FeatureSnapshot('Pad', 'extrude', {'depth_si': 0.010}, False, ('Pad.top',)),
        ),
        bom=rev_a.bom,
    )
    res_brk = diff_revisions(rev_a, rev_break)
    assert res_brk.severity == 'BREAKING'
    assert res_brk.material_changed
    assert 'Pad.bottom' in res_brk.removed_named_faces
    assert 'Fillet1.face_0' in res_brk.removed_named_faces

    # Deterministic JSON roundtrip
    j1 = res_brk.to_json()
    j2 = res_brk.to_json()
    assert j1 == j2
    payload = json.loads(j1)
    assert payload['severity'] == 'BREAKING'
    assert 'Pad.bottom' in payload['removed_named_faces']


def test_snapshot_from_duck_typed_part_and_refusals() -> None:
    def _named_faces() -> list[str]:
        return ['Base.top', 'Base.bottom']

    fake_part = SimpleNamespace(
        name='PLATE-01',
        material=SimpleNamespace(name='316L Stainless'),
        _features=[
            SimpleNamespace(name='Base', kind='extrude', params={'depth_si': 0.012}, suppressed=False),
        ],
        named_faces=_named_faces,
    )
    snap = snapshot_from_part(fake_part, revision='A', mass_kg=2.5, cg_mm=(10.0, 20.0, 6.0))
    assert snap.part_number == 'PLATE-01'
    assert snap.material == '316L Stainless'
    assert snap.features[0].named_faces == ('Base.bottom', 'Base.top')

    with pytest.raises(TypeError):
        diff_revisions(snap, 'not-a-snapshot')  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        RevisionSnapshot('', 'A')
    with pytest.raises(ValueError):
        BOMItemSnapshot('PN-1', 'Bolt', -1, 0.01, 0.5)


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.export.revision_diff\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
