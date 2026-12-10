"""export_stl(Assembly) skips suppressed instances of the active configuration.

Matches ``export_step`` / ``step_assembly.py``: an instance with
``bool(getattr(inst, 'suppressed', False))`` is not meshed. An
assembly whose every instance is suppressed is the empty-assembly
refusal. Suppression is the public configuration API, not
``_suppressed``.
"""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from kenforma.assembly import Assembly
from kenforma.export import ExportError, export_stl
from kenforma.export.stl import (
    EMPTY_OR_FAILED_SENTENCE,
    _has_anything_to_build,
    _solids_from_model,
)
from kenforma.units import UnitSystem, mm


_CUBE = """\
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

part = Part(name='box', units=UnitSystem('mm', 'degree'))

@part.sketch(part.XY_plane)
def profile(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (10 * mm, 0 * mm),
        (10 * mm, 10 * mm), (0 * mm, 10 * mm),
    ])
    return sk

part.extrude(profile, depth=10 * mm, name='Box')
"""


def _two_cubes(tmp_path):
    """Two 10 mm cubes, origins 30 mm apart on X (bbox x-extent 40 mm)."""
    (tmp_path / 'box.kenforma').write_text(_CUBE, encoding='utf-8')
    asm = Assembly(
        name='two_cubes',
        units=UnitSystem('mm', 'degree'),
        base_path=tmp_path,
    )
    asm.insert('box.kenforma', name='block_1')
    second = asm.insert('box.kenforma', name='block_2')
    second.translate(30.0 * mm, 0.0 * mm, 0.0 * mm)
    return asm


def _parse_binary_stl(path):
    data = Path(path).read_bytes()
    count = struct.unpack_from('<I', data, 80)[0]
    triangles = []
    offset = 84
    for _ in range(count):
        nums = struct.unpack_from('<12fH', data, offset)
        triangles.append((nums[3:6], nums[6:9], nums[9:12]))
        offset += 50
    return triangles


def _x_extent_mm(triangles) -> float:
    xs = [point[0] for tri in triangles for point in tri]
    return max(xs) - min(xs)


class TestSolidsSkipSuppressed:
    def test_one_suppressed_is_n_minus_one_and_all_is_empty(
            self, tmp_path, monkeypatch):
        asm = _two_cubes(tmp_path)
        n = asm.n_instances
        assert n == 2
        asm.add_configuration('Retracted')
        asm.set_configuration_suppressed('Retracted', 'block_2', True)
        asm.activate_configuration('Retracted')

        sentinels = {}

        def fake_part_solids(part):
            sentinels.setdefault(id(part), object())
            return [sentinels[id(part)]]

        monkeypatch.setattr('kenforma.export.stl._part_solids', fake_part_solids)
        monkeypatch.setattr(
            'kenforma.export.stl._transformed', lambda solid, _trsf: solid)
        placed = _solids_from_model(asm)
        assert len(placed) == n - 1
        live = asm.get_instance('block_1').part
        assert placed == [sentinels[id(live)]]

        asm.add_configuration('Empty')
        asm.set_configuration_suppressed('Empty', 'block_1', True)
        asm.set_configuration_suppressed('Empty', 'block_2', True)
        asm.activate_configuration('Empty')
        assert _has_anything_to_build(asm) is False
        with pytest.raises(ExportError) as caught:
            export_stl(asm, tmp_path / 'empty.stl')
        assert str(caught.value) == EMPTY_OR_FAILED_SENTENCE


@pytest.mark.occ
def test_retracted_configuration_halves_triangles_and_bbox(tmp_path):
    pytest.importorskip(
        'OCC.Core.BRepMesh',
        reason='pythonocc-core is required for STL export.',
    )
    asm = _two_cubes(tmp_path)
    asm.add_configuration('Retracted')
    asm.set_configuration_suppressed('Retracted', 'block_2', True)

    both = tmp_path / 'both.stl'
    both_result = export_stl(asm, both)
    both_tris = _parse_binary_stl(both)
    assert both_result.n_triangles == 24
    assert len(both_tris) == 24
    assert _x_extent_mm(both_tris) == pytest.approx(40.0, abs=1e-3)

    asm.activate_configuration('Retracted')
    one = tmp_path / 'one.stl'
    one_result = export_stl(asm, one)
    one_tris = _parse_binary_stl(one)
    assert one_result.n_triangles == 12
    assert len(one_tris) == 12
    assert _x_extent_mm(one_tris) == pytest.approx(10.0, abs=1e-3)
