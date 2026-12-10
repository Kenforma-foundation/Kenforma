"""Tests for OCC Conical / Belleville Disc-Spring Stack Builder (Almen-Laszlo / DIN 2092)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.toolbox.occ_belleville_stack import (
    BellevilleStackSpec,
    analyze_belleville_stack,
    build_belleville_stack_occ,
    get_belleville_stack_preset,
)
from kenforma.units import mm


def test_din2092_almen_laszlo_force_stiffness_and_stresses():
    spec = get_belleville_stack_preset('din2093_a50_series4')
    res = analyze_belleville_stack(spec)

    assert res.diameter_ratio_delta == pytest.approx(50.0 / 25.4, rel=1e-9)
    assert res.curve_regime == 'monotonic'
    assert res.has_negative_stiffness_zone is False
    assert res.can_snap_through is False
    assert res.single_disc_force_n > 0.0
    assert res.single_disc_flat_force_n > res.single_disc_force_n
    assert res.sigma_om_mpa < 0.0
    assert res.sigma_iii_mpa > 0.0
    assert res.passes_din2092 is True

    # Verify analytic tangent stiffness matches central finite difference of F(s)
    eps = 1e-4
    f_plus = analyze_belleville_stack(
        BellevilleStackSpec(50.0 * mm, 25.4 * mm, 3.0 * mm, 1.1 * mm, (0.55 + eps) * mm, 1, 4)
    ).single_disc_force_n
    f_minus = analyze_belleville_stack(
        BellevilleStackSpec(50.0 * mm, 25.4 * mm, 3.0 * mm, 1.1 * mm, (0.55 - eps) * mm, 1, 4)
    ).single_disc_force_n
    assert res.single_disc_stiffness_n_per_mm == pytest.approx((f_plus - f_minus) / (2.0 * eps), rel=1e-5)

    blob = json.dumps(res.to_dict())
    assert '"curve_regime": "monotonic"' in blob


def test_regressive_snap_through_and_series_parallel_hysteresis():
    # Regressive disc (h0/t = 2.0) has negative tangent stiffness at s = h0
    reg = analyze_belleville_stack(
        BellevilleStackSpec(50.0 * mm, 25.4 * mm, 1.0 * mm, 2.0 * mm, 2.0 * mm, 1, 1)
    )
    assert reg.curve_regime == 'regressive'
    assert reg.has_negative_stiffness_zone is True
    assert reg.can_snap_through is False
    assert reg.single_disc_stiffness_n_per_mm < 0.0

    # Snap-through disc (h0/t = 2.9 >= 2*sqrt(2))
    snap = analyze_belleville_stack(get_belleville_stack_preset('regressive_snap_disc'))
    assert snap.curve_regime == 'snap_through'
    assert snap.can_snap_through is True

    # Parallel x Series stack hysteresis: 2p3s has higher hysteresis than 1p4s
    s_1p = analyze_belleville_stack(get_belleville_stack_preset('din2093_a50_series4'))
    s_2p = analyze_belleville_stack(get_belleville_stack_preset('din2093_b50_2p3s'))
    assert s_2p.n_total_discs == 6
    assert s_2p.stack_loading_force_n > s_2p.stack_nominal_force_n > s_2p.stack_unloading_force_n
    assert s_2p.hysteresis_loss_fraction > s_1p.hysteresis_loss_fraction
    assert s_2p.stack_free_height_mm == pytest.approx(3.0 * (1.4 + 2.0 * 2.0), rel=1e-9)


def test_validation_guards():
    with pytest.raises(KeyError, match='Unknown preset'):
        get_belleville_stack_preset('unknown_disc')
    with pytest.raises(TypeError, match='Pint length Quantity'):
        analyze_belleville_stack(BellevilleStackSpec(50.0, 25.4 * mm, 3.0 * mm, 1.1 * mm, 0.5 * mm))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='outer_diameter'):
        analyze_belleville_stack(BellevilleStackSpec(25.0 * mm, 30.0 * mm, 2.0 * mm, 1.0 * mm, 0.5 * mm))
    with pytest.raises(ValueError, match='cannot exceed cone_height'):
        analyze_belleville_stack(BellevilleStackSpec(50.0 * mm, 25.4 * mm, 2.0 * mm, 1.0 * mm, 1.2 * mm))


def test_lazy_import_hygiene_no_occ_qt_opengl():
    code = (
        'import sys, kenforma.toolbox.occ_belleville_stack; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
@pytest.mark.parametrize('preset_name', ['din2093_a50_series4', 'din2093_b50_2p3s'])
def test_build_belleville_stack_occ_valid_volume_and_bbox(preset_name: str):
    spec = get_belleville_stack_preset(preset_name)
    out = build_belleville_stack_occ(spec)

    assert out.is_valid is True
    assert out.n_discs == spec.n_parallel * spec.n_series
    assert out.volume_mm3 > 0.0
    assert out.volume_rel_error < 1e-6

    re = 0.5 * out.analysis.outer_diameter_mm
    assert out.bbox_min_mm[0] == pytest.approx(-re, abs=1e-3)
    assert out.bbox_max_mm[0] == pytest.approx(re, abs=1e-3)
    assert out.bbox_min_mm[1] == pytest.approx(-re, abs=1e-3)
    assert out.bbox_max_mm[1] == pytest.approx(re, abs=1e-3)
    assert out.bbox_min_mm[2] == pytest.approx(0.0, abs=1e-3)
    assert out.bbox_max_mm[2] == pytest.approx(out.analysis.stack_free_height_mm, abs=1e-3)

    payload = json.dumps(out.to_dict())
    assert '"is_valid": true' in payload
