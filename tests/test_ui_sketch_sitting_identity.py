"""#3373 — sitting isolation is identity, not a plane name. No Qt."""

from __future__ import annotations

import ast
from dataclasses import replace
from types import SimpleNamespace

from kenforma.color import ColorRegistry
from kenforma.geometry.sketch_frame import sketch_plane_frame
from kenforma.part import Material, Part
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    KIND_HORIZONTAL, _sitting_function, apply_constraint, overlay_entities,
)
from kenforma.ui.sketch_construction import toggle_construction
from kenforma.ui.sketch_dimension_infer import DimensionIntent
from kenforma.ui.sketch_dimension_value import ParsedValue
from kenforma.ui.sketch_dof import (
    SITTING_GONE, SITTING_RENAME_RULE, feature_is_sitting, sitting_feature,
    sitting_feature_index, sitting_sketch, stamp_sitting_ordinal,
)
from kenforma.ui.sketch_emit import apply_arc, apply_line
from kenforma.ui.sketch_on_plane import (
    SketchOnPlane, pin_placed, place_on_offset, place_on_standard,
)
from kenforma.ui.sketch_overlay import SketchOverlay
from kenforma.ui.sketch_reenter import placed_for_sketch_feature
from kenforma.ui.sketch_smart_dimension import SmartDimensionSession
from kenforma.units import UnitSystem, execute_kenforma_source, mm

_LINE = (
    "    {a} = sk.point(0.0 * mm, 0.0 * mm, name='{a}')\n"
    "    {b} = sk.point(10.0 * mm, 0.0 * mm, name='{b}')\n"
    "    sk.line({a}, {b}, name='{n}')\n"
    "    return sk\n"
)
TWO_XY = (
    "from kenforma.units import mm\nfrom kenforma.part import Part\n"
    "part = Part(name='plate')\n"
    "@part.sketch(part.XY_plane)\ndef profile(sk):\n"
    + _LINE.format(a='A', b='B', n='P1')
    + "@part.sketch(part.XY_plane)\ndef other(sk):\n"
    + _LINE.format(a='C', b='D', n='O1')
    + "profile()\nother()\n"
)
OFFSET_XY = TWO_XY.replace(
    "@part.sketch(part.XY_plane)\ndef other",
    "@part.sketch(part.offset_plane(part.XY_plane, offset=10.0 * mm))\ndef other",
)
TWO_FACE = (
    "from kenforma.color import ColorRegistry\n"
    "from kenforma.part import Material, Part\n"
    "from kenforma.units import UnitSystem, mm\n"
    "part = Part(name='block', units=UnitSystem('mm', 'degree'), "
    "material=Material.aluminum(), registry=ColorRegistry())\n"
    "z = 0.0 * mm; s = 40.0 * mm\n"
    "@part.sketch(part.XY_plane)\ndef pad_profile(sk):\n"
    "    sk.polyline([(z, z), (s, z), (s, s), (z, s)], name='pad')\n"
    "    return sk\n"
    "part.extrude(pad_profile, depth=8.0 * mm, name='Pad')\n"
    "@part.sketch(part.plane_from_face('Pad.top'))\ndef profile(sk):\n"
    + _LINE.format(a='A', b='B', n='P1')
    + "@part.sketch(part.plane_from_face('Pad.top'))\ndef other(sk):\n"
    + _LINE.format(a='C', b='D', n='O1')
    + "profile()\nother()\n"
)
TWO_PARTS = (
    "from kenforma.units import mm\nfrom kenforma.part import Part\n"
    "part_a = Part(name='a')\n"
    "@part_a.sketch(part_a.XY_plane)\ndef profile(sk):\n"
    + _LINE.format(a='A', b='B', n='A1')
    + "profile()\n"
    "part_b = Part(name='b')\n"
    "@part_b.sketch(part_b.XY_plane)\ndef profile(sk):\n"
    + _LINE.format(a='C', b='D', n='B1')
    + "profile()\n"
)
COPY_ABOVE = (
    "from kenforma.units import mm\nfrom kenforma.part import Part\n"
    "part = Part(name='plate')\n"
    "@part.sketch(part.XY_plane)\ndef profile_copy(sk):\n"
    + _LINE.format(a='E', b='F', n='C1')
    + "profile_copy()\n"
    "@part.sketch(part.XY_plane)\ndef profile(sk):\n"
    + _LINE.format(a='A', b='B', n='P1')
    + "profile()\n"
    "@part.sketch(part.XY_plane)\ndef other(sk):\n"
    + _LINE.format(a='C', b='D', n='O1')
    + "other()\n"
)
YZ_ABOVE = (
    "from kenforma.units import mm\nfrom kenforma.part import Part\n"
    "part = Part(name='plate')\n"
    "@part.sketch(part.YZ_plane)\ndef base(sk):\n"
    + _LINE.format(a='E', b='F', n='Y1')
    + "base()\n"
    "@part.sketch(part.XY_plane)\ndef profile(sk):\n"
    + _LINE.format(a='A', b='B', n='P1')
    + "profile()\n"
    "@part.sketch(part.XY_plane)\ndef other(sk):\n"
    + _LINE.format(a='C', b='D', n='O1')
    + "other()\n"
)


