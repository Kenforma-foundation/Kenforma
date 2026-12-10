"""
tests/test_ui_feature_edit.py
=============================
Rewrite one existing ``part.hole``, ``part.extrude`` /
``part.cut_extrude``, ``part.fillet``, ``part.revolve``,
``part.chamfer``, ``part.loft``, ``part.draft``, ``part.shell``,
``part.thicken``, ``part.offset_face``, ``part.delete_face``,
``part.sweep``, ``part.mirror``, ``part.pattern_linear``, or
``part.pattern_circular`` call. Cloud tier.

No Qt. The dialog is tested in ``test_ui_feature_edit_dialog.py``; the
window wiring in ``test_ui_feature_edit_wiring.py``. What is here is
the finding, the keyword rewrite, and the refusals — open → edit →
write-back, without a display.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.ui.feature_edit import (
    ChamferEdit,
    DraftEdit,
    ExtrudeEdit,
    FilletEdit,
    HoleEdit,
    LoftEdit,
    MirrorEdit,
    PatternCircularEdit,
    PatternLinearEdit,
    RevolveEdit,
    ShellEdit,
    SweepEdit,
    _convert_to_unit,
    _format_override_literal,
    apply_edit,
    chamfer_edit_from_feature,
    chamfer_edit_from_source,
    draft_edit_from_feature,
    draft_edit_from_source,
    edit_action_label,
    edit_from_source,
    editable_kind,
    extrude_edit_from_feature,
    extrude_edit_from_source,
    fillet_edit_from_feature,
    fillet_edit_from_source,
    format_draft_direction,
    format_draft_faces,
    format_draft_neutral,
    format_loft_guides,
    format_loft_sections,
    format_mirror_plane,
    format_pattern_angle,
    format_pattern_axis,
    format_pattern_count,
    format_pattern_direction,
    format_pattern_seed,
    format_rounding_selector,
    hole_edit_from_feature,
    hole_edit_from_source,
    is_editable_feature,
    LOFT_NEED_TWO_SECTIONS,
    loft_edit_from_feature,
    loft_edit_from_source,
    loft_edit_title,
    loft_unknown_section_message,
    parse_loft_sections,
    mirror_edit_from_feature,
    mirror_edit_from_source,
    pattern_circular_edit_from_feature,
    pattern_circular_edit_from_source,
    pattern_linear_edit_from_feature,
    pattern_linear_edit_from_source,
    format_revolve_axis,
    format_revolve_sketch,
    format_shell_face_thickness,
    format_shell_openings,
    format_sweep_end,
    format_sweep_spine,
    format_sweep_start,
    revolve_edit_from_feature,
    revolve_edit_from_source,
    shell_edit_from_feature,
    shell_edit_from_source,
    sweep_edit_from_feature,
    sweep_edit_from_source,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit

HOLE_PLATE = Path(__file__).parent.parent / 'examples' / 'hole_plate.kenforma'

NAMED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.hole(
    plane=part.plane_from_face('Slab.top'),
    center=(20.0 * mm, 20.0 * mm),
    kind='simple',
    size='M8',
    through=True,
    name='Clearance',
)
'''

PLACED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.hole(
    plane=part.plane_from_face('Slab.top'),
    center=(0.0 * mm, 0.0 * mm),
    kind='simple',
    size='M8',
    through=True,
)
'''

VARIABLE_PLANE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
top_face = part.offset_plane(part.XY_plane, offset=8.0 * mm)
part.hole(
    plane=top_face,
    center=(20.0 * mm, 20.0 * mm),
    kind='simple',
    size='M8',
    through=True,
    name='Clearance',
)
'''

NAMED_EXTRUDE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.extrude(profile, depth=12.0 * mm, name='Boss1')
'''

NAMED_CUT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.cut_extrude(hole, depth=8.0 * mm, name='Cut1')
'''

LENGTH_KEYWORD = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.extrude(profile, length=12.0 * mm, name='Boss1')
'''

POSITIONAL = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.extrude(profile, 12.0 * mm, name='Boss1')
'''

ASSIGNED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
Boss1 = part.extrude(profile, depth=12.0 * mm)
'''

COMPUTED_DEPTH = '''\
from kenforma.units import mm
from kenforma.part import Part

THICK = 12.0 * mm
part = Part(name='plate')
part.extrude(profile, depth=THICK, name='Boss1')
'''

VANE = Path(__file__).parent.parent / 'examples' / 'transparency_inner.kenforma'


def _feat(name='Clearance', **params):
    defaults = dict(hole_kind='simple', hole_size='M8', hole_through=True)
    defaults.update(params)
    return SimpleNamespace(name=name, kind='cut_extrude', params=defaults)


def _edit(source=NAMED, **kwargs):
    current = hole_edit_from_source(source, kwargs.pop('name', 'Clearance'))
    assert isinstance(current, HoleEdit), current
    fields = dict(
        name=current.name,
        kind=current.kind,
        size=current.size,
        through=current.through,
        depth=current.depth,
        thread=current.thread,
        hand=current.hand,
        face=current.face,
        fit=current.fit,
        center=current.center,
    )
    fields.update(kwargs)
    got = apply_edit(source, HoleEdit(**fields))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestWhichFeatures:

    def test_a_stamped_hole_is_editable(self):
        assert editable_kind(_feat()) == 'hole'
        assert is_editable_feature(_feat())
        assert edit_action_label(_feat()) == 'Edit hole "Clearance"…'

    def test_a_plain_extrude_is_editable(self):
        boss = SimpleNamespace(name='Boss1', kind='extrude',
                               params={'depth_si': 0.012})
        assert editable_kind(boss) == 'extrude'
        assert is_editable_feature(boss)
        assert edit_action_label(boss) == 'Edit extrude "Boss1"…'

    def test_a_cut_extrude_is_editable(self):
        cut = SimpleNamespace(name='Cut1', kind='cut_extrude',
                              params={'depth_si': 0.008})
        assert editable_kind(cut) == 'extrude'
        assert is_editable_feature(cut)
        assert edit_action_label(cut) == 'Edit cut "Cut1"…'

    def test_a_fillet_is_editable(self):
        fillet = SimpleNamespace(name='Round1', kind='fillet',
                                 params={'radius_si': 0.001})
        assert editable_kind(fillet) == 'fillet'
        assert is_editable_feature(fillet)
        assert edit_action_label(fillet) == 'Edit fillet "Round1"…'

    def test_a_revolve_is_editable(self):
        hub = SimpleNamespace(name='Hub', kind='revolve',
                              params={'angle_deg': 360.0})
        assert editable_kind(hub) == 'revolve'
        assert is_editable_feature(hub)
        assert edit_action_label(hub) == 'Edit revolve "Hub"…'

    def test_a_cut_revolve_is_editable(self):
        bore = SimpleNamespace(name='Bore', kind='revolve',
                               params={'angle_deg': 360.0, 'hollow': True})
        assert editable_kind(bore) == 'revolve'
        assert edit_action_label(bore) == 'Edit cut revolve "Bore"…'

    def test_a_chamfer_is_editable(self):
        chamfer = SimpleNamespace(name='Break1', kind='chamfer',
                                  params={'distance_si': 0.001})
        assert editable_kind(chamfer) == 'chamfer'
        assert is_editable_feature(chamfer)
        assert edit_action_label(chamfer) == 'Edit chamfer "Break1"…'

    def test_a_loft_is_editable(self):
        loft = SimpleNamespace(name='Duct', kind='loft',
                               params={'sketches': ['inlet', 'outlet']})
        assert editable_kind(loft) == 'loft'
        assert is_editable_feature(loft)
        assert edit_action_label(loft) == 'Edit loft "Duct"…'

    def test_a_cut_loft_is_editable(self):
        loft = SimpleNamespace(
            name='Bore', kind='loft', method='cut_loft',
            params={'sketches': ['square', 'circle'], 'hollow': True})
        assert editable_kind(loft) == 'loft'
        assert is_editable_feature(loft)
        assert edit_action_label(loft) == 'Edit cut loft "Bore"…'
        assert loft_edit_title(loft_edit_from_feature(loft)) == (
            'Edit Cut Loft: Bore')

    def test_loft_edit_title_uses_kind_and_name(self):
        assert loft_edit_title(LoftEdit(name='Duct')) == 'Edit Loft: Duct'
        assert loft_edit_title(
            LoftEdit(name='Bore', call_kind='cut_loft')) == 'Edit Cut Loft: Bore'

    def test_parse_loft_sections_refuses_invalid_text(self):
        assert parse_loft_sections('inlet, outlet') == ('inlet', 'outlet')
        assert parse_loft_sections("'square', \"circle\"") == (
            'square', 'circle')
        got = parse_loft_sections('start end')
        assert isinstance(got, Refusal)
        assert 'not a sketch name' in str(got)

    def test_parse_loft_sections_refuses_one_section(self):
        got = parse_loft_sections('inlet')
        assert isinstance(got, Refusal)
        assert str(got) == LOFT_NEED_TWO_SECTIONS

    def test_parse_loft_sections_refuses_an_unknown_name(self):
        sketches = ('inlet', 'outlet')
        got = parse_loft_sections('foo, bar', sketches=sketches)
        assert isinstance(got, Refusal)
        assert str(got) == loft_unknown_section_message('foo', sketches)
        assert str(got) == (
            "'foo' is not a sketch. Sketches that exist: inlet, outlet.")

    def test_a_draft_is_editable(self):
        taper = SimpleNamespace(name='Taper', kind='draft',
                                params={'angle_si': 0.087266})
        assert editable_kind(taper) == 'draft'
        assert is_editable_feature(taper)
        assert edit_action_label(taper) == 'Edit draft "Taper"…'

    def test_a_shell_is_editable(self):
        shell = SimpleNamespace(name='Skin', kind='shell',
                                params={'thickness_si': 0.002})
        assert editable_kind(shell) == 'shell'
        assert is_editable_feature(shell)
        assert edit_action_label(shell) == 'Edit shell "Skin"…'

    def test_a_thicken_is_editable(self):
        coat = SimpleNamespace(name='Coat', kind='thicken',
                               params={'thickness_si': 0.002})
        assert editable_kind(coat) == 'thicken'
        assert is_editable_feature(coat)
        assert edit_action_label(coat) == 'Edit thicken "Coat"…'

    def test_an_offset_face_is_editable(self):
        raise_ = SimpleNamespace(name='Raise', kind='offset_face',
                                 params={'distance_si': 0.002})
        assert editable_kind(raise_) == 'offset_face'
        assert is_editable_feature(raise_)
        assert edit_action_label(raise_) == 'Edit offset face "Raise"…'

    def test_a_delete_face_is_editable(self):
        heal = SimpleNamespace(name='Heal', kind='delete_face',
                               params={'faces': ['Boss.top']})
        assert editable_kind(heal) == 'delete_face'
        assert is_editable_feature(heal)
        assert edit_action_label(heal) == 'Edit delete face "Heal"…'

    def test_a_sweep_is_editable(self):
        sweep = SimpleNamespace(name='Rail1', kind='sweep',
                                params={'length_si': 0.012})
        assert editable_kind(sweep) == 'sweep'
        assert is_editable_feature(sweep)
        assert edit_action_label(sweep) == 'Edit sweep "Rail1"…'

    def test_a_cut_sweep_is_editable(self):
        bore = SimpleNamespace(name='Bore', kind='sweep',
                               params={'length_si': 0.012, 'hollow': True})
        assert editable_kind(bore) == 'sweep'
        assert edit_action_label(bore) == 'Edit cut sweep "Bore"…'

    def test_a_mirror_is_editable(self):
        flip = SimpleNamespace(name='Flip1', kind='mirror',
                               params={'feature': 'Boss1',
                                       'plane': 'part.YZ_plane'})
        assert editable_kind(flip) == 'mirror'
        assert is_editable_feature(flip)
        assert edit_action_label(flip) == 'Edit mirror "Flip1"…'

    def test_a_linear_pattern_is_editable(self):
        row = SimpleNamespace(name='HolePattern', kind='pattern_linear',
                              params={'spacing_si': 0.020, 'count': 4,
                                      'feature': 'Cut1', 'direction': '+X'})
        assert editable_kind(row) == 'pattern_linear'
        assert is_editable_feature(row)
        assert edit_action_label(row) == 'Edit pattern "HolePattern"…'

    def test_a_circular_pattern_is_editable(self):
        ring = SimpleNamespace(name='BoltPattern', kind='pattern_circular',
                               params={'count': 6, 'feature': 'BoltCut',
                                       'axis': 'Z'})
        assert editable_kind(ring) == 'pattern_circular'
        assert is_editable_feature(ring)
        assert edit_action_label(ring) == 'Edit circular pattern "BoltPattern"…'

    def test_a_rib_is_editable(self):
        gusset = SimpleNamespace(name='Gusset', kind='rib',
                                 params={'thickness_si': 0.004,
                                         'thickness_side': 'midplane',
                                         'direction': 'parallel'})
        assert editable_kind(gusset) == 'rib'
        assert is_editable_feature(gusset)
        assert edit_action_label(gusset) == 'Edit rib "Gusset"…'

    def test_a_wizard_hole_still_wins_over_cut_extrude(self):
        hole = _feat()
        assert hole.kind == 'cut_extrude'
        assert editable_kind(hole) == 'hole'
        assert edit_action_label(hole) == 'Edit hole "Clearance"…'


class TestReadTheCall:

    def test_it_reads_kind_size_and_the_face(self):
        got = hole_edit_from_source(NAMED, 'Clearance')
        assert isinstance(got, HoleEdit)
        assert got.kind == 'simple'
        assert got.size == 'M8'
        assert got.through is True
        assert got.hand == 'right'
        assert got.face == 'Slab.top'

    def test_it_reads_hand_left(self):
        source = NAMED.replace("through=True,", "through=True,\n    hand='left',")
        got = hole_edit_from_source(source, 'Clearance')
        assert isinstance(got, HoleEdit)
        assert got.hand == 'left'

    def test_it_reads_left_handed_true(self):
        source = NAMED.replace(
            "through=True,", "through=True,\n    left_handed=True,")
        got = hole_edit_from_source(source, 'Clearance')
        assert got.hand == 'left'

    def test_a_place_hole_call_matches_the_auto_name(self):
        # A bare hole takes _auto_name('Hole_M8'), which is Hole_M81.
        got = hole_edit_from_source(PLACED, 'Hole_M81')
        assert isinstance(got, HoleEdit)
        assert got.size == 'M8'

    def test_stamps_fill_in_when_the_call_is_missing(self):
        got = hole_edit_from_source(
            'part = Part()\n', 'Clearance',
            _feat(hole_kind='tapped', hole_size='M6', hole_through=False,
                  hole_depth_si=0.012))
        assert isinstance(got, HoleEdit)
        assert got.kind == 'tapped'
        assert got.size == 'M6'
        assert got.through is False
        assert got.depth == 12.0
        assert got.hand == 'right'

    def test_stamps_fill_in_thread_hand(self):
        got = hole_edit_from_source(
            'part = Part()\n', 'Clearance',
            _feat(hole_kind='tapped', hole_size='M6', thread_hand='left'))
        assert isinstance(got, HoleEdit)
        assert got.hand == 'left'

    def test_hole_edit_from_feature_converts_si_depth(self):
        got = hole_edit_from_feature(
            _feat(hole_through=False, hole_depth_si=0.006), unit='mm')
        assert got.depth == 6.0


class TestWriteBack:

    def test_fit_and_center_round_trip(self):
        source = NAMED.replace(
            "size='M8',",
            "size='M8',\n    fit='coarse',\n    center=(4.0 * mm, 2.0 * mm),")
        got = _edit(source, center=(6.0, 1.0))
        assert "fit='coarse'" in got.text
        assert 'center=(6.0 * mm, 1.0 * mm)' in got.text

    def test_an_omitted_fit_stays_omitted(self):
        got = _edit(size='M6')
        assert 'fit=' not in got.text

    def test_a_computed_fit_is_refused(self):
        source = NAMED.replace(
            "size='M8',", "size='M8',\n    fit=chosen,")
        current = hole_edit_from_source(source, 'Clearance')
        got = apply_edit(source, current)
        assert isinstance(got, Refusal)
        assert 'fit=' in str(got)

    def test_an_explicit_medium_or_normal_fit_stays(self):
        medium = NAMED.replace(
            "size='M8',", "size='M8',\n    fit='medium',")
        assert "fit='medium'" in _edit(medium).text
        normal = NAMED.replace(
            "size='M8',", "size='1/2-13',\n    fit='normal',")
        assert "fit='normal'" in _edit(normal).text

    def test_a_wrong_standard_fit_is_refused(self):
        source = NAMED.replace(
            "size='M8',", "size='M8',\n    fit='close',")
        current = hole_edit_from_source(source, 'Clearance')
        got = apply_edit(source, current)
        assert isinstance(got, Refusal)
        assert 'ISO' in str(got)
        switched = NAMED.replace(
            "size='M8',", "size='M8',\n    fit='coarse',")
        current = hole_edit_from_source(switched, 'Clearance')
        asked = HoleEdit(
            name=current.name, kind=current.kind, size='1/4-20',
            through=current.through, depth=current.depth,
            thread=current.thread, hand=current.hand,
            face=current.face, fit='coarse', center=current.center,
        )
        got = apply_edit(switched, asked)
        assert isinstance(got, Refusal)
        assert 'UN' in str(got)

    def test_tapped_drops_fit(self):
        source = NAMED.replace(
            "size='M8',", "size='M8',\n    fit='coarse',")
        got = _edit(source, kind='tapped', fit='coarse')
        assert "kind='tapped'" in got.text
        assert 'fit=' not in got.text

    def test_it_rewrites_size_on_a_named_hole(self):
        got = _edit(size='M6')
        assert "size='M6'" in got.text
        assert "size='M8'" not in got.text
        assert "name='Clearance'" in got.text
        assert "plane_from_face('Slab.top')" in got.text
        assert 'Edited Clearance: simple M6' in got.summary

    def test_it_rewrites_kind(self):
        got = _edit(kind='tapped')
        assert "kind='tapped'" in got.text
        assert "kind='simple'" not in got.text
        assert "hand='right'" in got.text

    def test_it_rewrites_hand_left(self):
        got = _edit(kind='tapped', hand='left')
        assert "hand='left'" in got.text
        assert "kind='tapped'" in got.text

    def test_it_rewrites_an_existing_hand(self):
        source = NAMED.replace(
            "through=True,", "through=True,\n    hand='right',")
        got = _edit(source, hand='left')
        assert "hand='left'" in got.text
        assert "hand='right'" not in got.text

    def test_it_rewrites_left_handed_to_false(self):
        source = NAMED.replace(
            "through=True,", "through=True,\n    left_handed=True,")
        got = _edit(source, hand='right')
        assert 'left_handed=False' in got.text
        assert 'left_handed=True' not in got.text

    def test_blind_adds_a_depth(self):
        got = _edit(through=False, depth=6.0)
        assert 'through=False' in got.text
        assert 'depth=6.0 * mm' in got.text

    def test_a_place_hole_call_gains_name(self):
        got = _edit(PLACED, name='Hole_M81', size='M6')
        assert "name='Hole_M81'" in got.text
        assert "size='M6'" in got.text

    def test_a_variable_plane_stays_put(self):
        got = _edit(VARIABLE_PLANE, size='M10')
        assert 'plane=top_face' in got.text
        assert "size='M10'" in got.text
        assert 'plane_from_face' not in got.text.split('part.hole(')[1]

    def test_the_shipped_plate_rewrites_one_hole(self):
        source = HOLE_PLATE.read_text(encoding='utf-8')
        got = _edit(source, name='Clearance', size='M10')
        assert "name    = 'Clearance'" in got.text \
            or "name='Clearance'" in got.text
        assert got.text.count("size    = 'M8'") + got.text.count("size='M8'") \
            == 1  # the tap keeps M8
        assert "size    = 'M10'" in got.text or "size='M10'" in got.text


class TestRefusals:

    def test_no_call(self):
        got = apply_edit('part = Part()\n', HoleEdit(name='Clearance'))
        assert isinstance(got, Refusal)
        assert 'No call' in str(got)

    def test_unparseable(self):
        got = apply_edit('def (\n', HoleEdit(name='Clearance'))
        assert isinstance(got, Refusal)

    def test_computed_size_is_refused(self):
        source = NAMED.replace("size='M8'", "size=CHART")
        got = apply_edit(source, HoleEdit(name='Clearance', size='M6'))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)

    def test_computed_hand_is_refused(self):
        source = NAMED.replace("through=True,", "through=True,\n    hand=SIDE,")
        got = apply_edit(source, HoleEdit(name='Clearance', hand='left'))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)

    def test_blind_without_depth_is_refused(self):
        got = apply_edit(NAMED, HoleEdit(
            name='Clearance', through=False, depth=None))
        assert isinstance(got, Refusal)
        assert 'depth' in str(got)

    def test_two_calls_with_the_same_name(self):
        source = NAMED + NAMED[NAMED.index('part.hole'):]
        got = apply_edit(source, HoleEdit(name='Clearance', size='M6'))
        assert isinstance(got, Refusal)
        assert 'more than once' in str(got)


def _extrude_feat(name='Boss1', kind='extrude', **params):
    defaults = dict(depth_si=0.012)
    defaults.update(params)
    return SimpleNamespace(name=name, kind=kind, params=defaults)


def _extrude(source=NAMED_EXTRUDE, **kwargs):
    current = extrude_edit_from_source(source, kwargs.pop('name', 'Boss1'))
    assert isinstance(current, ExtrudeEdit), current
    fields = dict(
        name=current.name,
        depth=current.depth,
        call_kind=current.call_kind,
        length_keyword=current.length_keyword,
    )
    fields.update(kwargs)
    got = apply_edit(source, ExtrudeEdit(**fields))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestReadTheExtrude:

    def test_it_reads_depth_and_the_kind(self):
        got = extrude_edit_from_source(NAMED_EXTRUDE, 'Boss1')
        assert isinstance(got, ExtrudeEdit)
        assert got.depth == 12.0
        assert got.call_kind == 'extrude'
        assert got.length_keyword == 'depth'

    def test_it_reads_a_cut(self):
        got = extrude_edit_from_source(NAMED_CUT, 'Cut1')
        assert isinstance(got, ExtrudeEdit)
        assert got.depth == 8.0
        assert got.call_kind == 'cut_extrude'

    def test_it_reads_length_as_the_depth(self):
        got = extrude_edit_from_source(LENGTH_KEYWORD, 'Boss1')
        assert isinstance(got, ExtrudeEdit)
        assert got.depth == 12.0
        assert got.length_keyword == 'length'

    def test_it_reads_a_positional_depth(self):
        got = extrude_edit_from_source(POSITIONAL, 'Boss1')
        assert isinstance(got, ExtrudeEdit)
        assert got.depth == 12.0

    def test_an_assignment_matches_the_variable(self):
        got = extrude_edit_from_source(ASSIGNED, 'Boss1')
        assert isinstance(got, ExtrudeEdit)
        assert got.depth == 12.0

    def test_stamps_fill_in_when_the_call_is_missing(self):
        got = extrude_edit_from_source(
            'part = Part()\n', 'Boss1',
            _extrude_feat(depth_si=0.020))
        assert isinstance(got, ExtrudeEdit)
        assert got.depth == 20.0

    def test_extrude_edit_from_feature_converts_si_depth(self):
        got = extrude_edit_from_feature(
            _extrude_feat(depth_si=0.006), unit='mm')
        assert got.depth == 6.0

    def test_edit_from_source_picks_the_extrude(self):
        got = edit_from_source(NAMED_EXTRUDE, 'Boss1')
        assert isinstance(got, ExtrudeEdit)
        assert got.depth == 12.0

    def test_edit_from_source_picks_the_hole(self):
        got = edit_from_source(NAMED, 'Clearance')
        assert isinstance(got, HoleEdit)
        assert got.size == 'M8'


class TestWriteExtrudeDepth:

    def test_it_rewrites_depth_on_a_named_extrude(self):
        got = _extrude(depth=20.0)
        assert 'depth=20.0 * mm' in got.text
        assert 'depth=12.0 * mm' not in got.text
        assert "name='Boss1'" in got.text
        assert 'part.extrude(profile' in got.text
        assert 'Edited Boss1: extrude 20.0 mm' in got.summary

    def test_it_rewrites_a_cut(self):
        got = _extrude(NAMED_CUT, name='Cut1', depth=4.0)
        assert 'depth=4.0 * mm' in got.text
        assert 'depth=8.0 * mm' not in got.text
        assert 'part.cut_extrude' in got.text
        assert 'Edited Cut1: cut_extrude 4.0 mm' in got.summary

    def test_it_rewrites_length(self):
        got = _extrude(LENGTH_KEYWORD, depth=20.0)
        assert 'length=20.0 * mm' in got.text
        assert 'length=12.0 * mm' not in got.text
        assert 'depth=' not in got.text

    def test_it_rewrites_a_positional_depth(self):
        got = _extrude(POSITIONAL, depth=20.0)
        assert 'part.extrude(profile, 20.0 * mm, name=' in got.text
        assert '12.0 * mm' not in got.text

    def test_a_missing_depth_is_inserted(self):
        source = NAMED_EXTRUDE.replace('depth=12.0 * mm, ', '')
        got = apply_edit(source, ExtrudeEdit(name='Boss1', depth=20.0))
        assert isinstance(got, SourceEdit), got
        assert 'depth=20.0 * mm' in got.text

    def test_the_sketch_stays_put(self):
        got = _extrude(depth=20.0)
        assert 'part.extrude(profile,' in got.text

    def test_the_shipped_vane_rewrites_one_extrude(self):
        source = VANE.read_text(encoding='utf-8')
        got = _extrude(source, name='Vane0', depth=20.0)
        assert 'depth=20.0 * mm' in got.text
        assert 'depth=15 * mm' not in got.text
        assert "name='Vane0'" in got.text


class TestExtrudeRefusals:

    def test_no_call(self):
        got = apply_edit('part = Part()\n', ExtrudeEdit(name='Boss1', depth=20.0))
        assert isinstance(got, Refusal)
        assert 'No call' in str(got)

    def test_computed_depth_is_refused(self):
        got = apply_edit(COMPUTED_DEPTH, ExtrudeEdit(name='Boss1', depth=20.0))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)

    def test_no_depth_is_refused(self):
        got = apply_edit(NAMED_EXTRUDE, ExtrudeEdit(name='Boss1', depth=None))
        assert isinstance(got, Refusal)
        assert 'depth' in str(got)

    def test_two_calls_with_the_same_name(self):
        source = NAMED_EXTRUDE + NAMED_EXTRUDE[NAMED_EXTRUDE.index('part.extrude'):]
        got = apply_edit(source, ExtrudeEdit(name='Boss1', depth=20.0))
        assert isinstance(got, Refusal)
        assert 'more than once' in str(got)


TWO_SIDED_EXTRUDE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.extrude(profile, depth_1=10.0 * mm, depth_2=5.0 * mm, name='Pad')
'''


class TestTwoSidedExtrudeIsNotRewritten:

    def test_from_source_refuses(self):
        got = extrude_edit_from_source(TWO_SIDED_EXTRUDE, 'Pad')
        assert isinstance(got, Refusal)
        assert 'two-sided' in str(got)
        assert 'depth_1' in str(got)

    def test_apply_does_not_insert_depth(self):
        got = apply_edit(TWO_SIDED_EXTRUDE, ExtrudeEdit(name='Pad', depth=20.0))
        assert isinstance(got, Refusal), got
        assert 'two-sided' in str(got)
        assert 'depth=20' not in TWO_SIDED_EXTRUDE
        assert 'depth_1=10.0 * mm' in TWO_SIDED_EXTRUDE
        assert 'depth_2=5.0 * mm' in TWO_SIDED_EXTRUDE

    def test_the_tree_row_is_not_editable(self):
        pad = SimpleNamespace(
            name='Pad', kind='extrude',
            params={'depth_si': 0.015, 'depth_1_si': 0.010, 'depth_2_si': 0.005})
        assert editable_kind(pad) is None
        assert not is_editable_feature(pad)


NAMED_FILLET = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.fillet('Boss1.top', radius=2.0 * mm, name='Round1')
'''

TWO_RADIUS_FILLET = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.fillet('Box.top.edge_0', radius=(1.0 * mm, 3.0 * mm), name='VarRail')
'''

POSITIONAL_TWO_RADIUS = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.fillet('Box.top.edge_0', (1.0 * mm, 3.0 * mm), name='VarRail')
'''

CHAINED_FILLET = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.fillet('Box.top.edge_0', radius=2.0 * mm, tangent_chain=True, name='Rim')
'''

PLACED_FILLET = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.fillet('Boss1.top', radius=2.0 * mm)
'''

POSITIONAL_FILLET = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.fillet('Boss1.top', 2.0 * mm, name='Round1')
'''

ASSIGNED_FILLET = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
Round1 = part.fillet('Boss1.top', radius=2.0 * mm)
'''

EDGES_FILLET = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.fillet(['Box.top.edge_0', 'Box.top.edge_2'], radius=2.0 * mm, name='Round1')
'''

COMPUTED_SELECTOR = '''\
from kenforma.units import mm
from kenforma.part import Part

TARGET = 'Boss1.top'
part = Part(name='plate')
part.fillet(TARGET, radius=2.0 * mm, name='Round1')
'''

COMPUTED_RADIUS = '''\
from kenforma.units import mm
from kenforma.part import Part

EDGE = 2.0 * mm
part = Part(name='plate')
part.fillet('Boss1.top', radius=EDGE, name='Round1')
'''

NAMED_REVOLVE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='hub')
part.revolve(hub_profile, axis=part.axis.Z, angle=360 * degree, name='Hub')
'''

NAMED_CUT_REVOLVE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='hub')
part.cut_revolve(bore_profile, angle=360 * degree, name='Bore')
'''

OMITTED_ANGLE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='hub')
part.revolve(hub_profile, name='Hub')
'''

PLACED_REVOLVE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='hub')
part.revolve(hub_profile, angle=360 * degree)
'''

COMPUTED_ANGLE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

SWEEP = 360 * degree
part = Part(name='hub')
part.revolve(hub_profile, angle=SWEEP, name='Hub')
'''

COMPUTED_SKETCH = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='hub')
part.revolve(make_profile(), axis=part.axis.Z, angle=360 * degree, name='Hub')
'''

AXIS_STRING = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='hub')
part.revolve(hub_profile, axis='Y', angle=360 * degree, name='Hub')
'''

MANIFOLD = Path(__file__).parent.parent / 'examples' / 'sae_manifold.kenforma'


def _fillet_feat(name='Round1', **params):
    defaults = dict(radius_si=0.002)
    defaults.update(params)
    return SimpleNamespace(name=name, kind='fillet', params=defaults)


def _fillet(source=NAMED_FILLET, **kwargs):
    current = fillet_edit_from_source(source, kwargs.pop('name', 'Round1'))
    assert isinstance(current, FilletEdit), current
    fields = dict(name=current.name, radius=current.radius,
                  selector=current.selector)
    fields.update(kwargs)
    got = apply_edit(source, FilletEdit(**fields))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


def _revolve_feat(name='Hub', **params):
    defaults = dict(angle_deg=360.0)
    defaults.update(params)
    return SimpleNamespace(name=name, kind='revolve', params=defaults)


def _revolve(source=NAMED_REVOLVE, **kwargs):
    current = revolve_edit_from_source(source, kwargs.pop('name', 'Hub'))
    assert isinstance(current, RevolveEdit), current
    fields = dict(
        name=current.name,
        angle=current.angle,
        call_kind=current.call_kind,
        angle_unit=current.angle_unit,
        sketch=current.sketch,
        axis=current.axis,
    )
    fields.update(kwargs)
    got = apply_edit(source, RevolveEdit(**fields))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestReadTheFillet:

    def test_it_reads_radius(self):
        got = fillet_edit_from_source(NAMED_FILLET, 'Round1')
        assert isinstance(got, FilletEdit)
        assert got.radius == 2.0
        assert got.selector == ('Boss1.top',)

    def test_it_reads_an_edge_list(self):
        got = fillet_edit_from_source(EDGES_FILLET, 'Round1')
        assert isinstance(got, FilletEdit)
        assert got.selector == ('Box.top.edge_0', 'Box.top.edge_2')

    def test_a_computed_selector_is_empty_chrome(self):
        """The rewrite still leaves it put; the dialog says so."""
        got = fillet_edit_from_source(COMPUTED_SELECTOR, 'Round1')
        assert isinstance(got, FilletEdit)
        assert got.selector == ()
        assert 'stay put' in format_rounding_selector(got.selector)

    def test_a_face_keyword_is_the_same_chrome(self):
        source = NAMED_FILLET.replace(
            "part.fillet('Boss1.top', radius=2.0 * mm, name='Round1')",
            "part.fillet(face='Boss1.top', radius=2.0 * mm, name='Round1')")
        got = fillet_edit_from_source(source, 'Round1')
        assert isinstance(got, FilletEdit)
        assert got.selector == ('Boss1.top',)

    def test_a_place_fillet_matches_the_auto_name(self):
        got = fillet_edit_from_source(PLACED_FILLET, 'Fillet1')
        assert isinstance(got, FilletEdit)
        assert got.radius == 2.0

    def test_it_reads_a_positional_radius(self):
        got = fillet_edit_from_source(POSITIONAL_FILLET, 'Round1')
        assert isinstance(got, FilletEdit)
        assert got.radius == 2.0

    def test_an_assignment_matches_the_variable(self):
        got = fillet_edit_from_source(ASSIGNED_FILLET, 'Round1')
        assert isinstance(got, FilletEdit)
        assert got.radius == 2.0

    def test_stamps_fill_in_when_the_call_is_missing(self):
        got = fillet_edit_from_source(
            'part = Part()\n', 'Round1',
            _fillet_feat(radius_si=0.004, selector='Boss1.top'))
        assert isinstance(got, FilletEdit)
        assert got.radius == 4.0
        assert got.selector == ('Boss1.top',)

    def test_fillet_edit_from_feature_converts_si_radius(self):
        got = fillet_edit_from_feature(
            _fillet_feat(radius_si=0.006, selector='Boss1.top'), unit='mm')
        assert got.radius == 6.0
        assert got.selector == ('Boss1.top',)

    def test_edit_from_source_picks_the_fillet(self):
        got = edit_from_source(NAMED_FILLET, 'Round1')
        assert isinstance(got, FilletEdit)
        assert got.radius == 2.0

    def test_it_reads_both_ends_of_a_two_radius_pair(self):
        got = fillet_edit_from_source(TWO_RADIUS_FILLET, 'VarRail')
        assert isinstance(got, FilletEdit)
        assert got.radius == pytest.approx(1.0)
        assert got.radius_end == pytest.approx(3.0)
        assert got.selector == ('Box.top.edge_0',)

    def test_it_reads_a_positional_two_radius_pair(self):
        got = fillet_edit_from_source(POSITIONAL_TWO_RADIUS, 'VarRail')
        assert got.radius == pytest.approx(1.0)
        assert got.radius_end == pytest.approx(3.0)

    def test_fillet_edit_from_feature_reads_radius_end_si(self):
        got = fillet_edit_from_feature(
            _fillet_feat(
                radius_si=0.001, radius_end_si=0.003,
                selector='Box.top.edge_0'),
            unit='mm')
        assert got.radius == pytest.approx(1.0)
        assert got.radius_end == pytest.approx(3.0)
        assert got.selector == ('Box.top.edge_0',)

    def test_a_constant_stamp_has_no_end_radius(self):
        got = fillet_edit_from_feature(
            _fillet_feat(radius_si=0.002, selector='Boss1.top'), unit='mm')
        assert got.radius == 2.0
        assert got.radius_end is None


class TestRoundingSelectorChrome:

    def test_it_joins_the_names(self):
        assert format_rounding_selector(('a', 'b')) == 'a, b'

    def test_empty_says_stay_put(self):
        assert 'stay put' in format_rounding_selector(())
        assert 'stay put' in format_rounding_selector(None)


class TestRevolveRefsChrome:

    def test_it_names_the_profile(self):
        assert format_revolve_sketch('hub_profile') == 'hub_profile'

    def test_it_names_the_axis(self):
        assert format_revolve_axis('part.axis.Z') == 'part.axis.Z'

    def test_empty_says_stay_put(self):
        assert 'stays put' in format_revolve_sketch('')
        assert 'stays put' in format_revolve_sketch(None)
        assert 'stays put' in format_revolve_axis('')
        assert 'stays put' in format_revolve_axis(None)


class TestWriteFilletRadius:

    def test_it_rewrites_radius_on_a_named_fillet(self):
        got = _fillet(radius=4.0)
        assert 'radius=4.0 * mm' in got.text
        assert 'radius=2.0 * mm' not in got.text
        assert "name='Round1'" in got.text
        assert "part.fillet('Boss1.top'" in got.text
        assert 'Edited Round1: fillet 4.0 mm' in got.summary

    def test_it_rewrites_a_positional_radius(self):
        got = _fillet(POSITIONAL_FILLET, radius=4.0)
        assert "part.fillet('Boss1.top', 4.0 * mm, name=" in got.text
        assert '2.0 * mm' not in got.text

    def test_a_place_fillet_call_stays_bare(self):
        got = _fillet(PLACED_FILLET, name='Fillet1', radius=4.0)
        assert 'name=' not in got.text.split('part.fillet(', 1)[1]
        assert 'radius=4.0 * mm' in got.text

    def test_the_face_stays_put(self):
        got = _fillet(radius=4.0)
        assert "part.fillet('Boss1.top'" in got.text

    def test_the_shipped_manifold_computed_radius_is_refused(self):
        source = MANIFOLD.read_text(encoding='utf-8')
        got = apply_edit(source, FilletEdit(
            name='EdgeBreak', radius=4.0, radius_changed=True))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)
        assert 'EDGE_BREAK' in str(got)

    def test_it_rewrites_both_ends_of_a_two_radius_pair(self):
        got = apply_edit(TWO_RADIUS_FILLET, FilletEdit(
            name='VarRail', radius=2.0, radius_end=4.0,
            radius_changed=True, radius_end_changed=True))
        assert isinstance(got, SourceEdit)
        assert 'radius=(2.0 * mm, 4.0 * mm)' in got.text
        assert '1.0 * mm' not in got.text
        assert 'Edited VarRail: fillet 2.0 mm to 4.0 mm' in got.summary

    def test_it_rewrites_only_the_start_of_a_two_radius_pair(self):
        got = apply_edit(TWO_RADIUS_FILLET, FilletEdit(
            name='VarRail', radius=2.0, radius_end=3.0,
            radius_changed=True, radius_end_changed=False))
        assert 'radius=(2.0 * mm, 3.0 * mm)' in got.text

    def test_it_rewrites_only_the_end_of_a_two_radius_pair(self):
        got = apply_edit(TWO_RADIUS_FILLET, FilletEdit(
            name='VarRail', radius=1.0, radius_end=5.0,
            radius_changed=False, radius_end_changed=True))
        assert 'radius=(1.0 * mm, 5.0 * mm)' in got.text

    def test_clearing_the_end_collapses_to_a_constant(self):
        got = apply_edit(TWO_RADIUS_FILLET, FilletEdit(
            name='VarRail', radius=1.0, radius_end=None,
            radius_changed=False, radius_end_changed=True))
        assert 'radius=1.0 * mm' in got.text
        assert 'radius=(' not in got.text

    def test_equal_ends_collapse_to_a_constant(self):
        got = apply_edit(TWO_RADIUS_FILLET, FilletEdit(
            name='VarRail', radius=2.0, radius_end=2.0,
            radius_changed=True, radius_end_changed=True))
        assert 'radius=2.0 * mm' in got.text
        assert 'radius=(' not in got.text

    def test_a_constant_named_edge_gains_an_end_radius(self):
        source = (
            "from kenforma.units import mm\n"
            "from kenforma.part import Part\n"
            "part = Part(name='plate')\n"
            "part.fillet('Box.top.edge_0', radius=2.0 * mm, name='Rim')\n"
        )
        got = apply_edit(source, FilletEdit(
            name='Rim', radius=1.0, radius_end=3.0,
            radius_changed=True, radius_end_changed=True))
        assert "radius=(1.0 * mm, 3.0 * mm)" in got.text

    def test_adding_an_end_drops_tangent_chain(self):
        got = apply_edit(CHAINED_FILLET, FilletEdit(
            name='Rim', radius=1.0, radius_end=3.0,
            radius_changed=True, radius_end_changed=True,
            tangent_chain=True, chain_changed=False))
        assert 'radius=(1.0 * mm, 3.0 * mm)' in got.text
        assert 'tangent_chain' not in got.text
        assert got.summary == (
            'Edited Rim: fillet 1.0 mm to 3.0 mm (tangent chain is off)')

    def test_a_two_radius_pair_on_a_radius_set_is_refused(self):
        """QA A2 #1: sets= is not a two-radius law."""
        source = (
            "from kenforma.units import mm\n"
            "part.fillet(sets=[(2.0 * mm, ['Box.top.edge_0'])], "
            "name='Rim')\n"
        )
        got = apply_edit(source, FilletEdit(
            name='Rim', radius=2.0, radius_end=3.0,
            radius_changed=False, radius_end_changed=True,
            sets=((2.0, ('Box.top.edge_0',)),),
        ))
        assert got == Refusal(
            'Rim has a radius set, not a two-radius law.',
            'A two-radius pair applies to one named edge, not to a set.')

    def test_an_edited_end_radius_is_kept_when_the_rewrite_is_merged(self):
        """QA A2 #6: the new end survives the radius + drop-chain merge."""
        got = apply_edit(CHAINED_FILLET, FilletEdit(
            name='Rim', radius=1.0, radius_end=3.0,
            radius_changed=True, radius_end_changed=True,
            tangent_chain=True, chain_changed=False))
        assert isinstance(got, SourceEdit)
        assert (
            "part.fillet('Box.top.edge_0', "
            "radius=(1.0 * mm, 3.0 * mm), name='Rim')"
        ) in got.text
        assert '3.0 * mm' in got.text
        assert 'tangent_chain' not in got.text
        assert got.summary == (
            'Edited Rim: fillet 1.0 mm to 3.0 mm (tangent chain is off)')
        # The end is the entered 3, not the start 1 or the old 2.
        assert 'radius=1.0 * mm,' not in got.text
        assert 'radius=2.0 * mm' not in got.text

    def test_an_unchanged_two_radius_pair_stays_byte_identical(self):
        got = apply_edit(TWO_RADIUS_FILLET, FilletEdit(
            name='VarRail', radius=1.0, radius_end=3.0,
            radius_changed=False, radius_end_changed=False))
        assert got.text == TWO_RADIUS_FILLET


