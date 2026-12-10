"""
tests/test_structural_profiles_cutlist.py
=========================================
Tests for Phase 3 Structural Weldments & Routing: standard AISC/ISO
structural profiles, exact section properties, mitered structural members,
grouped Weldment BOM Cut-Lists (dict/JSON/CSV), zero-OCC import hygiene,
and watertight 3-D OCCT structural member solids.
"""

from __future__ import annotations

import csv
import io
import json
import math
import os
import subprocess
import sys

import pytest

from kenforma.routing import (
    STRUCTURAL_CATALOG,
    AngleIron,
    CChannel,
    CircularTube,
    ISection,
    RectangularTube,
    StructuralMember,
    build_member_shape,
    build_weldment_cut_list,
    get_structural_profile,
)
from kenforma.units import degree, inch, mm


# ── Plain-tier section properties & AISC/ISO catalog ─────────────────────────

class TestStructuralProfilesAndCatalog:

    def test_builtin_aisc_iso_catalog_entries(self):
        expected = {
            'W8x18',
            'HSS_2x2x0.125',
            'L2x2x0.25',
            'C6x8.2',
            'PIPE_2_SCH40',
            'ISO_HEA100',
        }
        assert expected.issubset(set(STRUCTURAL_CATALOG))

        # Case-insensitive lookup + physical sanity checks
        hea = get_structural_profile('iso_hea100')
        assert isinstance(hea, ISection)
        assert hea.standard == 'ISO'
        # HEA100 nominal: A = 2*100*8 + 80*5 = 2000 mm^2, mass ~ 15.7 kg/m
        assert hea.area_mm2 == pytest.approx(2000.0, rel=1e-6)
        assert hea.linear_mass_kg_per_m == pytest.approx(2000.0 * 1e-6 * 7850.0, rel=1e-6)
        assert hea.ix_mm4 > hea.iy_mm4 > 0.0
        assert hea.sx_mm3 > 0.0 and hea.sy_mm3 > 0.0

        w8 = get_structural_profile('W8x18')
        assert w8.standard == 'AISC'
        assert 24.0 < w8.linear_mass_kg_per_m < 30.0  # ~18 lb/ft ≈ 26.8 kg/m

    def test_exact_analytic_section_properties(self):
        # Rectangular tube 100x60x5 mm
        rt = RectangularTube(100.0 * mm, 60.0 * mm, 5.0 * mm)
        assert rt.area_mm2 == pytest.approx(100 * 60 - 90 * 50, rel=1e-9)
        assert rt.ix_mm4 == pytest.approx((100 * 60**3 - 90 * 50**3) / 12.0, rel=1e-9)
        assert rt.sy_mm3 == pytest.approx(rt.iy_mm4 / 50.0, rel=1e-9)

        # Circular tube OD=60 mm, t=5 mm (ro=30, ri=25)
        ct = CircularTube(60.0 * mm, 5.0 * mm)
        assert ct.area_mm2 == pytest.approx(math.pi * (30**2 - 25**2), rel=1e-9)
        assert ct.ix_mm4 == pytest.approx((math.pi / 4.0) * (30**4 - 25**4), rel=1e-9)
        assert ct.ix_mm4 == pytest.approx(ct.iy_mm4)

        # Equal angle iron 50x50x5 mm -> Ix == Iy
        ang = AngleIron(50.0 * mm, 50.0 * mm, 5.0 * mm)
        assert ang.area_mm2 == pytest.approx(475.0, rel=1e-9)
        assert ang.ix_mm4 == pytest.approx(ang.iy_mm4, rel=1e-9)

        # C-channel 100x50x5x8 mm
        cc = CChannel(100.0 * mm, 50.0 * mm, 5.0 * mm, 8.0 * mm)
        assert cc.area_mm2 == pytest.approx(2 * 50 * 8 + 84 * 5, rel=1e-9)
        assert cc.ix_mm4 > cc.iy_mm4 > 0.0

    def test_pint_unit_refusals_and_geometry_bounds(self):
        with pytest.raises(TypeError):
            ISection(100.0, 100.0 * mm, 5.0 * mm, 8.0 * mm)
        with pytest.raises(TypeError):
            RectangularTube(50.0 * mm, 50.0, 5.0 * mm)
        with pytest.raises(ValueError):
            CircularTube(20.0 * mm, 10.0 * mm)  # 2*t == od
        with pytest.raises(KeyError):
            get_structural_profile('NO_SUCH_PROFILE')
        with pytest.raises(TypeError):
            StructuralMember('HSS_2x2x0.125', (0, 0, 0), (100 * mm, 0 * mm, 0 * mm))
        with pytest.raises(TypeError):
            StructuralMember(
                'HSS_2x2x0.125',
                (0 * mm, 0 * mm, 0 * mm),
                (500 * mm, 0 * mm, 0 * mm),
                start_miter_angle=45.0,  # bare float angle refused
            )


