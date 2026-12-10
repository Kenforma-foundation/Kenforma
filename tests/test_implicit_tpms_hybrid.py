"""Tests for graded TPMS hybrid B-Rep lattice generation and STL export."""

from __future__ import annotations

import math
import struct

import numpy as np
import pytest

from kenforma.features.implicit_tpms_hybrid import (
    TPMSFieldSpec,
    TPMSType,
    evaluate_tpms_raw,
    generate_tpms_hybrid,
)


@pytest.mark.parametrize(
    "tpms_type",
    [TPMSType.GYROID, TPMSType.SCHWARZ_P, TPMSType.DIAMOND, TPMSType.LIDINOID],
)
def test_tpms_families_generate_watertight_stl(tpms_type: TPMSType) -> None:
    spec = TPMSFieldSpec(tpms_type=tpms_type, cell_size_mm=10.0, isovalue_base=0.45)
    res = generate_tpms_hybrid(
        spec,
        bounds_min=(0.0, 0.0, 0.0),
        bounds_max=(10.0, 10.0, 10.0),
        resolution=8,
    )
    assert res.triangle_count > 100
    assert res.vertex_count > 50
    assert res.is_watertight is True
    assert res.surface_area_mm2 > 0.0
    assert res.volume_mm3 > 0.0
    assert 0.05 < res.relative_density < 0.95
    # Verify binary STL header + triangle count consistency
    assert len(res.stl_bytes) == 84 + 50 * res.triangle_count
    tri_count = struct.unpack("<I", res.stl_bytes[80:84])[0]
    assert tri_count == res.triangle_count


def test_graded_tpms_density_increases_with_positive_slope() -> None:
    base_spec = TPMSFieldSpec(
        tpms_type=TPMSType.GYROID,
        cell_size_mm=10.0,
        isovalue_base=0.30,
        gradient_axis="z",
        gradient_slope=0.0,
    )
    graded_spec = TPMSFieldSpec(
        tpms_type=TPMSType.GYROID,
        cell_size_mm=10.0,
        isovalue_base=0.30,
        gradient_axis="z",
        gradient_slope=0.04,
    )
    r_base = generate_tpms_hybrid(base_spec, resolution=8)
    r_grad = generate_tpms_hybrid(graded_spec, resolution=8)
    assert r_grad.relative_density > r_base.relative_density
    assert r_grad.volume_mm3 > r_base.volume_mm3


def test_tpms_shell_skin_and_determinism() -> None:
    spec = TPMSFieldSpec(
        tpms_type=TPMSType.SCHWARZ_P,
        cell_size_mm=10.0,
        isovalue_base=0.35,
        shell_skin_mm=1.2,
    )
    r1 = generate_tpms_hybrid(spec, resolution=8)
    r2 = generate_tpms_hybrid(spec, resolution=8)
    assert r1.sha256 == r2.sha256
    assert r1.is_watertight is True


def test_tpms_raw_field_values_and_validation() -> None:
    x = np.array([0.0, 2.5])
    y = np.array([0.0, 2.5])
    z = np.array([0.0, 2.5])
    val = evaluate_tpms_raw(x, y, z, TPMSFieldSpec(TPMSType.SCHWARZ_P, cell_size_mm=10.0))
    assert abs(float(val[0]) - 3.0) < 1e-9
    with pytest.raises(ValueError):
        TPMSFieldSpec(cell_size_mm=-5.0)
    with pytest.raises(ValueError):
        TPMSFieldSpec(gradient_axis="invalid")


@pytest.mark.occ
def test_tpms_bounded_inside_live_occ_cylinder() -> None:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder

    cyl = BRepPrimAPI_MakeCylinder(6.0, 10.0).Shape()
    assert BRepCheck_Analyzer(cyl).IsValid()
    spec = TPMSFieldSpec(tpms_type=TPMSType.GYROID, cell_size_mm=8.0, isovalue_base=0.45)
    res = generate_tpms_hybrid(
        spec,
        bounds_min=(-6.0, -6.0, 0.0),
        bounds_max=(6.0, 6.0, 10.0),
        resolution=7,
        occ_shape=cyl,
    )
    assert res.is_watertight is True
    assert res.triangle_count > 100
    assert res.volume_mm3 < math.pi * 6.0 * 6.0 * 10.0