def _three_xy(*, order=('s0', 'profile', 'other')):
    """Three XY sketches. ``s0`` is one line longer so a reorder misses
    the old assignment line and hits the ordinal fallback (#3373 B7).
    """
    blocks = {
        's0': (
            "@part.sketch(part.XY_plane)\ndef s0(sk):\n"
            + _LINE.format(a='E', b='F', n='S0')
            + "# s0 pad\n"),
        'profile': (
            "@part.sketch(part.XY_plane)\ndef profile(sk):\n"
            + _LINE.format(a='A', b='B', n='P1')),
        'other': (
            "@part.sketch(part.XY_plane)\ndef other(sk):\n"
            + _LINE.format(a='C', b='D', n='O1')),
    }
    header = (
        "from kenforma.units import mm\nfrom kenforma.part import Part\n"
        "part = Part(name='plate')\n")
    calls = ''.join(f'{name}()\n' for name in order)
    return header + ''.join(blocks[name] for name in order) + calls


THREE_XY = _three_xy()
THREE_XY_REORDERED = _three_xy(order=('profile', 'other', 's0'))
THREE_XY_SWAPPED = _three_xy(order=('s0', 'other', 'profile'))
THREE_XY_SWAP_RENAME = THREE_XY_SWAPPED.replace(
    'def profile', 'def p2').replace('profile()\n', 'p2()\n')
THREE_XY_PASTE_DUP = THREE_XY.replace(
    "@part.sketch(part.XY_plane)\ndef profile(sk):\n"
    + _LINE.format(a='A', b='B', n='P1'),
    "@part.sketch(part.XY_plane)\ndef other_copy(sk):\n"
    + _LINE.format(a='C', b='D', n='O1'),
    1).replace('profile()\n', 'other_copy()\n')
_LINE_ANON = (
    "    a = sk.point(0.0 * mm, 0.0 * mm)\n"
    "    b = sk.point(10.0 * mm, 0.0 * mm)\n"
    "    sk.line(a, b)\n"
    "    return sk\n"
)


def _three_xy_anon(*, order=('s0', 'profile', 'other')):
    """Three XY sketches with no ``name=`` entities (#3373 QA2)."""
    blocks = {
        's0': (
            "@part.sketch(part.XY_plane)\ndef s0(sk):\n"
            + _LINE_ANON + "# s0 pad\n"),
        'profile': (
            "@part.sketch(part.XY_plane)\ndef profile(sk):\n"
            + _LINE_ANON),
        'other': (
            "@part.sketch(part.XY_plane)\ndef other(sk):\n"
            + _LINE_ANON),
    }
    header = (
        "from kenforma.units import mm\nfrom kenforma.part import Part\n"
        "part = Part(name='plate')\n")
    calls = ''.join(f'{name}()\n' for name in order)
    return header + ''.join(blocks[name] for name in order) + calls


THREE_XY_ANON = _three_xy_anon()
THREE_XY_ANON_SWAP_RENAME = _three_xy_anon(
    order=('s0', 'other', 'profile')).replace(
    'def profile', 'def p2').replace('profile()\n', 'p2()\n')


def _named(sk, name):
    sk.line(sk.point(0.0 * mm, 0.0 * mm), sk.point(10.0 * mm, 0.0 * mm), name=name)
    return sk


