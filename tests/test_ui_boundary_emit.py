"""
tests/test_ui_boundary_emit.py
==============================
Writing ``part.boundary`` from Features ▸ Boundary Boss….

Pure Python for the source edit, one undo, kernel refusals, and
the menu / palette rows. Offscreen Qt for the two ordered lists.
Geometry under ``-m occ``.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from kenforma.geometry.boundary import DIR2_NOT_TOUCHING
from kenforma.ui.boundary_emit import (
    ASSEMBLY_REFUSAL,
    NEED_TWO_DIR1,
    NO_PART,
    BoundaryPlacement,
    apply_placement,
    format_boundary_call,
    replacement_span,
    validate_boundary_source,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


REPO = Path(__file__).resolve().parents[1]

TWO_SQUARES = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(name='prism',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum())

@part.sketch(part.XY_plane, name='A')
def A(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
    return sk

top = part.offset_plane(part.XY_plane, offset=10 * mm)

@part.sketch(top, name='B')
def B(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
    return sk
'''

FRUSTUM = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(name='prism',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum())

@part.sketch(part.XY_plane, name='A')
def A(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
    return sk

top = part.offset_plane(part.XY_plane, offset=10 * mm)

@part.sketch(top, name='B')
def B(sk):
    sk.polyline([(5 * mm, 5 * mm), (15 * mm, 5 * mm),
                 (15 * mm, 15 * mm), (5 * mm, 15 * mm)])
    return sk
'''

GUIDED = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(name='prism',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum())

@part.sketch(part.XY_plane, name='A')
def A(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
    return sk

top = part.offset_plane(part.XY_plane, offset=10 * mm)

@part.sketch(top, name='B')
def B(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
    return sk

@part.sketch(part.XZ_plane, name='G1')
def G1(sk):
    a = sk.point(0 * mm, 0 * mm, name='g1_a')
    b = sk.point(0 * mm, 10 * mm, name='g1_b')
    sk.line(a, b, name='g1_g')
    return sk

@part.sketch(part.XZ_plane, name='G2')
def G2(sk):
    a = sk.point(20 * mm, 0 * mm, name='g2_a')
    b = sk.point(20 * mm, 10 * mm, name='g2_b')
    sk.line(a, b, name='g2_g')
    return sk
'''

MISS = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(name='prism',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum())

@part.sketch(part.XY_plane, name='A')
def A(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
    return sk

top = part.offset_plane(part.XY_plane, offset=10 * mm)

@part.sketch(top, name='B')
def B(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
    return sk

@part.sketch(part.XZ_plane, name='away')
def away(sk):
    a = sk.point(50 * mm, 0 * mm, name='away_a')
    b = sk.point(50 * mm, 10 * mm, name='away_b')
    sk.line(a, b, name='away_g')
    return sk
'''


def _place(source, **kwargs):
    defaults = dict(dir1=('A', 'B'))
    defaults.update(kwargs)
    got = apply_placement(source, BoundaryPlacement(**defaults))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


def test_two_offset_squares_write_part_boundary_and_rebuild():
    got = _place(TWO_SQUARES)
    assert 'part.boundary(A, B)' in got.text
    assert got.text.index('def B(') < got.text.index('part.boundary(A, B)')
    from kenforma.units import execute_kenforma_source
    namespace = execute_kenforma_source(got.text)
    part = namespace['part']
    node = part.get_feature('Boundary1')
    assert node.kind == 'boundary'
    assert node.params['dir1'] == ['A', 'B']
    assert 'dir2' not in node.params


def test_adding_two_guides_writes_dir2():
    got = _place(GUIDED, dir2=('G1', 'G2'))
    assert 'part.boundary(A, B, dir2=[G1, G2])' in got.text
    from kenforma.units import execute_kenforma_source
    namespace = execute_kenforma_source(got.text)
    node = namespace['part'].get_feature('Boundary1')
    assert node.params['dir2'] == ['G1', 'G2']


def test_reordering_direction_1_reorders_the_arguments():
    got = _place(TWO_SQUARES, dir1=('B', 'A'))
    assert 'part.boundary(B, A)' in got.text
    assert 'part.boundary(A, B)' not in got.text


def test_one_profile_is_refused_with_the_pinned_string():
    got = apply_placement(TWO_SQUARES, BoundaryPlacement(dir1=('A',)))
    assert isinstance(got, Refusal)
    assert str(got) == NEED_TWO_DIR1
    assert NEED_TWO_DIR1 == 'Pick at least two Direction 1 profiles'


def test_a_guide_that_does_not_touch_shows_the_kernel_refusal():
    proposed = _place(MISS, dir2=('away',), name='Nope')
    assert "part.boundary(A, B, dir2=[away], name='Nope')" in proposed.text
    got = validate_boundary_source(proposed.text)
    assert isinstance(got, Refusal)
    assert str(got) == DIR2_NOT_TOUCHING.format(name='Nope', guide='away')


def test_one_undo_restores_the_source_byte_identical():
    before = TWO_SQUARES
    got = _place(before)
    span = replacement_span(before, got.text)
    assert span is not None
    start, end, old, new = span
    assert before[:start] + new + before[end:] == got.text
    undone = got.text[:start] + old + got.text[start + len(new):]
    assert undone == before


def test_named_call_and_format():
    assert format_boundary_call('part', ('A', 'B')) == 'part.boundary(A, B)'
    assert format_boundary_call(
        'part', ('A', 'B'), dir2=('G1', 'G2'), name='Boss',
    ) == "part.boundary(A, B, dir2=[G1, G2], name='Boss')"
    got = _place(TWO_SQUARES, name='Boss')
    assert "part.boundary(A, B, name='Boss')" in got.text


def test_menu_and_palette_rows_exist():
    window_src = (REPO / 'kenforma' / 'ui' / 'mainwindow.py').read_text(
        encoding='utf-8')
    start = window_src.index("feat = add_owned_menu(mb, 'Fea&tures', self)")
    block = window_src[start:start + 900]
    assert 'feat.addAction(self._sweep_action)' in block
    assert 'feat.addAction(self._boundary_action)' in block
    assert block.index('self._sweep_action') < block.index(
        'self._boundary_action')
    assert 'self._place_boundary_from_menu' in window_src
    assert "QAction(BOUNDARY_TITLE" in window_src
    palette = (REPO / 'kenforma' / 'ui' / 'command_palette.py').read_text(
        encoding='utf-8')
    assert 'BOUNDARY_KEYWORDS' in palette
    assert 'boundary boss…' in palette
    from kenforma.ui.boundary_dialog import (
        PALETTE_DESCRIPTION, PALETTE_KEYWORDS, PALETTE_STEM, PALETTE_TITLE,
    )
    from kenforma.ui.command_palette import BOUNDARY_KEYWORDS
    assert PALETTE_TITLE == 'Boundary Boss…'
    assert PALETTE_STEM == 'Boundary'
    assert PALETTE_DESCRIPTION == (
        'Boundary Boss — a solid through two or more Direction 1 '
        'profiles, optionally guided by Direction 2 curves.'
    )
    assert PALETTE_KEYWORDS == (
        'boundary', 'boss', 'loft', 'dir1', 'dir2', 'guide', 'profiles',
        'thru sections',
    )
    assert 'boundary' in BOUNDARY_KEYWORDS
    assert 'boss' in BOUNDARY_KEYWORDS


def test_assembly_refusal():
    assert ASSEMBLY_REFUSAL == (
        'Boundary bosses belong on a part. Open the part, then place one.'
    )


def test_no_part():
    assert NO_PART == (
        'This file has no Part to add a boundary to.',
        'Boundary bosses belong in the part file — the one with '
        'part = Part(...) — not in an assembly.',
    )


def _qapp():
    from ._qt import require_qt

    require_qt(allow_module_level=False)
    from PyQt6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_dialog_fills_from_selected_sketches_and_reorders():
    from PyQt6.QtWidgets import QDialog

    from kenforma.ui.boundary_dialog import BoundaryDialog

    app = _qapp()
    assert app is not None
    dialog = BoundaryDialog(None, dir1=('A', 'B', 'G1', 'G2'))
    assert dialog.dir1_names() == ('A', 'B', 'G1', 'G2')
    assert dialog.dir2_names() == ()
    dialog._dir1.setCurrentRow(2)
    dialog._move_between(dialog._dir1, dialog._dir2)
    dialog._dir1.setCurrentRow(2)
    dialog._move_between(dialog._dir1, dialog._dir2)
    assert dialog.dir1_names() == ('A', 'B')
    assert dialog.dir2_names() == ('G1', 'G2')
    dialog._dir1.setCurrentRow(1)
    dialog._move_current(dialog._dir1, -1)
    assert dialog.dir1_names() == ('B', 'A')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    placed = dialog.placement()
    assert placed.dir1 == ('B', 'A')
    assert placed.dir2 == ('G1', 'G2')


def test_dialog_refuses_one_profile_with_the_pinned_string():
    from PyQt6.QtWidgets import QDialog

    from kenforma.ui.boundary_dialog import BoundaryDialog

    app = _qapp()
    assert app is not None
    dialog = BoundaryDialog(None, dir1=('A',))
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._error.text() == NEED_TWO_DIR1
    assert not dialog._error.isHidden()


@pytest.mark.display
def test_assembly_refusal_is_shown(monkeypatch):
    from types import SimpleNamespace

    from ._qt import require_editor_qt

    require_editor_qt(allow_module_level=False)
    from kenforma.ui import boundary_dialog
    from kenforma.ui.mainwindow import KenformaMainWindow
    from PyQt6.QtWidgets import QApplication

    def fail_if_dialog(*_args, **_kwargs):
        raise AssertionError(
            'ask_boundary_place must not open when an assembly is active')

    qapp = QApplication.instance() or QApplication([])
    window = KenformaMainWindow()
    qapp.processEvents()
    window._mate_result = SimpleNamespace(assembly=SimpleNamespace())
    monkeypatch.setattr(boundary_dialog, 'ask_boundary_place', fail_if_dialog)
    window._place_boundary_from_menu()
    assert window._statusbar._msg_label.text() == f'✗ {ASSEMBLY_REFUSAL}'
    window.close()


@pytest.mark.occ
def test_solid_volume_is_between_the_two_profile_prisms():
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from kenforma.export.step import FeatureEvaluator
    from kenforma.units import execute_kenforma_source

    got = _place(FRUSTUM, name='Boss')
    namespace = execute_kenforma_source(got.text)
    part = namespace['part']
    evaluator = FeatureEvaluator(part)
    solids = evaluator.evaluate()[1]
    assert solids
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(solids[0], props)
    volume = props.Mass()
    lo, hi = sorted((20.0 * 20.0 * 10.0, 10.0 * 10.0 * 10.0))
    if volume < 1.0:
        lo *= 1e-9
        hi *= 1e-9
    assert lo < volume < hi
