"""U1 wizard hole-callout planner (scorecard item 7). Plain tier: no OCC."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.drawing.annotation._symbols import (
    COUNTERBORE_SYMBOL, COUNTERSINK_SYMBOL,
)
from kenforma.drawing.annotation._symbols import (
    DEPTH_SYMBOL, DIAMETER_SYMBOL, THRU_TEXT,
)
from kenforma.drawing.annotation.hole_callout import (
    HoleCallout, format_hole_callout,
)
from kenforma.drawing.autodim._catalog import (
    CylindricalFeature, FeatureCatalog, _combine_bboxes,
    _identify_hole_patterns,
)
from kenforma.drawing.autodim._hole_callout import (
    hole_callout_plan, plan_hole_callouts,
)
from kenforma.drawing.autodim._layout import _anchor_for_intent, _regenerate_snippet
from kenforma.drawing.autodim._rules import baseline_rule, diametral_rule


def _existing(feature, count=1):
    """A real HoleCallout. ``circle`` may be any non-None object."""
    return HoleCallout(circle=object(), feature=feature, count=count)


def _bore(name, **params):
    base = {
        'hole_kind': 'simple',
        'hole_size': 'M8',
        'hole_role': 'bore',
        'hole_through': True,
        'hole_standard': 'ISO',
        'hole_fit': 'medium',
    }
    base.update(params)
    return SimpleNamespace(name=name, params=base)


def _views():
    top = SimpleNamespace(projection='top')
    bottom = SimpleNamespace(projection='bottom')
    return [top, bottom], {id(top): 'vtop'}


def _catalog(cylinders, patterns=()):
    return FeatureCatalog(
        part_name='plate',
        cylinders=tuple(cylinders),
        linear_edges=(),
        hole_patterns=tuple(patterns),
        bbox=(0, 0, 0, 80, 40, 10),
    )


def _drawing(views):
    return SimpleNamespace(views=list(views))


def _cyl(face, x, y=0.0):
    x = float(x)
    y = float(y)
    return CylindricalFeature(
        named_faces=(face,),
        radius_mm=4.5,
        axis=(0.0, 0.0, 1.0),
        centroids=((x, y, 0.0),),
        bbox=(x, y, 0.0, x + 1.0, y + 1.0, 1.0),
    )


class TestGrouping:

    def test_four_identical_holes_are_one_callout(self):
        views, var_map = _views()
        plan = plan_hole_callouts(
            [_bore('d'), _bore('a'), _bore('c'), _bore('b')],
            views, drawing_var='d', view_var_map=var_map,
        )
        assert len(plan.intents) == 1
        intent = plan.intents[0]
        assert isinstance(intent.suggested_code, str)
        assert 'HoleCallout.of' in intent.suggested_code
        assert 'count=4' in intent.suggested_code
        assert "'a'" in intent.suggested_code
        assert intent.view_name == 'vtop'
        assert '4× a on top' in intent.rationale
        assert 'a.wall' in plan.skip_faces
        assert 'a_counterbore.wall' in plan.skip_faces
        assert 'a_countersink.bore' in plan.skip_faces
        assert 'pos=(40' not in intent.suggested_code
        assert 'pos=(' in intent.suggested_code
        assert 'units=' not in intent.suggested_code
        rewritten = _regenerate_snippet(intent, (12.0, 34.0))
        assert 'pos=(12.000, 34.000)' in rewritten

    def test_a_hand_written_count_above_one_suppresses_the_group(self):
        views, var_map = _views()
        plan = plan_hole_callouts(
            [_bore('a'), _bore('b'), _bore('c'), _bore('d')],
            views, existing=[_existing('b', count=4)],
            drawing_var='d', view_var_map=var_map,
        )
        assert not plan.intents
        assert 'a.wall' in plan.skip_faces
        assert 'c.bore' in plan.skip_faces

    def test_count_one_excludes_only_that_member(self):
        views, var_map = _views()
        plan = plan_hole_callouts(
            [_bore('a'), _bore('b'), _bore('c'), _bore('d')],
            views, existing=[_existing('b', count=1)],
            drawing_var='d', view_var_map=var_map,
        )
        assert len(plan.intents) == 1
        assert 'count=3' in plan.intents[0].suggested_code
        assert 'b' not in plan.intents[0].suggested_code

    def test_a_left_hand_tap_does_not_group_with_a_right_hand_tap(self):
        views, var_map = _views()
        plan = plan_hole_callouts(
            [
                _bore('rh', hole_kind='tapped', thread_spec='M8',
                      thread_hand='right'),
                _bore('lh', hole_kind='tapped', thread_spec='M8',
                      thread_hand='left'),
            ],
            views, drawing_var='d', view_var_map=var_map,
        )
        assert len(plan.intents) == 2

    def test_top_wins_when_both_caps_are_drawn(self):
        views, var_map = _views()
        shown = plan_hole_callouts(
            [_bore('a')], views, drawing_var='d', view_var_map=var_map)
        assert 'on top' in shown.intents[0].rationale

    def test_a_blind_hole_never_takes_the_far_side(self):
        both, var_map = _views()
        blind = _bore('a', hole_through=False, hole_depth_si=0.006)
        shown = plan_hole_callouts(
            [blind], both, drawing_var='d', view_var_map=var_map)
        assert len(shown.intents) == 1
        assert 'on top' in shown.intents[0].rationale
        assert 'on bottom' not in shown.intents[0].rationale
        bottom_only = [SimpleNamespace(projection='bottom')]
        hidden = plan_hole_callouts([blind], bottom_only, drawing_var='d')
        assert not hidden.intents

    def test_a_through_hole_takes_the_far_side_when_the_entry_view_is_absent(self):
        bottom_only = [SimpleNamespace(projection='bottom')]
        plan = plan_hole_callouts(
            [_bore('a')], bottom_only, drawing_var='d')
        assert len(plan.intents) == 1
        assert 'on bottom' in plan.intents[0].rationale

    def test_section_and_detail_views_are_not_candidates(self):
        class SectionView:
            projection = 'front'

        class DetailView:
            projection = 'front'

        front = SimpleNamespace(projection='front')
        plan = plan_hole_callouts(
            [_bore('a', plane='XZ', direction='-Z')],
            [SectionView(), DetailView(), front],
            drawing_var='d',
        )
        assert len(plan.intents) == 1
        assert 'on front' in plan.intents[0].rationale
        assert plan.intents[0].view_name == 'view_2'
        only_sections = plan_hole_callouts(
            [_bore('a', plane='XZ', direction='-Z')],
            [SectionView(), DetailView()],
        )
        assert not only_sections.intents

    def test_a_side_face_does_not_land_on_top(self):
        views = [
            SimpleNamespace(projection='top'),
            SimpleNamespace(projection='left'),
        ]
        plan = plan_hole_callouts(
            [
                _bore('cap'),
                _bore('side', plane='YZ', direction='-Z'),
            ],
            views, drawing_var='d',
        )
        assert len(plan.intents) == 2
        text = ' '.join(item.rationale for item in plan.intents)
        assert 'on top' in text
        assert 'on left' in text

    def test_through_holes_group_on_the_printed_values(self):
        views, var_map = _views()
        same = plan_hole_callouts(
            [
                _bore('a', hole_diameter_si=0.009, hole_depth_si=0.010),
                _bore('b', hole_diameter_si=0.009, hole_depth_si=0.025),
            ],
            views, drawing_var='d', view_var_map=var_map,
        )
        assert len(same.intents) == 1
        assert 'count=2' in same.intents[0].suggested_code
        different = plan_hole_callouts(
            [
                _bore('a', hole_diameter_si=0.009),
                _bore('b', hole_diameter_si=0.010),
            ],
            views, drawing_var='d', view_var_map=var_map,
        )
        assert len(different.intents) == 2
        blind = plan_hole_callouts(
            [
                _bore('a', hole_through=False, hole_depth_si=0.006,
                      hole_diameter_si=0.009),
                _bore('b', hole_through=False, hole_depth_si=0.012,
                      hole_diameter_si=0.009),
            ],
            views, drawing_var='d', view_var_map=var_map,
        )
        assert len(blind.intents) == 2

    def test_an_inch_drawing_omits_units_and_prints_inch(self):
        from kenforma.drawing import DimUnits, Drawing, Sheet
        from kenforma.drawing.layout.sheet_format import SheetFormat

        drawing = Drawing(
            sheet=Sheet.B(sheet_format=SheetFormat(linear_unit='INCH')),
            units=DimUnits(primary='inch'),
        )
        drawing.views = [SimpleNamespace(projection='top')]
        drawing.annotations = []
        dia = 0.562 * 0.0254
        part = SimpleNamespace(
            _features=[_bore('a', hole_diameter_si=dia)], units=None)
        plan = hole_callout_plan(part, drawing, drawing_var='d')
        assert 'units=' not in plan.intents[0].suggested_code
        assert format_hole_callout(
            part._features[0].params, units='inch') == (
            f"{DIAMETER_SYMBOL['svg']}.562 {THRU_TEXT['svg']}")
        text = HoleCallout(
            circle=object(),
            feature=part._features[0].params,
        ).callout_text(drawing=drawing)
        # Inherit + DimUnits inch uses the drawing's 4-place default.
        assert text == f"{DIAMETER_SYMBOL['svg']}.5620 {THRU_TEXT['svg']}"

    def test_count_one_uses_the_real_class_including_a_params_dict(self):
        views, var_map = _views()
        hand = _existing('b', count=1)
        marked = _existing(
            {'name': 'c', 'hole_kind': 'simple'}, count=1)
        assert isinstance(hand, HoleCallout)
        assert isinstance(marked, HoleCallout)
        plan = plan_hole_callouts(
            [_bore('a'), _bore('b'), _bore('c'), _bore('d')],
            views, existing=[hand, marked],
            drawing_var='d', view_var_map=var_map,
        )
        assert 'count=2' in plan.intents[0].suggested_code
        assert "'b'" not in plan.intents[0].suggested_code
        assert "'c'" not in plan.intents[0].suggested_code

    def test_the_callout_anchor_is_circular(self):
        views, var_map = _views()
        plan = plan_hole_callouts(
            [_bore('a', hole_diameter_si=0.009)],
            views, drawing_var='d', view_var_map=var_map)
        intent = plan.intents[0]

        class _Circle:
            def resolve(self):
                return ((1.0, 2.0), 4.5)

        class _View:
            effective_scale = 1.0
            pos = (80.0, 60.0)

            def circle(self, face):
                return _Circle()

            def to_sheet(self, point):
                return point

        class _Part:
            def named_face(self, ident):
                return ident

            def get_feature(self, name):
                return _bore(name, hole_diameter_si=0.009)

        anchor = _anchor_for_intent(intent, view=_View(), part=_Part())
        assert anchor is not None
        assert anchor.kind == 'circular'
        assert anchor.text_len == len(
            f"{DIAMETER_SYMBOL['svg']}9 {THRU_TEXT['svg']}")


class TestCalloutText:

    def test_each_wizard_type_keeps_its_letters(self):
        tap = format_hole_callout({
            'hole_kind': 'tapped', 'thread_spec': 'M8',
            'hole_through': False, 'hole_depth_si': 0.012,
        })
        assert 'M8' in tap and 'THRU' not in tap
        counterbore = format_hole_callout({
            'hole_kind': 'counterbore', 'hole_diameter_si': 0.009,
            'hole_through': True, 'hole_counterbore_dia_si': 0.014,
            'hole_counterbore_depth_si': 0.0086,
        })
        assert COUNTERBORE_SYMBOL['svg'] in counterbore
        countersink = format_hole_callout({
            'hole_kind': 'countersink', 'hole_diameter_si': 0.009,
            'hole_through': True, 'hole_countersink_dia_si': 0.016,
            'hole_countersink_angle_deg': 90,
        })
        assert COUNTERSINK_SYMBOL['svg'] in countersink
        blind = format_hole_callout({
            'hole_kind': 'simple', 'hole_diameter_si': 0.0066,
            'hole_through': False, 'hole_depth_si': 0.006,
        })
        assert blind == (
            f"{DIAMETER_SYMBOL['svg']}6.6 {DEPTH_SYMBOL['svg']} 6")


class TestPositionAndDiametral:

    def test_separate_bores_still_get_a_position_dim(self):
        faces = ('near.wall', 'mid.wall', 'far.wall', 'last.wall')
        cylinders = [_cyl(face, x) for face, x in zip(faces, (0, 10, 30, 40))]
        assert _identify_hole_patterns(cylinders, hole_faces=None) == []
        patterns = _identify_hole_patterns(cylinders, hole_faces=set(faces))
        assert len(patterns) == 1
        merged = patterns[0].cylinders[0]
        paired = list(zip(merged.named_faces, merged.centroids, strict=True))
        assert paired[0] == ('near.wall', (0.0, 0.0, 0.0))
        assert paired[2][0] == 'far.wall'
        assert merged.bbox == _combine_bboxes([cyl.bbox for cyl in cylinders])
        views, _ = _views()
        catalog = _catalog(cylinders, patterns)
        intents, notes = baseline_rule(catalog, drawing=_drawing(views))
        assert notes == []
        assert any(item.kind == 'baseline' for item in intents)

    def test_a_two_by_two_layout_gets_position_dimensions(self):
        spots = ((0, 0, 'a'), (20, 0, 'b'), (0, 20, 'c'), (20, 20, 'd'))
        cylinders = [_cyl(f'{name}.wall', x, y) for x, y, name in spots]
        faces = {cyl.named_faces[0] for cyl in cylinders}
        patterns = _identify_hole_patterns(cylinders, hole_faces=faces)
        assert len(patterns) == 2
        assert patterns[0].cylinders[0].bbox == _combine_bboxes(
            [cyl.bbox for cyl in cylinders])
        views, _ = _views()
        intents, notes = baseline_rule(
            _catalog(cylinders, patterns), drawing=_drawing(views))
        assert notes == []
        assert any(item.kind == 'baseline' for item in intents)

    def test_a_called_out_bore_gets_no_diametral_and_a_plain_circle_does(self):
        bore = _cyl('a.wall', 0)
        plain = _cyl('Boss.side', 20)
        views, _ = _views()
        drawing = _drawing(views)
        skipped, _ = diametral_rule(
            _catalog([bore]), drawing=drawing, skip_faces={'a.wall'})
        assert skipped == []
        kept, _ = diametral_rule(_catalog([plain]), drawing=drawing)
        assert any('DiametralDimension' in item.suggested_code for item in kept)
        plan = plan_hole_callouts(
            [SimpleNamespace(name='Boss', params={})],
            views, drawing_var='d')
        assert not plan.intents


def _box(thickness_mm=10.0):
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    part = Part(name='box', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='rect')
    def rect(sk):
        a = sk.point(-20 * mm, -15 * mm, name='a')
        b = sk.point(20 * mm, -15 * mm, name='b')
        c = sk.point(20 * mm, 15 * mm, name='c')
        d = sk.point(-20 * mm, 15 * mm, name='d')
        sk.line(a, b, name='ab')
        sk.line(b, c, name='bc')
        sk.line(c, d, name='cd')
        sk.line(d, a, name='da')
        return sk

    part.extrude(rect, depth=thickness_mm * mm, name='Slab')
    return part


@pytest.mark.occ
def test_four_counterbore_holes_are_one_callout_on_a_real_part():
    """Item 7: autodim_drawing on a real Part, not a stand-in."""
    pytest.importorskip('OCC.Core.BRepAlgoAPI')
    from kenforma.drawing.autodim import autodim_drawing
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.sheet import Sheet
    from kenforma.drawing.view import OrthographicView
    from kenforma.units import mm

    part = _box()
    top_plane = part.offset_plane(part.XY_plane, offset=10 * mm)
    centres = ((-12, -8), (12, -8), (-12, 8), (12, 8))
    for index, (x, y) in enumerate(centres):
        part.hole(
            plane=top_plane,
            center=(x * mm, y * mm),
            kind='counterbore', size='M8', through=True,
            name=f'H{index}',
        )
    drawing = Drawing(sheet=Sheet.A())
    top = drawing.view(OrthographicView(
        part=part, projection='top', pos=(80, 160)))
    bottom = drawing.view(OrthographicView(
        part=part, projection='bottom', pos=(80, 40)))
    intents, _notes = autodim_drawing(
        drawing, part, view_var_map={id(top): 'top', id(bottom): 'bottom'})
    callouts = [item for item in intents if item.kind == 'hole_callout']
    assert len(callouts) == 1
    assert callouts[0].view_name == 'top'
    assert 'count=4' in callouts[0].suggested_code
    bore_faces = {
        f'H{index}.wall' for index in range(4)
    } | {
        f'H{index}.bore' for index in range(4)
    } | {
        f'H{index}_counterbore.wall' for index in range(4)
    } | {
        f'H{index}_counterbore.bore' for index in range(4)
    }
    for item in intents:
        if item.kind == 'diametral':
            assert not (set(item.feature_refs) & bore_faces)
    assert any(item.kind == 'baseline' for item in intents)
    namespace = {'d': drawing, 'top': top, 'HoleCallout': HoleCallout}
    exec(callouts[0].suggested_code, namespace)
    ann = drawing.annotations[-1]
    assert isinstance(ann, HoleCallout)
    expected = (
        f"4× {DIAMETER_SYMBOL['svg']}9 {THRU_TEXT['svg']} "
        f"{COUNTERBORE_SYMBOL['svg']} {DIAMETER_SYMBOL['svg']}14 "
        f"{DEPTH_SYMBOL['svg']} 8.6"
    )
    assert ann.callout_text() == expected


@pytest.mark.occ
def test_a_side_face_hole_callout_lands_on_the_matching_view():
    pytest.importorskip('OCC.Core.BRepAlgoAPI')
    from kenforma.drawing.autodim import autodim_drawing
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.sheet import Sheet
    from kenforma.drawing.view import OrthographicView
    from kenforma.units import mm

    part = _box()
    part.hole(
        plane=part.plane_from_face('Slab.side_0'),
        center=(0 * mm, 5 * mm),
        kind='simple', size='M8', through=True,
        name='Side',
    )
    drawing = Drawing(sheet=Sheet.A())
    back = drawing.view(OrthographicView(
        part=part, projection='back', pos=(80, 80)))
    top = drawing.view(OrthographicView(
        part=part, projection='top', pos=(80, 180)))
    intents, _notes = autodim_drawing(
        drawing, part, view_var_map={id(back): 'back', id(top): 'top'})
    callouts = [item for item in intents if item.kind == 'hole_callout']
    assert len(callouts) == 1
    assert 'on back' in callouts[0].rationale
    assert callouts[0].view_name == 'back'


@pytest.mark.occ
def test_an_existing_count_one_callout_uses_the_real_class():
    pytest.importorskip('OCC.Core.BRepAlgoAPI')
    from kenforma.drawing.autodim import autodim_drawing
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.sheet import Sheet
    from kenforma.drawing.view import OrthographicView
    from kenforma.units import mm

    part = _box()
    top_plane = part.offset_plane(part.XY_plane, offset=10 * mm)
    for index, (x, y) in enumerate(((-12, 0), (12, 0), (0, 10), (0, -10))):
        part.hole(
            plane=top_plane, center=(x * mm, y * mm),
            kind='simple', size='M8', through=True, name=f'H{index}',
        )
    drawing = Drawing(sheet=Sheet.A())
    top = drawing.view(OrthographicView(
        part=part, projection='top', pos=(80, 160)))
    hand = drawing.annotate(HoleCallout.of(top, 'H0', pos=(20, 20), count=1))
    marked = drawing.annotate(HoleCallout(
        circle=hand.circle,
        feature={'name': 'H1', 'hole_kind': 'simple'},
        count=1,
    ))
    assert isinstance(hand, HoleCallout)
    assert isinstance(marked, HoleCallout)
    intents, _notes = autodim_drawing(
        drawing, part, view_var_map={id(top): 'top'})
    callouts = [item for item in intents if item.kind == 'hole_callout']
    assert len(callouts) == 1
    assert 'count=2' in callouts[0].suggested_code
    assert 'H0' not in callouts[0].suggested_code
    assert 'H1' not in callouts[0].suggested_code


def _callouts_on(part, projections):
    """Hole-callout intents for ``projections`` on one sheet."""
    from kenforma.drawing.autodim import autodim_drawing
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.sheet import Sheet
    from kenforma.drawing.view import OrthographicView

    drawing = Drawing(sheet=Sheet.A())
    view_var_map = {}
    for index, name in enumerate(projections):
        view = drawing.view(OrthographicView(
            part=part, projection=name, pos=(80, 40 + 80 * index)))
        view_var_map[id(view)] = name
    intents, _notes = autodim_drawing(
        drawing, part, view_var_map=view_var_map)
    return [item for item in intents if item.kind == 'hole_callout']


@pytest.mark.occ
def test_a_blind_hole_entering_the_top_gets_the_top_view_only():
    """Geometric stand-in for hidden-line visibility. Not HLR."""
    pytest.importorskip('OCC.Core.BRepAlgoAPI')
    from kenforma.units import mm

    part = _box()
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=10 * mm),
        center=(0 * mm, 0 * mm),
        kind='simple', size='M8', through=False, depth=6 * mm,
        name='Blind',
    )
    both = _callouts_on(part, ('top', 'bottom'))
    assert len(both) == 1
    assert both[0].view_name == 'top'
    assert 'on top' in both[0].rationale
    assert 'on bottom' not in both[0].rationale
    assert _callouts_on(part, ('bottom',)) == []


@pytest.mark.occ
def test_a_through_hole_takes_top_or_bottom_when_top_is_absent():
    """Either side of a through hole. Entry side wins when both exist."""
    pytest.importorskip('OCC.Core.BRepAlgoAPI')
    from kenforma.units import mm

    part = _box()
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=10 * mm),
        center=(0 * mm, 0 * mm),
        kind='simple', size='M8', through=True,
        name='Thru',
    )
    both = _callouts_on(part, ('top', 'bottom'))
    assert len(both) == 1
    assert both[0].view_name == 'top'
    far = _callouts_on(part, ('bottom',))
    assert len(far) == 1
    assert far[0].view_name == 'bottom'
    assert 'on bottom' in far[0].rationale