class TestFilletRefusals:

    def test_no_call(self):
        got = apply_edit('part = Part()\n', FilletEdit(name='Round1', radius=4.0))
        assert isinstance(got, Refusal)
        assert 'No call' in str(got)

    def test_computed_radius_is_refused(self):
        got = apply_edit(COMPUTED_RADIUS, FilletEdit(
            name='Round1', radius=4.0, radius_changed=True))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)

    def test_no_radius_is_refused(self):
        got = apply_edit(NAMED_FILLET, FilletEdit(name='Round1', radius=None))
        assert isinstance(got, Refusal)
        assert 'radius' in str(got)

    def test_nan_and_inf_radii_are_refused(self):
        import math
        start = Refusal(
            'Round1 has no radius.', 'Give it a radius in mm.')
        end = Refusal(
            'VarRail has no end radius.', 'Give it an end radius in mm.')
        for bad in (math.nan, math.inf, -math.inf):
            got = apply_edit(NAMED_FILLET, FilletEdit(
                name='Round1', radius=bad, radius_changed=True))
            assert got == start
            got = apply_edit(TWO_RADIUS_FILLET, FilletEdit(
                name='VarRail', radius=1.0, radius_end=bad,
                radius_changed=False, radius_end_changed=True))
            assert got == end

    def test_two_calls_with_the_same_name(self):
        source = NAMED_FILLET + NAMED_FILLET[NAMED_FILLET.index('part.fillet'):]
        got = apply_edit(source, FilletEdit(name='Round1', radius=4.0))
        assert isinstance(got, Refusal)
        assert 'more than once' in str(got)


