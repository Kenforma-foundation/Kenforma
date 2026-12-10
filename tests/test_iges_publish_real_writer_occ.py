"""
tests/test_iges_publish_real_writer_occ.py
==========================================
Real-OCC publication through a destination whose literal target is
``linked_dir/../out.igs`` when ``linked_dir`` is a directory symlink.

The writer, reader, and evaluator are the production OCC objects.
Filesystem facts are not faked. Skip only when pythonocc-core or
symlink creation is actually missing.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from kenforma.export import export_iges
from kenforma.export.iges import IgesExportConfig
from kenforma.geometry.iges_import import (
    clear_iges_read_cache,
    occ_available,
    read_iges_compound,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


pytestmark = pytest.mark.occ

SENTINEL = b'SENTINEL-IGES-BYTES-v1'
VOLUME_MM3 = 1000.0
VOLUME_ABS_MM3 = 0.01
VOLUME_REL = 1e-6


def _require_occ():
    if not occ_available():
        pytest.skip('pythonocc-core is required for IGES I/O')


def _require_symlinks(directory: Path) -> None:
    src = directory / '.kf_symlink_probe_src'
    link = directory / '.kf_symlink_probe_link'
    try:
        src.write_bytes(b'x')
        link.symlink_to(src)
        if not link.is_symlink():
            pytest.skip('platform cannot create symlinks')
    except (OSError, NotImplementedError):
        pytest.skip('platform cannot create symlinks')
    finally:
        for path in (link, src):
            try:
                path.unlink()
            except OSError:
                pass


def _box_part():
    """20×10×5 mm slab — 1000 mm³, 6 faces."""
    part = Part(
        units=UnitSystem('mm', 'degree'),
        name='box_src',
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (20 * mm, 0 * mm),
            (20 * mm, 10 * mm),
            (0 * mm, 10 * mm),
        ])
        return sk

    part.extrude(sk_, depth=5.0 * mm, name='Box')
    return part


def _volume_mm3(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _stage_tmps(directory: Path, referent_name: str) -> list[Path]:
    return sorted(directory.glob(f'.{referent_name}.*.tmp'))


def _link_text(link: Path) -> str:
    return os.readlink(os.fspath(link))


@pytest.fixture(autouse=True)
def _clear_iges_cache():
    clear_iges_read_cache()
    yield
    clear_iges_read_cache()


@pytest.mark.parametrize(
    'referent_exists',
    [True, False],
    ids=['existing', 'dangling'],
)
def test_real_writer_symlink_dotdot_roundtrip(tmp_path, referent_exists):
    _require_occ()
    _require_symlinks(tmp_path)

    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.export._step.occ_util import _count_faces
    from OCC.Core.IGESCAFControl import (
        IGESCAFControl_Reader,
        IGESCAFControl_Writer,
    )

    assert IGESCAFControl_Writer is not type(None)
    assert IGESCAFControl_Reader is not type(None)

    nested = tmp_path / 'real' / 'nested'
    nested.mkdir(parents=True)
    intended_referent = tmp_path / 'real' / 'out.igs'
    lexical_decoy = tmp_path / 'out.igs'
    lexical_decoy.write_bytes(SENTINEL)
    if referent_exists:
        intended_referent.write_bytes(SENTINEL)
    else:
        assert not intended_referent.exists()

    linked_dir = tmp_path / 'linked_dir'
    linked_dir.symlink_to(nested)
    caller_path = tmp_path / 'export.igs'
    caller_path.symlink_to('linked_dir/../out.igs')
    dest_text = _link_text(caller_path)
    linked_text = _link_text(linked_dir)

    joined = caller_path.parent / dest_text
    assert Path(os.path.normpath(os.fspath(joined))) == lexical_decoy
    assert Path(os.path.realpath(os.fspath(caller_path))) == (
        intended_referent.resolve()
    )
    assert lexical_decoy.resolve() != intended_referent.resolve()

    result = export_iges(
        _box_part(),
        caller_path,
        config=IgesExportConfig(unit='MM'),
    )
    assert result.success is True
    assert result.errors == []
    assert result.path == caller_path
    assert result.body_kind == 'solid'
    assert result.n_faces == 6
    published_size = intended_referent.stat().st_size
    assert result.file_size_bytes == published_size
    assert published_size > 0

    assert caller_path.is_symlink()
    assert linked_dir.is_symlink()
    assert _link_text(caller_path) == dest_text
    assert _link_text(linked_dir) == linked_text
    assert lexical_decoy.read_bytes() == SENTINEL
    assert intended_referent.is_file()
    assert not intended_referent.is_symlink()
    assert caller_path.read_bytes() == intended_referent.read_bytes()

    leftover = (
        _stage_tmps(tmp_path, intended_referent.name)
        + _stage_tmps(intended_referent.parent, intended_referent.name)
    )
    assert leftover == [], leftover

    clear_iges_read_cache()
    imported = read_iges_compound(intended_referent)
    assert imported.n_faces == 6
    assert imported.shape is not None and not imported.shape.IsNull()
    assert _volume_mm3(imported.shape) == pytest.approx(
        VOLUME_MM3, abs=VOLUME_ABS_MM3, rel=VOLUME_REL)

    dst = Part(
        units=UnitSystem('mm', 'degree'),
        name='box_dst',
        material=Material.aluminum(),
    )
    dst.import_iges(intended_referent, name='Imported')
    compound, shapes = FeatureEvaluator(dst).evaluate()
    assert shapes
    assert _count_faces(compound) == 6
    assert _volume_mm3(compound) == pytest.approx(
        VOLUME_MM3, abs=VOLUME_ABS_MM3, rel=VOLUME_REL)
