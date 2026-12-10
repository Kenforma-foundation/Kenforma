"""A18 Sketch Picture — OCC export ignores the underlay.

Requires pythonocc-core 8.0.1.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for STEP export')

from kenforma.export import export_step
from kenforma.export.step import FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


def _write_png(path: Path, width: int, height: int, rgb=(255, 0, 0)):
    row = bytes(rgb) * width
    raw = b''.join(b'\x00' + row for _ in range(height))

    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xffffffff
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', crc)

    ihdr = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    path.write_bytes(
        b'\x89PNG\r\n\x1a\n'
        + chunk(b'IHDR', ihdr)
        + chunk(b'IDAT', zlib.compress(raw, 9))
        + chunk(b'IEND', b'')
    )
    return path


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def test_export_step_ignores_the_underlay(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _write_png(tmp_path / 'trace.png', 4, 4)
    part = Part(
        name='traced',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        sk.picture('trace.png', (0 * mm, 0 * mm), 20 * mm, 0 * degree)
        return sk

    part.extrude(profile, depth=5 * mm, name='Pad')
    written = export_step(part, tmp_path / 'traced.step')
    assert written.success, written.errors
    text = (tmp_path / 'traced.step').read_text(encoding='utf-8', errors='replace')
    assert 'trace.png' not in text
    assert 'sk.picture' not in text
    compound, solids = FeatureEvaluator(part).evaluate()
    assert len(solids) == 1
    # 20 mm × 20 mm × 5 mm block. The picture is not a solid.
    assert _volume(compound) == pytest.approx(2000.0, rel=1e-6)
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    assert BRepCheck_Analyzer(compound).IsValid()
    assert BRepCheck_Analyzer(solids[0]).IsValid()