class TestWeldmentBOMCutList:

    def test_four_member_mitered_frame_grouping_json_and_csv(self):
        # 1000 x 600 mm rectangular mitered frame of HSS_2x2x0.125
        zero = 0.0 * mm
        L = 1000.0 * mm
        W = 600.0 * mm
        m45 = 45.0 * degree

        members = [
            StructuralMember('HSS_2x2x0.125', (zero, zero, zero), (L, zero, zero),
                             start_miter_angle=m45, end_miter_angle=-m45, name='FrontRail'),
            StructuralMember('HSS_2x2x0.125', (L, W, zero), (zero, W, zero),
                             start_miter_angle=m45, end_miter_angle=-m45, name='RearRail'),
            StructuralMember('HSS_2x2x0.125', (L, zero, zero), (L, W, zero),
                             start_miter_angle=m45, end_miter_angle=-m45, name='RightSide'),
            StructuralMember('HSS_2x2x0.125', (zero, W, zero), (zero, zero, zero),
                             start_miter_angle=m45, end_miter_angle=-m45, name='LeftSide'),
        ]
        cut_list = build_weldment_cut_list(members)
        # 2 distinct lengths (600 mm qty=2, 1000 mm qty=2)
        assert len(cut_list.items) == 2
        assert cut_list.total_members == 4
        assert cut_list.total_length_mm == pytest.approx(3200.0, rel=1e-6)
        assert cut_list.total_mass_kg == pytest.approx(sum(m.mass_kg for m in members), rel=1e-6)

        by_len = {round(it.length_mm): it for it in cut_list.items}
        assert by_len[600].quantity == 2
        assert by_len[1000].quantity == 2
        assert by_len[1000].start_miter_deg == pytest.approx(45.0)
        assert by_len[1000].end_miter_deg == pytest.approx(45.0)

        # Deterministic JSON & CSV round-trip
        parsed = json.loads(cut_list.to_json())
        assert parsed['n_items'] == 2
        assert parsed['total_members'] == 4

        rows = list(csv.DictReader(io.StringIO(cut_list.to_csv())))
        assert len(rows) == 2
        assert {int(r['quantity']) for r in rows} == {2}

    def test_zero_occ_import_on_fresh_subprocess(self):
        env = dict(os.environ)
        env['MPLCONFIGDIR'] = '/tmp/mpl'
        code = (
            'import sys; '
            'from kenforma.routing import get_structural_profile, StructuralMember, build_weldment_cut_list; '
            'assert not any(m == "OCC" or m.startswith("OCC.") for m in sys.modules); '
            'print("ROUTING_PROBE_OK")'
        )
        proc = subprocess.run(
            [sys.executable, '-c', code],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert 'ROUTING_PROBE_OK' in proc.stdout


# ── OCC 3-D Structural Solid Tests ───────────────────────────────────────────

def _assert_watertight_and_volume(shape, expected_vol_mm3: float, rel: float = 1e-2) -> float:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer

    assert BRepCheck_Analyzer(shape).IsValid()
    fb = ShapeAnalysis_FreeBounds(shape)
    free_edges = 0
    exp = TopExp_Explorer(fb.GetOpenWires(), TopAbs_EDGE)
    while exp.More():
        free_edges += 1
        exp.Next()
    assert free_edges == 0, f'Expected watertight solid, found {free_edges} free edges'

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    vol = float(props.Mass())
    assert vol == pytest.approx(expected_vol_mm3, rel=rel)
    return vol


@pytest.mark.occ
class TestStructuralMemberOCC:

    @pytest.mark.parametrize('designation', [
        'ISO_HEA100',
        'HSS_2x2x0.125',
        'PIPE_2_SCH40',
        'L2x2x0.25',
        'C6x8.2',
    ])
    def test_straight_catalog_members_watertight_and_exact_volume(self, designation):
        member = StructuralMember(
            designation,
            (0.0 * mm, 0.0 * mm, 0.0 * mm),
            (500.0 * mm, 0.0 * mm, 0.0 * mm),
            name=f'beam_{designation}',
        )
        shape = build_member_shape(member)
        expected_vol = member.profile.area_mm2 * 500.0
        _assert_watertight_and_volume(shape, expected_vol, rel=1e-3)

    def test_mitered_tube_member_watertight(self):
        member = StructuralMember(
            'HSS_2x2x0.125',
            (0.0 * mm, 0.0 * mm, 0.0 * mm),
            (600.0 * mm, 0.0 * mm, 0.0 * mm),
            start_miter_angle=45.0 * degree,
            end_miter_angle=-45.0 * degree,
            name='MiterRail',
        )
        shape = build_member_shape(member)
        # Symmetric +45 / -45 miter cuts preserve centroidal volume = A * L
        expected_vol = member.profile.area_mm2 * 600.0
        _assert_watertight_and_volume(shape, expected_vol, rel=2e-2)
