"""
tests/test_geometry_hash_consumers.py
=====================================
The name-collision fix has to reach the callers that already trust
``part_geometry_hash``, not only the hasher's own tests.

Each test builds two parts that differ only in the first of three
features named ``Rib`` and asks one consumer whether it noticed.
Before occurrence indexing, every consumer answered "same part".

The consumer modules are not edited. This file only calls them.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.collab._pull import hash_pinned_part
from kenforma.collab._remote import RemotePart, source_file_hash
from kenforma.drawing import Drawing, DrawingMetadata, Sheet
from kenforma.drawing.annotation.dimension import LinearDimension
from kenforma.drawing.document import PartGeometryChangedError
from kenforma.drawing.relevance import drawing_relevance_hash
from kenforma.drawing.view.orthographic import ViewPoint
from kenforma.geometry import part_geometry_hash
from kenforma.geometry.assembly_hashing import assembly_geometry_hash
from kenforma.geometry.face import FaceStatus, NamedFace
from kenforma.ui.edit_debug import diff_trees, snapshot_tree
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.hour_path import solid_fingerprint
from tests.test_geometry_hash_feature_identity import _ribs


def _pose():
    return [[1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0]]


def _instance(name, part, source='ribs.kenforma'):
    from types import SimpleNamespace
    return SimpleNamespace(name=name, part=part, source_path=Path(source),
                           transform=_pose(), remote=None)


def _assembly(part):
    from types import SimpleNamespace
    return SimpleNamespace(name='asm', instances=[_instance('rib', part)],
                           mates=[])


def _sheet_naming_rib_top(part):
    """A one-view sheet whose only anchor is ``Rib.top``."""
    drawing = Drawing(sheet=Sheet.B(),
                      metadata=DrawingMetadata(title='T', drawing_number='X'))
    view = type('V', (), {})()
    view.part = part
    drawing.views.append(view)
    face = NamedFace(identifier='Rib.top', status=FaceStatus.ACTIVE,
                     created_by='Rib')
    point = ViewPoint(view=view, geom_ref=face)
    drawing.annotate(LinearDimension(from_=point, to_=point))
    return drawing


_PART_SOURCE = """\
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material
units = UnitSystem(length=mm, angle=degree)
part = Part(name='ribs', units=units, material=Material.aluminum())

def _box(sk, y0):
    y0 = y0 * mm
    sk.polyline([(0*mm, y0), (20*mm, y0), (20*mm, y0 + 1*mm), (0*mm, y0 + 1*mm)],
                name='p')
    return sk

@part.sketch(part.XY_plane, name='s0')
def s0(sk):
    return _box(sk, 0)

@part.sketch(part.XY_plane, name='s1')
def s1(sk):
    return _box(sk, 10)

@part.sketch(part.XY_plane, name='s2')
def s2(sk):
    return _box(sk, 20)

