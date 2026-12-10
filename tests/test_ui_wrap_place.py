"""
tests/test_ui_wrap_place.py
==========================
The Place-wrap payload, the cylindrical-face gate, and the
Insert / palette / right-click entries.

Pure Python unless a test asks for Qt. Geometry volume is
``tests/test_ui_wrap_emit.py`` under ``-m occ``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.part.wrap import UNKNOWN_MODE
from kenforma.ui.command_palette import WRAP_KEYWORDS
from kenforma.ui.context_menu import (
    FACE_IN_PART, KEY_WRAP, MenuState, Target, entries_for,
)
from kenforma.ui.wrap_emit import ASSEMBLY_REFUSAL, NEED_SKETCH_AND_FACE
from kenforma.ui.wrap_place import (
    NOT_CYLINDRICAL_FACE, WrapPlacement, face_is_cylindrical,
)
from kenforma.units import execute_kenforma_source


REPO = Path(__file__).resolve().parents[1]

BOSS = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='pipe',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='blank')
def blank(sk):
    sk.circle(sk.point(0 * mm, 0 * mm), 20 * mm)
    return sk

part.extrude(blank, depth=40 * mm, name='Boss')

@part.sketch(part.XY_plane, name='stamp')
def stamp(sk):
    sk.polyline([
        (2 * mm, 5 * mm), (12 * mm, 5 * mm),
        (12 * mm, 15 * mm), (2 * mm, 15 * mm),
    ])
    return sk
'''


def _keys(entries):
    found = []
    for item in entries:
        nested = getattr(item, 'entries', None)
        if getattr(item, 'title', None) is not None and nested is not None:
            found.extend(_keys(nested))
        elif getattr(item, 'key', None):
            found.append(item.key)
    return found


def _entry(entries, key):
    for item in entries:
        nested = getattr(item, 'entries', None)
        if getattr(item, 'title', None) is not None and nested is not None:
            got = _entry(nested, key)
            if got is not None:
                return got
        elif getattr(item, 'key', None) == key:
            return item
    return None


class TestTheRecord:

    def test_it_keeps_the_sketch_face_and_depth(self):
        got = WrapPlacement(
            sketch_lineno=10, sketch_name='stamp',
            face='Boss.lateral', depth=1.0)
        assert got.face == 'Boss.lateral'
        assert got.mode == 'emboss'
        assert got.depth == pytest.approx(1.0)
        assert got.name == ''

    def test_deboss_is_stored(self):
        got = WrapPlacement(
            sketch_lineno=10, sketch_name='stamp',
            face='Boss.lateral', depth=0.5, mode='deboss',
            name='Stamp')
        assert got.mode == 'deboss'
        assert got.name == 'Stamp'

    def test_depth_zero_is_left_for_the_kernel(self):
        got = WrapPlacement(
            sketch_lineno=10, sketch_name='stamp',
            face='Boss.lateral', depth=0.0)
        assert got.depth == pytest.approx(0.0)

    def test_a_bad_mode_is_the_kernel_refusal(self):
        with pytest.raises(ValueError) as exc:
            WrapPlacement(
                sketch_lineno=10, sketch_name='stamp',
                face='Boss.lateral', depth=1.0, mode='inflate')
        assert str(exc.value) == UNKNOWN_MODE.format(value='inflate')


class TestTheCylindricalGate:

    def test_the_pinned_string_is_exact(self):
        assert NOT_CYLINDRICAL_FACE == 'Wrap needs a cylindrical face'
        assert ASSEMBLY_REFUSAL == (
            'Wraps belong on a part. Open the part, then place one.')
        assert NEED_SKETCH_AND_FACE == (
            'Select a closed sketch and a named cylindrical face, then Wrap.')

    def test_a_boss_lateral_is_cylindrical(self):
        part = execute_kenforma_source(BOSS)['part']
        assert face_is_cylindrical(part, 'Boss.lateral') is True
        assert face_is_cylindrical(part, 'Boss.top') is False


class TestTheMenuEntries:

    def test_a_cylindrical_face_offers_wrap(self):
        entries = entries_for(
            Target(FACE_IN_PART, None, 'Boss.lateral'),
            MenuState(has_part=True, face_is_cylindrical=True))
        assert KEY_WRAP in _keys(entries)
        row = _entry(entries, KEY_WRAP)
        assert row.label == 'Wrap this face…'
        assert 'Boss.lateral' in row.tooltip

    def test_a_planar_face_does_not_offer_wrap(self):
        entries = entries_for(
            Target(FACE_IN_PART, None, 'Plate.top'),
            MenuState(has_part=True))
        assert KEY_WRAP not in _keys(entries)

    def test_the_palette_and_menu_entries_exist(self):
        main = (REPO / 'kenforma' / 'ui' / 'mainwindow.py').read_text(
            encoding='utf-8')
        assert "QAction('&Wrap…'" in main
        assert 'feat.addAction(self._wrap_action)' in main
        assert 'def _place_wrap_from_menu' in main
        palette = (REPO / 'kenforma' / 'ui' / 'command_palette.py').read_text(
            encoding='utf-8')
        assert 'WRAP_KEYWORDS' in palette
        assert WRAP_KEYWORDS == (
            'wrap', 'emboss', 'deboss', 'stamp',
        )
        from kenforma.ui.context_menu import KEY_WRAP as wrap_key
        assert wrap_key == 'wrap_face'


class TestTheDialog:

    def test_emboss_is_the_default(self):
        from ._qt import require_qt

        require_qt(allow_module_level=False)
        from PyQt6.QtWidgets import QApplication

        from kenforma.ui.wrap_dialog import WrapDialog, default_wrap_depth

        app = QApplication.instance() or QApplication([])
        dialog = WrapDialog(
            None, unit='mm', depth=default_wrap_depth('mm'),
            sketch_name='stamp', face='Boss.lateral')
        assert app is not None
        assert dialog.mode() == 'emboss'
        assert dialog.depth_magnitude() == pytest.approx(1.0)
        assert dialog.feature_name() == ''
        assert dialog._sketch.text() == 'stamp'
        assert dialog._face.text() == 'Boss.lateral'

    def test_deboss_is_offered(self):
        from ._qt import require_qt

        require_qt(allow_module_level=False)
        from PyQt6.QtWidgets import QApplication

        from kenforma.ui.wrap_dialog import WrapDialog

        app = QApplication.instance() or QApplication([])
        dialog = WrapDialog(
            None, unit='mm', depth=1.0, mode='deboss',
            sketch_name='stamp', face='Boss.lateral')
        assert app is not None
        assert dialog.mode() == 'deboss'
        assert dialog._mode.currentText() == 'Deboss'