class TestReadTheRevolve:

    def test_it_reads_angle_and_the_kind(self):
        got = revolve_edit_from_source(NAMED_REVOLVE, 'Hub')
        assert isinstance(got, RevolveEdit)
        assert got.angle == 360.0
        assert got.call_kind == 'revolve'
        assert got.angle_unit == 'degree'
        assert got.sketch == 'hub_profile'
        assert got.axis == 'part.axis.Z'

    def test_it_reads_a_cut(self):
        got = revolve_edit_from_source(NAMED_CUT_REVOLVE, 'Bore')
        assert isinstance(got, RevolveEdit)
        assert got.angle == 360.0
        assert got.call_kind == 'cut_revolve'
        assert got.sketch == 'bore_profile'

    def test_a_computed_sketch_is_empty_chrome(self):
        """The rewrite still leaves it put; the dialog says so."""
        got = revolve_edit_from_source(COMPUTED_SKETCH, 'Hub')
        assert isinstance(got, RevolveEdit)
        assert got.sketch == ''
        assert got.axis == 'part.axis.Z'
        assert 'stays put' in format_revolve_sketch(got.sketch)

    def test_a_string_axis_is_the_same_chrome(self):
        got = revolve_edit_from_source(AXIS_STRING, 'Hub')
        assert isinstance(got, RevolveEdit)
        assert got.sketch == 'hub_profile'
        assert got.axis == 'Y'

    def test_an_omitted_angle_is_a_full_turn(self):
        got = revolve_edit_from_source(OMITTED_ANGLE, 'Hub')
        assert isinstance(got, RevolveEdit)
        assert got.angle == 360.0

    def test_a_place_revolve_matches_the_auto_name(self):
        got = revolve_edit_from_source(PLACED_REVOLVE, 'Revolve1')
        assert isinstance(got, RevolveEdit)
        assert got.angle == 360.0

    def test_stamps_fill_in_when_the_call_is_missing(self):
        got = revolve_edit_from_source(
            'part = Part()\n', 'Hub',
            _revolve_feat(angle_deg=180.0, sketch='hub_profile', axis='Z'))
        assert isinstance(got, RevolveEdit)
        assert got.angle == 180.0
        assert got.sketch == 'hub_profile'
        assert got.axis == 'part.axis.Z'

    def test_revolve_edit_from_feature_reads_degrees(self):
        got = revolve_edit_from_feature(
            _revolve_feat(angle_deg=90.0, sketch='hub_profile', axis='X'))
        assert got.angle == 90.0
        assert got.sketch == 'hub_profile'
        assert got.axis == 'part.axis.X'

    def test_a_custom_axis_stamp_is_empty_chrome(self):
        got = revolve_edit_from_feature(
            _revolve_feat(sketch='hub_profile', axis='CUSTOM'))
        assert got.sketch == 'hub_profile'
        assert got.axis == ''
        assert 'stays put' in format_revolve_axis(got.axis)

    def test_an_omitted_axis_fills_from_the_stamp(self):
        got = revolve_edit_from_source(
            OMITTED_ANGLE, 'Hub',
            _revolve_feat(sketch='other', axis='Z'))
        assert got.sketch == 'hub_profile'
        assert got.axis == 'part.axis.Z'

    def test_edit_from_source_picks_the_revolve(self):
        got = edit_from_source(NAMED_REVOLVE, 'Hub')
        assert isinstance(got, RevolveEdit)
        assert got.angle == 360.0
        assert got.sketch == 'hub_profile'


