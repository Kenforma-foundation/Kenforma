"""Tests for kenforma.fem.shock_isolation (pure-Python + NumPy, zero OCC/Qt)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.shock_isolation import (
    ShockIsolatorSpec,
    compute_classical_shock_srs,
    evaluate_srs_isolation_curve,
    size_shock_isolator_mount,
)
from kenforma.units import inch, mm


def test_half_sine_undamped_and_damped_srs_textbook_benchmarks() -> None:
    # 10 ms half-sine pulse: fn * tau = [0.1, 0.81, 8.0] -> freqs = [10, 81, 800] Hz
    undamped = compute_classical_shock_srs('half_sine', 50.0, 10.0, freqs_hz=[10.0, 81.0, 800.0], damping_ratio=0.0)
    damped = compute_classical_shock_srs('half_sine', 50.0, 10.0, freqs_hz=[10.0, 81.0, 800.0], damping_ratio=0.10)

    # Low-freq isolation, textbook peak ~1.768 at fn*tau=0.81, high-freq asymptote ~1.0
    assert undamped.amplification_factors[0] < 0.45
    assert undamped.amplification_factors[1] == pytest.approx(1.768, rel=0.02)
    assert undamped.amplification_factors[2] == pytest.approx(1.0, abs=0.08)
    assert damped.amplification_factors[1] < undamped.amplification_factors[1]

    for shape in ('sawtooth', 'versed_sine'):
        srs = compute_classical_shock_srs(shape, 40.0, 11.0, damping_ratio=0.05)
        assert srs.max_amplification > 1.0
        assert srs.peak_srs_g > 40.0


def test_shock_isolator_mount_sizing_and_sway_space_check() -> None:
    # Soft 4-mount isolator (m=10 kg, 4 x 22 N/mm -> fn ~ 15 Hz, 40g 11 ms half-sine)
    soft = size_shock_isolator_mount(
        ShockIsolatorSpec(
            payload_mass_kg=10.0,
            n_isolators=4,
            isolator_stiffness_n_mm=22.0,
            damping_ratio=0.12,
            shock_peak_g=40.0,
            shock_duration_ms=11.0,
            max_allowable_g=25.0,
            available_sway_space=40.0 * mm,
        )
    )
    assert soft.natural_freq_hz == pytest.approx(14.93, rel=0.02)
    assert soft.shock_amplification < 0.65
    assert soft.transmitted_peak_g < 25.0
    assert soft.accel_ok is True and soft.sway_ok is True and soft.passes_design is True

    # Tight sway space triggers sway failure
    tight = size_shock_isolator_mount(
        ShockIsolatorSpec(10.0, 4, 22.0, 0.12, 40.0, 11.0, 25.0, available_sway_space=5.0 * mm)
    )
    assert tight.sway_ok is False and tight.passes_design is False


def test_pyroshock_srs_isolation_curve_pint_parity_and_refusals() -> None:
    pyro = [(100.0, 200.0), (500.0, 1000.0), (2000.0, 2000.0), (5000.0, 2000.0)]
    iso = evaluate_srs_isolation_curve(isolator_fn_hz=25.0, damping_ratio=0.10, input_srs_points=pyro)
    assert iso.high_freq_attenuation_db > 25.0
    assert iso.output_srs_g[-1] < 0.1 * iso.input_srs_g[-1]

    r_mm = size_shock_isolator_mount(ShockIsolatorSpec(10.0, 4, 22.0, 0.12, 40.0, 11.0, 25.0, 25.4 * mm))
    r_in = size_shock_isolator_mount(ShockIsolatorSpec(10.0, 4, 22.0, 0.12, 40.0, 11.0, 25.0, 1.0 * inch))
    assert r_in.sway_clearance_margin_mm == pytest.approx(r_mm.sway_clearance_margin_mm, rel=1e-12)

    for obj in (
        compute_classical_shock_srs('half_sine', 30.0, 11.0),
        r_mm,
        iso,
    ):
        assert json.loads(json.dumps(obj.to_dict())) is not None

    with pytest.raises(TypeError):
        size_shock_isolator_mount(ShockIsolatorSpec(10.0, 4, 22.0, 0.12, 40.0, 11.0, 25.0, 25.0))
    with pytest.raises(ValueError, match='pulse_shape'):
        compute_classical_shock_srs('square_bad', 30.0, 10.0)
    with pytest.raises(ValueError, match='damping_ratio'):
        evaluate_srs_isolation_curve(25.0, 1.2, pyro)

    code = (
        'import sys; '
        'import kenforma.fem.shock_isolation as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "size_shock_isolator_mount")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