part.extrude(s0, depth={first}*mm, name='Rib')
part.extrude(s1, depth=20*mm, name='Rib')
part.extrude(s2, depth=1*mm, name='Rib')
"""


def _write_part(directory: Path, first: int) -> Path:
    path = directory / f'ribs_{first}.kenforma'
    path.write_text(_PART_SOURCE.format(first=first), encoding='utf-8')
    return path


class TestDrawingPinAndRelease:

    def test_load_records_a_changed_first_rib(self, tmp_path):
        short = _write_part(tmp_path, 5)
        long = _write_part(tmp_path, 30)
        probed = Drawing(sheet=Sheet.B())
        probed.load_part(str(tmp_path / 'long.kendraw'), long)
        long_hash = probed.part_refs[0].geometry_hash
        drawing = Drawing(sheet=Sheet.B())
        drawing.load_part(str(tmp_path / 'sheet.kendraw'), short,
                          geometry_hash=long_hash)
        ref = drawing.part_refs[0]
        assert ref.geometry_changed
        assert ref.geometry_hash != long_hash
        assert ref.pinned_geometry_hash == long_hash

    def test_a_matching_pin_is_not_stale(self, tmp_path):
        short_path = _write_part(tmp_path, 5)
        probe = Drawing(sheet=Sheet.B())
        probe.load_part(str(tmp_path / 'sheet.kendraw'), short_path)
        digest = probe.part_refs[0].geometry_hash
        drawing = Drawing(sheet=Sheet.B())
        drawing.load_part(str(tmp_path / 'again.kendraw'), short_path,
                          geometry_hash=digest)
        assert drawing.stale_part_refs() == []
        assert drawing.part_refs[0].geometry_hash == digest

    def test_release_refuses_when_the_first_rib_moved(self, tmp_path):
        short = _write_part(tmp_path, 5)
        long = _write_part(tmp_path, 30)
        probed = Drawing(sheet=Sheet.B())
        probed.load_part(str(tmp_path / 'long.kendraw'), long)
        long_hash = probed.part_refs[0].geometry_hash
        drawing = Drawing(sheet=Sheet.B())
        drawing.load_part(str(tmp_path / 'sheet.kendraw'), short,
                          geometry_hash=long_hash)
        with pytest.raises(PartGeometryChangedError) as exc:
            drawing.release(tmp_path / 'sheet.tex')
        message = str(exc.value)
        assert long_hash in message
        assert drawing.part_refs[0].geometry_hash in message
        assert drawing.part_refs[0].geometry_hash != long_hash

    def test_export_warns_that_the_pin_moved(self, tmp_path, caplog):
        short = _write_part(tmp_path, 5)
        long = _write_part(tmp_path, 30)
        probed = Drawing(sheet=Sheet.B())
        probed.load_part(str(tmp_path / 'long.kendraw'), long)
        long_hash = probed.part_refs[0].geometry_hash
        drawing = Drawing(sheet=Sheet.B())
        drawing.load_part(str(tmp_path / 'sheet.kendraw'), short,
                          geometry_hash=long_hash)
        with caplog.at_level('WARNING'):
            drawing.export(tmp_path / 'sheet.svg')
        assert any(long_hash in record.getMessage() for record in caplog.records)


class TestDrawingRelevance:

    def test_a_sheet_naming_rib_top_moves_with_the_first_rib(self):
        short = drawing_relevance_hash(_sheet_naming_rib_top(
            _ribs((5.0, 20.0, 1.0))))
        long = drawing_relevance_hash(_sheet_naming_rib_top(
            _ribs((30.0, 20.0, 1.0))))
        assert short != long


class TestViewportFingerprint:

    def test_slot_fingerprints_split_the_two_ribs(self):
        from kenforma.gpu.shape_match import instance_shape_key

        short = _ribs((5.0, 20.0, 1.0))
        long = _ribs((30.0, 20.0, 1.0))
        assert instance_shape_key(short) != instance_shape_key(long)
        short_keys, _xforms = GlslSdfCompiler._slot_fingerprints(
            _assembly(short))
        long_keys, _xforms = GlslSdfCompiler._slot_fingerprints(
            _assembly(long))
        assert short_keys != long_keys
        assert short_keys[0].startswith('hash:')


class TestAssemblyPin:

    def test_verify_geometry_pin_refuses_the_edited_first_rib(self):
        from kenforma.assembly import Assembly
        from kenforma.collab import PinVerificationError

        short = _ribs((5.0, 20.0, 1.0))
        long_hash = part_geometry_hash(_ribs((30.0, 20.0, 1.0)))
        remote = RemotePart(
            url='https://example.com/ribs.git',
            path='ribs.kenforma',
            ref='main',
            geometry_hash=long_hash,
        )
        with pytest.raises(PinVerificationError) as exc:
            Assembly._verify_geometry_pin(remote, short)
        assert long_hash in str(exc.value)
        assert part_geometry_hash(short) in str(exc.value)

    def test_verify_geometry_pin_accepts_the_same_rib(self):
        from kenforma.assembly import Assembly

        short = _ribs((5.0, 20.0, 1.0))
        remote = RemotePart(
            url='https://example.com/ribs.git',
            path='ribs.kenforma',
            ref='main',
            geometry_hash=part_geometry_hash(short),
        )
        Assembly._verify_geometry_pin(remote, short)


class TestCollabPinnedPart:

    def test_hash_pinned_part_sees_the_first_rib(self, tmp_path, monkeypatch):
        monkeypatch.setenv('KENFORMA_CACHE_DIR', str(tmp_path / 'cache'))
        hashes = {}
        for first in (5, 30):
            text = _PART_SOURCE.format(first=first)
            data = text.encode('utf-8')
            commit = f'{first:040x}'
            cached = (tmp_path / 'cache' / 'parts' / commit / 'ribs.kenforma')
            cached.parent.mkdir(parents=True)
            cached.write_bytes(data)
            remote = RemotePart(
                url='file:///tmp/ribs.git',
                path='ribs.kenforma',
                ref='main',
                commit=commit,
                file_hash=source_file_hash(data),
            )
            digest, problem = hash_pinned_part(remote)
            assert problem is None, problem
            hashes[first] = digest
            from kenforma.runner import KenformaRunner
            built = KenformaRunner().run(str(cached))
            assert built.errors == []
            assert digest == part_geometry_hash(built.part)
        assert hashes[5] != hashes[30]


class TestAssemblyHashAndBom:

    def test_the_assembly_hash_moves_with_the_first_rib(self):
        short = assembly_geometry_hash(_assembly(_ribs((5.0, 20.0, 1.0))))
        long = assembly_geometry_hash(_assembly(_ribs((30.0, 20.0, 1.0))))
        assert short != long

    def test_the_bom_row_moves_with_the_first_rib(self):
        from kenforma.drawing.bom import bill_of_materials

        short = bill_of_materials(_assembly(_ribs((5.0, 20.0, 1.0))))
        long = bill_of_materials(_assembly(_ribs((30.0, 20.0, 1.0))))
        assert short.rows[0].geometry_hash != long.rows[0].geometry_hash
        assert short.warnings == ()


class TestEditDebugAndHourPath:

    def test_the_edit_diff_marks_the_shared_name(self):
        before = snapshot_tree(_ribs((5.0, 20.0, 1.0)))
        after = snapshot_tree(_ribs((30.0, 20.0, 1.0)))
        report = diff_trees(before, after)
        rib_rows = [row for row in report.deltas if row.name == 'Rib']
        assert rib_rows
        assert all(row.hash_changed for row in rib_rows)
        assert before.part_hash != after.part_hash

    def test_the_hour_path_fingerprint_moves(self):
        short = solid_fingerprint(_ribs((5.0, 20.0, 1.0)))
        long = solid_fingerprint(_ribs((30.0, 20.0, 1.0)))
        assert short != long
        assert short == part_geometry_hash(_ribs((5.0, 20.0, 1.0)))