def _part(*rows):
    part = Part(
        name='plate', units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(), registry=ColorRegistry())
    for plane, fn, line in rows:
        def body(sk, line=line):
            return _named(sk, line)
        body.__name__ = fn
        part.sketch(plane or part.XY_plane)(body)()
    return part


def _two_xy():
    return _part((None, 'profile', 'P1'), (None, 'other', 'O1'))


def _offset():
    part = Part(
        name='plate', units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(), registry=ColorRegistry())
    lifted = part.offset_plane(part.XY_plane, offset=10.0 * mm)

    @part.sketch(part.XY_plane)
    def profile(sk):
        return _named(sk, 'P1')

    @part.sketch(lifted)
    def other(sk):
        return _named(sk, 'O1')

    profile()
    other()
    return part


def _by_fn(part, name):
    for feat in part.features:
        if getattr(feat, 'kind', '') != 'sketch':
            continue
        if str((feat.params or {}).get('function') or feat.name) == name:
            return feat
    raise AssertionError(name)


def _ov(feature, label='XY'):
    return SimpleNamespace(
        _active_label=label, _sitting_feature=feature,
        _active_frame=object(), _part=None)


def _def_lineno(source, name, index=0):
    from kenforma.ui.sketch_emit import _assignment_lineno

    tree = ast.parse(source)
    found = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    return _assignment_lineno(found[index])


def _plane_sketch_count(source, plane='XY'):
    from kenforma.ui.sketch_emit import _same_plane_sketch_defs

    placed = place_on_standard(plane.lower())
    tree = ast.parse(source)
    return len(_same_plane_sketch_defs(tree, 'part', placed))


def _body_key(source, name, index=0):
    from kenforma.ui.sketch_on_plane import body_key_from_def

    tree = ast.parse(source)
    found = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    return body_key_from_def(found[index])


def _pin_xy(name='profile', source=TWO_XY, index=0, ordinal=None):
    return replace(
        place_on_standard('xy'),
        sketch_lineno=_def_lineno(source, name, index),
        sketch_function=name,
        sketch_ordinal=index if ordinal is None else ordinal,
        sketch_plane_count=_plane_sketch_count(source),
        sketch_body_key=_body_key(source, name, index))


def _pin_profile_three(source=THREE_XY):
    """Sit ``profile`` among s0 / profile / other (ordinal 1)."""
    return _pin_xy('profile', source=source, ordinal=1)


def _pin_face(name='profile', source=TWO_FACE):
    return SketchOnPlane(
        identifier='Pad.top', frame=sketch_plane_frame('XY'),
        kind='face', sketch_function=name,
        sketch_lineno=_def_lineno(source, name),
        sketch_body_key=_body_key(source, name))


def _run(source, key='part'):
    return execute_kenforma_source(source)[key]


def _fn_src(text, name, index=0):
    tree = ast.parse(text)
    found = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    if index >= len(found):
        return ''
    return ast.get_source_segment(text, found[index]) or ''


def _gone_xy(source=TWO_XY, name='profile'):
    """``source`` with ``name`` deleted. Same-plane ``other`` stays."""
    block = (
        f'@part.sketch(part.XY_plane)\ndef {name}(sk):\n'
        + _LINE.format(a='A', b='B', n='P1'))
    gone = source.replace(block, '# gone\n' * block.count('\n'))
    return gone.replace(f'{name}()\n', '# call gone\n')


def _writes_profile(source, placed):
    got = overlay_entities(source, placed)
    assert not isinstance(got, Refusal), got
    names = [getattr(item, 'name', '') for item in got]
    assert 'P1' in names and 'O1' not in names
    edit = apply_line(source, placed, (0.0, 0.0), (0.02, 0.01))
    assert not isinstance(edit, Refusal), edit
    assert 'sk.line' in _fn_src(edit.text, 'profile')
    assert _fn_src(edit.text, 'other') == _fn_src(source, 'other')
    line = next(item for item in got if item.name == 'P1')
    constr = toggle_construction(source, placed, (line,))
    assert 'sk.construction' in _fn_src(constr.text, 'profile')
    assert 'sk.construction' not in _fn_src(constr.text, 'other')
    horiz = apply_constraint(source, placed, KIND_HORIZONTAL, (line,))
    assert 'sk.horizontal' in _fn_src(horiz.text, 'profile')
    assert 'sk.horizontal' not in _fn_src(horiz.text, 'other')
    session = SmartDimensionSession(source, placed)
    session.intent = DimensionIntent(
        kind='length', factory='length', args=('P1',), picks=(line,))
    session.parsed = ParsedValue(written='10.0 * mm')
    dim = session._emit_new()
    assert 'sk.length(P1)' in _fn_src(dim.text, 'profile')
    assert 'sk.length' not in _fn_src(dim.text, 'other')


