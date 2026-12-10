"""Tests for kenforma.drawing.weld_bend_table (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.drawing.weld_bend_table import (
    BendTableRow,
    SurfaceFinishSpec,
    WeldMapRow,
    compile_bend_table,
    compile_weld_map,
    evaluate_surface_finish,
)
from kenforma.units import degree, inch, mm


class TestSurfaceFinishISO1302:
    def test_grade_conversion_lay_allowance_and_svg_validity(self) -> None:
        res = evaluate_surface_finish(SurfaceFinishSpec(
            iso_grade='N7',
            removal_mode='required',
            lay='⊥',
            machining_allowance=1.5 * mm,
            process_note='GRIND',
        ))
        assert res.ra_um == pytest.approx(1.6, rel=1e-9)
        assert res.rz_um == pytest.approx(6.4, rel=1e-9)
        assert res.ra_microinch == pytest.approx(1.6 / 0.0254, rel=1e-6)
        assert res.iso_grade == 'N7'
        assert res.lay == '⊥'
        assert res.machining_allowance_mm == pytest.approx(1.5, rel=1e-9)
        root = ET.fromstring(res.svg_group)
        assert root.attrib['id'] == 'iso1302-surface-finish'

        # Ra -> nearest ISO grade
        by_ra = evaluate_surface_finish(SurfaceFinishSpec(ra_um=3.2, removal_mode='prohibited'))
        assert by_ra.iso_grade == 'N8'
        assert ET.fromstring(by_ra.svg_group) is not None

        payload = res.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_surface_finish_refusals(self) -> None:
        with pytest.raises(ValueError, match='either ra_um or iso_grade'):
            evaluate_surface_finish(SurfaceFinishSpec())
        with pytest.raises(ValueError, match='Unknown ISO roughness grade'):
            evaluate_surface_finish(SurfaceFinishSpec(iso_grade='N99'))
        with pytest.raises(ValueError, match='lay must be one of'):
            evaluate_surface_finish(SurfaceFinishSpec(ra_um=1.6, lay='Z'))
        with pytest.raises(TypeError, match='Pint length Quantity'):
            evaluate_surface_finish(SurfaceFinishSpec(ra_um=1.6, machining_allowance=1.0))


class TestBendAndWeldTables:
    def test_bend_sequence_table_svg_markdown_and_pint_parity(self) -> None:
        bends = [
            BendTableRow('B1', 'UP', 90.0, 2.0 * mm, 3.4 * mm, 0.44),
            BendTableRow('B2', 'DOWN', 45.0, 2.0 * mm, 1.5 * mm, 0.44),
        ]
        rep = compile_bend_table(bends)
        assert rep.total_bends == 2
        assert rep.up_bends == 1
        assert rep.down_bends == 1
        assert rep.total_bend_deduction_mm == pytest.approx(4.9, rel=1e-9)
        root = ET.fromstring(rep.svg_group)
        assert root.attrib['id'] == 'bend-sequence-table'
        assert '| B1 | UP |' in rep.markdown

        # Inch/mm Pint parity
        rep_in = compile_bend_table([BendTableRow('B1', 'UP', 90.0, 0.1 * inch, 0.15 * inch)])
        rep_mm = compile_bend_table([BendTableRow('B1', 'UP', 90.0, 2.54 * mm, 3.81 * mm)])
        assert rep_in.total_bend_deduction_mm == pytest.approx(rep_mm.total_bend_deduction_mm, rel=1e-9)

        with pytest.raises(ValueError, match='UP or DOWN'):
            compile_bend_table([BendTableRow('B1', 'LEFT', 90.0, 2.0 * mm, 3.0 * mm)])
        with pytest.raises(TypeError, match='length dimensionality'):
            compile_bend_table([BendTableRow('B1', 'UP', 90.0, 2.0 * degree, 3.0 * mm)])

        payload = rep.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_weld_map_summary_volume_svg_and_markdown(self) -> None:
        welds = [
            WeldMapRow('W1', 'fillet', 6.0 * mm, 100.0 * mm, process='GMAW', quantity=2),
            WeldMapRow('W2', 'v_groove', 8.0 * mm, 50.0 * mm, process='GTAW', quantity=1),
        ]
        rep = compile_weld_map(welds)
        # W1: 0.5 * 6^2 * 200 = 3600 mm^3; W2: 0.65 * 8^2 * 50 = 2080 mm^3 -> total = 5680 mm^3
        assert rep.total_welds == 3
        assert rep.total_weld_length_mm == pytest.approx(250.0, rel=1e-9)
        assert rep.total_deposited_volume_mm3 == pytest.approx(5680.0, rel=1e-9)
        assert rep.total_deposited_volume_cm3 == pytest.approx(5.68, rel=1e-9)
        root = ET.fromstring(rep.svg_group)
        assert root.attrib['id'] == 'weld-map-table'
        assert '| W1 | fillet |' in rep.markdown

        with pytest.raises(ValueError, match='process must be one of'):
            compile_weld_map([WeldMapRow('W1', 'fillet', 5 * mm, 50 * mm, process='MAGIC')])

        payload = rep.to_dict()
        assert json.loads(json.dumps(payload)) == payload


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "from kenforma.drawing.weld_bend_table import "
            "evaluate_surface_finish, compile_bend_table, compile_weld_map, SurfaceFinishSpec; "
            "assert evaluate_surface_finish(SurfaceFinishSpec(iso_grade='N6')).ra_um == 0.8; "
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
