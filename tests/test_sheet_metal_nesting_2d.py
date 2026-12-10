"""Tests for kenforma.sheet_metal.nesting_2d (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
import math
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.sheet_metal.nesting_2d import (
    NestedSheet,
    NestingResult,
    NestPart,
    PlacedNestPart,
    SheetStock,
    nest_flat_patterns,
    verify_no_overlaps,
)
from kenforma.units import degree, inch, mm


class TestNesting2D:
    def test_multi_part_nesting_no_overlaps_and_svg_roundtrip(self) -> None:
        stock = SheetStock(width=300.0 * mm, height=200.0 * mm, kerf=1.0 * mm, margin=5.0 * mm)
        parts = [
            NestPart('bracket_A', 80.0 * mm, 60.0 * mm, quantity=3),
            NestPart('plate_B', 120.0 * mm, 40.0 * mm, quantity=2),
            NestPart('gusset_C', 45.0 * mm, 35.0 * mm, quantity=4),
        ]
        res = nest_flat_patterns(parts, stock)
        assert isinstance(res, NestingResult)
        assert res.total_parts_placed == 9
        assert res.unplaced_part_ids == ()
        assert res.total_sheets >= 1
        assert 0.0 < res.overall_utilization_pct <= 100.0
        assert math.isclose(res.overall_utilization_pct + res.scrap_pct, 100.0, rel_tol=1e-9)

        for sheet in res.sheets:
            assert verify_no_overlaps(sheet, stock) is True

        svg = res.to_svg(0)
        root = ET.fromstring(svg)
        assert root.tag.endswith('svg')

        payload = res.to_dict()
        assert json.loads(json.dumps(payload)) == payload
        assert payload['total_parts_placed'] == 9

    def test_rotation_90_enables_fit_and_improves_utilization(self) -> None:
        # Usable interior: 200 x 100 mm; part is 35 x 140 mm (fits only when rotated 90°)
        stock = SheetStock(width=210.0 * mm, height=110.0 * mm, kerf=1.0 * mm, margin=5.0 * mm)
        no_rot = nest_flat_patterns(
            [NestPart('strip', 35.0 * mm, 140.0 * mm, quantity=2, allow_rotate_90=False)],
            stock,
        )
        assert no_rot.total_parts_placed == 0
        assert no_rot.unplaced_part_ids == ('strip', 'strip')

        with_rot = nest_flat_patterns(
            [NestPart('strip', 35.0 * mm, 140.0 * mm, quantity=2, allow_rotate_90=True)],
            stock,
        )
        assert with_rot.total_parts_placed == 2
        assert with_rot.total_sheets == 1
        assert all(p.rotated_90 for p in with_rot.sheets[0].placements)
        assert verify_no_overlaps(with_rot.sheets[0], stock) is True
        assert with_rot.overall_utilization_pct > no_rot.overall_utilization_pct

    def test_multi_sheet_overflow_and_oversized_unplaced(self) -> None:
        stock = SheetStock(width=110.0 * mm, height=110.0 * mm, kerf=0.5 * mm, margin=5.0 * mm)
        parts = [
            NestPart('tile', 48.0 * mm, 48.0 * mm, quantity=6),
            NestPart('too_big', 150.0 * mm, 40.0 * mm, quantity=1),
        ]
        res = nest_flat_patterns(parts, stock)
        assert res.total_parts_placed == 6
        assert res.total_sheets == 2
        assert res.unplaced_part_ids == ('too_big',)
        for sheet in res.sheets:
            assert verify_no_overlaps(sheet, stock) is True

    def test_verify_no_overlaps_detects_violation(self) -> None:
        stock = SheetStock(width=100.0 * mm, height=100.0 * mm, kerf=1.0 * mm, margin=5.0 * mm)
        bad_overlap = NestedSheet(
            sheet_index=0,
            placements=(
                PlacedNestPart('a', 10.0, 10.0, 30.0, 30.0, False),
                PlacedNestPart('b', 35.0, 10.0, 30.0, 30.0, False),
            ),
            used_area_mm2=1800.0,
            utilization_pct=18.0,
        )
        assert verify_no_overlaps(bad_overlap, stock) is False

        bad_margin = NestedSheet(
            sheet_index=0,
            placements=(PlacedNestPart('a', 2.0, 10.0, 20.0, 20.0, False),),
            used_area_mm2=400.0,
            utilization_pct=4.0,
        )
        assert verify_no_overlaps(bad_margin, stock) is False

    def test_inch_mm_equivalence_and_pint_refusals(self) -> None:
        s_in = SheetStock(width=10.0 * inch, height=10.0 * inch, kerf=0.0 * inch, margin=0.5 * inch)
        s_mm = SheetStock(width=254.0 * mm, height=254.0 * mm, kerf=0.0 * mm, margin=12.7 * mm)
        r_in = nest_flat_patterns([NestPart('p', 4.0 * inch, 2.0 * inch, quantity=4)], s_in)
        r_mm = nest_flat_patterns([NestPart('p', 101.6 * mm, 50.8 * mm, quantity=4)], s_mm)
        assert math.isclose(r_in.overall_utilization_pct, r_mm.overall_utilization_pct, rel_tol=1e-9)

        with pytest.raises(TypeError, match='length Quantity'):
            NestPart('bad', 50.0, 20.0 * mm)
        with pytest.raises(TypeError, match='length Quantity'):
            NestPart('bad_deg', 45.0 * degree, 20.0 * mm)
        with pytest.raises(TypeError, match='length Quantity'):
            SheetStock(width=300.0, height=200.0 * mm)
        with pytest.raises(ValueError, match='usable interior'):
            SheetStock(width=10.0 * mm, height=10.0 * mm, margin=5.0 * mm)
        with pytest.raises(ValueError, match='non-empty'):
            nest_flat_patterns([], s_mm)


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "from kenforma.sheet_metal.nesting_2d import NestPart, SheetStock, nest_flat_patterns; "
            "from kenforma.units import mm; "
            "r = nest_flat_patterns([NestPart('a', 40*mm, 30*mm, 3)], SheetStock(200*mm, 150*mm)); "
            "assert r.total_parts_placed == 3; "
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