class TestTwoSketchesOnTheSameXYPlane:
    def test_only_the_pinned_sketch_is_sitting(self):
        part = _two_xy()
        profile, other = _by_fn(part, 'profile'), _by_fn(part, 'other')
        overlay = _ov(profile)
        overlay._part = part
        assert SketchOverlay._sketch_is_sitting(overlay, profile) is True
        assert SketchOverlay._sketch_is_sitting(overlay, other) is False
        assert feature_is_sitting(other, profile) is False
        placed = placed_for_sketch_feature(part, profile)
        assert sitting_feature(part, placed, feature=profile) is profile
        assert sitting_sketch(part, placed, feature=profile) is profile.params.get('sketch')
        assert sitting_feature(part, placed) is other
        assert SketchOverlay._sketch_is_sitting(_ov(None), profile) is False
        alias = SimpleNamespace(
            kind='sketch', name='renamed',
            params={'sketch': profile.params.get('sketch')})
        assert feature_is_sitting(profile, alias) is True
        assert feature_is_sitting(other, alias) is False

    def test_writers_and_entities_follow_the_profile_pin(self):
        _writes_profile(TWO_XY, _pin_xy())
        _writes_profile(OFFSET_XY, _pin_xy(source=OFFSET_XY))
        _writes_profile(TWO_FACE, _pin_face())


class TestOffsetXYPlaneIsADifferentSketch:
    def test_offset_sketch_is_not_sitting_when_xy_is_pinned(self):
        part = _offset()
        profile, lifted = _by_fn(part, 'profile'), _by_fn(part, 'other')
        overlay = _ov(profile)
        assert SketchOverlay._sketch_is_sitting(overlay, profile) is True
        assert SketchOverlay._sketch_is_sitting(overlay, lifted) is False
        placed = placed_for_sketch_feature(part, profile)
        assert sitting_feature(part, placed, feature=profile) is profile
        assert sitting_feature(part, place_on_offset('xy', 0.01), feature=profile) is None