class TestWriteRevolveAngle:

    def test_it_rewrites_angle_on_a_named_revolve(self):
        got = _revolve(angle=180.0)
        assert 'angle=180.0 * degree' in got.text
        assert 'angle=360 * degree' not in got.text
        assert "name='Hub'" in got.text
        assert 'part.revolve(hub_profile' in got.text
        assert 'Edited Hub: revolve 180.0 degree' in got.summary

    def test_it_rewrites_a_cut(self):
        got = _revolve(NAMED_CUT_REVOLVE, name='Bore', angle=90.0)
        assert 'angle=90.0 * degree' in got.text
        assert 'part.cut_revolve' in got.text
        assert 'Edited Bore: cut_revolve 90.0 degree' in got.summary

    def test_an_omitted_angle_is_inserted(self):
        got = _revolve(OMITTED_ANGLE, angle=180.0)
        assert 'angle=180.0 * degree' in got.text
        assert "name='Hub'" in got.text

    def test_a_place_revolve_call_gains_name(self):
        got = _revolve(PLACED_REVOLVE, name='Revolve1', angle=180.0)
        assert "name='Revolve1'" in got.text
        assert 'angle=180.0 * degree' in got.text

    def test_the_sketch_and_axis_stay_put(self):
        got = _revolve(angle=180.0)
        assert 'part.revolve(hub_profile, axis=part.axis.Z' in got.text

    def test_the_shipped_hub_rewrites_one_revolve(self):
        source = VANE.read_text(encoding='utf-8')
        got = _revolve(source, name='Hub', angle=180.0)
        assert 'angle=180.0 * degree' in got.text
        assert 'angle=360 * degree' not in got.text
        assert "name='Hub'" in got.text


class TestRevolveRefusals:

    def test_no_call(self):
        got = apply_edit('part = Part()\n', RevolveEdit(name='Hub', angle=180.0))
        assert isinstance(got, Refusal)
        assert 'No call' in str(got)

    def test_computed_angle_is_refused(self):
        got = apply_edit(COMPUTED_ANGLE, RevolveEdit(name='Hub', angle=180.0))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)

    def test_no_angle_is_refused(self):
        got = apply_edit(NAMED_REVOLVE, RevolveEdit(name='Hub', angle=None))
        assert isinstance(got, Refusal)
        assert 'angle' in str(got)

    def test_two_calls_with_the_same_name(self):
        source = NAMED_REVOLVE + NAMED_REVOLVE[NAMED_REVOLVE.index('part.revolve'):]
        got = apply_edit(source, RevolveEdit(name='Hub', angle=180.0))
        assert isinstance(got, Refusal)
        assert 'more than once' in str(got)


NAMED_CHAMFER = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.chamfer('Boss1.top', distance=1.0 * mm, name='Break1')
'''

PLACED_CHAMFER = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.chamfer('Boss1.top', distance=1.0 * mm)
'''

POSITIONAL_CHAMFER = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.chamfer('Boss1.top', 1.0 * mm, name='Break1')
'''

ASSIGNED_CHAMFER = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
Break1 = part.chamfer('Boss1.top', distance=1.0 * mm)
'''

EDGES_CHAMFER = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.chamfer(['Box.top.edge_0', 'Box.top.edge_2'], distance=0.5 * mm, name='Break1')
'''

COMPUTED_DISTANCE = '''\
from kenforma.units import mm
from kenforma.part import Part

EDGE = 1.0 * mm
part = Part(name='plate')
part.chamfer('Boss1.top', distance=EDGE, name='Break1')
'''


def _chamfer_feat(name='Break1', **params):
    defaults = dict(distance_si=0.001)
    defaults.update(params)
    return SimpleNamespace(name=name, kind='chamfer', params=defaults)


def _chamfer(source=NAMED_CHAMFER, **kwargs):
    current = chamfer_edit_from_source(source, kwargs.pop('name', 'Break1'))
    assert isinstance(current, ChamferEdit), current
    fields = dict(name=current.name, distance=current.distance,
                  selector=current.selector)
    fields.update(kwargs)
    got = apply_edit(source, ChamferEdit(**fields))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestReadTheChamfer:

    def test_it_reads_distance(self):
        got = chamfer_edit_from_source(NAMED_CHAMFER, 'Break1')
        assert isinstance(got, ChamferEdit)
        assert got.distance == 1.0
        assert got.selector == ('Boss1.top',)

    def test_it_reads_an_edge_list(self):
        got = chamfer_edit_from_source(EDGES_CHAMFER, 'Break1')
        assert isinstance(got, ChamferEdit)
        assert got.selector == ('Box.top.edge_0', 'Box.top.edge_2')

    def test_a_place_chamfer_matches_the_auto_name(self):
        got = chamfer_edit_from_source(PLACED_CHAMFER, 'Chamfer1')
        assert isinstance(got, ChamferEdit)
        assert got.distance == 1.0

    def test_it_reads_a_positional_distance(self):
        got = chamfer_edit_from_source(POSITIONAL_CHAMFER, 'Break1')
        assert isinstance(got, ChamferEdit)
        assert got.distance == 1.0

    def test_an_assignment_matches_the_variable(self):
        got = chamfer_edit_from_source(ASSIGNED_CHAMFER, 'Break1')
        assert isinstance(got, ChamferEdit)
        assert got.distance == 1.0

    def test_stamps_fill_in_when_the_call_is_missing(self):
        got = chamfer_edit_from_source(
            'part = Part()\n', 'Break1',
            _chamfer_feat(distance_si=0.004, selectors=['Box.top.edge_0']))
        assert isinstance(got, ChamferEdit)
        assert got.distance == 4.0
        assert got.selector == ('Box.top.edge_0',)

    def test_chamfer_edit_from_feature_converts_si_distance(self):
        got = chamfer_edit_from_feature(
            _chamfer_feat(distance_si=0.006, selector='Boss1.top'), unit='mm')
        assert got.distance == 6.0
        assert got.selector == ('Boss1.top',)

    def test_edit_from_source_picks_the_chamfer(self):
        got = edit_from_source(NAMED_CHAMFER, 'Break1')
        assert isinstance(got, ChamferEdit)
        assert got.distance == 1.0


class TestWriteChamferDistance:

    def test_it_rewrites_distance_on_a_named_chamfer(self):
        got = _chamfer(distance=2.0)
        assert 'distance=2.0 * mm' in got.text
        assert 'distance=1.0 * mm' not in got.text
        assert "name='Break1'" in got.text
        assert "part.chamfer('Boss1.top'" in got.text
        assert 'Edited Break1: chamfer 2.0 mm' in got.summary

    def test_it_rewrites_a_positional_distance(self):
        got = _chamfer(POSITIONAL_CHAMFER, distance=2.0)
        assert "part.chamfer('Boss1.top', 2.0 * mm, name=" in got.text
        assert '1.0 * mm' not in got.text

    def test_a_place_chamfer_call_stays_bare(self):
        got = _chamfer(PLACED_CHAMFER, name='Chamfer1', distance=2.0)
        assert 'name=' not in got.text.split('part.chamfer(', 1)[1]
        assert 'distance=2.0 * mm' in got.text

    def test_the_face_stays_put(self):
        got = _chamfer(distance=2.0)
        assert "part.chamfer('Boss1.top'" in got.text

    def test_the_edges_stay_put(self):
        got = _chamfer(EDGES_CHAMFER, distance=2.0)
        assert "['Box.top.edge_0', 'Box.top.edge_2']" in got.text
        assert 'distance=2.0 * mm' in got.text
        assert "name='Break1'" in got.text

    def test_an_existing_name_stays_put(self):
        got = _chamfer(distance=2.0)
        assert got.text.count("name='Break1'") == 1


class TestChamferRefusals:

    def test_no_call(self):
        got = apply_edit(
            'part = Part()\n', ChamferEdit(name='Break1', distance=2.0))
        assert isinstance(got, Refusal)
        assert 'No call' in str(got)

    def test_computed_distance_is_refused(self):
        got = apply_edit(
            COMPUTED_DISTANCE, ChamferEdit(
                name='Break1', distance=2.0, distance_changed=True))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)
        assert 'EDGE' in str(got)

    def test_no_distance_is_refused(self):
        got = apply_edit(NAMED_CHAMFER, ChamferEdit(name='Break1', distance=None))
        assert isinstance(got, Refusal)
        assert 'distance' in str(got)

    def test_two_calls_with_the_same_name(self):
        source = NAMED_CHAMFER + NAMED_CHAMFER[NAMED_CHAMFER.index('part.chamfer'):]
        got = apply_edit(source, ChamferEdit(name='Break1', distance=2.0))
        assert isinstance(got, Refusal)
        assert 'more than once' in str(got)


NAMED_LOFT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='duct')
part.loft(inlet, outlet, name='Duct')
'''

PLACED_LOFT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='duct')
part.loft(inlet, outlet)
'''

LIST_LOFT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='duct')
part.loft([inlet, outlet], name='Duct')
'''

ASSIGNED_LOFT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='duct')
Duct = part.loft(inlet, outlet)
'''

GUIDED_LOFT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='duct')
part.loft(inlet, outlet, guides='rail', name='Duct')
'''

COMPUTED_GUIDES = '''\
from kenforma.units import mm
from kenforma.part import Part

RAILS = 'rail'
part = Part(name='duct')
part.loft(inlet, outlet, guides=RAILS, name='Duct')
'''


def _loft_feat(name='Duct', **params):
    defaults = dict(sketches=['inlet', 'outlet'])
    defaults.update(params)
    return SimpleNamespace(name=name, kind='loft', params=defaults)


def _loft(source=NAMED_LOFT, **kwargs):
    current = loft_edit_from_source(source, kwargs.pop('name', 'Duct'))
    assert isinstance(current, LoftEdit), current
    fields = dict(
        name=current.name,
        sketches=current.sketches,
        guides=current.guides,
    )
    fields.update(kwargs)
    got = apply_edit(source, LoftEdit(**fields))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


