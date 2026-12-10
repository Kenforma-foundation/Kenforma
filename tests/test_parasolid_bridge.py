"""Tests for Parasolid (.x_t) ASCII parser/writer & OCC bridge (Sprint 98 Track 1)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.export.parasolid_bridge import (
    ParasolidBody,
    format_parasolid_xt,
    parasolid_xt_to_occ_shape,
    parse_parasolid_xt,
    write_parasolid_xt,
)


def _sample_bodies() -> list[ParasolidBody]:
    return [
        ParasolidBody('Block_1', 'BOX', (40.0, 30.0, 20.0), origin_mm=(0.0, 0.0, 0.0)),
        ParasolidBody('Pin_1', 'CYLINDER', (8.0, 25.0), origin_mm=(60.0, 0.0, 0.0)),
        ParasolidBody('Ball_1', 'SPHERE', (12.0,), origin_mm=(100.0, 0.0, 0.0)),
        ParasolidBody('Nozzle_1', 'CONE', (14.0, 6.0, 22.0), origin_mm=(140.0, 0.0, 0.0)),
    ]


def test_parasolid_xt_write_and_parse_roundtrip(tmp_path: Path) -> None:
    bodies = _sample_bodies()
    xt_path = write_parasolid_xt(bodies, tmp_path / 'assembly.x_t')
    assert xt_path.exists()
    raw = xt_path.read_text(encoding='utf-8')
    assert '**END_OF_HEADER' in raw
    assert 'SCH=SCH_3500137_35000' in raw

    doc = parse_parasolid_xt(raw)
    assert doc.schema_version == 'SCH_3500137_35000'
    assert doc.producer == 'Kenforma-CAD'
    assert doc.units == 'mm'
    assert len(doc.bodies) == 4
    for orig, parsed in zip(bodies, doc.bodies):
        assert parsed.name == orig.name
        assert parsed.primitive == orig.primitive
        assert parsed.params_mm == pytest.approx(orig.params_mm)
        assert parsed.origin_mm == pytest.approx(orig.origin_mm)


def test_parasolid_xt_validation() -> None:
    with pytest.raises(ValueError, match='END_OF_HEADER'):
        parse_parasolid_xt('not a parasolid file')
    with pytest.raises(ValueError, match='BOX requires'):
        format_parasolid_xt([ParasolidBody('Bad', 'BOX', (10.0, -5.0, 5.0))])


@pytest.mark.occ
def test_parasolid_xt_occ_roundtrip_bridge() -> None:
    bodies = _sample_bodies()
    xt_text = format_parasolid_xt(bodies)
    doc = parse_parasolid_xt(xt_text)
    shape, is_valid, vol_mm3 = parasolid_xt_to_occ_shape(xt_text)
    assert shape is not None
    assert is_valid is True
    assert vol_mm3 == pytest.approx(doc.total_volume_mm3, rel=1e-4)


def test_parasolid_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.export.parasolid_bridge import ParasolidBody, format_parasolid_xt, parse_parasolid_xt\n'
        'txt = format_parasolid_xt([ParasolidBody("B1", "BOX", (10.0, 20.0, 30.0))])\n'
        'doc = parse_parasolid_xt(txt)\n'
        'assert doc.total_volume_mm3 == 6000.0\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