class TestRepinByIdentityNotIndex:
    def test_copy_and_yz_above_keep_the_profile_pin(self):
        copy_pin = pin_placed(
            place_on_standard('xy'), _by_fn(_run(COPY_ABOVE), 'profile'))
        rebuilt = _run(COPY_ABOVE)
        found = sitting_feature(rebuilt, copy_pin)
        assert found is _by_fn(rebuilt, 'profile')
        assert sitting_feature_index(rebuilt, found) == 1
        yz_pin = pin_placed(
            place_on_standard('xy'), _by_fn(_run(YZ_ABOVE), 'profile'))
        rebuilt = _run(YZ_ABOVE)
        assert sitting_feature(rebuilt, yz_pin) is _by_fn(rebuilt, 'profile')
        thin = _run(TWO_XY)
        # TWO_XY's ``def profile`` is a different assignment line. A
        # name match would sit it; lineno must refuse (#3235).
        assert sitting_feature(thin, copy_pin) is None
        gone = apply_line(TWO_XY, copy_pin, (0.0, 0.0), (0.02, 0.01))
        assert isinstance(gone, Refusal) and gone.message == SITTING_GONE

    def test_delete_pinned_refuses_and_writes_nothing(self):
        placed = _pin_xy()
        gone = _gone_xy()
        assert 'def profile' not in gone
        edit = apply_line(gone, placed, (0.0, 0.0), (0.02, 0.01))
        assert isinstance(edit, Refusal) and edit.message == SITTING_GONE
        leftover = _run(gone)
        assert sitting_feature(leftover, placed) is None

    def test_cross_part_and_rename_do_not_sit_another_sketch(self):
        a, b = _two_xy(), _two_xy()
        placed = pin_placed(place_on_standard('xy'), _by_fn(a, 'profile'))
        assert sitting_feature(b, placed, feature=_by_fn(a, 'profile')) is None
        assert 'not by function name' in SITTING_RENAME_RULE
        assert 'in-place rename' in SITTING_RENAME_RULE
        assert sitting_feature(
            _run(TWO_XY), replace(_pin_xy(), sketch_lineno=999,
                                  sketch_function='renamed')) is None
        # History-list Edit Sketch can fire before the viewport has a
        # part. The live FeatureNode is still the pin.
        assert sitting_feature(None, placed, feature=_by_fn(a, 'profile')) is (
            _by_fn(a, 'profile'))

    def test_same_named_sketches_in_two_parts_keep_the_pinned_one(self):
        ns = execute_kenforma_source(TWO_PARTS)
        part_a, part_b = ns['part_a'], ns['part_b']
        first = _by_fn(part_a, 'profile')
        placed = pin_placed(place_on_standard('xy'), first)
        assert sitting_feature(part_a, placed) is first
        assert sitting_feature(part_b, placed) is None
        assert sitting_feature(part_b, placed, feature=first) is None
        rebuilt = execute_kenforma_source(TWO_PARTS)
        again = sitting_feature(rebuilt['part_a'], placed)
        assert again is _by_fn(rebuilt['part_a'], 'profile')
        assert again is not _by_fn(rebuilt['part_b'], 'profile')
        names = [
            getattr(item, 'name', '')
            for item in overlay_entities(TWO_PARTS, placed)]
        assert 'A1' in names and 'B1' not in names
        edit = apply_line(TWO_PARTS, placed, (0.0, 0.0), (0.02, 0.01))
        assert not isinstance(edit, Refusal), edit
        assert _fn_src(edit.text, 'profile', 0).count('sk.line') == 2
        assert _fn_src(edit.text, 'profile', 1) == _fn_src(TWO_PARTS, 'profile', 1)
        undone = execute_kenforma_source(TWO_PARTS)
        assert sitting_feature(undone['part_a'], placed) is _by_fn(
            undone['part_a'], 'profile')
        assert sitting_feature(undone['part_b'], placed) is None


class TestSketchOnPlaneStillTakesTheLastOnThatPlane:
    def test_unpinned_xy_is_the_later_sketch(self):
        part = _two_xy()
        other = _by_fn(part, 'other')
        placed = place_on_standard('xy')
        assert sitting_feature(part, placed) is other
        assert sitting_sketch(part, placed) is other.params.get('sketch')

    def test_unpinned_miss_is_none_even_when_other_sketches_live(self):
        """A plane with no sketch is None. Never the last sketch on the part."""
        part = _two_xy()
        placed = place_on_standard('yz')
        assert sitting_feature(part, placed) is None
        assert sitting_sketch(part, placed) is None


class TestGonePinNeverFallsBack:
    def test_sitting_function_gone_pin_is_sitting_gone(self):
        """F5. Pinned line gone → SITTING_GONE, never last-on-plane."""
        placed = _pin_xy()
        gone = _gone_xy()
        assert 'def other' in gone and 'def profile' not in gone
        got = _sitting_function(ast.parse(gone), 'part', placed)
        assert got is None or (
            isinstance(got, Refusal) and got.message == SITTING_GONE)
        assert getattr(got, 'name', None) != 'other'
        ents = overlay_entities(gone, placed)
        assert isinstance(ents, Refusal) and ents.message == SITTING_GONE

    def test_nothing_sitting_is_none_even_when_sketches_exist(self):
        """F6. sitting_feature(part, None) is None, even with live sketches."""
        part = _two_xy()
        assert any(getattr(feat, 'kind', '') == 'sketch' for feat in part.features)
        assert sitting_feature(part, None) is None
        assert sitting_sketch(part, None) is None