NAMED_DRAFT = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')
part.draft('Boss.side_0', 5.0 * degree, direction='+Z',
           neutral='Boss.bottom', name='Taper')
'''

KEYWORD_DRAFT = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')
part.draft('Boss.side_0', angle=5.0 * degree, name='Taper')
'''

PLACED_DRAFT = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')
part.draft('Boss.side_0', 5.0 * degree)
'''

ASSIGNED_DRAFT = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')
Taper = part.draft('Boss.side_0', 5.0 * degree)
'''

FACES_DRAFT = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')
part.draft(['Boss.side_0', 'Boss.side_1'], 5.0 * degree, name='Taper')
'''

COMPUTED_DRAFT_ANGLE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

TAPER = 5.0 * degree
part = Part(name='plate')
part.draft('Boss.side_0', TAPER, name='Taper')
'''


def _draft_feat(name='Taper', **params):
    defaults = dict(angle_si=0.08726646259971647)  # 5 degrees
    defaults.update(params)
    return SimpleNamespace(name=name, kind='draft', params=defaults)


def _draft(source=NAMED_DRAFT, **kwargs):
    current = draft_edit_from_source(source, kwargs.pop('name', 'Taper'))
    assert isinstance(current, DraftEdit), current
    fields = dict(
        name=current.name,
        angle=current.angle,
        angle_unit=current.angle_unit,
        faces=current.faces,
        direction=current.direction,
        neutral=current.neutral,
    )
    fields.update(kwargs)
    got = apply_edit(source, DraftEdit(**fields))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestLoftRefsChrome:

    def test_it_joins_the_sections(self):
        assert format_loft_sections(('inlet', 'outlet')) == 'inlet, outlet'

    def test_it_names_a_guide(self):
        assert format_loft_guides(('rail',)) == 'rail'

    def test_empty_says_stay_put(self):
        assert 'stay put' in format_loft_sections(())
        assert 'stay put' in format_loft_sections(None)
        assert 'stay put' in format_loft_guides(())
        assert 'stay put' in format_loft_guides(None)


class TestReadTheLoft:

    def test_it_reads_the_sections(self):
        got = loft_edit_from_source(NAMED_LOFT, 'Duct')
        assert isinstance(got, LoftEdit)
        assert got.sketches == ('inlet', 'outlet')
        assert got.guides == ()
        assert 'stay put' in format_loft_guides(got.guides)

    def test_it_reads_a_guide(self):
        got = loft_edit_from_source(GUIDED_LOFT, 'Duct')
        assert isinstance(got, LoftEdit)
        assert got.sketches == ('inlet', 'outlet')
        assert got.guides == ('rail',)

    def test_a_computed_guide_is_named_chrome(self):
        """The rewrite still leaves it put; the dialog names the ident."""
        got = loft_edit_from_source(COMPUTED_GUIDES, 'Duct')
        assert isinstance(got, LoftEdit)
        assert got.guides == ('RAILS',)
        assert format_loft_guides(got.guides) == 'RAILS'

    def test_a_place_loft_matches_the_auto_name(self):
        got = loft_edit_from_source(PLACED_LOFT, 'Loft1')
        assert isinstance(got, LoftEdit)
        assert got.sketches == ('inlet', 'outlet')

    def test_it_reads_a_list_of_sections(self):
        got = loft_edit_from_source(LIST_LOFT, 'Duct')
        assert isinstance(got, LoftEdit)
        assert got.sketches == ('inlet', 'outlet')

    def test_an_assignment_matches_the_variable(self):
        got = loft_edit_from_source(ASSIGNED_LOFT, 'Duct')
        assert isinstance(got, LoftEdit)

    def test_stamps_fill_in_when_the_call_is_missing(self):
        got = loft_edit_from_source(
            'part = Part()\n', 'Duct',
            _loft_feat(sketches=['a', 'b', 'c'], guides=['rail']))
        assert isinstance(got, LoftEdit)
        assert got.sketches == ('a', 'b', 'c')
        assert got.guides == ('rail',)

    def test_loft_edit_from_feature_reads_sketches(self):
        got = loft_edit_from_feature(_loft_feat())
        assert got.sketches == ('inlet', 'outlet')
        assert got.guides == ()

    def test_edit_from_source_picks_the_loft(self):
        got = edit_from_source(NAMED_LOFT, 'Duct')
        assert isinstance(got, LoftEdit)
        assert got.name == 'Duct'


class TestWriteLoftName:

    def test_a_named_loft_keeps_sections_and_name(self):
        got = _loft()
        assert "name='Duct'" in got.text
        assert 'part.loft(inlet, outlet' in got.text
        assert 'Edited Duct: loft' in got.summary

    def test_a_place_loft_call_gains_name(self):
        got = _loft(PLACED_LOFT, name='Loft1')
        assert "name='Loft1'" in got.text
        assert 'part.loft(inlet, outlet' in got.text

    def test_the_sections_stay_put(self):
        got = _loft()
        assert 'part.loft(inlet, outlet' in got.text

    def test_the_guides_stay_put(self):
        got = _loft(GUIDED_LOFT)
        assert "guides='rail'" in got.text
        assert "name='Duct'" in got.text

    def test_computed_guides_stay_put(self):
        got = _loft(COMPUTED_GUIDES)
        assert 'guides=RAILS' in got.text
        assert "name='Duct'" in got.text

    def test_a_list_of_sections_stays_put(self):
        got = _loft(LIST_LOFT)
        assert 'part.loft([inlet, outlet]' in got.text

    def test_an_edit_rewrites_the_sections(self):
        got = apply_edit(
            NAMED_LOFT,
            LoftEdit(name='Duct', sketches=('start', 'end')))
        assert 'part.loft(start, end' in got.text
        assert "name='Duct'" in got.text


class TestLoftRefusals:

    def test_no_call(self):
        got = apply_edit('part = Part()\n', LoftEdit(name='Duct'))
        assert isinstance(got, Refusal)
        assert 'No call' in str(got)

    def test_two_calls_with_the_same_name(self):
        source = NAMED_LOFT + NAMED_LOFT[NAMED_LOFT.index('part.loft'):]
        got = apply_edit(source, LoftEdit(name='Duct'))
        assert isinstance(got, Refusal)
        assert 'more than once' in str(got)

    def test_one_section_is_refused(self):
        got = apply_edit(
            NAMED_LOFT, LoftEdit(name='Duct', sketches=('inlet',)))
        assert isinstance(got, Refusal)
        assert str(got) == LOFT_NEED_TWO_SECTIONS
        assert 'part.loft(inlet, outlet' in NAMED_LOFT

    def test_an_unknown_section_is_refused(self):
        live = [
            SimpleNamespace(kind='sketch', name='inlet'),
            SimpleNamespace(kind='sketch', name='outlet'),
            SimpleNamespace(kind='loft', name='Duct'),
        ]
        got = apply_edit(
            NAMED_LOFT,
            LoftEdit(name='Duct', sketches=('foo', 'bar')),
            live=live)
        assert isinstance(got, Refusal)
        assert str(got) == loft_unknown_section_message(
            'foo', ('inlet', 'outlet'))
        assert 'part.loft(inlet, outlet' in NAMED_LOFT


class TestDraftRefsChrome:

    def test_it_joins_the_faces(self):
        assert format_draft_faces(('a', 'b')) == 'a, b'

    def test_it_names_the_pull(self):
        assert format_draft_direction('+Z') == '+Z'

    def test_it_names_the_neutral(self):
        assert format_draft_neutral('Boss.bottom') == 'Boss.bottom'

    def test_empty_says_stay_put(self):
        assert 'stay put' in format_draft_faces(())
        assert 'stay put' in format_draft_faces(None)
        assert 'stays put' in format_draft_direction('')
        assert 'stays put' in format_draft_direction(None)
        assert 'stays put' in format_draft_neutral('')
        assert 'stays put' in format_draft_neutral(None)


class TestReadTheDraft:

    def test_it_reads_angle_and_the_faces(self):
        got = draft_edit_from_source(NAMED_DRAFT, 'Taper')
        assert isinstance(got, DraftEdit)
        assert got.angle == 5.0
        assert got.angle_unit == 'degree'
        assert got.faces == ('Boss.side_0',)
        assert got.direction == '+Z'
        assert got.neutral == 'Boss.bottom'

    def test_it_reads_a_keyword_angle(self):
        got = draft_edit_from_source(KEYWORD_DRAFT, 'Taper')
        assert isinstance(got, DraftEdit)
        assert got.angle == 5.0
        assert got.faces == ('Boss.side_0',)
        assert 'stays put' in format_draft_direction(got.direction)
        assert 'stays put' in format_draft_neutral(got.neutral)

    def test_it_reads_a_face_list(self):
        got = draft_edit_from_source(FACES_DRAFT, 'Taper')
        assert isinstance(got, DraftEdit)
        assert got.faces == ('Boss.side_0', 'Boss.side_1')

    def test_a_place_draft_matches_the_auto_name(self):
        got = draft_edit_from_source(PLACED_DRAFT, 'Draft1')
        assert isinstance(got, DraftEdit)
        assert got.angle == 5.0

    def test_an_assignment_matches_the_variable(self):
        got = draft_edit_from_source(ASSIGNED_DRAFT, 'Taper')
        assert isinstance(got, DraftEdit)
        assert got.angle == 5.0

    def test_stamps_fill_in_when_the_call_is_missing(self):
        got = draft_edit_from_source(
            'part = Part()\n', 'Taper',
            _draft_feat(angle_si=0.17453292519943295,  # 10 degrees
                        faces=['Boss.side_0'],
                        direction='+Z',
                        neutral='Boss.bottom'))
        assert isinstance(got, DraftEdit)
        assert got.angle == pytest.approx(10.0)
        assert got.faces == ('Boss.side_0',)
        assert got.direction == '+Z'
        assert got.neutral == 'Boss.bottom'

    def test_draft_edit_from_feature_converts_si_angle(self):
        import math
        got = draft_edit_from_feature(
            _draft_feat(angle_si=math.radians(2.0)))
        assert got.angle == pytest.approx(2.0)

    def test_edit_from_source_picks_the_draft(self):
        got = edit_from_source(NAMED_DRAFT, 'Taper')
        assert isinstance(got, DraftEdit)
        assert got.angle == 5.0


class TestWriteDraftAngle:

    def test_it_rewrites_angle_on_a_named_draft(self):
        got = _draft(angle=2.0)
        assert '2.0 * degree' in got.text
        assert '5.0 * degree' not in got.text
        assert "name='Taper'" in got.text
        assert "part.draft('Boss.side_0'" in got.text
        assert 'Edited Taper: draft 2.0 degree' in got.summary

    def test_it_rewrites_a_keyword_angle(self):
        got = _draft(KEYWORD_DRAFT, angle=2.0)
        assert 'angle=2.0 * degree' in got.text
        assert 'angle=5.0 * degree' not in got.text

    def test_a_place_draft_call_gains_name(self):
        got = _draft(PLACED_DRAFT, name='Draft1', angle=2.0)
        assert "name='Draft1'" in got.text
        assert '2.0 * degree' in got.text

    def test_the_faces_stay_put(self):
        got = _draft(FACES_DRAFT, angle=2.0)
        assert "['Boss.side_0', 'Boss.side_1']" in got.text
        assert "name='Taper'" in got.text

    def test_direction_and_neutral_stay_put(self):
        got = _draft(angle=2.0)
        assert "direction='+Z'" in got.text
        assert "neutral='Boss.bottom'" in got.text

    def test_a_negative_angle_is_written(self):
        got = _draft(angle=-3.0)
        assert '-3.0 * degree' in got.text


class TestDraftRefusals:

    def test_no_call(self):
        got = apply_edit(
            'part = Part()\n', DraftEdit(name='Taper', angle=2.0))
        assert isinstance(got, Refusal)
        assert 'No call' in str(got)

    def test_computed_angle_is_refused(self):
        got = apply_edit(
            COMPUTED_DRAFT_ANGLE, DraftEdit(name='Taper', angle=2.0))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)
        assert 'TAPER' in str(got)

    def test_no_angle_is_refused(self):
        got = apply_edit(NAMED_DRAFT, DraftEdit(name='Taper', angle=None))
        assert isinstance(got, Refusal)
        assert 'angle' in str(got)

    def test_a_right_angle_is_refused(self):
        got = apply_edit(NAMED_DRAFT, DraftEdit(name='Taper', angle=90.0))
        assert isinstance(got, Refusal)
        assert '90' in str(got)

    def test_two_calls_with_the_same_name(self):
        source = NAMED_DRAFT + NAMED_DRAFT[NAMED_DRAFT.index('part.draft'):]
        got = apply_edit(source, DraftEdit(name='Taper', angle=2.0))
        assert isinstance(got, Refusal)
        assert 'more than once' in str(got)


NAMED_SHELL = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.shell(2.0 * mm, openings='Box.top', name='Skin')
'''

PLACED_SHELL = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.shell(2.0 * mm)
'''

KEYWORD_SHELL = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.shell(thickness=2.0 * mm, openings='Box.top', name='Skin')
'''

ASSIGNED_SHELL = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
Skin = part.shell(2.0 * mm, openings='Box.top')
'''

LIST_SHELL = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.shell(2.0 * mm, openings=['Box.top', 'Box.bottom'], name='Skin')
'''

POSITIONAL_OPENINGS = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.shell(2.0 * mm, 'Box.top', name='Skin')
'''

CLOSED_SHELL = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.shell(2.0 * mm, name='Skin')
'''

COMPUTED_THICKNESS = '''\
from kenforma.units import mm
from kenforma.part import Part

WALL = 2.0 * mm
part = Part(name='plate')
part.shell(WALL, openings='Box.top', name='Skin')
'''

COMPUTED_OPENINGS = '''\
from kenforma.units import mm
from kenforma.part import Part

FACES = 'Box.top'
part = Part(name='plate')
part.shell(2.0 * mm, openings=FACES, name='Skin')
'''

OVERRIDE_SHELL = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.shell(
    1.0 * mm, openings='Box.top',
    face_thickness={'Box.bottom': 3.0 * mm}, name='Skin')
'''

COMPUTED_OVERRIDES = '''\
from kenforma.units import mm
from kenforma.part import Part

WALLS = {'Box.bottom': 3.0 * mm}
part = Part(name='plate')
part.shell(1.0 * mm, openings='Box.top', face_thickness=WALLS, name='Skin')
'''

