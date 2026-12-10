"""
tests/test_ui_extrude_emit.py
=============================
Extruded Boss/Base source write. No Qt.

Pairs a live sketch FeatureNode with its ``@part.sketch`` by identity
and lineno (#3235), then writes ``part.extrude(<token>, depth=...)``.
"""

from __future__ import annotations

import pytest

from kenforma.ui.extrude_emit import (
    AMBIGUOUS_LINE,
    CANNOT_BIND,
    ExtrudePlacement,
    NO_SKETCH_DEF,
    OPEN_PROFILE,
    OPEN_PROFILE_FIX,
    apply_placement,
    bind_sketch,
    bind_unique_sketch_def,
    format_extrude_call,
    refuse_open_profile,
    sketch_has_closed_profile,
)
from kenforma.ui.extrude_place import (
    AMBIGUOUS,
    AMBIGUOUS_SITTING,
    ASSEMBLY_REFUSAL,
    NO_SKETCH,
    NOT_A_SKETCH,
    is_user_sketch,
    resolve_extrude_sketch,
    sketch_nodes_for_ids,
    sketches_on_placed_plane,
    user_sketches,
)
from kenforma.ui.hole_emit import replacement_span as hole_span
from kenforma.ui.picking import Refusal
from kenforma.units import execute_kenforma_source

PAD = '''\
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

part = Part(name='pad', units=UnitSystem('mm', 'degree'))
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='pad_outline',
    )
    return sk

pad_profile()
'''

COLLIDING = '''\
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

part = Part(name='pad', units=UnitSystem('mm', 'degree'))
side = 20.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='outline')
def first_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='one',
    )
    return sk

@part.sketch(part.XY_plane, name='other')
def outline(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='two',
    )
    return sk

first_profile()
outline()
'''

SWAPPED = '''\
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

part = Part(name='pad', units=UnitSystem('mm', 'degree'))
side = 20.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='First')
def first_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='one',
    )
    return sk

@part.sketch(part.XY_plane, name='Second')
def second_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='two',
    )
    return sk

second_profile()
first_profile()
'''


def _part(source: str):
    ns = execute_kenforma_source(source)
    return ns['part']


def test_format_call_is_the_shipped_shape():
    assert format_extrude_call('part', 'pad_profile', 10.0) == (
        'part.extrude(pad_profile, depth=10.0 * mm)'
    )


def test_apply_placement_writes_the_call():
    part = _part(PAD)
    sketch = next(f for f in part.features if f.kind == 'sketch')
    binding = bind_sketch(PAD, sketch, part.features)
    assert not isinstance(binding, Refusal)
    assert binding.token == 'pad_profile'
    written = apply_placement(PAD, ExtrudePlacement(
        sketch_lineno=binding.lineno,
        sketch_name=sketch.name,
        depth=10.0,
    ))
    assert not isinstance(written, Refusal)
    assert 'part.extrude(pad_profile, depth=10.0 * mm)' in written.text
    assert written.summary == 'Extruded pad_profile'
    assert written.text.index('pad_profile()') < written.text.index(
        'part.extrude(pad_profile')


def test_one_undo_is_one_replace_spans():
    part = _part(PAD)
    sketch = next(f for f in part.features if f.kind == 'sketch')
    binding = bind_sketch(PAD, sketch, part.features)
    written = apply_placement(PAD, ExtrudePlacement(
        sketch_lineno=binding.lineno,
        sketch_name=sketch.name,
        depth=10.0,
    ))
    span = hole_span(PAD, written.text)
    assert span is not None
    start, end, _old, new = span
    assert PAD[:start] + new + PAD[end:] == written.text


def test_bind_uses_identity_not_the_feature_name():
    """Feature name 'outline' is first_profile. Function 'outline' is other."""
    part = _part(COLLIDING)
    sketches = [f for f in part.features if f.kind == 'sketch']
    named = {f.name: f for f in sketches}
    assert set(named) == {'outline', 'other'}
    first = named['outline']
    second = named['other']
    assert first is not second
    bound_first = bind_sketch(COLLIDING, first, part.features)
    bound_second = bind_sketch(COLLIDING, second, part.features)
    assert bound_first.token == 'first_profile'
    assert bound_second.token == 'outline'
    written = apply_placement(COLLIDING, ExtrudePlacement(
        sketch_lineno=bound_first.lineno,
        sketch_name=first.name,
        depth=8.0,
    ))
    assert 'part.extrude(first_profile, depth=8.0 * mm)' in written.text
    assert written.text.count('part.extrude(') == 1