class TestPinSurvivesSourceMutation:
    def test_first_arc_without_degree_lands_in_profile(self):
        placed = _pin_xy()
        edit = apply_arc(TWO_XY, placed, (0.01, 0.01), 0.005, 0.0, 1.570796)
        assert not isinstance(edit, Refusal), edit
        assert 'sk.arc' in _fn_src(edit.text, 'profile')
        assert 'sk.arc' not in _fn_src(edit.text, 'other')
        assert 'degree' in edit.text

    def test_line_typed_above_keeps_the_profile_pin(self):
        placed = _pin_xy()
        shifted = '# keep\n' + TWO_XY
        part = _run(shifted)
        assert sitting_feature(part, placed) is _by_fn(part, 'profile')
        edit = apply_line(shifted, placed, (0.0, 0.0), (0.02, 0.01))
        assert not isinstance(edit, Refusal), edit
        assert 'sk.line' in _fn_src(edit.text, 'profile')
        assert _fn_src(edit.text, 'other') == _fn_src(shifted, 'other')

    def test_same_plane_sketch_on_old_line_is_sitting_gone(self):
        placed = _pin_xy()
        s1 = (
            '@part.sketch(part.XY_plane)\ndef s1(sk):\n'
            + _LINE.format(a='E', b='F', n='S1'))
        occupied = TWO_XY.replace(
            '@part.sketch(part.XY_plane)\ndef profile',
            s1 + '@part.sketch(part.XY_plane)\ndef profile', 1)
        assert _def_lineno(occupied, 's1') == placed.sketch_lineno
        before = occupied
        edit = apply_line(occupied, placed, (0.0, 0.0), (0.02, 0.01))
        assert isinstance(edit, Refusal) and edit.message == SITTING_GONE
        assert occupied == before

    def test_yz_def_on_the_pinned_line_is_sitting_gone(self):
        placed = _pin_xy()
        yz = TWO_XY.replace(
            '@part.sketch(part.XY_plane)\ndef profile',
            '@part.sketch(part.YZ_plane)\ndef profile', 1)
        edit = apply_line(yz, placed, (0.0, 0.0), (0.02, 0.01))
        assert isinstance(edit, Refusal) and edit.message == SITTING_GONE
        assert yz.count('sk.line') == TWO_XY.count('sk.line')

    def test_reorder_s0_below_other_is_sitting_gone(self):
        """B7. Move s0 below other while sitting on profile → refuse."""
        placed = _pin_profile_three()
        assert placed.sketch_ordinal == 1
        assert placed.sketch_plane_count == 3
        part = _run(THREE_XY_REORDERED)
        assert sitting_feature(part, placed) is None
        before = THREE_XY_REORDERED
        edit = apply_line(before, placed, (0.0, 0.0), (0.02, 0.01))
        assert isinstance(edit, Refusal) and edit.message == SITTING_GONE
        assert before == THREE_XY_REORDERED
        assert _fn_src(before, 'other') == _fn_src(THREE_XY, 'other')
        ents = overlay_entities(before, placed)
        assert isinstance(ents, Refusal) and ents.message == SITTING_GONE

    def test_swap_same_plane_sketches_is_sitting_gone(self):
        """B7. Swap profile and other; ordinal rematch must not sit other."""
        placed = _pin_profile_three()
        part = _run(THREE_XY_SWAPPED)
        assert sitting_feature(part, placed) is None
        before = THREE_XY_SWAPPED
        edit = apply_line(before, placed, (0.0, 0.0), (0.02, 0.01))
        assert isinstance(edit, Refusal) and edit.message == SITTING_GONE
        assert before == THREE_XY_SWAPPED
        assert _fn_src(before, 'other') == _fn_src(THREE_XY, 'other')
        ents = overlay_entities(before, placed)
        assert isinstance(ents, Refusal) and ents.message == SITTING_GONE

    def test_three_xy_unchanged_order_still_writes_profile(self):
        """B7. Unchanged s0 / profile / other still sits and writes profile."""
        from kenforma.ui.sketch_on_plane import (
            body_key_from_def, body_key_from_feature,
        )

        placed = _pin_profile_three()
        part = _run(THREE_XY)
        feat = _by_fn(part, 'profile')
        node = next(
            item for item in ast.parse(THREE_XY).body
            if isinstance(item, ast.FunctionDef) and item.name == 'profile')
        assert body_key_from_def(node) == body_key_from_feature(feat)
        assert sitting_feature(part, placed) is feat
        _writes_profile(THREE_XY, placed)

    def test_inplace_rename_keeps_sitting_and_writes_renamed(self):
        """B7. In-place rename at the same lineno keeps sitting."""
        placed = _pin_profile_three()
        renamed = THREE_XY.replace('def profile', 'def renamed').replace(
            'profile()\n', 'renamed()\n')
        assert _def_lineno(renamed, 'renamed') == placed.sketch_lineno
        part = _run(renamed)
        found = sitting_feature(part, placed)
        assert found is _by_fn(part, 'renamed')
        stamped = stamp_sitting_ordinal(placed, part, found)
        assert stamped.sketch_function == 'renamed'
        ents = overlay_entities(renamed, placed)
        assert not isinstance(ents, Refusal), ents
        assert 'P1' in [getattr(item, 'name', '') for item in ents]
        edit = apply_line(renamed, placed, (0.0, 0.0), (0.02, 0.01))
        assert not isinstance(edit, Refusal), edit
        assert 'sk.line' in _fn_src(edit.text, 'renamed')
        assert _fn_src(edit.text, 'other') == _fn_src(renamed, 'other')
        assert _fn_src(edit.text, 's0') == _fn_src(renamed, 's0')
        assert edit.sketch_function == 'renamed'

    def test_swap_then_rename_is_sitting_gone(self):
        """B7. Swap profile/other, then rename profile → p2, must not sit other."""
        placed = _pin_profile_three()
        assert sitting_feature(_run(THREE_XY_SWAP_RENAME), placed) is None
        before = THREE_XY_SWAP_RENAME
        edit = apply_line(before, placed, (0.0, 0.0), (0.02, 0.01))
        assert isinstance(edit, Refusal) and edit.message == SITTING_GONE
        assert before == THREE_XY_SWAP_RENAME
        assert _fn_src(before, 'other') == _fn_src(THREE_XY, 'other')
        ents = overlay_entities(before, placed)
        assert isinstance(ents, Refusal) and ents.message == SITTING_GONE

    def test_paste_duplicate_of_other_is_sitting_gone(self):
        """B7. A pasted copy of other at the pinned line is not a rename."""
        placed = _pin_profile_three()
        assert sitting_feature(_run(THREE_XY_PASTE_DUP), placed) is None
        before = THREE_XY_PASTE_DUP
        edit = apply_line(before, placed, (0.0, 0.0), (0.02, 0.01))
        assert isinstance(edit, Refusal) and edit.message == SITTING_GONE
        assert before == THREE_XY_PASTE_DUP
        assert _fn_src(before, 'other') == _fn_src(THREE_XY, 'other')
        ents = overlay_entities(before, placed)
        assert isinstance(ents, Refusal) and ents.message == SITTING_GONE

    def test_anon_swap_then_rename_is_sitting_gone(self):
        """B7. No name= entities: swap+rename must not sit other."""
        placed = _pin_xy('profile', source=THREE_XY_ANON, ordinal=1)
        assert placed.sketch_body_key  # dump fallback, never empty
        assert sitting_feature(_run(THREE_XY_ANON_SWAP_RENAME), placed) is None
        before = THREE_XY_ANON_SWAP_RENAME
        edit = apply_line(before, placed, (0.0, 0.0), (0.02, 0.01))
        assert isinstance(edit, Refusal) and edit.message == SITTING_GONE
        assert before == THREE_XY_ANON_SWAP_RENAME
        assert _fn_src(before, 'other') == _fn_src(THREE_XY_ANON, 'other')
        ents = overlay_entities(before, placed)
        assert isinstance(ents, Refusal) and ents.message == SITTING_GONE

    def test_stroke_after_inplace_rename_keeps_sitting(self):
        """B7. Re-stamp the body key so a stroke after rename still writes."""
        placed = _pin_profile_three()
        renamed = THREE_XY.replace('def profile', 'def renamed').replace(
            'profile()\n', 'renamed()\n')
        edit = apply_line(renamed, placed, (0.0, 0.0), (0.02, 0.01))
        assert not isinstance(edit, Refusal), edit
        assert edit.sketch_body_key
        placed = replace(
            placed,
            sketch_lineno=edit.sketch_lineno,
            sketch_function=edit.sketch_function,
            sketch_body_key=edit.sketch_body_key)
        ents = overlay_entities(edit.text, placed)
        assert not isinstance(ents, Refusal), ents
        edit2 = apply_line(edit.text, placed, (0.03, 0.0), (0.05, 0.01))
        assert not isinstance(edit2, Refusal), edit2
        assert _fn_src(edit2.text, 'renamed').count('sk.line(') == 3
        assert _fn_src(edit2.text, 'other') == _fn_src(renamed, 'other')
        assert _fn_src(edit2.text, 's0') == _fn_src(renamed, 's0')