MIXED_MM_INCH = '''\
from kenforma.units import mm, inch
from kenforma.part import Part

part = Part(name='plate')
part.shell(2*mm, openings='Box.top', face_thickness={'Box.bottom': 0.125*inch}, name='Skin')
'''

MIXED_INCH_MM = '''\
from kenforma.units import mm, inch
from kenforma.part import Part

part = Part(name='plate')
part.shell(0.125*inch, openings='Box.top', face_thickness={'Box.bottom': 2*mm}, name='Skin')
'''

MIXED_MM_INCH_MAP = '''\
from kenforma.units import mm, inch
from kenforma.part import Part

part = Part(name='plate')
part.shell(2*mm, openings='Box.top', face_thickness={'Box.bottom': 0.125*inch, 'Box.side_0': 3.0 * mm}, name='Skin')
'''

MIXED_MM_INCH_LIVE = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm

part = Part(
    name='box',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
    return sk

part.extrude(outline, depth=10 * mm, name='Box')
part.shell(2*mm, openings='Box.top', face_thickness={'Box.bottom': 0.125*inch}, name='Skin')
'''

MM_ONLY_SHELL_LIVE = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='box',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
    return sk

part.extrude(outline, depth=10 * mm, name='Box')
part.shell(2*mm, openings='Box.top', name='Skin')
'''

MIXED_INCH_MM_LIVE = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm

part = Part(
    name='box',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
    return sk

part.extrude(outline, depth=10 * mm, name='Box')
part.shell(0.125*inch, openings='Box.top', face_thickness={'Box.bottom': 2*mm}, name='Skin')
'''

OPEN_BOX = Path(__file__).parent.parent / 'examples' / 'open_box.kenforma'


def _shell_feat(name='Skin', **params):
    defaults = dict(thickness_si=0.002)
    defaults.update(params)
    return SimpleNamespace(name=name, kind='shell', params=defaults)


def _shell(source=NAMED_SHELL, **kwargs):
    current = shell_edit_from_source(source, kwargs.pop('name', 'Skin'))
    assert isinstance(current, ShellEdit), current
    fields = dict(
        name=current.name,
        thickness=current.thickness,
        openings=current.openings,
        openings_writable=current.openings_writable,
        face_thickness=current.face_thickness,
        face_thickness_writable=current.face_thickness_writable,
    )
    fields.update(kwargs)
    got = apply_edit(source, ShellEdit(**fields))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestShellOpeningsChrome:

    def test_it_joins_the_names(self):
        assert format_shell_openings(('Box.top', 'Box.bottom')) == (
            'Box.top, Box.bottom')

    def test_empty_says_stay_put(self):
        assert format_shell_openings(()) == '(openings stay put)'
        assert format_shell_openings(None) == '(openings stay put)'

    def test_overrides_show_each_row_unit(self):
        assert format_shell_face_thickness((
            ('Box.bottom', 0.125, 'inch'),
            ('Box.side_0', 3.0, 'mm'),
        )) == 'Box.bottom = 0.125 inch, Box.side_0 = 3 mm'


class TestReadTheShell:

    def test_it_reads_thickness_and_openings(self):
        got = shell_edit_from_source(NAMED_SHELL, 'Skin')
        assert isinstance(got, ShellEdit)
        assert got.thickness == 2.0
        assert got.openings == ('Box.top',)
        assert got.openings_writable is True

    def test_a_place_shell_matches_the_auto_name(self):
        got = shell_edit_from_source(PLACED_SHELL, 'Skin1')
        assert isinstance(got, ShellEdit)
        assert got.thickness == 2.0
        assert got.openings == ()

    def test_it_reads_a_thickness_keyword(self):
        got = shell_edit_from_source(KEYWORD_SHELL, 'Skin')
        assert isinstance(got, ShellEdit)
        assert got.thickness == 2.0

    def test_an_assignment_matches_the_variable(self):
        got = shell_edit_from_source(ASSIGNED_SHELL, 'Skin')
        assert isinstance(got, ShellEdit)
        assert got.thickness == 2.0

    def test_it_reads_a_list_of_openings(self):
        got = shell_edit_from_source(LIST_SHELL, 'Skin')
        assert got.openings == ('Box.top', 'Box.bottom')
        assert got.openings_writable is True

    def test_it_reads_positional_openings(self):
        got = shell_edit_from_source(POSITIONAL_OPENINGS, 'Skin')
        assert got.openings == ('Box.top',)

    def test_computed_openings_are_not_writable(self):
        got = shell_edit_from_source(COMPUTED_OPENINGS, 'Skin')
        assert isinstance(got, ShellEdit)
        assert got.thickness == 2.0
        assert got.openings == ('FACES',)
        assert got.openings_writable is False
        assert format_shell_openings(got.openings) == 'FACES'

    def test_stamps_fill_in_when_the_call_is_missing(self):
        got = shell_edit_from_source(
            'part = Part()\n', 'Skin',
            _shell_feat(thickness_si=0.004, openings=['Box.top']))
        assert isinstance(got, ShellEdit)
        assert got.thickness == 4.0
        assert got.openings == ('Box.top',)

    def test_shell_edit_from_feature_converts_si_thickness(self):
        got = shell_edit_from_feature(
            _shell_feat(thickness_si=0.006), unit='mm')
        assert got.thickness == 6.0

    def test_edit_from_source_picks_the_shell(self):
        got = edit_from_source(NAMED_SHELL, 'Skin')
        assert isinstance(got, ShellEdit)
        assert got.thickness == 2.0

    def test_it_reads_face_thickness(self):
        got = shell_edit_from_source(OVERRIDE_SHELL, 'Skin')
        assert got.face_thickness == (('Box.bottom', 3.0, 'mm'),)
        assert got.face_thickness_writable is True

    def test_computed_face_thickness_is_not_writable(self):
        got = shell_edit_from_source(COMPUTED_OVERRIDES, 'Skin')
        assert got.face_thickness == ()
        assert got.face_thickness_writable is False

    def test_stamps_fill_in_face_thickness(self):
        got = shell_edit_from_source(
            'part = Part()\n', 'Skin',
            _shell_feat(thickness_si=0.001,
                        face_thickness={'Box.bottom': 0.003}))
        assert got.face_thickness == (('Box.bottom', 3.0, 'mm'),)


class TestWriteShellThickness:

    def test_it_rewrites_thickness_on_a_named_shell(self):
        got = _shell(thickness=4.0)
        assert '4.0 * mm' in got.text
        assert '2.0 * mm' not in got.text
        assert "name='Skin'" in got.text
        assert "openings='Box.top'" in got.text
        assert 'Edited Skin: shell 4.0 mm' in got.summary

    def test_it_rewrites_a_thickness_keyword(self):
        got = _shell(KEYWORD_SHELL, thickness=4.0)
        assert 'thickness=4.0 * mm' in got.text
        assert 'thickness=2.0 * mm' not in got.text

    def test_a_place_shell_call_gains_name(self):
        got = _shell(PLACED_SHELL, name='Skin1', thickness=4.0)
        assert "name='Skin1'" in got.text
        assert '4.0 * mm' in got.text

    def test_the_openings_stay_put(self):
        got = _shell(thickness=4.0)
        assert "openings='Box.top'" in got.text

    def test_a_list_of_openings_stays_put(self):
        got = _shell(LIST_SHELL, thickness=4.0)
        assert "['Box.top', 'Box.bottom']" in got.text
        assert '4.0 * mm' in got.text

    def test_it_rewrites_literal_openings(self):
        got = _shell(thickness=2.0, openings=('Box.bottom',))
        assert "openings='Box.bottom'" in got.text
        assert "openings='Box.top'" not in got.text

    def test_it_inserts_openings_on_a_closed_shell(self):
        got = _shell(CLOSED_SHELL, thickness=2.0, openings=('Box.top',))
        assert "openings='Box.top'" in got.text
        assert "name='Skin'" in got.text

    def test_computed_openings_stay_when_thickness_changes(self):
        got = _shell(COMPUTED_OPENINGS, thickness=4.0,
                     openings=(), openings_writable=False)
        assert '4.0 * mm' in got.text
        assert 'openings=FACES' in got.text

    def test_an_existing_name_stays_put(self):
        got = _shell(thickness=4.0)
        assert got.text.count("name='Skin'") == 1

    def test_it_rewrites_face_thickness(self):
        got = _shell(OVERRIDE_SHELL, thickness=1.0,
                     openings=('Box.top',),
                     face_thickness=(('Box.bottom', 4.0),))
        assert "face_thickness={'Box.bottom': 4.0 * mm}" in got.text
        assert '3.0 * mm' not in got.text

    def test_it_adds_face_thickness(self):
        got = _shell(thickness=2.0, openings=('Box.top',),
                     face_thickness=(('Box.bottom', 3.0),))
        assert "face_thickness={'Box.bottom': 3.0 * mm}" in got.text

    def test_it_omits_an_empty_face_thickness_map(self):
        got = _shell(OVERRIDE_SHELL, thickness=1.0,
                     openings=('Box.top',), face_thickness=())
        assert 'face_thickness' not in got.text

    def test_unchanged_rows_keep_their_source_text(self):
        source = MIXED_MM_INCH_MAP
        got = _shell(
            source, thickness=2.0, openings=('Box.top',),
            face_thickness=(
                ('Box.bottom', 0.125, 'inch'),
                ('Box.side_0', 4.0, 'mm'),
            ))
        assert "'Box.bottom': 0.125*inch" in got.text
        assert "'Box.side_0': 4.0 * mm" in got.text


class TestMixedUnitFaceThicknessNoOp:
    """Kernel B1: an unchanged OK must not rewrite a row into the
    default wall's unit. 2*mm + 0.125*inch stays 0.125*inch."""

    def test_mm_plus_inch_ok_is_byte_identical(self):
        source = MIXED_MM_INCH
        current = shell_edit_from_source(source, 'Skin')
        assert current.face_thickness == (('Box.bottom', 0.125, 'inch'),)
        got = apply_edit(source, current)
        assert isinstance(got, SourceEdit), got
        assert got.text == source

    def test_inch_plus_mm_ok_is_byte_identical(self):
        source = MIXED_INCH_MM
        current = shell_edit_from_source(source, 'Skin')
        assert current.face_thickness == (('Box.bottom', 2.0, 'mm'),)
        got = apply_edit(source, current)
        assert isinstance(got, SourceEdit), got
        assert got.text == source

    def test_mm_plus_inch_round_trips_through_part_shell(self):
        from kenforma.units import execute_kenforma_source

        source = MIXED_MM_INCH_LIVE
        current = shell_edit_from_source(source, 'Skin')
        got = apply_edit(source, current)
        assert isinstance(got, SourceEdit), got
        assert got.text == source
        part = execute_kenforma_source(got.text)['part']
        thickness = part.get_feature('Skin').params['face_thickness']
        assert thickness == {'Box.bottom': pytest.approx(0.003175, rel=1e-12)}

    def test_inch_plus_mm_round_trips_through_part_shell(self):
        from kenforma.units import execute_kenforma_source

        source = MIXED_INCH_MM_LIVE
        current = shell_edit_from_source(source, 'Skin')
        got = apply_edit(source, current)
        assert isinstance(got, SourceEdit), got
        assert got.text == source
        part = execute_kenforma_source(got.text)['part']
        thickness = part.get_feature('Skin').params['face_thickness']
        assert thickness == {'Box.bottom': pytest.approx(0.002, rel=1e-12)}


class TestTypedInchOverrideUsesTheFileUnit:
    """mm-only file, type 0.125 inch in Edit Feature, then Run."""

    def test_edit_inch_on_mm_only_file_round_trips(self):
        from kenforma.units import execute_kenforma_source

        got = _shell(
            MM_ONLY_SHELL_LIVE,
            face_thickness=(('Box.bottom', 0.125, 'inch'),))
        assert ' * in' not in got.text.split('face_thickness=')[-1]
        assert "face_thickness={'Box.bottom': 3.175 * mm}" in got.text
        ast.parse(got.text)
        part = execute_kenforma_source(got.text)['part']
        thickness = part.get_feature('Skin').params['face_thickness']
        assert thickness == {'Box.bottom': pytest.approx(0.003175, rel=1e-12)}

    def test_edit_three_in_round_trips_through_part_shell(self):
        from kenforma.units import execute_kenforma_source

        got = _shell(
            MM_ONLY_SHELL_LIVE,
            face_thickness=(('Box.bottom', 3.0, 'in'),))
        ast.parse(got.text)
        assert "face_thickness={'Box.bottom': 76.2 * mm}" in got.text
        part = execute_kenforma_source(got.text)['part']
        thickness = part.get_feature('Skin').params['face_thickness']
        assert thickness == {'Box.bottom': pytest.approx(0.0762, rel=1e-12)}

    def test_edit_does_not_raise_on_in_override(self):
        got = apply_edit(
            MM_ONLY_SHELL_LIVE,
            ShellEdit(
                name='Skin', thickness=2.0, openings=('Box.top',),
                face_thickness=(('Box.bottom', 3.0, 'in'),)))
        assert isinstance(got, SourceEdit), got
        ast.parse(got.text)


METER_ONLY_SHELL = '''\
from kenforma.units import meter
from kenforma.part import Part

part = Part(name='plate')
part.shell(0.002 * meter, openings='Box.top', name='Skin')
'''

MIL_THICKNESS_SHELL = '''\
from kenforma.units import inch
from kenforma.part import Part

MIL = 0.001 * inch
part = Part(name='plate')
part.shell(40 * MIL, openings='Box.top', face_thickness={'Box.bottom': 20 * MIL}, name='Skin')
'''

METER_ONLY_SHELL_LIVE = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, meter

part = Part(
    name='box',
    units=UnitSystem(length=meter, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([(0 * meter, 0 * meter), (0.01 * meter, 0 * meter),
                 (0.01 * meter, 0.01 * meter), (0 * meter, 0.01 * meter)])
    return sk

part.extrude(outline, depth=0.01 * meter, name='Box')
part.shell(0.002 * meter, openings='Box.top', name='Skin')
'''


class TestFaceThicknessUnitConversion:
    """#3134: full-precision conversion; unknown aliases refuse."""

    def test_quarter_mm_into_meter_is_full_precision(self):
        assert _convert_to_unit(0.25, 'mm', 'meter') == 0.00025
        assert _format_override_literal(0.25, 'mm', 'meter') == (
            '0.00025 * meter')
        assert _format_override_literal(0.25, 'mm', 'meter') != (
            '0.0003 * meter')

    def test_quarter_mm_into_meter_file(self):
        from kenforma.units import execute_kenforma_source

        got = _shell(
            METER_ONLY_SHELL,
            face_thickness=(('Box.bottom', 0.25, 'mm'),))
        assert "face_thickness={'Box.bottom': 0.00025 * meter}" in got.text
        assert '0.0003' not in got.text
        live = _shell(
            METER_ONLY_SHELL_LIVE,
            face_thickness=(('Box.bottom', 0.25, 'mm'),))
        assert "face_thickness={'Box.bottom': 0.00025 * meter}" in live.text
        part = execute_kenforma_source(live.text)['part']
        assert part.get_feature('Skin').params['face_thickness'] == {
            'Box.bottom': pytest.approx(0.00025, rel=1e-12),
        }

    def test_same_unit_still_uses_four_decimals(self):
        assert _format_override_literal(3.0, 'mm', 'mm') == '3.0 * mm'

    def test_unknown_alias_refuses(self):
        with pytest.raises(ValueError) as caught:
            _convert_to_unit(0.25, 'MM', 'meter')
        assert str(caught.value) == "'MM' is not a known length unit."
        with pytest.raises(ValueError) as caught:
            _format_override_literal(0.25, 'MM', 'mm')
        assert str(caught.value) == "'MM' is not a known length unit."

    def test_unknown_alias_on_a_meter_file_is_a_refusal(self):
        got = apply_edit(
            METER_ONLY_SHELL,
            ShellEdit(
                name='Skin', thickness=0.002, openings=('Box.top',),
                face_thickness=(('Box.bottom', 0.25, 'MM'),)))
        assert isinstance(got, Refusal), got
        assert str(got) == (
            "'MM' is not a known length unit. "
            'Use mm, inch, or meter for a face override.')

    def test_module_constant_unit_keeps_a_same_unit_edit(self):
        """B1: thickness in ``MIL``; same-unit row rewrite stays ``* MIL``."""
        assert _convert_to_unit(30.0, 'MIL', 'MIL') == 30.0
        assert _format_override_literal(30.0, 'MIL', 'MIL') == '30.0 * MIL'
        got = _shell(
            MIL_THICKNESS_SHELL,
            face_thickness=(('Box.bottom', 30.0, 'MIL'),))
        assert "face_thickness={'Box.bottom': 30.0 * MIL}" in got.text

    def test_typed_mm_against_module_constant_dest_uses_file_unit(self):
        assert _format_override_literal(0.25, 'mm', 'MIL', 'inch') == (
            '0.009842519685 * inch')
        got = _shell(
            MIL_THICKNESS_SHELL,
            face_thickness=(('Box.bottom', 0.25, 'mm'),))
        assert "face_thickness={'Box.bottom': 0.009842519685 * inch}" in got.text
        assert ' * MIL' not in got.text.split('face_thickness=')[-1]


class TestShellRefusals:

    def test_no_call(self):
        got = apply_edit(
            'part = Part()\n', ShellEdit(name='Skin', thickness=4.0))
        assert isinstance(got, Refusal)
        assert 'No call' in str(got)

    def test_computed_thickness_is_refused(self):
        got = apply_edit(
            COMPUTED_THICKNESS, ShellEdit(name='Skin', thickness=4.0))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)
        assert 'WALL' in str(got)

    def test_the_shipped_open_box_computed_thickness_is_refused(self):
        source = OPEN_BOX.read_text(encoding='utf-8')
        got = apply_edit(source, ShellEdit(name='Skin', thickness=4.0))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)
        assert 'WALL' in str(got)

    def test_computed_openings_are_refused_when_rewritten(self):
        got = apply_edit(
            COMPUTED_OPENINGS,
            ShellEdit(name='Skin', thickness=2.0, openings=('Box.bottom',)))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)
        assert 'FACES' in str(got)

    def test_computed_face_thickness_is_refused_when_rewritten(self):
        got = apply_edit(
            COMPUTED_OVERRIDES,
            ShellEdit(name='Skin', thickness=1.0, openings=('Box.top',),
                      face_thickness=(('Box.bottom', 4.0),)))
        assert isinstance(got, Refusal)
        assert got.message == (
            "Skin's face_thickness= is computed, not a literal: WALLS.")

    def test_no_thickness_is_refused(self):
        got = apply_edit(NAMED_SHELL, ShellEdit(name='Skin', thickness=None))
        assert isinstance(got, Refusal)
        assert 'thickness' in str(got)

    def test_two_calls_with_the_same_name(self):
        source = NAMED_SHELL + NAMED_SHELL[NAMED_SHELL.index('part.shell'):]
        got = apply_edit(source, ShellEdit(name='Skin', thickness=4.0))
        assert isinstance(got, Refusal)
        assert 'more than once' in str(got)


