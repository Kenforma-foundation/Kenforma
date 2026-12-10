"""A1 Sketch Text — ``sk.text`` entity, refusals, profiles, hashes.

Plain tier. OCC extrude/cut lives in ``test_sketch_text_occ.py``.
"""

from __future__ import annotations

import copy
import pickle
import re

import pytest

from kenforma.export.sketch_loops import classify_sketch_profile, closed_profile_loops
from kenforma.geometry.hashing import _sketch_entities, part_geometry_hash
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.sketch import Sketch, SketchText
from kenforma.sketch._entities_text import (
    MSG_ALONG, MSG_AMBIGUOUS, MSG_CONTROL, MSG_EMPTY, MSG_FONT, MSG_HEIGHT,
)
from kenforma.sketch._font_outlines import (
    FontIdentity, load_font, resolve_font,
)
from kenforma.units import UnitSystem, degree, mm
from tests.test_geometry_hash import EXAMPLE_HASHES


def _sketch():
    return Sketch(units=UnitSystem('mm', 'degree'))


def _part(name='letter'):
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )


class TestSketchText:
    def test_returns_sketch_text(self):
        sk = _sketch()
        entity = sk.text('ABC', at=(0 * mm, 0 * mm), height=5 * mm)
        assert isinstance(entity, SketchText)
        assert entity.text == 'ABC'
        assert entity.font == 'DejaVu Sans'
        assert entity.construction is False
        assert sk.get_entity(entity.name) is entity

    def test_a_has_outer_and_hole(self):
        sk = _sketch()
        entity = sk.text('A', at=(0 * mm, 0 * mm), height=5 * mm)
        assert len(entity.profile_loops) == 2
        faces = classify_sketch_profile(sk, feature='Pad')
        assert len(faces) == 1
        assert len(faces[0].holes) == 1

    def test_o_has_a_hole(self):
        sk = _sketch()
        sk.text('O', at=(0 * mm, 0 * mm), height=8 * mm)
        faces = classify_sketch_profile(sk, feature='Pad')
        assert len(faces) == 1
        assert len(faces[0].holes) == 1

    def test_construction_emits_no_profiles(self):
        sk = _sketch()
        entity = sk.text(
            'A', at=(0 * mm, 0 * mm), height=5 * mm, construction=True,
        )
        assert entity.profile_loops == []
        with pytest.raises(Exception, match='no closed profile loop'):
            closed_profile_loops(sk, feature='Pad')

    def test_to_dict_round_trip_fields(self):
        sk = _sketch()
        entity = sk.text(
            'Hi', at=(2 * mm, 3 * mm), height=6 * mm, angle=15,
            font='DejaVu Sans', name='Title',
        )
        payload = entity.to_dict()
        assert payload['type'] == 'text'
        assert payload['name'] == 'Title'
        assert payload['text'] == 'Hi'
        assert payload['font'] == 'DejaVu Sans'
        assert payload['construction'] is False
        assert payload['along'] is None
        assert payload['loops_si']
        clone = pickle.loads(pickle.dumps(entity))
        assert clone.to_dict()['text'] == 'Hi'
        assert clone.profile_loops == entity.profile_loops
        deep = copy.deepcopy(entity)
        assert deep.to_dict()['height_si'] == entity.height_si

    def test_along_a_line_places_text(self):
        sk = _sketch()
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(30 * mm, 0 * mm, name='B')
        line = sk.line(a, b, name='Path')
        entity = sk.text(
            'A', at=(0 * mm, 0 * mm), height=5 * mm, along=line,
        )
        assert entity.along_name == 'Path'
        assert len(entity.profile_loops) == 2

    def test_along_a_point_is_refused(self):
        sk = _sketch()
        point = sk.point(0 * mm, 0 * mm, name='P')
        with pytest.raises(ValueError, match=re.escape(MSG_ALONG)):
            sk.text('A', at=(0 * mm, 0 * mm), height=5 * mm, along=point)

    def test_along_uses_at_as_path_offset(self):
        sk = _sketch()
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(50 * mm, 0 * mm, name='B')
        line = sk.line(a, b, name='Path')
        base = sk.text(
            'A', at=(0 * mm, 0 * mm), height=5 * mm, along=line, name='T0',
        )
        moved = sk.text(
            'A', at=(10 * mm, 4 * mm), height=5 * mm, along=line, name='T1',
        )
        bx = [p[0] for loop in base.profile_loops for p in loop]
        by = [p[1] for loop in base.profile_loops for p in loop]
        mx = [p[0] for loop in moved.profile_loops for p in loop]
        my = [p[1] for loop in moved.profile_loops for p in loop]
        assert sum(mx) / len(mx) - sum(bx) / len(bx) == pytest.approx(0.010, abs=1e-6)
        assert sum(my) / len(my) - sum(by) / len(by) == pytest.approx(0.004, abs=1e-6)


