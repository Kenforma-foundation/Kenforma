"""export_iges writes an Assembly at its solved placement.

IGES export of an Assembly used to be refused ("not in this slice").
It now writes the XCAF document assembly STEP uses: every placed,
unsuppressed instance is its own located body in one IGES file.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from OCC.Core.Bnd import Bnd_Box  # noqa: E402
from OCC.Core.BRepBndLib import brepbndlib  # noqa: E402
from OCC.Core.BRepGProp import brepgprop  # noqa: E402
from OCC.Core.GProp import GProp_GProps  # noqa: E402
from OCC.Core.IFSelect import IFSelect_RetDone  # noqa: E402
from OCC.Core.IGESControl import IGESControl_Reader  # noqa: E402
from OCC.Core.TopAbs import TopAbs_SOLID  # noqa: E402
from OCC.Core.TopExp import TopExp_Explorer  # noqa: E402

from kenforma.assembly import Assembly  # noqa: E402
from kenforma.export import ITARViolationError, export_iges  # noqa: E402
from kenforma.export.iges import ASSEMBLY_EMPTY_SENTENCE  # noqa: E402
from kenforma.runner import Classification  # noqa: E402
from kenforma.units import UnitSystem, mm  # noqa: E402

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
    """Two 10 mm cubes, origins 30 mm apart on X (x extent 40 mm)."""
    (tmp_path / 'box.kenforma').write_text(_CUBE, encoding='utf-8')
    asm = Assembly(
        name='two_cubes',
        units=UnitSystem('mm', 'degree'),
        base_path=tmp_path,
    )
    first = asm.insert('box.kenforma', name='block_1')
    second = asm.insert('box.kenforma', name='block_2')
    second.translate(30.0 * mm, 0.0 * mm, 0.0 * mm)
    return asm, first, second


def _read_back(path):
    reader = IGESControl_Reader()
    assert reader.ReadFile(str(path)) == IFSelect_RetDone
    reader.TransferRoots()
    shape = reader.OneShape()
    n_solids = 0
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    while explorer.More():
        n_solids += 1
        explorer.Next()
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    box = Bnd_Box()
    brepbndlib.Add(shape, box, False)
    x0, y0, z0, x1, y1, z1 = box.Get()
    return n_solids, props.Mass(), x1 - x0


def test_an_assembly_writes_every_placed_instance(tmp_path):
    asm, _first, _second = _two_cubes(tmp_path)
    result = export_iges(asm, tmp_path / 'asm.igs')
    assert result.success, result.errors
    assert result.n_shapes == 2
    assert result.file_size_bytes > 0
    n_solids, volume, x_extent = _read_back(tmp_path / 'asm.igs')
    assert n_solids == 2
    assert volume == pytest.approx(2000.0, rel=1e-6)
    assert x_extent == pytest.approx(40.0, abs=1e-3)


def test_a_suppressed_instance_is_not_written(tmp_path):
    asm, _first, second = _two_cubes(tmp_path)
    second.suppressed = True
    result = export_iges(asm, tmp_path / 'asm.igs')
    assert result.success, result.errors
    assert result.n_shapes == 1
    n_solids, volume, x_extent = _read_back(tmp_path / 'asm.igs')
    assert n_solids == 1
    assert volume == pytest.approx(1000.0, rel=1e-6)
    assert x_extent == pytest.approx(10.0, abs=1e-3)


def test_an_assembly_with_every_instance_suppressed_writes_nothing(tmp_path):
    asm, first, second = _two_cubes(tmp_path)
    first.suppressed = True
    second.suppressed = True
    target = tmp_path / 'asm.igs'
    target.write_bytes(b'keep me')
    result = export_iges(asm, target)
    assert result.success is False
    assert result.errors == [ASSEMBLY_EMPTY_SENTENCE]
    assert target.read_bytes() == b'keep me'


def test_an_inch_file_reads_back_at_the_same_size(tmp_path):
    asm, _first, _second = _two_cubes(tmp_path)
    result = export_iges(asm, tmp_path / 'asm_in.igs', unit='inch')
    assert result.success, result.errors
    n_solids, volume, x_extent = _read_back(tmp_path / 'asm_in.igs')
    assert n_solids == 2
    assert x_extent == pytest.approx(40.0, abs=1e-3)


def test_an_itar_assembly_needs_allow_itar(tmp_path):
    asm, _first, _second = _two_cubes(tmp_path)
    asm._file_classification = Classification.ITAR
    assert asm.classification_level == Classification.ITAR
    with pytest.raises(ITARViolationError):
        export_iges(asm, tmp_path / 'asm.igs')
    assert not (tmp_path / 'asm.igs').exists()
    result = export_iges(asm, tmp_path / 'asm.igs', allow_itar=True)
    assert result.success, result.errors
