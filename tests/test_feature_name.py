"""
tests/test_feature_name.py
==========================
Feature-name uniqueness, without Qt.

The kernel compares names with ``==`` and does not strip or
casefold. ``Part.get_feature`` raises on a repeated name, so the
helper reads the feature list. A file that already has two
features with one name still builds; this module does not rename it.
"""

from __future__ import annotations

import pytest

from kenforma.part import AmbiguousFeatureName, Part
from kenforma.ui.feature_name import (
    EMPTY_FEATURE_NAME,
    duplicate_feature_name,
    feature_name_message,
    features_in_use,
    names_in_use,
)
from kenforma.ui.feature_rename import (
    _analysis,
    _call_spec,
    _is_bound,
    _later_auto_pins,
    _name_map,
    _parsed_edit,
    _source_call_groups,
    apply_rename,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import PALETTE_COMMANDS
from kenforma.ui.sketch_emit import _parse
from kenforma.units import UnitSystem, degree, inch


SQUARE = [(0, 0), (1, 0), (1, 1), (0, 1)]


def _bare_counter_names(tree, live=()) -> dict:
    """``id(call) -> Boss1`` for a bare call this test inspects.

    The name is the kernel's when ``live`` carries kinds, and the
    source-order simulation otherwise. A call bound to a variable
    still consumes the counter, but the tree row is the variable,
    so that call is not in this map.
    """
    mapped = _name_map(tree, live)
    if isinstance(mapped, Refusal):
        mapped = _analysis(tree).names
    found = {}
    groups, _loose = _source_call_groups(tree)
    wanted = {'Boss', 'Cut', 'Union', 'Diff', 'Inter', 'SmoothUnion'}
    for prefix, calls in groups.items():
        if prefix not in wanted:
            continue
        for call in calls:
            if _is_bound(tree, call):
                continue
            if _call_spec(call) is not False:
                continue
            name = mapped.get(id(call))
            if name:
                found[id(call)] = name
    return found


def _part_with(*solids):
    """A part whose solid features are ``(name, ...)`` extrudes.

    Two entries may share a name. That is a file the kernel still
    opens: sketch registration is the only duplicate that raises,
    and these are extrudes.
    """
    part = Part(units=UnitSystem(length=inch, angle=degree), name='plate')

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        sk.polyline([(x * inch, y * inch) for x, y in SQUARE])
        return sk

    sketch = profile()
    for name in solids:
        part.extrude(sketch, depth=0.5 * inch, name=name)
    return part


class TestTheHelperFollowsTheKernel:

    def test_comparison_is_case_sensitive(self):
        assert feature_name_message(['Rib1'], 'rib1') is None
        assert feature_name_message(['Rib1'], 'Rib1') == (
            "A feature named 'Rib1' already exists in this part.")
        assert duplicate_feature_name('Rib1') == (
            "A feature named 'Rib1' already exists in this part.")

    def test_a_blank_name_is_refused(self):
        assert feature_name_message(['Rib1'], '') == (
            'A feature name cannot be empty.')
        assert feature_name_message(['Rib1'], '   ') == (
            'A feature name cannot be empty.')
        assert EMPTY_FEATURE_NAME == 'A feature name cannot be empty.'

    def test_create_may_leave_the_name_blank_for_the_kernel(self):
        assert feature_name_message(['Rib1'], '', allow_blank=True) is None
        assert feature_name_message(
            ['Rib1'], '   ', allow_blank=True) == EMPTY_FEATURE_NAME

    def test_renaming_to_the_current_name_is_allowed(self):
        assert feature_name_message(
            ['Rib1', 'Boss1'], 'Rib1', current='Rib1') is None

    def test_a_second_copy_does_not_make_the_current_name_illegal(self):
        # Two Rib1 rows. Renaming one of them to Rib1 changes nothing.
        assert feature_name_message(
            ['Rib1', 'Rib1'], 'Rib1', current='Rib1') is None

    def test_the_other_feature_still_blocks_its_name(self):
        assert feature_name_message(
            ['Rib1', 'Boss1'], 'Boss1', current='Rib1') == (
                duplicate_feature_name('Boss1'))

    def test_names_in_use_keeps_duplicates(self):
        part = _part_with('Rib1', 'Rib1')
        assert names_in_use(part) == ('profile', 'Rib1', 'Rib1')
        # An explicit lookup of the repeated name raises. The list
        # still shows both rows.
        with pytest.raises(AmbiguousFeatureName):
            part.get_feature('Rib1')
        assert [f.name for f in part.features if f.kind == 'extrude'] == [
            'Rib1', 'Rib1']


class TestRenameRewritesOneCall:

    SOURCE = (
        "part = Part(name='plate')\n"
        "part.extrude(profile, depth=8.0 * mm, name='Rib1')\n"
        "part.extrude(profile, depth=4.0 * mm, name='Boss1')\n"
    )

    def test_a_duplicate_is_not_written(self):
        got = apply_rename(self.SOURCE, 'Rib1', 'Boss1')
        assert isinstance(got, Refusal)
        assert got.message == duplicate_feature_name('Boss1')

    def test_the_same_name_is_a_no_op(self):
        got = apply_rename(self.SOURCE, 'Rib1', 'Rib1')
        assert got.text == self.SOURCE
        assert got.summary == ''

    def test_a_unique_name_replaces_the_literal(self):
        got = apply_rename(self.SOURCE, 'Rib1', 'Slot1')
        assert "name='Slot1'" in got.text
        assert "name='Rib1'" not in got.text
        assert "name='Boss1'" in got.text
        assert got.summary == 'Renamed Rib1 to Slot1'

    def test_a_blank_name_is_not_written(self):
        got = apply_rename(self.SOURCE, 'Rib1', '  ')
        assert isinstance(got, Refusal)
        assert got.message == EMPTY_FEATURE_NAME

    def test_a_computed_name_is_not_rewritten(self):
        source = "boss = part.extrude(profile, depth=8.0 * mm, name=label)\n"
        got = apply_rename(source, 'boss', 'Slot1')
        assert isinstance(got, Refusal)
        assert got.message.startswith('boss is named by an expression')
        assert 'name=label' in source

    def test_a_missing_call_names_the_feature(self):
        got = apply_rename(self.SOURCE, 'Missing', 'Slot1')
        assert isinstance(got, Refusal)
        assert got.message == 'No call in this file makes Missing.'

    def test_a_variable_name_gains_a_literal(self):
        source = "boss = part.extrude(profile, depth=8.0 * mm)\n"
        got = apply_rename(source, 'boss', 'Slot1')
        assert "name='Slot1'" in got.text
        assert got.text.startswith('boss = part.extrude')

    def test_each_duplicate_can_take_its_own_name(self):
        source = (
            "part.extrude(profile, depth=8.0 * mm, name='Rib1')\n"
            "part.extrude(profile, depth=4.0 * mm, name='Rib1')\n"
        )
        first = apply_rename(source, 'Rib1', 'Left', occurrence=0)
        assert first.text.index("name='Left'") < first.text.index(
            "name='Rib1'")
        second = apply_rename(first.text, 'Rib1', 'Right', occurrence=0)
        assert "name='Left'" in second.text
        assert "name='Right'" in second.text
        assert "name='Rib1'" not in second.text

        direct = apply_rename(source, 'Rib1', 'Right', occurrence=1)
        assert direct.text.index("name='Rib1'") < direct.text.index(
            "name='Right'")

    def test_a_part_that_already_has_the_name_blocks_the_write(self):
        got = apply_rename(
            self.SOURCE, 'Rib1', 'Slot1', taken_names=('Slot1',))
        assert isinstance(got, Refusal)
        assert 'Slot1' in got.message


PLATE = '''
from kenforma.part import Part
from kenforma.units import UnitSystem, degree, inch

part = Part(name='plate', units=UnitSystem(length=inch, angle=degree))

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    sk.polyline([
        (0 * inch, 0 * inch),
        (1 * inch, 0 * inch),
        (1 * inch, 1 * inch),
        (0 * inch, 1 * inch),
    ])
    return sk

sketch = profile()
part.extrude(sketch, depth=0.5 * inch, name='Boss')
'''


def _run(source: str):
    ns = {}
    exec(source, ns)
    return ns['part']


class TestAnUnnamedCallIsTheAutoName:

    def test_a_bare_fillet_is_fillet1_not_a_loop(self):
        source = (
            PLATE
            + "part.fillet('Boss.top', radius=0.05 * inch)\n"
        )
        got = apply_rename(source, 'Fillet1', 'Round')
        assert not isinstance(got, Refusal)
        assert "name='Round'" in got.text
        assert 'loop' not in str(got)
        ast_ok = _run(got.text)
        assert [f.name for f in ast_ok.features if f.kind == 'fillet'] == [
            'Round']

    def test_chamfer_draft_and_shell_use_the_edit_finders(self):
        cases = (
            ("part.chamfer('Boss.top', distance=0.05 * inch)\n",
             'Chamfer1', 'Break'),
            ("part.draft('Boss.top', 2.0 * degree)\n", 'Draft1', 'Taper'),
            ("part.shell(0.05 * inch, openings='Boss.top')\n",
             'Skin1', 'Wall'),
        )
        for call, auto, new in cases:
            got = apply_rename(PLATE + call, auto, new)
            assert not isinstance(got, Refusal), call
            assert f"name={new!r}" in got.text


class TestPinningLaterAutoNames:

    def test_the_second_unnamed_fillet_stays_fillet2(self):
        source = (
            PLATE
            + "part.fillet('Boss.top', radius=0.05 * inch)\n"
            + "part.fillet('Boss.bottom', radius=0.05 * inch)\n"
            + "part.extrude(sketch, depth=0.2 * inch, name='Cap',"
            + " up_to='Fillet2.top')\n"
        )
        got = apply_rename(source, 'Fillet1', 'Slot')
        assert not isinstance(got, Refusal)
        assert "name='Slot'" in got.text
        assert "name='Fillet2'" in got.text
        assert "up_to='Fillet2.top'" in got.text
        part = _run(got.text)
        fillets = [f.name for f in part.features if f.kind == 'fillet']
        assert fillets == ['Slot', 'Fillet2']
        assert part.get_feature('Fillet2').params['selector'] == 'Boss.bottom'
        assert part.get_feature('Cap').params['up_to'] == 'Fillet2.top'


class TestBossAndCutCounters:

    def test_the_first_bare_extrude_leaves_boss2_top(self):
        source = (
            PLATE
            + 'part.extrude(sketch, depth=0.2 * inch)\n'
            + 'part.extrude(sketch, depth=0.2 * inch)\n'
            + "part.fillet('Boss2.top', radius=0.05 * inch)\n"
        )
        got = apply_rename(source, 'Boss1', 'Slot')
        assert not isinstance(got, Refusal)
        assert "name='Slot'" in got.text
        assert "name='Boss2'" in got.text
        assert "Boss2.top" in got.text
        part = _run(got.text)
        assert [f.name for f in part.features if f.kind == 'extrude'] == [
            'Boss', 'Slot', 'Boss2']
        assert part.get_feature('Fillet1').params['selector'] == 'Boss2.top'
        assert part.named_face('Boss2.top').identifier == 'Boss2.top'

    def test_a_bound_extrude_pins_the_later_bare_boss(self):
        source = (
            PLATE
            + 'base = part.extrude(sketch, depth=0.2 * inch)\n'
            + 'part.extrude(sketch, depth=0.2 * inch)\n'
            + "part.fillet('Boss2.top', radius=0.05 * inch)\n"
        )
        got = apply_rename(source, 'base', 'Slot')
        assert not isinstance(got, Refusal)
        assert 'base = part.extrude' in got.text
        assert "name='Slot'" in got.text
        assert "name='Boss2'" in got.text
        part = _run(got.text)
        assert part.get_feature('Boss2') is not None
        assert part.get_feature('Fillet1').params['selector'] == 'Boss2.top'
        assert part.named_face('Boss2.top').identifier == 'Boss2.top'

    def test_the_first_bare_cut_leaves_cut2(self):
        source = (
            PLATE
            + 'part.cut_extrude(sketch, depth=0.2 * inch)\n'
            + 'part.cut_extrude(sketch, depth=0.2 * inch)\n'
            + "part.fillet('Cut2.bottom', radius=0.02 * inch)\n"
        )
        got = apply_rename(source, 'Cut1', 'Pocket')
        assert not isinstance(got, Refusal)
        assert "name='Pocket'" in got.text
        assert "name='Cut2'" in got.text
        assert "'Cut2.bottom'" in got.text
        part = _run(got.text)
        assert [f.name for f in part.features if f.kind == 'cut_extrude'] == [
            'Pocket', 'Cut2']
        assert part.get_feature('Fillet1').params['selector'] == 'Cut2.bottom'
        assert part.named_face('Cut2.bottom').identifier == 'Cut2.bottom'

    def test_boolean_counters_stay_on_the_second_call(self):
        bodies = (
            "a = part.extrude(sketch, depth=0.2 * inch, name='A')\n"
            "b = part.extrude(sketch, depth=0.2 * inch, name='B')\n"
        )
        cases = (
            ("part.union(a, b, merge=True)\n", 'Union', 'union'),
            ("part.difference(a, b)\n", 'Diff', 'difference'),
            ("part.intersection(a, b)\n", 'Inter', 'intersection'),
            ("part.smooth_union(a, b, blend_radius=0.05 * inch)\n",
             'SmoothUnion', 'smooth_union'),
        )
        for call, prefix, kind in cases:
            source = (
                PLATE + bodies + call + call
                + "part.extrude(sketch, depth=0.1 * inch, name='Cap',"
                + f" up_to='{prefix}2')\n"
            )
            got = apply_rename(source, f'{prefix}1', 'Weld')
            assert not isinstance(got, Refusal), prefix
            assert "name='Weld'" in got.text
            assert f"name='{prefix}2'" in got.text
            assert f"up_to='{prefix}2'" in got.text
            part = _run(got.text)
            assert [f.name for f in part.features if f.kind == kind] == [
                'Weld', f'{prefix}2']
            assert part.get_feature('Cap').params['up_to'] == f'{prefix}2'
            assert part.get_feature(f'{prefix}2') is not None


class TestPinsAndBareTargetsShareTheCounter:

    def test_the_next_name_matches_part_auto_name(self):
        # Unnamed, then name=, then a variable binding, then a
        # non-literal name=, then another unnamed. The binding
        # counts. Either name= leaves the counter alone. Pins and
        # the bare-target list must name the last call the same,
        # and that sequence is what Part._auto_name returned.
        source = (
            PLATE
            + 'part.extrude(sketch, depth=0.2 * inch)\n'
            + "part.extrude(sketch, depth=0.2 * inch, name='Lid')\n"
            + 'base = part.extrude(sketch, depth=0.2 * inch)\n'
            + "label = 'Kept'\n"
            + 'part.extrude(sketch, depth=0.2 * inch, name=label)\n'
            + 'part.extrude(sketch, depth=0.2 * inch)\n'
        )
        tree = _parse(source)
        groups, _loose = _source_call_groups(tree)
        named = [
            call for call in groups['Boss'] if _call_spec(call) is False]
        assert [
            _analysis(tree).names[id(call)] for call in named
        ] == ['Boss1', 'Boss2', 'Boss3']

        first, bound, last = named
        bare = _bare_counter_names(tree)
        assert bare[id(first)] == 'Boss1'
        assert id(bound) not in bare
        assert bare[id(last)] == 'Boss3'

        pins = {
            id(call): name
            for call, name in _later_auto_pins(tree, first)
        }
        assert pins[id(bound)] == 'Boss2'
        assert pins[id(last)] == bare[id(last)] == 'Boss3'

        seen = []
        original = Part._auto_name

        def _recording(self, prefix, *held):
            # ``held`` is the sketch argument. The recorded pairs are
            # still ``(prefix, name)``, the sequence Part._auto_name
            # returns for a call that passes only the prefix.
            name = original(self, prefix, *held)
            seen.append((prefix, name))
            return name

        Part._auto_name = _recording
        try:
            part = _run(source)
        finally:
            Part._auto_name = original

        assert [name for prefix, name in seen if prefix == 'Boss'] == [
            'Boss1', 'Boss2', 'Boss3']
        assert [f.name for f in part.features if f.kind == 'extrude'] == [
            'Boss', 'Boss1', 'Lid', 'Boss2', 'Kept', 'Boss3']


class TestRenameKeepsTheOtherAutoNames:
    """An explicit name occupies that slot for the UI pins too.

    A trial merge of the old counter onto the kernel wrote a second
    ``Boss2`` and turned the feature that was ``Boss3`` into that
    duplicate. The pins have to be the names the kernel already
    gave those calls.
    """

    def test_renaming_boss1_does_not_duplicate_boss2_or_rename_boss3(self):
        source = (
            PLATE
            + "part.extrude(sketch, depth=0.2 * inch, name='Boss2')\n"
            + 'part.extrude(sketch, depth=0.2 * inch)\n'
            + 'part.extrude(sketch, depth=0.2 * inch)\n'
        )
        before = _run(source)
        assert [f.name for f in before.features if f.kind == 'extrude'] == [
            'Boss', 'Boss2', 'Boss1', 'Boss3']

        got = apply_rename(source, 'Boss1', 'Base')
        assert not isinstance(got, Refusal)
        assert got.text.count("name='Boss2'") == 1
        assert "name='Base'" in got.text
        assert "name='Boss3'" in got.text

        part = _run(got.text)
        names = [f.name for f in part.features if f.kind == 'extrude']
        assert names == ['Boss', 'Boss2', 'Base', 'Boss3']
        assert len(names) == len(set(names))

    def test_a_sketch_named_boss1_is_not_pinned_onto_an_extrude(self):
        # The sketch is named by its function, not by a name= literal.
        # A keyword walk of name= does not see Boss1; only the sketch
        # target does. Removing that loop lets the pin write Boss1
        # onto the extrude.
        source = PLATE.replace(
            "@part.sketch(part.XY_plane, name='profile')\n"
            "def profile(sk):",
            "@part.sketch(part.XY_plane)\n"
            "def Boss1(sk):",
        ).replace('sketch = profile()', 'sketch = Boss1()')
        source += 'part.extrude(sketch, depth=0.2 * inch)\n'
        before = _run(source)
        assert [f.name for f in before.features] == ['Boss1', 'Boss', 'Boss2']
        got = apply_rename(
            source, 'Boss2', 'Base', taken_names=names_in_use(before))
        assert not isinstance(got, Refusal)
        part = _run(got.text)
        assert [f.name for f in part.features] == ['Boss1', 'Boss', 'Base']
        assert len({f.name for f in part.features}) == 3

    def test_renaming_an_explicit_boss2_does_not_rename_boss3(self):
        source = (
            PLATE
            + "part.extrude(sketch, depth=0.2 * inch, name='Boss2')\n"
            + 'part.extrude(sketch, depth=0.2 * inch)\n'
            + 'part.extrude(sketch, depth=0.2 * inch)\n'
        )
        before = _run(source)
        assert [f.name for f in before.features if f.kind == 'extrude'] == [
            'Boss', 'Boss2', 'Boss1', 'Boss3']
        got = apply_rename(
            source, 'Boss2', 'Zed', taken_names=names_in_use(before))
        assert not isinstance(got, Refusal)
        names = [f.name for f in _run(got.text).features if f.kind == 'extrude']
        assert names == ['Boss', 'Zed', 'Boss1', 'Boss3']

    def test_renaming_fillet1_leaves_the_later_fillets(self):
        source = (
            PLATE
            + "part.fillet('Boss.top', radius=0.05 * inch, name='Fillet1')\n"
            + "part.fillet('Boss.bottom', radius=0.04 * inch)\n"
            + "part.fillet('Boss.side_0', radius=0.02 * inch)\n"
        )
        before = _run(source)
        assert [f.name for f in before.features if f.kind == 'fillet'] == [
            'Fillet1', 'Fillet2', 'Fillet3']
        got = apply_rename(
            source, 'Fillet1', 'Zed', taken_names=names_in_use(before))
        assert not isinstance(got, Refusal)
        names = [f.name for f in _run(got.text).features if f.kind == 'fillet']
        assert names == ['Zed', 'Fillet2', 'Fillet3']

    def test_renaming_fillet2_rewrites_that_call_and_edit_opens_it(self):
        from kenforma.ui.feature_edit import edit_from_source

        source = (
            PLATE
            + "part.fillet('Boss.top', radius=0.05 * inch, name='Fillet1')\n"
            + "part.fillet('Boss.bottom', radius=0.04 * inch)\n"
            + "part.fillet('Boss.side_0', radius=0.02 * inch)\n"
        )
        before = _run(source)
        opened = edit_from_source(source, 'Fillet2')
        assert not isinstance(opened, Refusal)
        assert opened.selector == ('Boss.bottom',)
        assert opened.radius == pytest.approx(0.04)
        got = apply_rename(
            source, 'Fillet2', 'Zed', taken_names=names_in_use(before))
        assert not isinstance(got, Refusal)
        bottom = next(line for line in got.text.splitlines()
                      if 'Boss.bottom' in line)
        side = next(line for line in got.text.splitlines()
                    if 'Boss.side_0' in line)
        assert "name='Zed'" in bottom
        assert "name='Zed'" not in side
        assert "name='Fillet1'" in got.text
        names = [f.name for f in _run(got.text).features if f.kind == 'fillet']
        assert names == ['Fillet1', 'Zed', 'Fillet3']
        again = edit_from_source(got.text, 'Fillet2')
        assert isinstance(again, Refusal)

    def test_a_helper_sketch_is_not_pinned_onto_a_later_extrude(self):
        source = '''
from kenforma.part import Part
from kenforma.units import UnitSystem, degree, inch

part = Part(name='plate', units=UnitSystem(length=inch, angle=degree))

def make_sketch(part, sketch_name):
    @part.sketch(part.XY_plane, name=sketch_name)
    def profile(sk):
        sk.polyline([
            (0 * inch, 0 * inch),
            (1 * inch, 0 * inch),
            (1 * inch, 1 * inch),
            (0 * inch, 1 * inch),
        ])
        return sk
    return profile

sketch = make_sketch(part, 'Boss4')()
part.extrude(sketch, depth=0.2 * inch)
part.extrude(sketch, depth=0.2 * inch, name='Boss3')
part.extrude(sketch, depth=0.2 * inch)
part.extrude(sketch, depth=0.2 * inch)
'''
        before = _run(source)
        assert [f.name for f in before.features if f.kind == 'extrude'] == [
            'Boss1', 'Boss3', 'Boss2', 'Boss5']
        got = apply_rename(
            source, 'Boss1', 'Zed', taken_names=features_in_use(before))
        assert not isinstance(got, Refusal)
        assert "name='Boss4'" not in got.text
        names = [f.name for f in _run(got.text).features]
        assert names == ['Boss4', 'Zed', 'Boss3', 'Boss2', 'Boss5']
        assert len(names) == len(set(names))

    def test_a_late_helper_sketch_is_not_the_next_extrude(self):
        # Same part as the helper-sketch test, except Boss4 is made
        # just before the last extrude. Matching live names without
        # their kinds takes that sketch for the fourth extrude.
        source = '''
from kenforma.part import Part
from kenforma.units import UnitSystem, degree, inch

part = Part(name='plate', units=UnitSystem(length=inch, angle=degree))

def make_sketch(part, sketch_name):
    @part.sketch(part.XY_plane, name=sketch_name)
    def profile(sk):
        sk.polyline([
            (0 * inch, 0 * inch),
            (1 * inch, 0 * inch),
            (1 * inch, 1 * inch),
            (0 * inch, 1 * inch),
        ])
        return sk
    return profile

sketch = make_sketch(part, 'S')()
part.extrude(sketch, depth=0.2 * inch)
part.extrude(sketch, depth=0.2 * inch, name='Boss3')
part.extrude(sketch, depth=0.2 * inch)
late = make_sketch(part, 'Boss4')()
part.extrude(late, depth=0.2 * inch)
'''
        before = _run(source)
        assert [f.name for f in before.features if f.kind == 'extrude'] == [
            'Boss1', 'Boss3', 'Boss2', 'Boss5']
        sketches = [f.name for f in before.features if f.kind == 'sketch']
        assert sketches == ['S', 'Boss4']
        live = features_in_use(before)
        expect = {
            'Boss1': ['Zed', 'Boss3', 'Boss2', 'Boss5'],
            'Boss2': ['Boss1', 'Boss3', 'Zed', 'Boss5'],
            'Boss3': ['Boss1', 'Zed', 'Boss2', 'Boss5'],
            'Boss5': ['Boss1', 'Boss3', 'Boss2', 'Zed'],
        }
        for old, extrudes in expect.items():
            got = apply_rename(source, old, 'Zed', taken_names=live)
            assert not isinstance(got, Refusal), old
            assert "name='Boss4'" not in got.text
            part = _run(got.text)
            assert [f.name for f in part.features if f.kind == 'extrude'] == (
                extrudes), old
            assert [f.name for f in part.features if f.kind == 'sketch'] == (
                sketches), old
            names = [f.name for f in part.features]
            assert len(names) == len(set(names)), old

    def test_a_sketch_named_fillet1_numbers_each_fillet_row(self):
        from kenforma.ui.feature_edit import edit_from_source

        source = '''
from kenforma.part import Part
from kenforma.units import UnitSystem, degree, mm

part = Part(name='plate', units=UnitSystem(length=mm, angle=degree))

@part.sketch(part.XY_plane)
def Fillet1(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (10 * mm, 0 * mm),
        (10 * mm, 10 * mm),
        (0 * mm, 10 * mm),
    ])
    return sk

part.extrude(Fillet1, depth=5 * mm, name='P')
part.fillet('P.top', radius=1 * mm)
part.fillet('P.bottom', radius=0.5 * mm)
'''
        before = _run(source)
        assert [(f.name, f.kind) for f in before.features] == [
            ('Fillet1', 'sketch'), ('P', 'extrude'),
            ('Fillet2', 'fillet'), ('Fillet3', 'fillet')]
        live = features_in_use(before)
        top = edit_from_source(source, 'Fillet2')
        bottom = edit_from_source(source, 'Fillet3')
        assert not isinstance(top, Refusal)
        assert not isinstance(bottom, Refusal)
        assert top.selector == ('P.top',)
        assert top.radius == pytest.approx(1)
        assert bottom.selector == ('P.bottom',)
        assert bottom.radius == pytest.approx(0.5)

        got = apply_rename(source, 'Fillet2', 'Zed', taken_names=live)
        assert not isinstance(got, Refusal)
        top_line = next(line for line in got.text.splitlines() if 'P.top' in line)
        bot_line = next(
            line for line in got.text.splitlines() if 'P.bottom' in line)
        assert "name='Zed'" in top_line
        assert "name='Zed'" not in bot_line
        renamed = _run(got.text)
        assert [(f.name, f.kind) for f in renamed.features] == [
            ('Fillet1', 'sketch'), ('P', 'extrude'),
            ('Zed', 'fillet'), ('Fillet3', 'fillet')]
        assert isinstance(edit_from_source(got.text, 'Fillet2'), Refusal)
        still = edit_from_source(got.text, 'Fillet3')
        assert still.selector == ('P.bottom',)
        assert still.radius == pytest.approx(0.5)

        got3 = apply_rename(source, 'Fillet3', 'Zed', taken_names=live)
        assert not isinstance(got3, Refusal)
        top_line = next(
            line for line in got3.text.splitlines() if 'P.top' in line)
        bot_line = next(
            line for line in got3.text.splitlines() if 'P.bottom' in line)
        assert "name='Zed'" not in top_line
        assert "name='Zed'" in bot_line
        renamed = _run(got3.text)
        assert [(f.name, f.kind) for f in renamed.features] == [
            ('Fillet1', 'sketch'), ('P', 'extrude'),
            ('Fillet2', 'fillet'), ('Zed', 'fillet')]
        opened = edit_from_source(got3.text, 'Fillet2')
        assert opened.selector == ('P.top',)
        assert opened.radius == pytest.approx(1)

    def test_a_sketch_named_chamfer1_numbers_each_chamfer_row(self):
        from kenforma.ui.feature_edit import edit_from_source

        source = '''
from kenforma.part import Part
from kenforma.units import UnitSystem, degree, mm

part = Part(name='plate', units=UnitSystem(length=mm, angle=degree))

@part.sketch(part.XY_plane)
def Chamfer1(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (10 * mm, 0 * mm),
        (10 * mm, 10 * mm),
        (0 * mm, 10 * mm),
    ])
    return sk

part.extrude(Chamfer1, depth=5 * mm, name='P')
part.chamfer('P.top', distance=1 * mm)
part.chamfer('P.bottom', distance=0.5 * mm)
'''
        before = _run(source)
        assert [(f.name, f.kind) for f in before.features] == [
            ('Chamfer1', 'sketch'), ('P', 'extrude'),
            ('Chamfer2', 'chamfer'), ('Chamfer3', 'chamfer')]
        live = features_in_use(before)
        top = edit_from_source(source, 'Chamfer2')
        bottom = edit_from_source(source, 'Chamfer3')
        assert top.selector == ('P.top',)
        assert top.distance == pytest.approx(1)
        assert bottom.selector == ('P.bottom',)
        assert bottom.distance == pytest.approx(0.5)
        got = apply_rename(source, 'Chamfer2', 'Zed', taken_names=live)
        assert not isinstance(got, Refusal)
        top_line = next(line for line in got.text.splitlines() if 'P.top' in line)
        bot_line = next(
            line for line in got.text.splitlines() if 'P.bottom' in line)
        assert "name='Zed'" in top_line
        assert "name='Zed'" not in bot_line
        renamed = _run(got.text)
        assert [(f.name, f.kind) for f in renamed.features] == [
            ('Chamfer1', 'sketch'), ('P', 'extrude'),
            ('Zed', 'chamfer'), ('Chamfer3', 'chamfer')]
        still = edit_from_source(got.text, 'Chamfer3')
        assert still.selector == ('P.bottom',)
        assert still.distance == pytest.approx(0.5)

    def test_a_later_explicit_fillet1_does_not_rename_the_earlier_bare_call(self):
        # The kernel names the bare call Fillet1, duplicating the
        # later explicit one. Preloading every name= in the file
        # would predict Fillet2 and a pin would write the wrong name.
        source = (
            PLATE
            + "part.fillet('Boss.top', radius=0.05 * inch)\n"
            + "part.fillet('Boss.bottom', radius=0.04 * inch, name='Fillet1')\n"
        )
        before = _run(source)
        assert [f.name for f in before.features if f.kind == 'fillet'] == [
            'Fillet1', 'Fillet1']
        tree = _parse(source)
        groups, _loose = _source_call_groups(tree)
        bare = [
            call for call in groups['Fillet'] if _call_spec(call) is False]
        assert [_analysis(tree).names[id(call)] for call in bare] == ['Fillet1']


class TestDownstreamReferences:

    def test_old_top_and_up_to_follow_the_new_name(self):
        source = (
            PLATE.replace("name='Boss'", "name='Old'")
            + "part.fillet('Old.top', radius=0.05 * inch)\n"
            + "@part.sketch(part.plane_from_face('Old.top'), name='lid')\n"
            + 'def lid(sk):\n'
            + '    return sk\n'
            + 'lid()\n'
            + "part.extrude(sketch, depth=0.2 * inch, name='Cap',"
            + " up_to='Old.top')\n"
        )
        got = apply_rename(source, 'Old', 'New')
        assert not isinstance(got, Refusal)
        assert "'Old'" not in got.text
        assert "'Old.top'" not in got.text
        assert "name='New'" in got.text
        assert "up_to='New.top'" in got.text
        assert "plane_from_face('New.top')" in got.text
        part = _run(got.text)
        assert part.get_feature('New').name == 'New'
        assert part.get_feature('New').kind == 'extrude'
        assert part.get_feature('Fillet1').params['selector'] == 'New.top'
        assert part.get_feature('Cap').params['up_to'] == 'New.top'
        assert part.plane_from_face('New.top') is not None

    def test_a_named_edge_follows_the_renamed_feature(self):
        # The face name is looked up for real. This tier has no
        # OpenCASCADE, so the face is lent one edge and the fillet
        # can record the selector the rewritten call asked for.
        from kenforma.geometry.edge import NamedEdge
        from kenforma.geometry.face import NamedFace

        source = (
            PLATE.replace("name='Boss'", "name='Old'")
            + "part.fillet(part.named_edge('Old.top.edge_0'),"
            + " radius=0.05 * inch)\n"
        )
        got = apply_rename(source, 'Old', 'New')
        assert not isinstance(got, Refusal)
        assert "part.named_edge('New.top.edge_0')" in got.text
        assert "part.named_edge('Old.top.edge_0')" not in got.text

        def _one_edge(face):
            return [NamedEdge(
                identifier=f'{face.identifier}.edge_0',
                parent_face=face,
                index=0,
            )]

        original = NamedFace.edges
        NamedFace.edges = property(_one_edge)
        try:
            part = _run(got.text)
        finally:
            NamedFace.edges = original
        fillet = part.get_feature('Fillet1')
        assert fillet.params['selector'] == 'New.top.edge_0'
        assert fillet.params['selector_kind'] == 'edge'
        assert part.named_face('New.top').identifier == 'New.top'

    def test_a_part_name_and_an_export_path_stay(self):
        source = PLATE.replace(
            "part = Part(name='plate', units=UnitSystem(length=inch, angle=degree))\n",
            "part = Part(name='Old', units=UnitSystem(length=inch, angle=degree))\n"
            "export_path = 'Old.step'\n"
            "label = 'Old'\n",
        ).replace("name='Boss'", "name='Old'")
        source += (
            "part.fillet('Old.top', radius=0.05 * inch)\n"
            "part.extrude(sketch, depth=0.2 * inch, name='Cap',"
            " up_to='Old.top')\n"
            "kept = 'leave Old alone'\n"
        )
        got = apply_rename(source, 'Old', 'New')
        assert not isinstance(got, Refusal)
        assert "Part(name='Old'" in got.text
        assert "export_path = 'Old.step'" in got.text
        assert "label = 'Old'" in got.text
        assert "kept = 'leave Old alone'" in got.text
        assert "name='New'" in got.text
        assert "'Old.top'" not in got.text
        assert "up_to='New.top'" in got.text
        part = _run(got.text)
        assert part.name == 'Old'
        assert part.get_feature('New').kind == 'extrude'
        assert part.get_feature('Fillet1').params['selector'] == 'New.top'
        assert part.get_feature('Cap').params['up_to'] == 'New.top'


class TestCallSyntax:

    def test_a_multi_line_call_without_a_trailing_comma_parses(self):
        source = (
            "part.fillet(\n"
            "    'Boss.top',\n"
            "    radius=2.0 * mm\n"
            ")\n"
        )
        got = apply_rename(source, 'Fillet1', 'Round')
        assert not isinstance(got, Refusal)
        assert "name='Round'" in got.text
        compile(got.text, '<rename>', 'exec')

    def test_a_multi_line_call_with_a_trailing_comma_parses(self):
        source = (
            "part.fillet(\n"
            "    'Boss.top',\n"
            "    radius=2.0 * mm,\n"
            ")\n"
        )
        got = apply_rename(source, 'Fillet1', 'Round')
        assert not isinstance(got, Refusal)
        assert got.text.count(',') >= 2
        compile(got.text, '<rename>', 'exec')
        assert 'radius=2.0 * mm,,' not in got.text

    def test_a_call_with_no_arguments_parses(self):
        got = apply_rename('part.fillet()\n', 'Fillet1', 'Round')
        assert not isinstance(got, Refusal)
        assert got.text.strip() == "part.fillet(name='Round')"
        compile(got.text, '<rename>', 'exec')

    def test_a_multi_line_call_with_no_arguments_parses(self):
        got = apply_rename('part.fillet(\n)\n', 'Fillet1', 'Round')
        assert not isinstance(got, Refusal)
        compile(got.text, '<rename>', 'exec')
        assert "name='Round'" in got.text

    def test_a_crlf_file_is_written_back_as_crlf(self):
        source = (
            "part.fillet(\r\n"
            "    'Boss.top',\r\n"
            "    radius=2.0 * mm\r\n"
            ")\r\n"
        )
        got = apply_rename(source, 'Fillet1', 'Round')
        assert not isinstance(got, Refusal)
        assert "name='Round'" in got.text
        assert '\n' not in got.text.replace('\r\n', '')
        assert got.text.count('\r\n') == source.count('\r\n') + 1
        compile(got.text, '<rename>', 'exec')

    def test_an_unparseable_rewrite_is_a_refusal(self):
        got = _parsed_edit('part.fillet()\n', 'part.fillet(\n', 1, 'nope')
        assert isinstance(got, Refusal)
        assert got.message == (
            'Renaming this feature would make the file invalid.')


class TestAPositionalSketchName:

    def test_sketch_s1_first_is_renamed(self):
        source = (
            "@part.sketch('S1', part.XY_plane)\n"
            'def profile(sk):\n'
            '    return sk\n'
        )
        got = apply_rename(source, 'S1', 'S2')
        assert not isinstance(got, Refusal)
        assert "sketch('S2', part.XY_plane)" in got.text
        assert 'S1' not in got.text

    def test_sketch_plane_then_name_is_renamed(self):
        source = (
            "@part.sketch(part.XY_plane, 'S1')\n"
            'def profile(sk):\n'
            '    return sk\n'
        )
        got = apply_rename(source, 'S1', 'S2')
        assert not isinstance(got, Refusal)
        assert "sketch(part.XY_plane, 'S2')" in got.text
        assert 'S1' not in got.text


class TestThePaletteListsRename:

    def test_rename_feature_is_a_catalog_row(self):
        keys = [cmd.key for cmd in PALETTE_COMMANDS]
        assert 'rename_feature' in keys
        assert keys.index('edit_feature') < keys.index('rename_feature')