def test_apply_finds_the_function_by_lineno():
    part = _part(COLLIDING)
    second = next(f for f in part.features if f.name == 'other')
    binding = bind_sketch(COLLIDING, second, part.features)
    written = apply_placement(COLLIDING, ExtrudePlacement(
        sketch_lineno=binding.lineno,
        sketch_name='shown-only',
        depth=5.0,
    ))
    assert 'part.extrude(outline, depth=5.0 * mm)' in written.text
    assert written.summary == 'Extruded shown-only'


def test_unique_unused_def_binds_without_a_feature_node():
    unused = PAD.replace('pad_profile()\n', '')
    binding = bind_unique_sketch_def(unused)
    assert not isinstance(binding, Refusal)
    assert binding.token == 'pad_profile'
    two = bind_unique_sketch_def(COLLIDING)
    assert isinstance(two, Refusal)


def test_missing_lineno_refuses():
    refused = apply_placement(PAD, ExtrudePlacement(
        sketch_lineno=0, sketch_name='pad_profile', depth=10.0))
    assert isinstance(refused, Refusal)


def test_bad_depth_refuses():
    part = _part(PAD)
    sketch = next(f for f in part.features if f.kind == 'sketch')
    binding = bind_sketch(PAD, sketch, part.features)
    refused = apply_placement(PAD, ExtrudePlacement(
        sketch_lineno=binding.lineno, sketch_name=sketch.name, depth=0.0))
    assert isinstance(refused, Refusal)


def test_resolve_refuses_empty_and_ambiguous():
    assert isinstance(resolve_extrude_sketch(), Refusal)
    assert resolve_extrude_sketch().message == NO_SKETCH
    a = type('S', (), {'kind': 'sketch', 'method': 'sketch', 'name': 'A'})()
    b = type('S', (), {'kind': 'sketch', 'method': 'sketch', 'name': 'B'})()
    assert resolve_extrude_sketch(viewport_nodes=(a, b)).message == AMBIGUOUS
    assert resolve_extrude_sketch(sitting_ambiguous=True).message == (
        AMBIGUOUS_SITTING)
    extrude = type('E', (), {'kind': 'extrude', 'method': 'extrude',
                             'name': 'Boss1'})()
    assert NOT_A_SKETCH.format(name='Boss1') in str(
        resolve_extrude_sketch(tree_node=extrude))
    assert is_user_sketch(a)
    assert not is_user_sketch(extrude)
    assert ASSEMBLY_REFUSAL.startswith('Extrudes belong')


def test_sitting_wins_over_a_different_tree_row():
    sitting = type('S', (), {'kind': 'sketch', 'method': 'sketch',
                             'name': 'A'})()
    other = type('S', (), {'kind': 'sketch', 'method': 'sketch',
                           'name': 'B'})()
    assert resolve_extrude_sketch(
        sitting=sitting, tree_node=other) is sitting


def test_name_collision_on_viewport_highlight_refuses():
    a = type('S', (), {'kind': 'sketch', 'method': 'sketch', 'name': 'dup'})()
    b = type('S', (), {'kind': 'sketch', 'method': 'sketch', 'name': 'dup'})()
    part = type('P', (), {'features': (a, b)})()
    resolved = sketch_nodes_for_ids(part, ('dup',))
    assert isinstance(resolved, Refusal)
    assert resolved.message == AMBIGUOUS
    one = type('P', (), {'features': (a,)})()
    assert sketch_nodes_for_ids(one, ('dup',)) == (a,)
    assert sketch_nodes_for_ids(one, (a,)) == (a,)
    assert user_sketches(one) == (a,)
    internal = type('S', (), {
        'kind': 'sketch', 'method': 'internal', 'name': 'hole'})()
    assert user_sketches(type('P', (), {'features': (internal, a)})()) == (a,)


def test_two_xy_sketches_are_both_on_the_placed_plane():
    """Sketch on Plane last-on-plane is not unique; Extrude must refuse."""
    from kenforma.ui.sketch_on_plane import place_on_standard

    part = _part(SWAPPED)
    placed = place_on_standard('xy')
    on_plane = sketches_on_placed_plane(part, placed)
    assert len(on_plane) == 2
    assert resolve_extrude_sketch(sitting_ambiguous=True).message == (
        AMBIGUOUS_SITTING)


