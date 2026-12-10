"""Tests for modular OCC extrude, revolve, sweep, loft & rib evaluator helpers."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.export._step.eval_sweeps_lofts import (
    eval_extrude_polygon,
    eval_multi_section_loft,
    eval_pipe_sweep,
    eval_revolve_polygon,
    eval_rib_extrude,
)


def test_sweeps_lofts_validation_and_zero_occ_import() -> None:
    with pytest.raises(ValueError):
        eval_extrude_polygon([(0.0, 0.0), (10.0, 0.0)], 5.0)
    with pytest.raises(ValueError):
        eval_revolve_polygon([(-1.0, 0.0), (5.0, 0.0), (5.0, 10.0)], 360.0)
    with pytest.raises(ValueError):
        eval_pipe_sweep(-2.0, [(0.0, 0.0, 0.0), (0.0, 0.0, 20.0)])

    code = (
        "import sys; import kenforma.export._step.eval_sweeps_lofts as m; "
        "assert 'OCC' not in sys.modules and 'PyQt6' not in sys.modules; "
        "assert hasattr(m, 'eval_multi_section_loft')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_occ_extrude_revolve_sweep_loft_and_rib() -> None:
    ext = eval_extrude_polygon([(0.0, 0.0), (20.0, 0.0), (20.0, 10.0), (0.0, 10.0)], 15.0)
    assert ext.is_valid and ext.volume_mm3 == pytest.approx(3000.0, rel=1e-3)
    assert '"op_kind": "extrude"' in json.dumps(ext.to_dict())

    rev = eval_revolve_polygon([(10.0, 0.0), (20.0, 0.0), (20.0, 10.0), (10.0, 10.0)], 360.0)
    assert rev.is_valid
    assert rev.volume_mm3 == pytest.approx(math.pi * (20.0 ** 2 - 10.0 ** 2) * 10.0, rel=1e-3)

    swp = eval_pipe_sweep(4.0, [(0.0, 0.0, 0.0), (0.0, 0.0, 30.0)])
    assert swp.is_valid
    assert swp.volume_mm3 == pytest.approx(math.pi * 16.0 * 30.0, rel=1e-3)

    loft = eval_multi_section_loft(
        [
            [(0.0, 0.0, 0.0), (20.0, 0.0, 0.0), (20.0, 20.0, 0.0), (0.0, 20.0, 0.0)],
            [(5.0, 5.0, 20.0), (15.0, 5.0, 20.0), (15.0, 15.0, 20.0), (5.0, 15.0, 20.0)],
        ]
    )
    assert loft.is_valid and loft.volume_mm3 > 4000.0

    rib = eval_rib_extrude([(0.0, 0.0), (30.0, 0.0), (30.0, 20.0)], thickness_mm=4.0, height_mm=10.0)
    assert rib.is_valid and rib.volume_mm3 > 1500.0
