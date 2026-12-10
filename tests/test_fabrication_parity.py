"""Tests for Sprint 7 Track 3 Fabrication Depth:
- Sheet Metal: ``tab_and_slot`` and ``lofted_bend``
- Weldments: ``trim_extend_member`` and ``end_cap``

Covers plain-tier math/validation/cut-list integration, zero-OCC/scipy/networkx
import probes, and ``@pytest.mark.occ`` watertight B-Rep solid verification.
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.routing import (
    EndCapSpec,
    StructuralMember,
    build_weldment_cut_list,
    end_cap,
    get_structural_profile,
    trim_extend_member,
)
from kenforma.sheet_metal import (
    LoftedBendResult,
    TabAndSlotResult,
    lofted_bend,
    tab_and_slot,
)
from kenforma.units import mm


# ---------------------------------------------------------------------------
# Plain-tier unit tests
# ---------------------------------------------------------------------------


def test_tab_and_slot_math_clearance_and_validation() -> None:
    res = tab_and_slot(
        edge_length=120.0 * mm,
        thickness=2.0 * mm,
        count=3,
        tab_length=12.0 * mm,
        tab_height=6.0 * mm,
        slot_clearance=0.25 * mm,
    )
    assert isinstance(res, TabAndSlotResult)
    assert len(res.tabs) == 3
    assert len(res.slots) == 3
    for tb, sl in zip(res.tabs, res.slots):
        assert tb.center_mm == pytest.approx(sl.center_mm)
        assert sl.length_mm == pytest.approx(12.5)
        assert sl.width_mm == pytest.approx(2.5)
    # Even spacing: centers symmetric around 60 mm.
    assert res.tabs[1].center_mm == pytest.approx(60.0)
    assert res.tabs[0].center_mm + res.tabs[2].center_mm == pytest.approx(120.0)
    assert res.to_dict()['count'] == 3

    with pytest.raises(TypeError, match='length Quantity'):
        tab_and_slot(120.0, 2.0 * mm, 2, 10.0 * mm, 5.0 * mm, 0.2 * mm)
    with pytest.raises(ValueError, match='exceed edge_length'):
        tab_and_slot(20.0 * mm, 2.0 * mm, 3, 10.0 * mm, 5.0 * mm, 0.2 * mm)


def test_lofted_bend_flat_pattern_and_validation() -> None:
    res = lofted_bend(
        width=100.0 * mm,
        depth=80.0 * mm,
        diameter=50.0 * mm,
        height=70.0 * mm,
        thickness=2.0 * mm,
        bend_radius=2.0 * mm,
        k_factor=0.44,
        facet_count=16,
    )
    assert isinstance(res, LoftedBendResult)
    assert res.total_bend_lines >= 6
    assert len(res.flat_pattern.bend_lines) == res.total_bend_lines
    assert res.flat_pattern.area > 0.0
    assert res.flat_pattern.width > 0.0
    assert res.flat_pattern.height > 0.0
    assert len(res.flat_pattern.outer_contour) >= 10

    with pytest.raises(TypeError, match='length Quantity'):
        lofted_bend(100.0, 80.0 * mm, 50.0 * mm, 70.0 * mm, 2.0 * mm)
    with pytest.raises(ValueError, match='multiple of 4'):
        lofted_bend(100.0 * mm, 80.0 * mm, 50.0 * mm, 70.0 * mm, 2.0 * mm, facet_count=10)


def test_trim_extend_member_updates_length_miter_and_cut_list() -> None:
    member = StructuralMember(
        'HSS_2x2x0.125',
        (0.0 * mm, 0.0 * mm, 0.0 * mm),
        (500.0 * mm, 0.0 * mm, 0.0 * mm),
        name='Rail_1',
    )

    # 1. Trim end at x=400 mm with a 45-degree miter plane normal (1, 1, 0).
    trimmed = trim_extend_member(
        member,
        plane_point=(400.0 * mm, 0.0 * mm, 0.0 * mm),
        plane_normal=(1.0, 1.0, 0.0),
        end='end',
    )
    assert trimmed.length_mm == pytest.approx(400.0, abs=1e-6)
    assert trimmed.end_miter_deg == pytest.approx(45.0, abs=1e-6)
    assert trimmed.start_miter_deg == pytest.approx(0.0)

    # 2. Extend start back to x=-100 mm with a square cut plane normal (1, 0, 0).
    extended = trim_extend_member(
        trimmed,
        plane_point=(-100.0 * mm, 0.0 * mm, 0.0 * mm),
        plane_normal=(1.0, 0.0, 0.0),
        end='start',
    )
    assert extended.length_mm == pytest.approx(500.0, abs=1e-6)
    assert extended.start_miter_deg == pytest.approx(0.0, abs=1e-6)
    assert extended.end_miter_deg == pytest.approx(45.0, abs=1e-6)

    # Cut list reflects exact trimmed length & miter angle.
    cut_list = build_weldment_cut_list([trimmed])
    assert len(cut_list.items) == 1
    assert cut_list.items[0].length_mm == pytest.approx(400.0, abs=1e-3)
    assert cut_list.items[0].end_miter_deg == pytest.approx(45.0, abs=1e-3)

    # Parallel plane must be refused.
    with pytest.raises(ValueError, match='parallel'):
        trim_extend_member(member, (0.0 * mm, 10.0 * mm, 0.0 * mm), (0.0, 1.0, 0.0))


def test_end_cap_flush_inset_and_chamfer_metadata() -> None:
    prof = get_structural_profile('HSS_2x2x0.125')
    cap_flush = end_cap(prof, thickness=6.0 * mm)
    cap_inset = end_cap(prof, thickness=6.0 * mm, inset=3.0 * mm)
    cap_chamf = end_cap(prof, thickness=6.0 * mm, chamfer=4.0 * mm)

    assert isinstance(cap_flush, EndCapSpec)
    assert cap_flush.width_mm == pytest.approx(prof.width_mm)
    assert cap_inset.width_mm == pytest.approx(prof.width_mm - 6.0)
    assert cap_chamf.area_mm2 == pytest.approx(cap_flush.area_mm2 - 2.0 * 16.0)
    assert cap_flush.mass_kg > cap_chamf.mass_kg > cap_inset.mass_kg
    assert cap_chamf.to_cut_list_dict()['chamfer_mm'] == pytest.approx(4.0)

    pipe_cap = end_cap('PIPE_2_SCH40', thickness=5.0 * mm, inset=2.0 * mm, chamfer=1.0 * mm)
    assert pipe_cap.shape_kind == 'circular'
    assert pipe_cap.diameter_mm is not None and pipe_cap.diameter_mm > 0.0

    with pytest.raises(TypeError, match='length Quantity'):
        end_cap(prof, thickness=6.0)


def test_pure_python_zero_occ_scipy_networkx_import_probe() -> None:
    """Fresh subprocess confirms routing/weldment_ops & sheet_metal load with 0 OCC/scipy/networkx."""
    code = (
        "import sys\n"
        "for mod in ('OCC', 'OCC.Core', 'scipy', 'networkx'):\n"
        "    sys.modules[mod] = None\n"
        "import kenforma.routing as r\n"
        "import kenforma.sheet_metal as sm\n"
        "assert hasattr(r, 'trim_extend_member') and hasattr(r, 'end_cap')\n"
        "assert hasattr(sm, 'tab_and_slot') and hasattr(sm, 'lofted_bend')\n"
        "print('FAB_IMPORT_PROBE_OK')\n"
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=True)
    assert 'FAB_IMPORT_PROBE_OK' in proc.stdout


# ---------------------------------------------------------------------------
# Real OpenCASCADE 8.0.1.2 tests (@pytest.mark.occ)
# ---------------------------------------------------------------------------


def _assert_watertight_valid_solid(shape) -> float:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer

    assert shape is not None and not shape.IsNull()
    assert BRepCheck_Analyzer(shape).IsValid()
    bounds = ShapeAnalysis_FreeBounds(shape)
    assert not TopExp_Explorer(bounds.GetClosedWires(), TopAbs_EDGE).More()
    assert not TopExp_Explorer(bounds.GetOpenWires(), TopAbs_EDGE).More()
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    vol = float(props.Mass())
    assert vol > 0.0
    return vol


@pytest.mark.occ
def test_occ_tab_and_slot_watertight_solids() -> None:
    res = tab_and_slot(
        edge_length=100.0 * mm,
        thickness=2.0 * mm,
        count=2,
        tab_length=15.0 * mm,
        tab_height=5.0 * mm,
        slot_clearance=0.2 * mm,
    )
    v_tab = _assert_watertight_valid_solid(res.build_tab_plate_shape())
    v_slot = _assert_watertight_valid_solid(res.build_slotted_plate_shape())
    base_vol = res.plate_depth_mm * res.edge_length_mm * res.thickness_mm
    assert v_tab == pytest.approx(base_vol + 2 * 15.0 * 5.0 * 2.0, rel=1e-4)
    assert v_slot == pytest.approx(base_vol - 2 * 15.4 * 2.4 * 2.0, rel=1e-4)


@pytest.mark.occ
def test_occ_lofted_bend_watertight_solid() -> None:
    res = lofted_bend(
        width=80.0 * mm,
        depth=80.0 * mm,
        diameter=40.0 * mm,
        height=60.0 * mm,
        thickness=2.0 * mm,
    )
    vol = _assert_watertight_valid_solid(res.build_shape())
    assert vol > 0.0


@pytest.mark.occ
def test_occ_end_cap_rectangular_and_circular_watertight_solids() -> None:
    rect_cap = end_cap('HSS_2x2x0.125', thickness=6.0 * mm, chamfer=4.0 * mm)
    v_rect = _assert_watertight_valid_solid(rect_cap.build_shape())
    assert v_rect == pytest.approx(rect_cap.volume_mm3, rel=1e-4)

    circ_cap = end_cap('PIPE_2_SCH40', thickness=6.0 * mm, inset=2.0 * mm, chamfer=1.0 * mm)
    v_circ = _assert_watertight_valid_solid(circ_cap.build_shape())
    assert 0.0 < v_circ <= circ_cap.volume_mm3