def test_bind_swapped_calls_uses_function_identity():
    """Call order is not source order. Second is still second_profile."""
    part = _part(SWAPPED)
    sketches = [f for f in part.features if f.kind == 'sketch']
    assert [f.name for f in sketches] == ['Second', 'First']
    second = next(f for f in sketches if f.name == 'Second')
    first = next(f for f in sketches if f.name == 'First')
    assert second.params['function'] == 'second_profile'
    assert first.params['function'] == 'first_profile'
    bound = bind_sketch(SWAPPED, second, part.features)
    assert not isinstance(bound, Refusal)
    assert bound.token == 'second_profile'
    written = apply_placement(SWAPPED, ExtrudePlacement(
        sketch_lineno=bound.lineno,
        sketch_name=second.name,
        depth=6.0,
    ))
    calls = [
        line.strip() for line in written.text.splitlines()
        if line.strip().startswith('part.extrude(')
    ]
    assert calls == ['part.extrude(second_profile, depth=6.0 * mm)']


def test_bind_refuses_when_function_identity_is_missing():
    bare = type('S', (), {
        'kind': 'sketch', 'method': 'sketch', 'name': 'pad_profile',
        'params': {},
    })()
    refused = bind_sketch(PAD, bare)
    assert isinstance(refused, Refusal)
    assert str(refused) == f'{NO_SKETCH_DEF} {CANNOT_BIND}'


TWO_PARTS = '''\
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

a = Part(name='a', units=UnitSystem('mm', 'degree'))
b = Part(name='b', units=UnitSystem('mm', 'degree'))
side = 20.0 * mm
zero = 0.0 * mm

@a.sketch(a.XY_plane)
def profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='a_outline',
    )
    return sk

a_profile = profile
a_profile()

@b.sketch(b.XZ_plane)
def profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='b_outline',
    )
    return sk

profile()
'''


def test_bind_refuses_no_lineno_across_parts():
    """N9: no-lineno by_name would bind B's profile to A's first Part."""
    ns = execute_kenforma_source(TWO_PARTS)
    b_sketch = next(f for f in ns['b'].features if f.kind == 'sketch')
    assert b_sketch.params['function'] == 'profile'
    b_sketch.lineno = 0
    refused = bind_sketch(TWO_PARTS, b_sketch)
    assert isinstance(refused, Refusal)
    assert str(refused) == f'{NO_SKETCH_DEF} {CANNOT_BIND}'


def test_bind_refuses_when_lineno_is_missing_even_with_function():
    """N9: a unique function name is not identity without the lineno pin."""
    part = _part(PAD)
    sketch = next(f for f in part.features if f.kind == 'sketch')
    assert sketch.params['function'] == 'pad_profile'
    sketch.lineno = 0
    refused = bind_sketch(PAD, sketch, part.features)
    assert isinstance(refused, Refusal)
    assert str(refused) == f'{NO_SKETCH_DEF} {CANNOT_BIND}'


def test_bind_refuses_when_lineno_pin_disagrees_with_function():
    part = _part(PAD)
    sketch = next(f for f in part.features if f.kind == 'sketch')
    sketch.lineno = 1
    refused = bind_sketch(PAD, sketch, part.features)
    assert isinstance(refused, Refusal)
    assert str(refused) == f'{NO_SKETCH_DEF} {CANNOT_BIND}'


def test_ambiguous_line_constant_is_the_sentence():
    assert 'same line' in AMBIGUOUS_LINE


OPEN_LINE = '''\
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

part = Part(name='pad', units=UnitSystem('mm', 'degree'))

@part.sketch(part.XY_plane)
def open_profile(sk):
    a = sk.point(0.0 * mm, 0.0 * mm)
    b = sk.point(10.0 * mm, 0.0 * mm)
    sk.line(a, b)
    return sk

open_profile()
'''


def test_bind_refuses_an_open_profile():
    part = _part(OPEN_LINE)
    sketch = next(f for f in part.features if f.kind == 'sketch')
    assert sketch_has_closed_profile(sketch.params['sketch']) is False
    refused = bind_sketch(OPEN_LINE, sketch, part.features)
    assert isinstance(refused, Refusal)
    assert str(refused) == f'{OPEN_PROFILE} {OPEN_PROFILE_FIX}'
    assert refuse_open_profile(None) is None
    assert refuse_open_profile('pad_profile') is None


def test_extrude_reuses_an_already_registered_sketch():
    """part.extrude(func) after func() must not raise a duplicate name."""
    ns = execute_kenforma_source(PAD)
    part = ns['part']
    assert any(f.kind == 'sketch' for f in part.features)
    part.extrude(ns['pad_profile'], depth=10.0 * ns['mm'])
    kinds = [f.kind for f in part.features]
    assert kinds.count('sketch') == 1
    assert 'extrude' in kinds
    lo, hi = part.bbox_si()
    vol = (hi[0] - lo[0]) * (hi[1] - lo[1]) * (hi[2] - lo[2])
    assert vol == pytest.approx(1.6e-5)
