"""A18 Sketch Picture — ``sk.picture`` underlay, refusals, assets, hashes.

Plain tier. OCC export lives in ``test_sketch_picture_occ.py``.
"""

from __future__ import annotations

import copy
import inspect
import logging
import pickle
import re
import struct
import zlib
from pathlib import Path

import numpy as np
import pytest

from kenforma.color import ColorRegistry, EntityType
from kenforma.export.sketch_loops import closed_profile_loops
from kenforma.geometry.hashing import _sketch_entities, part_geometry_hash
from kenforma.geometry.sketch_frame import sketch_plane_frame
from kenforma.part import (
    PART_READER_DATUMS,
    PART_READER_DERIVED_SKETCH,
    PART_READER_EXTERNAL,
    PART_READER_FILLET_VARIABLE,
    PART_READER_INFINITE_LINE,
    PART_READER_PICTURE,
    PART_READER_REPLACE,
    PART_READER_SKETCH3D,
    PART_READER_VERSION,
    Material,
    Part,
    dump_min_reader,
    require_min_reader,
)
from kenforma.runner import KenformaRunner
from kenforma.sketch import Sketch, SketchPicture, SketchTransformError
from kenforma.sketch._entities_picture import (
    MAX_IMAGE_PIXELS,
    MSG_ANGLE,
    MSG_CONSTRAINT,
    MSG_FROM_DICT,
    MSG_HASH_MISSING,
    MSG_NOT_IMAGE,
    MSG_PIXEL_SIZE,
    MSG_PLANE,
    MSG_TOO_MANY_PIXELS,
    MSG_TRANSPARENCY,
    MSG_UNSAVED,
    MSG_WIDTH,
    SKETCH_READER_VERSION,
    WARN_CHANGED,
    WARN_MISSING,
    WARN_OUTSIDE,
    WARN_OVERSIZE,
    WARN_UNREADABLE,
    hash_image_file,
    parse_picture_args,
    picture_corners_si,
    picture_corners_world,
    read_image_size,
)
from kenforma.sketch._trim import TrimError
from kenforma.sketch.transform import mirror_entities, move_entities
from kenforma.units import UnitSystem, degree, mm
from kenforma.ui.sketch_constraint import OverlayLine, hit_entity
from tests.test_geometry_hash import EXAMPLE_HASHES


def _write_png(path: Path, width: int, height: int, rgb=(255, 0, 0)):
    """Filter-0 8-bit RGB PNG."""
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


def _write_jpeg_stub(path: Path, width: int, height: int):
    """SOI + SOF0 + EOI. Enough for the header reader."""
    path.write_bytes(
        b'\xff\xd8\xff\xc0\x00\x0b\x08'
        + struct.pack('>HH', height, width)
        + b'\x01\x01\x11\x00\xff\xd9'
    )
    return path


def _write_png_header(path: Path, width: int, height: int):
    """IHDR only — enough for the size / pixel-cap reader."""
    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xffffffff
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', crc)

    ihdr = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr))
    return path


@pytest.fixture
def pic_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _sketch():
    return Sketch(units=UnitSystem('mm', 'degree'))


def _part(name='underlay'):
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )


def _traced_part(image_name, *, visible=False):
    part = _part()

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ], name='outline')
        sk.picture(image_name, (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
        return sk

    part.extrude(profile, depth=2 * mm, name='Pad')
    if visible:
        for feature in part.features:
            if feature.kind == 'sketch':
                feature.visible = True
    return part


class TestPlacement:
    def test_returns_sketch_picture(self, pic_root):
        _write_png(pic_root / 'plate.png', 4, 2)
        sk = _sketch()
        entity = sk.picture(
            'plate.png', (0 * mm, 0 * mm), 40 * mm, 0 * degree, name='Trace',
        )
        assert isinstance(entity, SketchPicture)
        assert entity.path == 'plate.png'
        assert entity.content_hash.startswith('sha256:')
        assert entity.content_hash == hash_image_file(pic_root / 'plate.png')
        assert entity.pixel_size == (4, 2)
        assert entity.width_si == pytest.approx(0.040)
        assert entity.height_si == pytest.approx(0.020)
        assert entity.transparency is None
        assert entity.entity_type is EntityType.REFERENCE
        assert sk.get_entity('Trace') is entity
        assert entity in sk.entities

    def test_corners_in_sketch_uv(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        entity = sk.picture('sq.png', (10 * mm, 5 * mm), 20 * mm, 0)
        assert entity.corners_si() == (
            pytest.approx((0.010, 0.005)),
            pytest.approx((0.030, 0.005)),
            pytest.approx((0.030, 0.025)),
            pytest.approx((0.010, 0.025)),
        )

    def test_rotation_about_origin(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        entity = sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 90 * degree)
        corners = entity.corners_si()
        assert corners[0] == pytest.approx((0.0, 0.0))
        assert corners[1] == pytest.approx((0.0, 0.010))
        assert corners[2] == pytest.approx((-0.010, 0.010), abs=1e-12)
        assert corners[3] == pytest.approx((-0.010, 0.0), abs=1e-12)

    def test_corners_in_world_xy(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        entity = sk.picture('sq.png', (0 * mm, 0 * mm), 40 * mm, 0)
        world = entity.corners_world(sk._plane)
        assert world == (
            pytest.approx((0.0, 0.0, 0.0)),
            pytest.approx((0.040, 0.0, 0.0)),
            pytest.approx((0.040, 0.040, 0.0)),
            pytest.approx((0.0, 0.040, 0.0)),
        )

    def test_corners_in_world_xz(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        from kenforma.sketch import SketchPlane
        sk = Sketch(plane=SketchPlane.XZ, units=UnitSystem('mm', 'degree'))
        entity = sk.picture('sq.png', (0 * mm, 0 * mm), 20 * mm, 0)
        world = entity.corners_world(sk._plane)
        assert world == (
            pytest.approx((0.0, 0.0, 0.0)),
            pytest.approx((0.020, 0.0, 0.0)),
            pytest.approx((0.020, 0.0, 0.020)),
            pytest.approx((0.0, 0.0, 0.020)),
        )

    def test_jpeg_header_sets_aspect(self, pic_root):
        image = _write_jpeg_stub(pic_root / 'scan.jpg', 8, 4)
        assert read_image_size(image) == (8, 4)
        sk = _sketch()
        entity = sk.picture('scan.jpg', (0 * mm, 0 * mm), 16 * mm, 0)
        assert entity.height_si == pytest.approx(0.008)

    def test_headless_corner_helper(self):
        corners = picture_corners_si((0.0, 0.0), 0.01, 0.005, 0.0)
        frame = sketch_plane_frame('XY')
        world = picture_corners_world(corners, frame)
        assert world[2] == pytest.approx((0.01, 0.005, 0.0))


class TestRefusals:
    def test_missing_file_places_with_warning(self, pic_root):
        sk = _sketch()
        entity = sk.picture('gone.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
        assert entity.placeholder
        assert entity.path == 'gone.png'
        warning = WARN_MISSING.format(name='Scan', path='gone.png')
        assert warning in entity.asset_warnings
        assert 'Scan' in sk._pictures

    def test_non_image(self, pic_root):
        junk = pic_root / 'notes.txt'
        junk.write_text('not an image', encoding='utf-8')
        sk = _sketch()
        with pytest.raises(ValueError, match=re.escape(
            MSG_NOT_IMAGE.format(path='notes.txt'),
        )):
            sk.picture('notes.txt', (0 * mm, 0 * mm), 10 * mm, 0)
        assert sk._pictures == {}

    def test_width_not_positive(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        with pytest.raises(ValueError, match=re.escape(MSG_WIDTH)):
            sk.picture('sq.png', (0 * mm, 0 * mm), 0 * mm, 0)
        with pytest.raises(ValueError, match=re.escape(MSG_WIDTH)):
            sk.picture('sq.png', (0 * mm, 0 * mm), -4 * mm, 0)
        assert sk._pictures == {}

    def test_bare_width_is_refused(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        with pytest.raises(TypeError, match='length Quantity'):
            sk.picture('sq.png', (0 * mm, 0 * mm), 10, 0)

    def test_transparency_out_of_range(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        with pytest.raises(ValueError, match=re.escape(MSG_TRANSPARENCY)):
            sk.picture(
                'sq.png', (0 * mm, 0 * mm), 10 * mm, 0, transparency=1.5,
            )

    def test_absolute_path_warns(self, pic_root, tmp_path_factory):
        outside = tmp_path_factory.mktemp('abs')
        image = _write_png(outside / 'sq.png', 2, 2)
        sk = _sketch()
        entity = sk.picture(str(image), (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
        assert entity.path == image.resolve().as_posix()
        assert not entity.placeholder
        assert WARN_OUTSIDE.format(name='Scan', path=entity.path) in entity.asset_warnings

    def test_path_outside_folder_warns(self, pic_root):
        image = _write_png(pic_root.parent / 'away.png', 2, 2)
        sk = _sketch()
        entity = sk.picture(
            '../away.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan',
        )
        assert entity.path == image.resolve().as_posix()
        assert WARN_OUTSIDE.format(name='Scan', path=entity.path) in entity.asset_warnings
        assert 'Scan' in sk._pictures

    def test_unsaved_design_refuses(self, pic_root):
        _write_png(pic_root / 'trace.png', 2, 2)
        source = (
            'from kenforma.color import ColorRegistry\n'
            'from kenforma.part import Material, Part\n'
            'from kenforma.units import UnitSystem, mm\n'
            'part = Part(name="u", units=UnitSystem("mm", "degree"),'
            ' material=Material.aluminum(), registry=ColorRegistry())\n'
            '@part.sketch(part.XY_plane)\n'
            'def profile(sk):\n'
            '    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),'
            ' (10 * mm, 10 * mm), (0 * mm, 10 * mm)])\n'
            '    sk.picture("trace.png", (0 * mm, 0 * mm), 10 * mm, 0)\n'
            '    return sk\n'
            'part.extrude(profile, depth=2 * mm, name="Pad")\n'
        )
        result = KenformaRunner().run_source(source)
        assert not result.success
        assert any(MSG_UNSAVED in item for item in result.errors)

    def test_nan_inf_angle_refused(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        with pytest.raises(ValueError, match=re.escape(MSG_ANGLE)):
            sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, float('nan'))
        with pytest.raises(ValueError, match=re.escape(MSG_ANGLE)):
            sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, float('inf'))
        assert sk._pictures == {}

    def test_oversize_file_refused(self, pic_root, monkeypatch):
        monkeypatch.setattr(
            'kenforma.sketch._entities_picture.MAX_IMAGE_BYTES', 64,
        )
        path = pic_root / 'fat.png'
        path.write_bytes(b'\x89PNG\r\n\x1a\n' + b'x' * 80)
        sk = _sketch()
        with pytest.raises(ValueError, match='byte limit'):
            parse_picture_args(
                'fat.png', (0 * mm, 0 * mm), 10 * mm, 0, None,
            )
        assert sk._pictures == {}

    def test_oversize_pixels_refused(self, pic_root):
        _write_png_header(pic_root / 'huge.png', 100000, 100000)
        sk = _sketch()
        with pytest.raises(ValueError, match=re.escape(
            MSG_TOO_MANY_PIXELS.format(
                limit=MAX_IMAGE_PIXELS, w=100000, h=100000, path='huge.png',
            ),
        )):
            sk.picture('huge.png', (0 * mm, 0 * mm), 10 * mm, 0)
        assert sk._pictures == {}


class TestNotGeometry:
    def test_no_solver_dof(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        before = sk.degrees_of_freedom()
        sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0)
        assert sk.degrees_of_freedom() == before

    def test_not_a_profile_loop(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0)
        with pytest.raises(Exception, match='no closed profile loop'):
            closed_profile_loops(sk, feature='Pad')

    def test_does_not_change_geometry_hash(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        part = _part()

        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (20 * mm, 0 * mm),
                (20 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            return sk

        part.extrude(profile, depth=5 * mm, name='Pad')
        without = part_geometry_hash(part)
        sketch = part.features[0].params['sketch']
        lines_before = _sketch_entities(sketch, where='test')
        sketch.picture('sq.png', (0 * mm, 0 * mm), 20 * mm, 0)
        dumped = part.to_dict()
        sketch_dump = dumped['features'][0]['params']['sketch']
        assert isinstance(sketch_dump, dict)
        assert any(item.get('type') == 'picture' for item in sketch_dump['entities'])
        depth = dumped['features'][1]['params']['depth_si']
        assert isinstance(depth, str)
        assert dumped['features'][1]['params']['sketch'] == 'profile'
        assert part_geometry_hash(part) == without
        assert _sketch_entities(sketch, where='test') == lines_before

    def test_constraints_refuse_pictures(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        a = sk.point(0 * mm, 0 * mm, name='A')
        pic = sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
        with pytest.raises(TypeError, match=re.escape(MSG_CONSTRAINT)):
            sk.constrain(sk.coincident(pic, a))
        assert sk.n_constraints == 0

    def test_move_refuses_pictures(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        pic = sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
        with pytest.raises(SketchTransformError, match='Cannot transform'):
            move_entities(sk, [pic], 1 * mm, 0 * mm)

    def test_mirror_refuses_pictures(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(10 * mm, 0 * mm, name='B')
        axis = sk.line(a, b, name='L1')
        pic = sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
        with pytest.raises(SketchTransformError, match='Cannot transform'):
            mirror_entities(sk, [pic], axis)

    def test_trim_refuses_pictures(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        pic = sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
        with pytest.raises(TrimError, match='picture cannot be trimmed'):
            sk.trim(pic, (1 * mm, 1 * mm))

    def test_closed_profile_and_region_hash_skip_pictures(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ], name='box')
        before = list(_sketch_entities(sk, where='loops'))
        loops_before = closed_profile_loops(sk, feature='Pad')
        sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
        assert _sketch_entities(sk, where='loops') == before
        assert [loop.label for loop in closed_profile_loops(sk, feature='Pad')] == [
            loop.label for loop in loops_before
        ]

    def test_entities_consumers_skip_pictures(self):
        from kenforma.export import sketch_loops
        from kenforma.geometry import hashing
        from kenforma.sketch import _trim, transform
        sources = (
            inspect.getsource(sketch_loops._collect_loops),
            inspect.getsource(hashing._sketch_entities),
            inspect.getsource(_trim._cutters),
            inspect.getsource(transform._require_supported),
        )
        joined = '\n'.join(sources)
        assert '_pictures' not in inspect.getsource(hashing._sketch_entities)
        assert 'SketchLine' in inspect.getsource(_trim._cutters)
        assert '_SUPPORTED' in inspect.getsource(transform._require_supported)
        assert joined

    @pytest.mark.parametrize('name', (
        'first_hour', 'filleted_block', 'cut_plate', 'open_box',
    ))
    def test_shipped_example_hash(self, name):
        result = KenformaRunner().run(f'examples/{name}.kenforma')
        assert result.part is not None, result.errors
        assert part_geometry_hash(result.part) == EXAMPLE_HASHES[name]


class TestSaveLoad:
    def test_to_dict_omits_unset_transparency(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        entity = sk.picture('sq.png', (2 * mm, 3 * mm), 12 * mm, 15)
        payload = entity.to_dict()
        assert payload['type'] == 'picture'
        assert payload['min_reader'] == SKETCH_READER_VERSION
        assert 'transparency' not in payload
        assert payload['path'] == 'sq.png'
        assert payload['content_hash'].startswith('sha256:')
        assert payload['pixel_size'] == [2, 2]

    def test_transparency_stored_only_when_set(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        entity = sk.picture(
            'sq.png', (0 * mm, 0 * mm), 10 * mm, 0, transparency=0.25,
        )
        assert entity.to_dict()['transparency'] == pytest.approx(0.25)
        assert entity.opacity == pytest.approx(0.75)

    def test_round_trip_through_sketch_serialiser(self, pic_root):
        _write_png(pic_root / 'sq.png', 3, 3)
        sk = _sketch()
        entity = sk.picture(
            'sq.png', (1 * mm, 2 * mm), 9 * mm, 30 * degree,
            transparency=0.1, name='Scan',
        )
        payload = sk.to_dict()
        assert payload['min_reader'] == SKETCH_READER_VERSION
        loaded = Sketch.from_dict(payload, ColorRegistry(), sk._units)
        clone = loaded.get_entity('Scan')
        assert clone is not None
        assert clone.to_dict() == entity.to_dict()
        for got, want in zip(clone.corners_si(), entity.corners_si()):
            assert got == pytest.approx(want)
        assert clone.asset_warnings == []

    def test_round_trip_through_part_serialiser(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        part = _traced_part('sq.png', visible=True)
        dumped = part.to_dict()
        assert dumped['min_reader'] == PART_READER_PICTURE
        sketch_dump = dumped['features'][0]['params']['sketch']
        assert isinstance(sketch_dump, dict)
        assert any(item.get('type') == 'picture' for item in sketch_dump['entities'])
        loaded = Sketch.from_dict(sketch_dump, ColorRegistry(), part._units)
        assert loaded.get_entity('Scan') is not None
        assert loaded.get_entity('outline') is not None
        assert loaded.get_entity('Scan').to_dict()['type'] == 'picture'

    def test_reader_constants_are_distinct_and_picture_is_4(self):
        assert (
            PART_READER_DATUMS
            < PART_READER_SKETCH3D
            < PART_READER_REPLACE
            < PART_READER_PICTURE
            == 4
            < PART_READER_DERIVED_SKETCH
            == 5
            < PART_READER_EXTERNAL
            == 6
            < PART_READER_INFINITE_LINE
            == 7
            < PART_READER_FILLET_VARIABLE
            == PART_READER_VERSION
            == 8
        )
        assert PART_READER_PICTURE == 4
        assert PART_READER_DERIVED_SKETCH == 5
        assert PART_READER_EXTERNAL == 6
        assert PART_READER_INFINITE_LINE == 7
        assert PART_READER_FILLET_VARIABLE == PART_READER_VERSION == 8
        assert len({
            PART_READER_DATUMS,
            PART_READER_SKETCH3D,
            PART_READER_REPLACE,
            PART_READER_PICTURE,
            PART_READER_DERIVED_SKETCH,
            PART_READER_EXTERNAL,
            PART_READER_INFINITE_LINE,
            PART_READER_FILLET_VARIABLE,
        }) == 8

    def test_picture_plus_replace_dumps_min_reader_4(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        part = _part('both')

        @part.sketch(part.XY_plane)
        def profile(sk):
            a = sk.point(0.0 * mm, 0.0 * mm, name='A')
            b = sk.point(10.0 * mm, 0.0 * mm, name='B')
            c = sk.point(10.0 * mm, 10.0 * mm, name='C')
            d = sk.point(0.0 * mm, 10.0 * mm, name='D')
            ab = sk.line(a, b, name='AB')
            sk.line(b, c, name='BC')
            sk.line(c, d, name='CD')
            sk.line(d, a, name='DA')
            extra = sk.line(a, b, name='AB2')
            sk.replace_entity(ab, extra)
            sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
            return sk

        part.extrude(profile, depth=3 * mm, name='Pad')
        assert dump_min_reader(part) == 4
        dumped = part.to_dict()
        assert dumped['min_reader'] == 4

    def test_v3_reader_refuses_picture_dump(self, pic_root):
        from kenforma.geometry.reference import ReferenceGeometryError
        import kenforma.part as part_mod

        _write_png(pic_root / 'sq.png', 2, 2)
        part = _traced_part('sq.png')
        dumped = part.to_dict()
        assert dumped['min_reader'] == 4
        previous = part_mod.PART_READER_VERSION
        try:
            part_mod.PART_READER_VERSION = 3
            with pytest.raises(ReferenceGeometryError) as caught:
                require_min_reader(dumped)
            assert caught.value.code == 'min_reader'
        finally:
            part_mod.PART_READER_VERSION = previous

    def test_from_dict_refuses_unknown_plane(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
        payload = sk.to_dict()
        payload['plane'] = 'NOT_A_PLANE'
        with pytest.raises(ValueError, match=re.escape(
            MSG_PLANE.format(plane='NOT_A_PLANE'),
        )):
            Sketch.from_dict(payload, ColorRegistry(), sk._units)

    def test_from_dict_refuses_unknown_entity(self, pic_root):
        payload = {
            'name': 's',
            'plane': 'XY',
            'entities': [{'type': 'not_a_kind', 'name': 'X'}],
            'n_constraints': 0,
        }
        with pytest.raises(ValueError, match=re.escape(
            MSG_FROM_DICT.format(kind='not_a_kind'),
        )):
            Sketch.from_dict(payload, ColorRegistry(), UnitSystem('mm', 'degree'))

    def test_corrupt_save_zero_width(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        digest = hash_image_file(pic_root / 'sq.png')
        payload = {
            'type': 'picture',
            'name': 'Bad',
            'path': 'sq.png',
            'content_hash': digest,
            'origin_si': [0.0, 0.0],
            'width_si': 0.0,
            'angle_rad': 0.0,
            'pixel_size': [2, 2],
            'min_reader': 1,
        }
        with pytest.raises(ValueError, match=re.escape(MSG_WIDTH)):
            SketchPicture.from_dict(
                payload, ColorRegistry(), UnitSystem('mm', 'degree'),
            )

    def test_corrupt_save_missing_hash(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        payload = {
            'type': 'picture',
            'name': 'Bad',
            'path': 'sq.png',
            'origin_si': [0.0, 0.0],
            'width_si': 0.01,
            'angle_rad': 0.0,
            'pixel_size': [2, 2],
        }
        with pytest.raises(ValueError, match=re.escape(MSG_HASH_MISSING)):
            SketchPicture.from_dict(
                payload, ColorRegistry(), UnitSystem('mm', 'degree'),
            )

    def test_corrupt_save_missing_pixel_size(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        payload = {
            'type': 'picture',
            'name': 'Bad',
            'path': 'sq.png',
            'content_hash': hash_image_file(pic_root / 'sq.png'),
            'origin_si': [0.0, 0.0],
            'width_si': 0.01,
            'angle_rad': 0.0,
        }
        with pytest.raises(ValueError, match=re.escape(MSG_PIXEL_SIZE)):
            SketchPicture.from_dict(
                payload, ColorRegistry(), UnitSystem('mm', 'degree'),
            )

    def test_corrupt_save_nan_angle(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        payload = {
            'type': 'picture',
            'name': 'Bad',
            'path': 'sq.png',
            'content_hash': hash_image_file(pic_root / 'sq.png'),
            'origin_si': [0.0, 0.0],
            'width_si': 0.01,
            'angle_rad': float('nan'),
            'pixel_size': [2, 2],
        }
        with pytest.raises(ValueError, match=re.escape(MSG_ANGLE)):
            SketchPicture.from_dict(
                payload, ColorRegistry(), UnitSystem('mm', 'degree'),
            )

    def test_old_save_without_transparency_loads(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        digest = hash_image_file(pic_root / 'sq.png')
        payload = {
            'type': 'picture',
            'name': 'Old',
            'path': 'sq.png',
            'content_hash': digest,
            'origin_si': [0.0, 0.0],
            'width_si': 0.01,
            'angle_rad': 0.0,
            'pixel_size': [2, 2],
        }
        clone = SketchPicture.from_dict(
            payload, ColorRegistry(), UnitSystem('mm', 'degree'),
        )
        assert clone.transparency is None
        assert clone.height_si == pytest.approx(0.01)
        assert 'transparency' not in clone.to_dict()

    def test_pickle_and_deepcopy(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        entity = sk.picture('sq.png', (0 * mm, 0 * mm), 8 * mm, 0, name='P')
        loaded = pickle.loads(pickle.dumps(sk))
        assert 'P' in loaded._pictures
        assert loaded._pictures['P'].corners_si() == entity.corners_si()
        deep = copy.deepcopy(entity)
        assert deep.to_dict()['content_hash'] == entity.content_hash

    def test_missing_asset_warning_on_reload(self, pic_root):
        image = _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        entity = sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
        payload = entity.to_dict()
        image.unlink()
        clone = SketchPicture.from_dict(
            payload, ColorRegistry(), sk._units,
        )
        warning = WARN_MISSING.format(name='Scan', path='sq.png')
        assert warning in clone.asset_warnings
        assert clone.placeholder
        for got, want in zip(clone.corners_si(), entity.corners_si()):
            assert got == pytest.approx(want)

    def test_changed_asset_is_placeholder(self, pic_root):
        image = _write_png(pic_root / 'sq.png', 2, 2, rgb=(255, 0, 0))
        sk = _sketch()
        entity = sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
        payload = entity.to_dict()
        _write_png(image, 4, 4, rgb=(0, 255, 0))
        clone = SketchPicture.from_dict(
            payload, ColorRegistry(), sk._units,
        )
        current = hash_image_file(image)
        warning = WARN_CHANGED.format(
            name='Scan', path='sq.png',
            stored=payload['content_hash'], current=current,
        )
        assert warning in clone.asset_warnings
        assert clone.placeholder
        from kenforma.ui.gl.sketch_picture import picture_rgba
        rgba = picture_rgba(clone)
        assert rgba is not None
        # Placeholder is the labelled outline, not the green 4×4 file.
        assert rgba.shape[0] != 4 or rgba.shape[1] != 4
        assert not np.all(rgba[:, :, 1] > 200)


class TestRunnerReload:
    def _source(self):
        return (
            'from kenforma.color import ColorRegistry\n'
            'from kenforma.part import Material, Part\n'
            'from kenforma.units import UnitSystem, mm\n'
            'part = Part(name="underlay", units=UnitSystem("mm", "degree"),'
            ' material=Material.aluminum(), registry=ColorRegistry())\n'
            '@part.sketch(part.XY_plane)\n'
            'def profile(sk):\n'
            '    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),'
            ' (10 * mm, 10 * mm), (0 * mm, 10 * mm)])\n'
            '    sk.picture("trace.png", (0 * mm, 0 * mm), 10 * mm, 0,'
            ' name="Scan")\n'
            '    return sk\n'
            'part.extrude(profile, depth=2 * mm, name="Pad")\n'
        )

    def test_rerun_after_deleting_image(self, pic_root):
        _write_png(pic_root / 'trace.png', 2, 2)
        source = pic_root / 'part.kenforma'
        source.write_text(self._source(), encoding='utf-8')
        first = KenformaRunner().run(str(source))
        assert first.success, first.errors
        (pic_root / 'trace.png').unlink()
        second = KenformaRunner().run(str(source))
        assert second.success, second.errors
        assert second.part is not None
        warning = WARN_MISSING.format(name='Scan', path='trace.png')
        assert warning in second.warnings
        sketch = second.part.features[0].params['sketch']
        assert sketch.get_entity('Scan').placeholder

    def test_run_from_another_working_directory(self, pic_root, tmp_path_factory):
        _write_png(pic_root / 'trace.png', 2, 2)
        source = pic_root / 'part.kenforma'
        source.write_text(self._source(), encoding='utf-8')
        other = tmp_path_factory.mktemp('cwd')
        result = KenformaRunner().run(str(source))
        assert result.success, result.errors
        # The runner already resolved against the design folder.
        # Re-run from another cwd to pin that it does not use cwd.
        import os
        previous = os.getcwd()
        try:
            os.chdir(other)
            again = KenformaRunner().run(str(source))
        finally:
            os.chdir(previous)
        assert again.success, again.errors
        assert again.part is not None
        sketch = again.part.features[0].params['sketch']
        assert sketch.get_entity('Scan').path == 'trace.png'
        assert not sketch.get_entity('Scan').placeholder


class TestCollectAndDraw:
    def test_collect_world_quads(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        part = _traced_part('sq.png', visible=True)
        from kenforma.ui.gl.sketch_picture import collect_sketch_pictures
        rows = collect_sketch_pictures(part)
        assert len(rows) == 1
        picture, _frame, world, depth_test = rows[0]
        assert picture.name == 'Scan'
        assert depth_test is True
        assert world[0] == pytest.approx((0.0, 0.0, 0.0))
        assert world[2] == pytest.approx((0.010, 0.010, 0.0))

    def test_hidden_sketch_is_skipped(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        part = _traced_part('sq.png', visible=False)
        from kenforma.ui.gl.sketch_picture import collect_sketch_pictures
        assert collect_sketch_pictures(part) == []
        for feature in part.features:
            if feature.kind == 'sketch':
                feature.visible = True
        assert len(collect_sketch_pictures(part)) == 1

    def test_eye_toggle_is_read_at_collect(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        part = _traced_part('sq.png', visible=False)
        from kenforma.ui.gl.sketch_picture import collect_sketch_pictures
        sketch_feat = next(f for f in part.features if f.kind == 'sketch')
        assert collect_sketch_pictures(part) == []
        sketch_feat.visible = True
        assert len(collect_sketch_pictures(part)) == 1
        sketch_feat.visible = False
        assert collect_sketch_pictures(part) == []
        shown = collect_sketch_pictures(part, editing=sketch_feat)
        assert len(shown) == 1
        assert shown[0][3] is False

    def test_face_sketch_corners_sit_on_the_cap(self, pic_root):
        """Picture on the base plane under an extrusion cap (z = 8 mm)."""
        _write_png(pic_root / 'sq.png', 2, 2)
        part = _part()

        @part.sketch(part.XY_plane)
        def base(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (20 * mm, 0 * mm),
                (20 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            sk.picture('sq.png', (0 * mm, 0 * mm), 20 * mm, 0, name='Scan')
            return sk

        part.extrude(base, depth=8 * mm, name='Pad')
        for feature in part.features:
            if feature.kind == 'sketch':
                feature.visible = True
        from kenforma.ui.gl.sketch_picture import (
            SketchPictureDrawer, collect_sketch_pictures,
        )
        rows = collect_sketch_pictures(part)
        pictures = [row for row in rows if row[0].name == 'Scan']
        assert len(pictures) == 1
        _pic, _frame, world, depth_test = pictures[0]
        assert depth_test is True
        for corner in world:
            assert corner[2] == pytest.approx(0.0)
        assert part.named_face('Pad.top') is not None
        gl = _RecordingGL()
        drawer = SketchPictureDrawer()
        painted = drawer.draw(gl, pictures, _Cam(), 64, 64)
        assert painted == 1
        assert gl.draw_states
        assert gl.draw_states[0]['depth'] is True
        assert gl.draw_states[0]['offset'] is True
        assert gl.draw_states[0]['polygon_offset'] == (-1.0, -1.0)

    def test_png_pixels_decode(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 1, rgb=(10, 20, 30))
        sk = _sketch()
        entity = sk.picture('sq.png', (0 * mm, 0 * mm), 4 * mm, 0)
        from kenforma.ui.gl.sketch_picture import picture_rgba
        rgba = picture_rgba(entity)
        assert rgba is not None
        assert rgba.shape == (1, 2, 4)
        assert tuple(rgba[0, 0, :3]) == (10, 20, 30)
        assert int(rgba[0, 0, 3]) == 255

    def test_decode_is_cached_by_path_and_hash(self, pic_root, monkeypatch):
        _write_png(pic_root / 'sq.png', 2, 2, rgb=(10, 20, 30))
        sk = _sketch()
        entity = sk.picture('sq.png', (0 * mm, 0 * mm), 4 * mm, 0)
        from kenforma.ui.gl import sketch_picture as mod
        calls = {'n': 0}
        real = mod._rgba_via_png

        def counted(path):
            calls['n'] += 1
            return real(path)

        monkeypatch.setattr(mod, '_rgba_via_png', counted)
        monkeypatch.setattr(mod, '_rgba_via_qt', lambda path: None)
        first = mod.picture_rgba(entity)
        second = mod.picture_rgba(entity)
        assert first is second
        assert calls['n'] == 1

    def test_pick_over_picture_hits_the_line(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(10 * mm, 0 * mm, name='B')
        sk.line(a, b, name='L1')
        pic = sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
        assert pic.entity_type is EntityType.REFERENCE
        overlay = OverlayLine(
            name='L1', start_name='A', end_name='B',
            start_uv=(0.0, 0.0), end_uv=(0.010, 0.0),
        )
        from kenforma.ui.sketch_constraint import HIT_M, _entity_distance
        # Inside the quad, just off L1, still within HIT_M. On the
        # line itself the line wins a tie by _type_rank even if the
        # picture skip is removed.
        click = (0.005, 0.0005)
        assert _entity_distance(*click, pic) == pytest.approx(0.0)
        line_d = _entity_distance(*click, overlay)
        assert line_d is not None
        assert 0.0 < line_d <= HIT_M
        hit = hit_entity(click, [pic, overlay])
        assert hit is overlay
        assert hit is not pic

    def test_reference_is_only_pictures(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(10 * mm, 0 * mm, name='B')
        line = sk.line(a, b, name='L1')
        pic = sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
        assert pic.entity_type is EntityType.REFERENCE
        assert line.entity_type is not EntityType.REFERENCE
        assert a.entity_type is not EntityType.REFERENCE
        used = {
            type(entity).__name__
            for entity in (a, line, pic)
            if entity.entity_type is EntityType.REFERENCE
        }
        assert used == {'SketchPicture'}

    def test_overlay_has_no_qpainter_picture_path(self):
        from kenforma.ui.sketch_overlay import SketchOverlay
        source = inspect.getsource(SketchOverlay._draw_sketch_entities)
        assert 'draw_pictures_qpainter' not in source

    def test_gl_drawer_records_one_upload_and_restores(self, pic_root):
        _write_png(pic_root / 'sq.png', 2, 2, rgb=(10, 20, 30))
        sk = _sketch()
        entity = sk.picture(
            'sq.png', (0 * mm, 0 * mm), 10 * mm, 0, transparency=0.25,
        )
        from kenforma.ui.gl.sketch_picture import SketchPictureDrawer
        gl = _RecordingGL()
        drawer = SketchPictureDrawer()
        corners = entity.corners_world('XY')
        rows = [(entity, None, corners, True)]
        camera = _Cam()
        first = drawer.draw(gl, rows, camera, 64, 64)
        second = drawer.draw(gl, rows, camera, 64, 64)
        assert first == 1
        assert second == 1
        assert gl.counts['glTexImage2D'] == 1
        assert gl.counts['glDrawArrays'] == 2
        assert gl.counts['glGetAttribLocation'] >= 2
        assert gl.last_opacity == pytest.approx(0.75)
        assert gl.draw_states
        for state in gl.draw_states:
            assert state['depth'] is True
            assert state['offset'] is True
            assert state['polygon_offset'] == (-1.0, -1.0)
            assert state['vao_before_attrib'] is True
        assert gl.enabled[gl.GL_DEPTH_TEST] is True
        assert gl.depth_mask is True
        assert gl.program == 0
        assert gl.bound_texture == 0
        assert gl.blend_src == gl.GL_ONE
        assert gl.blend_dst == gl.GL_ZERO
        drawer.release(gl)
        assert gl.deleted_textures == [1]
        assert drawer._textures == {}
        assert drawer._geom == {}

    def test_two_pictures_draw_at_their_own_corners(self, pic_root):
        _write_png(pic_root / 'a.png', 2, 2, rgb=(10, 20, 30))
        _write_png(pic_root / 'b.png', 2, 2, rgb=(40, 50, 60))
        sk = _sketch()
        left = sk.picture('a.png', (0 * mm, 0 * mm), 10 * mm, 0, name='L')
        right = sk.picture('b.png', (20 * mm, 0 * mm), 10 * mm, 0, name='R')
        from kenforma.ui.gl.sketch_picture import SketchPictureDrawer
        gl = _RecordingGL()
        drawer = SketchPictureDrawer()
        rows = [
            (left, None, left.corners_world('XY'), True),
            (right, None, right.corners_world('XY'), True),
        ]
        assert drawer.draw(gl, rows, _Cam(), 64, 64) == 2
        assert len(drawer._geom) == 2
        vaos = {geom['vao'] for geom in drawer._geom.values()}
        assert len(vaos) == 2
        pos_payloads = [
            bytes(item) for item in gl.buffer_payloads
            if item and len(item) == 72
        ]
        assert len(pos_payloads) == 2
        assert pos_payloads[0] != pos_payloads[1]
        left_bl = np.asarray(left.corners_world('XY')[0], dtype=np.float32)
        right_bl = np.asarray(right.corners_world('XY')[0], dtype=np.float32)

        def _has(corner):
            for payload in pos_payloads:
                first = np.frombuffer(payload, dtype=np.float32)[:3]
                if np.allclose(first, corner):
                    return True
            return False

        assert _has(left_bl)
        assert _has(right_bl)

    def test_missing_texture_is_uploaded(self, pic_root):
        sk = _sketch()
        entity = sk.picture(
            'gone.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan',
        )
        assert entity.placeholder
        from kenforma.ui.gl.sketch_picture import (
            SketchPictureDrawer, placeholder_rgba,
        )
        gl = _RecordingGL()
        drawer = SketchPictureDrawer()
        painted = drawer.draw(
            gl, [(entity, None, entity.corners_world('XY'), True)],
            _Cam(), 64, 64,
        )
        assert painted == 1
        assert gl.counts['glTexImage2D'] == 1
        uploaded = gl.last_pixels
        assert uploaded is not None
        want = placeholder_rgba(entity)
        assert uploaded.shape == want.shape
        assert np.array_equal(np.asarray(uploaded), want)

    def test_verify_asset_labels_oversize_and_unreadable(self, pic_root, monkeypatch):
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        entity = sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
        from kenforma.sketch import _entities_picture as picmod
        monkeypatch.setattr(picmod, 'MAX_IMAGE_BYTES', 1)
        oversize = entity.verify_asset()
        assert WARN_OVERSIZE.format(name='Scan', path='sq.png') in oversize

        def boom(path, *, limit=None):
            raise ValueError('cannot decode')

        monkeypatch.setattr(picmod, '_read_capped', boom)
        unread = entity.verify_asset()
        assert WARN_UNREADABLE.format(name='Scan', path='sq.png') in unread

    def test_decode_cache_is_bounded_and_clearable(self, pic_root):
        from kenforma.ui.gl import sketch_picture as gmod
        gmod.clear_rgba_cache()
        _write_png(pic_root / 'sq.png', 2, 2)
        sk = _sketch()
        entity = sk.picture('sq.png', (0 * mm, 0 * mm), 4 * mm, 0)
        gmod.picture_rgba(entity)
        assert len(gmod._RGBA_CACHE) == 1
        gmod.clear_rgba_cache()
        assert gmod._RGBA_CACHE == {}

    def test_sdf_march_writes_depth(self):
        from kenforma.ui.gl.loft_fallback import inject_write_frag_depth
        from kenforma.ui.gl.viewport import KenformaGLViewport
        src = (
            '\n#version 330 core\n'
            'void main() {\n'
            '    float t = march_counted(ro, rd, primary_steps);\n'
            '}\n'
        )
        view = KenformaGLViewport.__new__(KenformaGLViewport)
        view._loft_fallback_meshes = None
        # No pictures, no loft meshes: the unclipped shader matches main.
        assert KenformaGLViewport._fallback_frag(view, src) == src

        class _Sketch:
            _pictures = {'Scan': object()}

        class _Feat:
            kind = 'sketch'
            suppressed = False
            params = {'sketch': _Sketch()}

        class _Part:
            features = (_Feat(),)

        view._part_ref = _Part()
        injected = KenformaGLViewport._fallback_frag(view, src)
        assert '#define WRITE_FRAG_DEPTH 1' in injected
        assert 'gl_FragDepth' in injected
        assert inject_write_frag_depth(injected) == injected

    def test_suppressed_sketch_hides_picture(self, pic_root):
        """Suppressed sketches drop the underlay and the FragDepth gate."""
        _write_png(pic_root / 'sq.png', 2, 2)
        part = _traced_part('sq.png', visible=True)
        sketch_feat = next(
            feature for feature in part.features if feature.kind == 'sketch')
        from kenforma.ui.gl.sketch_picture import collect_sketch_pictures
        from kenforma.ui.gl.viewport import KenformaGLViewport

        assert len(collect_sketch_pictures(part)) == 1
        sketch_feat.suppressed = True
        assert collect_sketch_pictures(part) == []

        view = KenformaGLViewport.__new__(KenformaGLViewport)
        view._loft_fallback_meshes = None
        view._part_ref = part
        src = (
            '\n#version 330 core\n'
            'void main() {\n'
            '    float t = march_counted(ro, rd, primary_steps);\n'
            '}\n'
        )
        assert KenformaGLViewport._part_has_sketch_pictures(view) is False
        assert KenformaGLViewport._fallback_frag(view, src) == src

        sketch_feat.suppressed = False
        assert len(collect_sketch_pictures(part)) == 1
        assert KenformaGLViewport._part_has_sketch_pictures(view) is True
        injected = KenformaGLViewport._fallback_frag(view, src)
        assert '#define WRITE_FRAG_DEPTH 1' in injected

    def test_load_part_releases_pictures_and_tolerates_absent_state(
            self, pic_root):
        """Reload frees the drawer; a camera-only host does not raise."""
        _write_png(pic_root / 'sq.png', 2, 2)
        part = _traced_part('sq.png', visible=True)
        from kenforma.ui.gl.camera import OrbitCamera
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        from kenforma.ui.gl.viewport import KenformaGLViewport

        released = []

        class _Drawer:
            def release(self, gl):
                released.append(gl)

        class _Host:
            _show_undrawn_notice = KenformaGLViewport._show_undrawn_notice

            def __init__(self, drawer=None):
                self._camera = OrbitCamera()
                self._compiler = GlslSdfCompiler()
                self._overlay = None
                self._imported_gl = object()
                if drawer is not None:
                    self._sketch_picture_drawer = drawer

            def _rebuild_shader(self):
                return None

            def update(self):
                return None

        host = _Host(_Drawer())
        assert not hasattr(host, '_release_sketch_pictures')
        assert KenformaGLViewport.load_part(host, part) is True
        assert released, 'load_part must release the previous picture drawer'
        assert host._sketch_picture_drawer is None

        released.clear()
        assert KenformaGLViewport.load_part(host, part, keep_camera=True) is False
        assert released == []

        bare = _Host()
        assert not hasattr(bare, '_release_sketch_pictures')
        assert not hasattr(bare, '_sketch_picture_drawer')
        assert KenformaGLViewport.load_part(bare, part) is True
        assert not hasattr(bare, '_sketch_picture_drawer')

    def test_new_stub_refuses_picture_drawer(self, caplog, monkeypatch):
        """``__new__`` without QOpenGLWidget.__init__ cannot store a drawer."""
        from kenforma.ui.gl.sketch_picture import SketchPictureDrawer
        from kenforma.ui.gl.viewport import KenformaGLViewport

        reason = (
            'super-class __init__() of type KenformaGLViewport was never called'
        )

        class _NewStub:
            _sketch_picture_drawer = None
            READBACK_SCALE_FLAGS = KenformaGLViewport.READBACK_SCALE_FLAGS
            _store_sketch_picture_drawer = (
                KenformaGLViewport._store_sketch_picture_drawer
            )
            _draw_sketch_pictures = KenformaGLViewport._draw_sketch_pictures
            _id_or_debug_pass = KenformaGLViewport._id_or_debug_pass
            _edited_sketch_feature = KenformaGLViewport._edited_sketch_feature

            def __setattr__(self, name, value):
                if name == '_sketch_picture_drawer':
                    raise RuntimeError(reason)
                object.__setattr__(self, name, value)

        view = _NewStub.__new__(_NewStub)
        drawn = []

        def record_draw(*_args, **_kwargs):
            drawn.append(1)
            return 0

        monkeypatch.setattr(SketchPictureDrawer, 'draw', record_draw)
        with caplog.at_level(logging.WARNING, logger='kenforma.viewport'):
            assert view._store_sketch_picture_drawer(object()) is False
            view._draw_sketch_pictures()
        assert view._sketch_picture_drawer is None
        assert drawn == []
        messages = [record.getMessage() for record in caplog.records]
        assert any(
            'not stored' in text and 'never called' in text
            for text in messages
        )
        assert any('draw skipped' in text and 'no drawer' in text
                   for text in messages)

    def test_mismatched_file_is_not_drawn(self, pic_root):
        image = _write_png(pic_root / 'sq.png', 2, 2, rgb=(10, 20, 30))
        sk = _sketch()
        entity = sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0)
        payload = entity.to_dict()
        _write_png(image, 2, 2, rgb=(0, 255, 0))
        clone = SketchPicture.from_dict(
            payload, ColorRegistry(), sk._units,
        )
        from kenforma.ui.gl.sketch_picture import SketchPictureDrawer, picture_rgba
        rgba = picture_rgba(clone)
        assert rgba is not None
        assert not np.array_equal(rgba[0, 0, :3], np.array([0, 255, 0]))
        gl = _RecordingGL()
        drawer = SketchPictureDrawer()
        painted = drawer.draw(
            gl, [(clone, None, clone.corners_world('XY'), True)], _Cam(), 64, 64,
        )
        assert painted == 1
        uploaded = gl.last_pixels
        assert uploaded is not None
        flat = np.frombuffer(uploaded.tobytes(), dtype=np.uint8)
        # Placeholder ink is yellow-ish, not the green file bytes.
        assert not np.any(flat[1::4] == 255) or np.any(flat[0::4] > 200)


class _Cam:
    def position(self):
        return (1.0, 1.0, 1.0)
    target = (0.0, 0.0, 0.0)
    fov = 45.0
    distance = 2.0


class _RecordingGL:
    GL_BLEND = 0x0BE2
    GL_DEPTH_TEST = 0x0B71
    GL_POLYGON_OFFSET_FILL = 0x8037
    GL_SRC_ALPHA = 0x0302
    GL_ONE_MINUS_SRC_ALPHA = 0x0303
    GL_ONE = 1
    GL_ZERO = 0
    GL_BLEND_SRC = 0x0BE1
    GL_BLEND_DST = 0x0BE0
    GL_TEXTURE_2D = 0x0DE1
    GL_TEXTURE0 = 0x84C0
    GL_RGBA = 0x1908
    GL_UNSIGNED_BYTE = 0x1401
    GL_LINEAR = 0x2601
    GL_LINEAR_MIPMAP_LINEAR = 0x2703
    GL_CLAMP_TO_EDGE = 0x812F
    GL_TEXTURE_MIN_FILTER = 0x2801
    GL_TEXTURE_MAG_FILTER = 0x2800
    GL_TEXTURE_WRAP_S = 0x2802
    GL_TEXTURE_WRAP_T = 0x2803
    GL_UNPACK_ALIGNMENT = 0x0CF5
    GL_MAX_TEXTURE_SIZE = 0x0D33
    GL_DEPTH_WRITEMASK = 0x0B72
    GL_ARRAY_BUFFER = 0x8892
    GL_STATIC_DRAW = 0x88E4
    GL_FLOAT = 0x1406
    GL_FALSE = 0
    GL_TRUE = 1
    GL_TRIANGLES = 0x0004
    GL_VERTEX_SHADER = 0x8B31
    GL_FRAGMENT_SHADER = 0x8B30
    GL_COMPILE_STATUS = 0x8B81
    GL_LINK_STATUS = 0x8B82

    def __init__(self):
        self.counts = {
            'glTexImage2D': 0,
            'glDrawArrays': 0,
            'glGetAttribLocation': 0,
        }
        self.enabled = {
            self.GL_BLEND: False,
            self.GL_DEPTH_TEST: True,
            self.GL_POLYGON_OFFSET_FILL: False,
        }
        self.depth_mask = True
        self.program = 0
        self.bound_texture = 0
        self.bound_vao = 0
        self.bound_buffer = 0
        self.last_opacity = None
        self.last_pixels = None
        self.last_polygon_offset = None
        self.deleted_textures = []
        self.draw_states = []
        self.buffer_payloads = []
        self._tex = 0
        self._buf = 0
        self._vao = 0
        self._shader = 0
        self.unpack = 4
        self.blend_src = self.GL_ONE
        self.blend_dst = self.GL_ZERO
        self._vao_before_attrib = False

    def glIsEnabled(self, cap):
        return self.enabled.get(cap, False)

    def glEnable(self, cap):
        self.enabled[cap] = True

    def glDisable(self, cap):
        self.enabled[cap] = False

    def glDepthMask(self, flag):
        self.depth_mask = bool(flag)

    def glBlendFunc(self, src, dst):
        self.blend_src = src
        self.blend_dst = dst

    def glPolygonOffset(self, factor, units):
        self.last_polygon_offset = (float(factor), float(units))

    def glGetBooleanv(self, pname):
        if pname == self.GL_DEPTH_WRITEMASK:
            return self.depth_mask
        return False

    def glGetIntegerv(self, pname, data=None):
        if pname == self.GL_MAX_TEXTURE_SIZE:
            return 2048
        if pname == self.GL_UNPACK_ALIGNMENT:
            return self.unpack
        if pname == self.GL_BLEND_SRC:
            return self.blend_src
        if pname == self.GL_BLEND_DST:
            return self.blend_dst
        return 0

    def glPixelStorei(self, pname, value):
        if pname == self.GL_UNPACK_ALIGNMENT:
            self.unpack = int(value)

    def glUseProgram(self, prog):
        self.program = int(prog)

    def glGetUniformLocation(self, prog, name):
        return {'uMVP': 1, 'uTex': 2, 'uOpacity': 3}.get(name, -1)

    def glUniformMatrix4fv(self, *args):
        return None

    def glUniform1i(self, *args):
        return None

    def glUniform1f(self, loc, value):
        self.last_opacity = float(value)

    def glGetAttribLocation(self, prog, name):
        self.counts['glGetAttribLocation'] += 1
        return {'aPos': 0, 'aUV': 1}.get(name, -1)

    def glBindAttribLocation(self, *args):
        return None

    def glGenTextures(self, n):
        self._tex += 1
        return self._tex

    def glBindTexture(self, target, tex):
        self.bound_texture = int(tex)

    def glTexParameteri(self, *args):
        return None

    def glTexImage2D(self, *args):
        self.counts['glTexImage2D'] += 1
        self.last_pixels = args[-1]

    def glGenerateMipmap(self, *args):
        return None

    def glDeleteTextures(self, n, names):
        self.deleted_textures.extend(int(x) for x in names)

    def glGenVertexArrays(self, n):
        self._vao += 1
        return self._vao

    def glGenBuffers(self, n):
        self._buf += 1
        return self._buf

    def glBindVertexArray(self, vao):
        self.bound_vao = int(vao)
        if int(vao):
            self._vao_before_attrib = True

    def glBindBuffer(self, kind, buf):
        self.bound_buffer = int(buf)

    def glBufferData(self, target, nbytes, data, usage):
        if data is None:
            self.buffer_payloads.append(b'')
            return
        raw = getattr(data, 'tobytes', lambda: bytes(data))()
        self.buffer_payloads.append(raw)

    def glEnableVertexAttribArray(self, *args):
        return None

    def glVertexAttribPointer(self, *args):
        if not self.bound_vao:
            self._vao_before_attrib = False

    def glActiveTexture(self, *args):
        return None

    def glDrawArrays(self, *args):
        self.counts['glDrawArrays'] += 1
        self.draw_states.append({
            'depth': bool(self.enabled.get(self.GL_DEPTH_TEST)),
            'offset': bool(self.enabled.get(self.GL_POLYGON_OFFSET_FILL)),
            'polygon_offset': self.last_polygon_offset,
            'vao': self.bound_vao,
            'vao_before_attrib': bool(self._vao_before_attrib and self.bound_vao),
            'depth_mask': self.depth_mask,
        })

    def glCreateShader(self, kind):
        self._shader += 1
        return self._shader

    def glShaderSource(self, *args):
        return None

    def glCompileShader(self, *args):
        return None

    def glGetShaderiv(self, shader, pname):
        return 1

    def glCreateProgram(self):
        return 7

    def glAttachShader(self, *args):
        return None

    def glLinkProgram(self, *args):
        return None

    def glGetProgramiv(self, prog, pname):
        return 1

    def glDeleteProgram(self, *args):
        return None

    def glDeleteShader(self, *args):
        return None

    def glDeleteBuffers(self, n, names):
        return None

    def glDeleteVertexArrays(self, n, names):
        return None