NAMED_SWEEP = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pipe')
part.sweep(large_end, small_end, length=12.0 * mm, name='Reducer')
'''

NAMED_CUT_SWEEP = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pipe')
part.cut_sweep(large_bore, small_bore, length=12.0 * mm, name='Bore')
'''

OMITTED_LENGTH = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pipe')
part.sweep(large_end, small_end, spine=elbow, name='Elbow')
'''

PLACED_SWEEP = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pipe')
part.sweep(large_end, small_end, length=12.0 * mm)
'''

POSITIONAL_SWEEP = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pipe')
part.sweep(large_end, small_end, 12.0 * mm, name='Reducer')
'''

COMPUTED_LENGTH = '''\
from kenforma.units import mm
from kenforma.part import Part

TAPER = 12.0 * mm
part = Part(name='pipe')
part.sweep(large_end, small_end, length=TAPER, name='Reducer')
'''

COMPUTED_START = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pipe')
part.sweep(make_end(), small_end, length=12.0 * mm, name='Reducer')
'''

SPINE_SWEEP = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pipe')
part.sweep(large_end, small_end, length=12.0 * mm, spine=elbow, name='Elbow')
'''

PIPE = Path(__file__).parent.parent / 'examples' / 'pipe_reducer.kenforma'


def _sweep_feat(name='Reducer', **params):
    defaults = dict(length_si=0.012)
    defaults.update(params)
    return SimpleNamespace(name=name, kind='sweep', params=defaults)


def _sweep(source=NAMED_SWEEP, **kwargs):
    current = sweep_edit_from_source(source, kwargs.pop('name', 'Reducer'))
    assert isinstance(current, SweepEdit), current
    fields = dict(
        name=current.name,
        length=current.length,
        call_kind=current.call_kind,
        sketch_start=current.sketch_start,
        sketch_end=current.sketch_end,
        spine=current.spine,
    )
    fields.update(kwargs)
    got = apply_edit(source, SweepEdit(**fields))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestSweepRefsChrome:

    def test_it_names_the_start(self):
        assert format_sweep_start('large_end') == 'large_end'

    def test_it_names_the_end(self):
        assert format_sweep_end('small_end') == 'small_end'

    def test_it_names_the_spine(self):
        assert format_sweep_spine('elbow') == 'elbow'

    def test_empty_says_stay_put(self):
        assert 'stays put' in format_sweep_start('')
        assert 'stays put' in format_sweep_start(None)
        assert 'stays put' in format_sweep_end('')
        assert 'stays put' in format_sweep_end(None)
        assert 'stays put' in format_sweep_spine('')
        assert 'stays put' in format_sweep_spine(None)


class TestReadTheSweep:

    def test_it_reads_length_and_the_sections(self):
        got = sweep_edit_from_source(NAMED_SWEEP, 'Reducer')
        assert isinstance(got, SweepEdit)
        assert got.length == 12.0
        assert got.call_kind == 'sweep'
        assert got.sketch_start == 'large_end'
        assert got.sketch_end == 'small_end'
        assert got.spine == ''

    def test_it_reads_a_cut(self):
        got = sweep_edit_from_source(NAMED_CUT_SWEEP, 'Bore')
        assert isinstance(got, SweepEdit)
        assert got.length == 12.0
        assert got.call_kind == 'cut_sweep'
        assert got.sketch_start == 'large_bore'
        assert got.sketch_end == 'small_bore'

    def test_it_reads_a_spine(self):
        got = sweep_edit_from_source(SPINE_SWEEP, 'Elbow')
        assert isinstance(got, SweepEdit)
        assert got.spine == 'elbow'
        assert got.sketch_start == 'large_end'

    def test_a_computed_start_is_empty_chrome(self):
        got = sweep_edit_from_source(COMPUTED_START, 'Reducer')
        assert isinstance(got, SweepEdit)
        assert got.sketch_start == ''
        assert 'stays put' in format_sweep_start(got.sketch_start)
        assert got.sketch_end == 'small_end'

    def test_a_place_sweep_matches_the_auto_name(self):
        got = sweep_edit_from_source(PLACED_SWEEP, 'Sweep1')
        assert isinstance(got, SweepEdit)
        assert got.length == 12.0

    def test_it_reads_a_positional_length(self):
        got = sweep_edit_from_source(POSITIONAL_SWEEP, 'Reducer')
        assert isinstance(got, SweepEdit)
        assert got.length == 12.0

    def test_stamps_fill_in_when_the_call_is_missing(self):
        got = sweep_edit_from_source(
            'part = Part()\n', 'Reducer',
            _sweep_feat(length_si=0.020, sketch_start='large_end',
                        sketch_end='small_end'))
        assert isinstance(got, SweepEdit)
        assert got.length == 20.0
        assert got.sketch_start == 'large_end'
        assert got.sketch_end == 'small_end'

    def test_sweep_edit_from_feature_converts_si_length(self):
        got = sweep_edit_from_feature(
            _sweep_feat(length_si=0.006, sketch_start='large_end',
                        sketch_end='small_end', spine='elbow'),
            unit='mm')
        assert got.length == 6.0
        assert got.sketch_start == 'large_end'
        assert got.spine == 'elbow'

    def test_a_hollow_stamp_is_a_cut(self):
        got = sweep_edit_from_feature(
            _sweep_feat(hollow=True, sketch_start='large_bore'))
        assert got.call_kind == 'cut_sweep'

    def test_unknown_section_stamps_stay_unnamed(self):
        got = sweep_edit_from_feature(
            _sweep_feat(sketch_start='unknown', sketch_end='unknown'))
        assert got.sketch_start == ''
        assert got.sketch_end == ''

    def test_edit_from_source_picks_the_sweep(self):
        got = edit_from_source(NAMED_SWEEP, 'Reducer')
        assert isinstance(got, SweepEdit)
        assert got.length == 12.0
        assert got.sketch_start == 'large_end'


class TestWriteSweepLength:

    def test_it_rewrites_length_on_a_named_sweep(self):
        got = _sweep(length=20.0)
        assert 'length=20.0 * mm' in got.text
        assert 'length=12.0 * mm' not in got.text
        assert "name='Reducer'" in got.text
        assert 'part.sweep(large_end, small_end' in got.text
        assert 'Edited Reducer: sweep 20.0 mm' in got.summary

    def test_it_rewrites_a_cut(self):
        got = _sweep(NAMED_CUT_SWEEP, name='Bore', length=8.0)
        assert 'length=8.0 * mm' in got.text
        assert 'part.cut_sweep' in got.text
        assert 'Edited Bore: cut_sweep 8.0 mm' in got.summary

    def test_an_omitted_length_is_inserted(self):
        got = _sweep(OMITTED_LENGTH, name='Elbow', length=20.0)
        assert 'length=20.0 * mm' in got.text
        assert "name='Elbow'" in got.text

    def test_a_place_sweep_call_gains_name(self):
        got = _sweep(PLACED_SWEEP, name='Sweep1', length=20.0)
        assert "name='Sweep1'" in got.text
        assert 'length=20.0 * mm' in got.text

    def test_it_rewrites_a_positional_length(self):
        got = _sweep(POSITIONAL_SWEEP, length=20.0)
        assert 'part.sweep(large_end, small_end, 20.0 * mm, name=' in got.text
        assert '12.0 * mm' not in got.text

    def test_the_sections_and_spine_stay_put(self):
        got = _sweep(SPINE_SWEEP, name='Elbow', length=20.0)
        assert 'part.sweep(large_end, small_end' in got.text
        assert 'spine=elbow' in got.text


class TestSweepRefusals:

    def test_no_call(self):
        got = apply_edit('part = Part()\n', SweepEdit(name='Reducer', length=20.0))
        assert isinstance(got, Refusal)
        assert 'No call' in str(got)

    def test_computed_length_is_refused(self):
        got = apply_edit(COMPUTED_LENGTH, SweepEdit(name='Reducer', length=20.0))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)
        assert 'TAPER' in str(got)

    def test_the_shipped_reducer_computed_length_is_refused(self):
        source = PIPE.read_text(encoding='utf-8')
        got = apply_edit(source, SweepEdit(name='LargeStub', length=20.0))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)
        assert 'STUB' in str(got)

    def test_no_length_is_refused(self):
        got = apply_edit(NAMED_SWEEP, SweepEdit(name='Reducer', length=None))
        assert isinstance(got, Refusal)
        assert 'length' in str(got)

    def test_two_calls_with_the_same_name(self):
        source = NAMED_SWEEP + NAMED_SWEEP[NAMED_SWEEP.index('part.sweep'):]
        got = apply_edit(source, SweepEdit(name='Reducer', length=20.0))
        assert isinstance(got, Refusal)
        assert 'more than once' in str(got)


NAMED_MIRROR = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.mirror(Boss1, plane=part.YZ_plane, name='Flip1')
'''

PLACED_MIRROR = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.mirror(Boss1, plane=part.YZ_plane)
'''

ASSIGNED_MIRROR = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
Flip1 = part.mirror(Boss1, plane=part.YZ_plane)
'''

