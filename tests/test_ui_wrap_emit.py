"""
tests/test_ui_wrap_emit.py
=========================
Writing ``part.wrap`` into the .kenforma source.

The viewport is an editor for the file, so the test of Place
wrap is what the file says afterwards. Pure Python — no Qt.
Volume under ``-m occ``.
"""

from __future__ import annotations

import ast

import pytest

from kenforma.part.wrap import NONPOSITIVE_DEPTH, OPEN_SKETCH
from kenforma.ui.hole_emit import replacement_span
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.wrap_emit import apply_placement, format_wrap_call
from kenforma.ui.wrap_place import NOT_CYLINDRICAL_FACE, WrapPlacement
from kenforma.units import execute_kenforma_source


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

OPEN = '''\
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

@part.sketch(part.XY_plane, name='path')
def path(sk):
    sk.polyline([
        (2 * mm, 5 * mm), (12 * mm, 5 * mm), (12 * mm, 15 * mm),
    ], closed=False)
    return sk
'''


def _lineno(source: str, name: str) -> int:
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return int(node.lineno)
    raise AssertionError(f'no sketch {name!r}')


def _place(source=BOSS, sketch='stamp', **kwargs):
    defaults = dict(
        sketch_lineno=_lineno(source, sketch),
        sketch_name=sketch,
        face='Boss.lateral',
        depth=1.0,
    )
    defaults.update(kwargs)
    return WrapPlacement(**defaults)


def _edit(source=BOSS, placement=None):
    placement = placement or _place(source)
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_emboss_writes_the_shipped_line(self):
        got = _edit()
        assert "part.wrap(stamp, 'Boss.lateral', depth=1.0 * mm)" in got.text
        assert 'mode=' not in got.text.split('part.wrap(')[-1]
        assert 'Wrap stamp' in got.summary

    def test_deboss_writes_the_mode(self):
        got = _edit(placement=_place(mode='deboss', depth=0.5, name='Stamp'))
        assert (
            "part.wrap(stamp, 'Boss.lateral', mode='deboss', "
            "depth=0.5 * mm, name='Stamp')"
        ) in got.text

    def test_it_sits_after_the_sketch(self):
        got = _edit()
        assert got.text.index('def stamp') < got.text.index('part.wrap(')
        assert got.text.index("name='Boss'") < got.text.index('part.wrap(')

    def test_defaults_are_omitted(self):
        text = format_wrap_call('part', 'stamp', 'Boss.lateral', depth=1.0)
        assert 'mode=' not in text
        assert 'name=' not in text
        assert text == "part.wrap(stamp, 'Boss.lateral', depth=1.0 * mm)"

    def test_the_name_defaults_to_the_kernel_auto_name(self):
        got = _edit()
        assert 'name=' not in got.text.split('part.wrap(')[-1]
        part = execute_kenforma_source(got.text)['part']
        node = part.get_feature('Wrap1')
        assert node.kind == 'wrap'
        assert node.params['mode'] == 'emboss'


class TestRefusals:

    def test_a_planar_face_is_the_pinned_string(self):
        got = apply_placement(BOSS, _place(face='Boss.top'))
        assert isinstance(got, Refusal)
        assert got.message == NOT_CYLINDRICAL_FACE
        assert str(got) == NOT_CYLINDRICAL_FACE

    def test_an_open_sketch_is_the_kernel_refusal(self):
        got = apply_placement(OPEN, _place(OPEN, sketch='path'))
        assert isinstance(got, Refusal)
        assert got.message == OPEN_SKETCH

    def test_depth_zero_is_the_kernel_refusal(self):
        got = apply_placement(BOSS, _place(depth=0.0))
        assert isinstance(got, Refusal)
        assert got.message == NONPOSITIVE_DEPTH


class TestOneUndo:

    def test_one_undo_restores_the_source_byte_identical(self):
        got = _edit()
        span = replacement_span(BOSS, got.text)
        assert span is not None
        start, end, old, new = span
        assert BOSS[:start] + new + BOSS[end:] == got.text
        restored = got.text[:start] + old + got.text[start + len(new):]
        assert restored == BOSS


class TestWrapVolumeOcc:
    pytestmark = pytest.mark.occ

    def test_emboss_increases_the_volume(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for wrap B-rep')
        from kenforma.export.step import FeatureEvaluator

        bare = execute_kenforma_source(BOSS)['part']
        written = _edit()
        wrapped = execute_kenforma_source(written.text)['part']
        before = _volume(FeatureEvaluator(bare).evaluate()[0])
        after = _volume(FeatureEvaluator(wrapped).evaluate()[0])
        assert after > before

    def test_deboss_decreases_the_volume(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for wrap B-rep')
        from kenforma.export.step import FeatureEvaluator

        bare = execute_kenforma_source(BOSS)['part']
        written = _edit(placement=_place(mode='deboss', depth=1.0))
        wrapped = execute_kenforma_source(written.text)['part']
        before = _volume(FeatureEvaluator(bare).evaluate()[0])
        after = _volume(FeatureEvaluator(wrapped).evaluate()[0])
        assert after < before


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()
