"""Tests for kenforma.assembly.interference_audit (plain + OCC narrowphase)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.assembly.interference_audit import (
    InterferenceAuditReport,
    PairAuditEntry,
    audit_assembly_clearances,
)


class TestAABBBroadphaseAudit:
    def test_overlapping_touching_and_separated_trio(self) -> None:
        bboxes = {
            'box_a': ((0.0, 0.0, 0.0), (20.0, 20.0, 20.0)),
            # Overlaps box_a by 10x10x10 = 1000 mm^3
            'box_b': ((10.0, 10.0, 10.0), (30.0, 30.0, 30.0)),
            # Touches box_a at x=0 (contact), separated from box_b by 10 mm
            'box_c': ((-10.0, 0.0, 0.0), (0.0, 20.0, 20.0)),
        }
        report = audit_assembly_clearances(bboxes, min_required_clearance_mm=0.0)
        assert isinstance(report, InterferenceAuditReport)
        assert len(report.entries) == 3
        assert report.n_interferences == 1
        assert report.n_contacts == 1
        assert report.n_clearances == 1
        assert report.passed is False
        assert math.isclose(report.min_clearance_mm, 0.0, abs_tol=1e-12)

        by_pair = {e.pair: e for e in report.entries}
        ab = by_pair[('box_a', 'box_b')]
        assert isinstance(ab, PairAuditEntry)
        assert ab.status == 'interference'
        assert math.isclose(ab.overlap_volume_mm3, 1000.0, rel_tol=1e-9)
        assert ab.meets_clearance is False

        ac = by_pair[('box_a', 'box_c')]
        assert ac.status == 'contact'
        assert math.isclose(ac.min_distance_mm, 0.0, abs_tol=1e-12)
        assert ac.meets_clearance is True

        bc = by_pair[('box_b', 'box_c')]
        assert bc.status == 'clearance'
        assert math.isclose(bc.min_distance_mm, 10.0, rel_tol=1e-9)
        assert bc.meets_clearance is True

        # Markdown + JSON roundtrip
        md = report.to_markdown()
        assert 'box_a <-> box_b' in md
        assert 'interference' in md
        assert 'FAIL' in md
        payload = report.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_min_required_clearance_violation(self) -> None:
        bboxes = {
            'part_1': (0.0, 0.0, 0.0, 10.0, 10.0, 10.0),
            'part_2': (12.0, 0.0, 0.0, 22.0, 10.0, 10.0),
        }
        ok = audit_assembly_clearances(bboxes, min_required_clearance_mm=2.0)
        assert ok.passed is True
        assert ok.n_clearances == 1
        assert math.isclose(ok.min_clearance_mm, 2.0, rel_tol=1e-9)

        tight = audit_assembly_clearances(bboxes, min_required_clearance_mm=3.0)
        assert tight.passed is False
        assert tight.entries[0].status == 'clearance'
        assert tight.entries[0].meets_clearance is False

    def test_invalid_inputs_refused(self) -> None:
        with pytest.raises(ValueError, match='at least 2'):
            audit_assembly_clearances({'only_one': (0, 0, 0, 1, 1, 1)})
        with pytest.raises(ValueError, match='min > max'):
            audit_assembly_clearances({
                'a': (10, 0, 0, 5, 1, 1),
                'b': (0, 0, 0, 1, 1, 1),
            })
        with pytest.raises(ValueError, match='finite and >= 0'):
            audit_assembly_clearances(
                {'a': (0, 0, 0, 1, 1, 1), 'b': (2, 0, 0, 3, 1, 1)},
                min_required_clearance_mm=-1.0,
            )
        with pytest.raises(ValueError, match='missing shape'):
            audit_assembly_clearances(
                {'a': (0, 0, 0, 1, 1, 1), 'b': (2, 0, 0, 3, 1, 1)},
                occ_shapes={'a': object()},
            )


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "from kenforma.assembly.interference_audit import audit_assembly_clearances; "
            "r = audit_assembly_clearances({'a': (0,0,0,10,10,10), 'b': (15,0,0,25,10,10)}); "
            "assert r.passed and r.n_clearances == 1; "
            "bad = [k for k in sys.modules if k.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
            "assert not bad, f'Heavy modules loaded: {bad}'"
        )
        proc = subprocess.run(
            [sys.executable, '-c', code],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
class TestOCCNarrowphaseAudit:
    def test_occ_overlap_contact_and_clearance(self) -> None:
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt

        # box_a: [0, 20]^3
        # box_b: [10, 30] x [10, 30] x [10, 30] -> exact 10x10x10 = 1000 mm^3 overlap with box_a
        # box_c: [-10, 0] x [0, 20] x [0, 20] -> exact face contact with box_a at x=0
        # box_d: [35, 45] x [10, 30] x [10, 30] -> separated by exact 5.0 mm from box_b
        box_a = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(20.0, 20.0, 20.0)).Shape()
        box_b = BRepPrimAPI_MakeBox(gp_Pnt(10.0, 10.0, 10.0), gp_Pnt(30.0, 30.0, 30.0)).Shape()
        box_c = BRepPrimAPI_MakeBox(gp_Pnt(-10.0, 0.0, 0.0), gp_Pnt(0.0, 20.0, 20.0)).Shape()
        box_d = BRepPrimAPI_MakeBox(gp_Pnt(35.0, 10.0, 10.0), gp_Pnt(45.0, 30.0, 30.0)).Shape()

        bboxes = {
            'box_a': (0.0, 0.0, 0.0, 20.0, 20.0, 20.0),
            'box_b': (10.0, 10.0, 10.0, 30.0, 30.0, 30.0),
            'box_c': (-10.0, 0.0, 0.0, 0.0, 20.0, 20.0),
            'box_d': (35.0, 10.0, 10.0, 45.0, 30.0, 30.0),
        }
        shapes = {'box_a': box_a, 'box_b': box_b, 'box_c': box_c, 'box_d': box_d}

        report = audit_assembly_clearances(bboxes, min_required_clearance_mm=0.0, occ_shapes=shapes)
        assert report.n_interferences == 1
        assert report.n_contacts == 1
        assert report.n_clearances == 4
        assert report.passed is False

        by_pair = {e.pair: e for e in report.entries}
        assert by_pair[('box_a', 'box_b')].status == 'interference'
        assert math.isclose(by_pair[('box_a', 'box_b')].overlap_volume_mm3, 1000.0, rel_tol=1e-4)
        assert by_pair[('box_a', 'box_c')].status == 'contact'
        assert math.isclose(by_pair[('box_a', 'box_c')].min_distance_mm, 0.0, abs_tol=1e-6)
        assert by_pair[('box_b', 'box_d')].status == 'clearance'
        assert math.isclose(by_pair[('box_b', 'box_d')].min_distance_mm, 5.0, rel_tol=1e-6)