POSITIONAL_MIRROR = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.mirror(Boss1, part.YZ_plane, name='Flip1')
'''


def _mirror_feat(name='Flip1', **params):
    defaults = dict(feature='Boss1', plane='part.YZ_plane')
    defaults.update(params)
    return SimpleNamespace(name=name, kind='mirror', params=defaults)


def _mirror(source=NAMED_MIRROR, **kwargs):
    current = mirror_edit_from_source(source, kwargs.pop('name', 'Flip1'))
    assert isinstance(current, MirrorEdit), current
    fields = dict(
        name=current.name,
        feature=current.feature,
        plane=current.plane,
    )
    fields.update(kwargs)
    got = apply_edit(source, MirrorEdit(**fields))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestMirrorRefsChrome:

    def test_it_names_the_seed(self):
        assert format_pattern_seed('Boss1') == 'Boss1'

    def test_it_names_the_plane(self):
        assert format_mirror_plane('part.YZ_plane') == 'part.YZ_plane'

    def test_empty_says_stay_put(self):
        assert 'stays put' in format_pattern_seed('')
        assert 'stays put' in format_mirror_plane('')
        assert 'stays put' in format_mirror_plane(None)


class TestReadTheMirror:

    def test_it_reads_the_seed_and_plane(self):
        got = mirror_edit_from_source(NAMED_MIRROR, 'Flip1')
        assert isinstance(got, MirrorEdit)
        assert got.feature == 'Boss1'
        assert got.plane == 'part.YZ_plane'

    def test_a_place_mirror_matches_the_auto_name(self):
        got = mirror_edit_from_source(PLACED_MIRROR, 'Mir1')
        assert isinstance(got, MirrorEdit)
        assert got.feature == 'Boss1'

    def test_an_assignment_matches_the_variable(self):
        got = mirror_edit_from_source(ASSIGNED_MIRROR, 'Flip1')
        assert isinstance(got, MirrorEdit)

    def test_a_positional_plane_is_named(self):
        got = mirror_edit_from_source(POSITIONAL_MIRROR, 'Flip1')
        assert got.plane == 'part.YZ_plane'

    def test_stamps_fill_in_when_the_call_is_missing(self):
        got = mirror_edit_from_source(
            'part = Part()\n', 'Flip1',
            _mirror_feat(feature='Cut1', plane='part.XY_plane'))
        assert isinstance(got, MirrorEdit)
        assert got.feature == 'Cut1'
        assert got.plane == 'part.XY_plane'

    def test_mirror_edit_from_feature_reads_seed(self):
        got = mirror_edit_from_feature(_mirror_feat())
        assert got.feature == 'Boss1'
        assert got.plane == 'part.YZ_plane'

    def test_edit_from_source_picks_the_mirror(self):
        got = edit_from_source(NAMED_MIRROR, 'Flip1')
        assert isinstance(got, MirrorEdit)
        assert got.name == 'Flip1'


class TestWriteMirrorName:

    def test_a_named_mirror_keeps_seed_and_name(self):
        got = _mirror()
        assert "name='Flip1'" in got.text
        assert 'part.mirror(Boss1' in got.text
        assert 'Edited Flip1: mirror' in got.summary

    def test_a_place_mirror_call_gains_name(self):
        got = _mirror(PLACED_MIRROR, name='Mir1')
        assert "name='Mir1'" in got.text
        assert 'part.mirror(Boss1' in got.text

    def test_the_seed_and_plane_stay_put(self):
        got = _mirror()
        assert 'part.mirror(Boss1' in got.text
        assert 'plane=part.YZ_plane' in got.text


class TestMirrorRefusals:

    def test_no_call(self):
        got = apply_edit('part = Part()\n', MirrorEdit(name='Flip1'))
        assert isinstance(got, Refusal)
        assert 'No call' in str(got)

    def test_two_calls_with_the_same_name(self):
        source = NAMED_MIRROR + NAMED_MIRROR[NAMED_MIRROR.index('part.mirror'):]
        got = apply_edit(source, MirrorEdit(name='Flip1'))
        assert isinstance(got, Refusal)
        assert 'more than once' in str(got)


NAMED_LINEAR = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.pattern_linear(Cut1, direction='+X', spacing=20.0 * mm, count=4,
                    name='HolePattern')
'''

PLACED_LINEAR = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.pattern_linear(Cut1, direction='+X', spacing=20.0 * mm, count=4)
'''

ASSIGNED_LINEAR = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
HolePattern = part.pattern_linear(Cut1, direction='+X', spacing=20.0 * mm,
                                  count=4)
'''

COMPUTED_SPACING = '''\
from kenforma.units import mm
from kenforma.part import Part

PITCH = 20.0 * mm
part = Part(name='plate')
part.pattern_linear(Cut1, direction='+X', spacing=PITCH, count=4,
                    name='HolePattern')
'''

POSITIONAL_LINEAR = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.pattern_linear(Cut1, '+X', 20.0 * mm, name='HolePattern')
'''


def _linear_feat(name='HolePattern', **params):
    defaults = dict(feature='Cut1', direction='+X', spacing_si=0.020, count=4)
    defaults.update(params)
    return SimpleNamespace(name=name, kind='pattern_linear', params=defaults)


def _linear(source=NAMED_LINEAR, **kwargs):
    current = pattern_linear_edit_from_source(
        source, kwargs.pop('name', 'HolePattern'))
    assert isinstance(current, PatternLinearEdit), current
    fields = dict(
        name=current.name,
        spacing=current.spacing,
        feature=current.feature,
        direction=current.direction,
        count=current.count,
    )
    fields.update(kwargs)
    got = apply_edit(source, PatternLinearEdit(**fields))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestLinearRefsChrome:

    def test_it_names_the_seed(self):
        assert format_pattern_seed('Cut1') == 'Cut1'

    def test_it_names_the_direction(self):
        assert format_pattern_direction('+X') == '+X'

    def test_it_names_the_count(self):
        assert format_pattern_count(4) == '4'

    def test_empty_says_stay_put(self):
        assert 'stays put' in format_pattern_seed('')
        assert 'stays put' in format_pattern_direction('')
        assert 'stays put' in format_pattern_count(None)


class TestReadTheLinear:

    def test_it_reads_spacing_seed_and_direction(self):
        got = pattern_linear_edit_from_source(NAMED_LINEAR, 'HolePattern')
        assert isinstance(got, PatternLinearEdit)
        assert got.spacing == pytest.approx(20.0)
        assert got.feature == 'Cut1'
        assert got.direction == '+X'
        assert got.count == 4

    def test_a_place_pattern_matches_the_auto_name(self):
        got = pattern_linear_edit_from_source(PLACED_LINEAR, 'Pat1')
        assert isinstance(got, PatternLinearEdit)
        assert got.spacing == pytest.approx(20.0)

    def test_an_assignment_matches_the_variable(self):
        got = pattern_linear_edit_from_source(ASSIGNED_LINEAR, 'HolePattern')
        assert isinstance(got, PatternLinearEdit)

    def test_a_positional_spacing_is_read(self):
        got = pattern_linear_edit_from_source(POSITIONAL_LINEAR, 'HolePattern')
        assert got.spacing == pytest.approx(20.0)
        assert got.direction == '+X'

    def test_stamps_fill_in_when_the_call_is_missing(self):
        got = pattern_linear_edit_from_source(
            'part = Part()\n', 'HolePattern', _linear_feat())
        assert isinstance(got, PatternLinearEdit)
        assert got.spacing == pytest.approx(20.0)
        assert got.feature == 'Cut1'

    def test_pattern_linear_edit_from_feature_reads_spacing(self):
        got = pattern_linear_edit_from_feature(_linear_feat())
        assert got.spacing == pytest.approx(20.0)
        assert got.count == 4

    def test_edit_from_source_picks_the_linear(self):
        got = edit_from_source(NAMED_LINEAR, 'HolePattern')
        assert isinstance(got, PatternLinearEdit)
        assert got.name == 'HolePattern'


class TestWriteLinearSpacing:

    def test_it_rewrites_the_spacing(self):
        got = _linear(spacing=12.0)
        assert 'spacing=12.0 * mm' in got.text
        assert 'spacing=20.0 * mm' not in got.text
        assert "name='HolePattern'" in got.text
        assert 'Edited HolePattern: pattern' in got.summary

    def test_a_place_pattern_call_gains_name(self):
        got = _linear(PLACED_LINEAR, name='Pat1', spacing=12.0)
        assert "name='Pat1'" in got.text
        assert 'spacing=12.0 * mm' in got.text

    def test_the_seed_direction_and_count_stay_put(self):
        got = _linear(spacing=12.0)
        assert 'part.pattern_linear(Cut1' in got.text
        assert "direction='+X'" in got.text
        assert 'count=4' in got.text

    def test_it_rewrites_a_positional_spacing(self):
        got = _linear(POSITIONAL_LINEAR, spacing=12.0)
        assert '12.0 * mm' in got.text
        assert '20.0 * mm' not in got.text
        assert "direction" not in got.text or "'+X'" in got.text


class TestLinearRefusals:

    def test_no_call(self):
        got = apply_edit(
            'part = Part()\n',
            PatternLinearEdit(name='HolePattern', spacing=12.0))
        assert isinstance(got, Refusal)
        assert 'No call' in str(got)

    def test_computed_spacing_is_refused(self):
        got = apply_edit(
            COMPUTED_SPACING,
            PatternLinearEdit(name='HolePattern', spacing=12.0))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)
        assert 'PITCH' in str(got)

    def test_no_spacing_is_refused(self):
        got = apply_edit(
            NAMED_LINEAR, PatternLinearEdit(name='HolePattern', spacing=None))
        assert isinstance(got, Refusal)
        assert 'spacing' in str(got)

    def test_two_calls_with_the_same_name(self):
        source = (
            NAMED_LINEAR
            + NAMED_LINEAR[NAMED_LINEAR.index('part.pattern_linear'):])
        got = apply_edit(
            source, PatternLinearEdit(name='HolePattern', spacing=12.0))
        assert isinstance(got, Refusal)
        assert 'more than once' in str(got)


NAMED_CIRCULAR = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='flange')
part.pattern_circular(BoltCut, axis=part.axis.Z, count=6,
                      angle=360.0 * degree, name='BoltPattern')
'''

PLACED_CIRCULAR = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='flange')
part.pattern_circular(BoltCut, axis=part.axis.Z, count=6)
'''

ASSIGNED_CIRCULAR = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='flange')
BoltPattern = part.pattern_circular(BoltCut, axis=part.axis.Z, count=6)
'''

COMPUTED_COUNT = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

N = 6
part = Part(name='flange')
part.pattern_circular(BoltCut, axis=part.axis.Z, count=N,
                      name='BoltPattern')
'''


def _circular_feat(name='BoltPattern', **params):
    defaults = dict(feature='BoltCut', axis='Z', count=6, angle_rad=6.283185)
    defaults.update(params)
    return SimpleNamespace(name=name, kind='pattern_circular', params=defaults)


def _circular(source=NAMED_CIRCULAR, **kwargs):
    current = pattern_circular_edit_from_source(
        source, kwargs.pop('name', 'BoltPattern'))
    assert isinstance(current, PatternCircularEdit), current
    fields = dict(
        name=current.name,
        count=current.count,
        feature=current.feature,
        axis=current.axis,
        angle=current.angle,
        angle_unit=current.angle_unit,
    )
    fields.update(kwargs)
    got = apply_edit(source, PatternCircularEdit(**fields))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestCircularRefsChrome:

    def test_it_names_the_axis(self):
        assert format_pattern_axis('part.axis.Z') == 'part.axis.Z'

    def test_it_names_the_angle(self):
        assert '360' in format_pattern_angle(360.0, 'degree')

    def test_empty_says_stay_put(self):
        assert 'stays put' in format_pattern_axis('')
        assert 'stays put' in format_pattern_angle(None)


class TestReadTheCircular:

    def test_it_reads_count_seed_and_axis(self):
        got = pattern_circular_edit_from_source(NAMED_CIRCULAR, 'BoltPattern')
        assert isinstance(got, PatternCircularEdit)
        assert got.count == 6
        assert got.feature == 'BoltCut'
        assert got.axis == 'part.axis.Z'
        assert got.angle == pytest.approx(360.0)

    def test_a_place_pattern_matches_the_auto_name(self):
        got = pattern_circular_edit_from_source(PLACED_CIRCULAR, 'CPat1')
        assert isinstance(got, PatternCircularEdit)
        assert got.count == 6

    def test_an_assignment_matches_the_variable(self):
        got = pattern_circular_edit_from_source(ASSIGNED_CIRCULAR, 'BoltPattern')
        assert isinstance(got, PatternCircularEdit)

    def test_stamps_fill_in_when_the_call_is_missing(self):
        got = pattern_circular_edit_from_source(
            'part = Part()\n', 'BoltPattern', _circular_feat())
        assert isinstance(got, PatternCircularEdit)
        assert got.count == 6
        assert got.feature == 'BoltCut'
        assert got.axis == 'part.axis.Z'

    def test_pattern_circular_edit_from_feature_reads_count(self):
        got = pattern_circular_edit_from_feature(_circular_feat())
        assert got.count == 6
        assert got.axis == 'part.axis.Z'

    def test_edit_from_source_picks_the_circular(self):
        got = edit_from_source(NAMED_CIRCULAR, 'BoltPattern')
        assert isinstance(got, PatternCircularEdit)
        assert got.name == 'BoltPattern'


class TestWriteCircularCount:

    def test_it_rewrites_the_count(self):
        got = _circular(count=8)
        assert 'count=8' in got.text
        assert 'count=6' not in got.text
        assert "name='BoltPattern'" in got.text
        assert 'Edited BoltPattern: circular pattern ×8' in got.summary

    def test_a_place_pattern_call_gains_name(self):
        got = _circular(PLACED_CIRCULAR, name='CPat1', count=8)
        assert "name='CPat1'" in got.text
        assert 'count=8' in got.text

    def test_the_seed_axis_and_angle_stay_put(self):
        got = _circular(count=8)
        assert 'part.pattern_circular(BoltCut' in got.text
        assert 'axis=part.axis.Z' in got.text
        assert '360.0 * degree' in got.text


class TestCircularRefusals:

    def test_no_call(self):
        got = apply_edit(
            'part = Part()\n', PatternCircularEdit(name='BoltPattern', count=8))
        assert isinstance(got, Refusal)
        assert 'No call' in str(got)

    def test_computed_count_is_refused(self):
        got = apply_edit(
            COMPUTED_COUNT, PatternCircularEdit(name='BoltPattern', count=8))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)
        assert 'N' in str(got)

    def test_no_count_is_refused(self):
        got = apply_edit(
            NAMED_CIRCULAR, PatternCircularEdit(name='BoltPattern', count=None))
        assert isinstance(got, Refusal)
        assert 'count' in str(got)

    def test_count_below_two_is_refused(self):
        got = apply_edit(
            NAMED_CIRCULAR, PatternCircularEdit(name='BoltPattern', count=1))
        assert isinstance(got, Refusal)
        assert 'count' in str(got)

    def test_two_calls_with_the_same_name(self):
        source = (
            NAMED_CIRCULAR
            + NAMED_CIRCULAR[NAMED_CIRCULAR.index('part.pattern_circular'):])
        got = apply_edit(
            source, PatternCircularEdit(name='BoltPattern', count=8))
        assert isinstance(got, Refusal)
        assert 'more than once' in str(got)