class TestRefusals:
    def test_empty_text(self):
        sk = _sketch()
        with pytest.raises(ValueError, match=re.escape(MSG_EMPTY)):
            sk.text('', at=(0 * mm, 0 * mm), height=5 * mm)

    def test_height_not_positive(self):
        sk = _sketch()
        with pytest.raises(ValueError, match=re.escape(MSG_HEIGHT)):
            sk.text('A', at=(0 * mm, 0 * mm), height=0 * mm)
        with pytest.raises(ValueError, match=re.escape(MSG_HEIGHT)):
            sk.text('A', at=(0 * mm, 0 * mm), height=-2 * mm)

    def test_unknown_font(self):
        sk = _sketch()
        with pytest.raises(ValueError, match=r"unknown font 'NoSuchFontXYZ'"):
            sk.text(
                'A', at=(0 * mm, 0 * mm), height=5 * mm,
                font='NoSuchFontXYZ',
            )
        assert 'NoSuchFontXYZ' in MSG_FONT.format(font='NoSuchFontXYZ')

    def test_along_non_curve(self):
        sk = _sketch()
        with pytest.raises(ValueError, match=re.escape(MSG_ALONG)):
            sk.text('A', at=(0 * mm, 0 * mm), height=5 * mm, along='not-a-curve')

    @pytest.mark.parametrize('ch', ('\n', '\t', '\x00', '\x1f', '\x7f'))
    def test_control_character_is_refused(self, ch):
        sk = _sketch()
        with pytest.raises(ValueError, match=re.escape(MSG_CONTROL)):
            sk.text(f'A{ch}B', at=(0 * mm, 0 * mm), height=5 * mm)


class TestExistingHashesUnchanged:
    @pytest.mark.parametrize('name', (
        'first_hour', 'filleted_block', 'cut_plate', 'open_box',
    ))
    def test_shipped_example_hash(self, name):
        result = KenformaRunner().run(f'examples/{name}.kenforma')
        assert result.part is not None, result.errors
        assert part_geometry_hash(result.part) == EXAMPLE_HASHES[name]


class TestSaveLoad:
    def test_source_round_trip_keeps_hash(self):
        source = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree
part = Part(name='letter', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum())
@part.sketch(part.XY_plane)
def profile(sk):
    sk.text('A', at=(0 * mm, 0 * mm), height=8 * mm)
    return sk
part.extrude(profile, depth=3 * mm, name='Pad')
"""
        first = KenformaRunner().run_source(source, file_path='letter.kenforma')
        second = KenformaRunner().run_source(source, file_path='letter.kenforma')
        assert first.part is not None and second.part is not None
        assert first.part.geometry_hash == second.part.geometry_hash
        sk = first.part.features[0].params['sketch']
        loaded = pickle.loads(pickle.dumps(sk))
        assert loaded._texts
        entity = next(iter(loaded._texts.values()))
        assert entity.text == 'A'
        assert len(entity.profile_loops) == 2


def _text_header_line(sketch):
    lines = _sketch_entities(sketch, where='sketch-text')
    return next(
        line for line in lines
        if line.startswith('text|') and '|loop|' not in line
    )


def _letter_part(font='DejaVu Sans', text='A', name='T1'):
    part = _part(name='letter')

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.text(text, at=(0 * mm, 0 * mm), height=8 * mm, font=font, name=name)
        return sk

    part.extrude(profile, depth=3 * mm, name='Pad')
    return part


class TestFontIdentity:
    def test_bundled_hash_ignores_system_catalog(self, monkeypatch):
        bundled = resolve_font('DejaVu Sans')
        assert 'kenforma/sketch/fonts' in bundled.path.replace('\\', '/')
        first = part_geometry_hash(_letter_part())
        fake = FontIdentity(
            path=bundled.path,
            family='DejaVu Sans',
            style='Book',
            file_hash='0' * 64,
        )
        monkeypatch.setattr(
            'kenforma.sketch._font_outlines.system_catalog',
            lambda: (fake,),
        )
        load_font.cache_clear()
        again = resolve_font('DejaVu Sans')
        assert again.file_hash == bundled.file_hash
        assert part_geometry_hash(_letter_part()) == first

    def test_regular_and_bold_are_distinct(self):
        regular = resolve_font('DejaVu Sans')
        bold = resolve_font('DejaVu Sans Bold')
        assert regular.file_hash != bold.file_hash
        assert regular.style != bold.style
        assert part_geometry_hash(_letter_part('DejaVu Sans')) != (
            part_geometry_hash(_letter_part('DejaVu Sans Bold'))
        )

    def test_ambiguous_font_is_refused(self, monkeypatch):
        catalog = (
            FontIdentity(
                path='a.ttf', family='Duplex', style='Regular',
                file_hash='a' * 64,
            ),
            FontIdentity(
                path='b.ttf', family='Duplex', style='Regular',
                file_hash='b' * 64,
            ),
        )
        monkeypatch.setattr(
            'kenforma.sketch._font_outlines.bundled_catalog',
            lambda: catalog,
        )
        monkeypatch.setattr(
            'kenforma.sketch._font_outlines.system_catalog',
            lambda: (),
        )
        load_font.cache_clear()
        sk = _sketch()
        with pytest.raises(
            ValueError, match=re.escape(MSG_AMBIGUOUS.format(font='Duplex')),
        ):
            sk.text(
                'A', at=(0 * mm, 0 * mm), height=5 * mm, font='Duplex',
            )


class TestHashNits:
    def test_hash_escapes_pipe_in_text(self):
        sk = _sketch()
        sk.text('A|B', at=(0 * mm, 0 * mm), height=5 * mm, name='T1')
        header = _text_header_line(sk)
        assert 'str:A\\|B|' in header
        left = part_geometry_hash(_letter_part(text='x|str:y', name='T1'))
        right = part_geometry_hash(_letter_part(text='y', name='T1|str:x'))
        assert left != right
        assert 'file:sha256:' in header
        ident = resolve_font('DejaVu Sans')
        assert f'family:{ident.family}' in header
        assert f'style:{ident.style}' in header
        assert f'file:sha256:{ident.file_hash}' in header
