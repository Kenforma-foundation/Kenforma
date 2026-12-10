"""Public dimension furniture that used to be patched after layout.

A shipped drawing states a centreline witness, a witness origin,
and a slide of the value. The engine cuts a gap where an extension
crosses another value. None of that assigns ``_layout`` or edits
``_DimGeometry`` from the drawing script.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from kenforma.drawing import (
    Drawing,
    HiddenLineData,
    LinearDimension,
    OrthographicView,
    Sheet,
)
from kenforma.drawing.annotation.dimension import (
    _compute_geometry,
    _dimension_line_segments,
    _emit_dimension_svg,
    _gaps_for_boxes,
)
from kenforma.drawing.backend._styles import (
    DIM_EXTENSION_GAP,
    DIM_TEXT_HEIGHT,
)


REPO = Path(__file__).parent.parent


class _MockPart:
    name = 'mock'


@dataclass(frozen=True)
class _MockFace:
    identifier: str


class _Lines:
    name = 'svg'
    dim_text_height = DIM_TEXT_HEIGHT

    def __init__(self):
        self.lines = []

    def emit_line(self, line):
        self.lines.append(line)


def _view_with_edge(run, pos=(100.0, 100.0)):
    face = _MockFace('edge')
    view = OrthographicView(part=_MockPart(), projection='front', pos=pos)
    data = HiddenLineData()
    data.face_to_polylines[face] = [run]
    data.visible_sharp.append(run)
    data.recompute_bbox()
    view._hidden_line_data = data
    return view, face


class TestCentrelineWitness:
    def test_it_runs_through_the_feature_with_no_gap(self):
        geom = _compute_geometry(
            a=(0.0, 0.0), b=(40.0, 0.0), pos=(20.0, 16.0),
            text='40.00', text_height=DIM_TEXT_HEIGHT,
            centreline_b=True,
        )
        assert geom.ext_b_centreline is True
        assert geom.ext_a_centreline is False
        assert geom.ext_b_start == pytest.approx((40.0, 0.0))
        assert geom.ext_a_start[1] == pytest.approx(DIM_EXTENSION_GAP)
        assert geom.dim_b[0] == pytest.approx(40.0)
        assert geom.ext_b_end[1] > geom.dim_b[1]

    def test_the_sheet_draws_it_as_a_centreline(self):
        geom = _compute_geometry(
            a=(0.0, 0.0), b=(40.0, 0.0), pos=(20.0, 16.0),
            text='40.00', text_height=DIM_TEXT_HEIGHT,
            centreline_b=True,
        )
        backend = _Lines()
        _emit_dimension_svg(backend, geom, '40.00')
        svg = '\n'.join(backend.lines)
        assert 'class="centerline"' in svg
        assert 'stroke-dasharray=' in svg
        assert 'class="extension"' in svg

    def test_the_author_names_which_end(self):
        view, face = _view_with_edge([(-20.0, 0.0), (20.0, 0.0)])
        drawing = Drawing(sheet=Sheet.B())
        drawing.view(view)
        dim = drawing.annotate(LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(100.0, 80.0),
            centreline_witness='both',
        ))
        geom, _text = dim._layout(_Lines(), drawing)
        assert geom.ext_a_centreline is True
        assert geom.ext_b_centreline is True

    def test_a_steep_circular_leader_stops_short_of_the_text(self):
        from kenforma.drawing.annotation.radial import _compute_leader_geometry
        from kenforma.drawing.backend._styles import DIM_TEXT_GAP

        geom = _compute_leader_geometry((0.0, 0.0), 5.0, (6.0, 40.0))
        # The glyphs start one gap past the shoulder, so the stroke
        # ends on text_pos and the open paper is that millimetre.
        gap = math.hypot(
            geom.leader_end[0] - 6.0, geom.leader_end[1] - 40.0)
        assert gap == pytest.approx(0.0, abs=0.05)
        assert DIM_TEXT_GAP == pytest.approx(1.0)
        assert geom.bend[1] == pytest.approx(geom.leader_end[1])

    def test_a_diameter_leader_stops_on_the_circle(self):
        """The head points at the centre and does not enter it.

        The body used to run inward, so on a small hole the arrow
        ended on the centre. The tip stays on the circumference and
        a horizontal shoulder lands at the note.
        """
        from kenforma.drawing.annotation.radial import (
            LEADER_SHOULDER_MM,
            _compute_leader_geometry,
            _leader_head_shaft,
        )
        from kenforma.drawing.backend._styles import DIM_ARROWHEAD_LENGTH

        geom = _compute_leader_geometry((0.0, 0.0), 8.0, (-28.0, 6.0))
        assert math.dist(geom.arrow_tip, geom.centre) == pytest.approx(
            geom.radius, abs=0.1)
        shaft = _leader_head_shaft(geom)
        base = (
            geom.arrow_tip[0] + DIM_ARROWHEAD_LENGTH * shaft[0],
            geom.arrow_tip[1] + DIM_ARROWHEAD_LENGTH * shaft[1],
        )
        assert math.dist(base, geom.centre) > math.dist(
            geom.arrow_tip, geom.centre) + 1.0
        assert geom.bend[1] == pytest.approx(geom.leader_end[1])
        assert abs(geom.bend[0] - geom.leader_end[0]) == pytest.approx(
            LEADER_SHOULDER_MM)
        assert geom.leader_end == pytest.approx((-28.0, 6.0))
        _assert_centre_beyond_the_tip(
            geom.arrow_tip, geom.bend, geom.centre)

    def test_a_mark_arm_on_the_witness_is_not_drawn_twice(self):
        from kenforma.drawing.annotation.centerline import _trim_arm

        arm = ((0.0, 0.0), (6.4, 0.0))
        witness = ((-2.0, 0.0), (20.0, 0.0))
        assert _trim_arm(arm, [witness]) == []
        other = ((0.0, 0.0), (0.0, 6.4))
        assert _trim_arm(other, [witness]) == [other]

    def test_omitted_witnesses_are_not_drawn(self):
        view, face = _view_with_edge([(-20.0, 0.0), (20.0, 0.0)])
        drawing = Drawing(sheet=Sheet.B())
        drawing.view(view)
        dim = drawing.annotate(LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(100.0, 80.0),
            witnesses=False,
        ))
        geom, text = dim._layout(_Lines(), drawing)
        assert geom.witnesses is False
        backend = _Lines()
        _emit_dimension_svg(backend, geom, text)
        svg = '\n'.join(backend.lines)
        assert 'class="extension"' not in svg
        assert 'linear-dimension' in svg

    def test_a_bad_side_is_refused(self):
        view, face = _view_with_edge([(-20.0, 0.0), (20.0, 0.0)])
        with pytest.raises(ValueError, match='centreline_witness'):
            LinearDimension(
                from_=view.endpoint(face, at='corner_0'),
                to_=view.endpoint(face, at='corner_1'),
                pos=(100.0, 80.0),
                centreline_witness='hole',
            )


class TestWitnessOrigin:
    def test_the_extension_starts_at_the_origin(self):
        geom = _compute_geometry(
            a=(0.0, 0.0), b=(40.0, 0.0), pos=(20.0, -12.0),
            witness_b=(40.0, 18.0),
        )
        assert geom.ext_b_start[0] == pytest.approx(40.0)
        assert geom.ext_b_start[1] == pytest.approx(18.0 - DIM_EXTENSION_GAP)
        assert geom.dim_a[0] == pytest.approx(0.0)
        assert geom.dim_b[0] == pytest.approx(40.0)
        assert geom.ext_a_start[1] == pytest.approx(-DIM_EXTENSION_GAP)


class TestExtensionGap:
    def test_a_crossing_cuts_one_witness(self):
        geom = _compute_geometry(
            a=(0.0, 0.0), b=(80.0, 0.0), pos=(40.0, 30.0),
        )
        gap_a, gap_b = _gaps_for_boxes(geom, [(-4.0, 12.0, 8.0, 20.0)])
        assert gap_a is not None
        assert gap_b is None
        assert gap_a[0][1] < 12.0
        assert gap_a[1][1] > 20.0

    def test_layout_cuts_a_foreign_value(self):
        """The drawing does not pass the gap. Layout finds the text."""
        view, face = _view_with_edge([(-40.0, 0.0), (40.0, 0.0)])
        drawing = Drawing(sheet=Sheet.B())
        drawing.view(view)
        victim = drawing.annotate(LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(100.0, 70.0),
        ))

        class _Parked(LinearDimension):
            def _layout(self, backend, drawing):
                geom = _compute_geometry(
                    a=(0.0, 0.0), b=(10.0, 0.0), pos=(5.0, 8.0),
                    text='FOREIGN', text_height=DIM_TEXT_HEIGHT,
                )
                return replace(
                    geom, text_pos=(60.0, 85.0), text_angle=0.0,
                ), 'FOREIGN-VALUE'

        drawing.annotate(_Parked(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(100.0, 70.0),
        ))
        geom, _text = victim._layout(_Lines(), drawing)
        assert geom.ext_a_gap is not None or geom.ext_b_gap is not None


class TestTextSlide:
    def test_the_value_and_the_break_move_together(self):
        kwargs = dict(
            a=(0.0, 0.0), b=(80.0, 0.0), pos=(40.0, 12.0),
            text='12.00', text_height=DIM_TEXT_HEIGHT,
        )
        base = _compute_geometry(**kwargs)
        slid = _compute_geometry(**kwargs, text_along=6.0)
        assert slid.text_pos[0] == pytest.approx(base.text_pos[0] + 6.0)
        assert slid.text_pos[1] == pytest.approx(base.text_pos[1])
        pieces = _dimension_line_segments(slid)
        assert len(pieces) == 2
        centre = 0.5 * (pieces[0][1][0] + pieces[1][0][0])
        assert centre == pytest.approx(slid.text_pos[0])

    def test_zero_leaves_the_value_at_mid_span(self):
        geom = _compute_geometry(
            a=(0.0, 0.0), b=(80.0, 0.0), pos=(40.0, 12.0),
            text='12.00', text_height=DIM_TEXT_HEIGHT,
        )
        assert geom.text_pos[0] == pytest.approx(40.0)


#: Dimension, centreline, and layout classes a shipped script must
#: not subclass or monkeypatch. ``ViewPoint`` is not one of them:
#: an anchor that only projects a point is not a fake dimension.
_ENGINE_CLASSES = frozenset({
    'Annotation',
    'AngularDimension',
    'BaselineDimension',
    'Centerline',
    'ChainDimension',
    'DiametralDimension',
    'DiameterDimension',
    'FeatureControlFrame',
    'HoleCallout',
    'LinearDimension',
    'OrdinateDimension',
    'OriginDimension',
    'RadialDimension',
    'ThroughLineDimension',
    '_AngGeometry',
    '_CircularDimension',
    '_DatumRelativeDimension',
    '_DimGeometry',
    '_LeaderGeometry',
})

#: Names that used to be private layout patches on the shipped sheets.
_FORBIDDEN_NAMES = frozenset({
    '_DimGeometry',
    '_hole_dim_y',
    '_layout',
    '_outside_the_hole',
    'along_shift',
})


def _shipped_kendraws():
    """Every shipped ``.kendraw``. Fixtures under ``tests/`` stay out.

    ``drawings/*.kendraw`` and ``examples/**/*.kendraw`` are the
    trees the gate is named for. The first-hour script is the other
    shipped sheet; it is named, not discovered by walking the repo
    root.
    """
    found = list((REPO / 'drawings').glob('*.kendraw'))
    found.extend((REPO / 'examples').glob('**/*.kendraw'))
    tutorial = REPO / 'docs' / 'first-hour' / 'first_hour.kendraw'
    if tutorial.is_file():
        found.append(tutorial)
    return sorted(found)


def _base_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ''


def _root_name(node):
    while isinstance(node, ast.Attribute):
        node = node.value
    if isinstance(node, ast.Name):
        return node.id
    return ''


def _forbidden_base(name):
    if name in _ENGINE_CLASSES:
        return True
    return name.endswith('Dimension')


def _engine_private_attrs():
    """``_``-prefixed attributes of the dimension and layout classes."""
    from kenforma.drawing.annotation.centerline import Centerline
    from kenforma.drawing.annotation.dimension import (
        LinearDimension,
        _DimGeometry,
    )
    from kenforma.drawing.layout.lead_rulings import DimensionMargins

    names = set(_FORBIDDEN_NAMES)
    for cls in (LinearDimension, _DimGeometry, Centerline, DimensionMargins):
        names.update(
            name for name in dir(cls)
            if name.startswith('_') and not name.startswith('__')
        )
    return frozenset(names)


def kendraw_engine_offenses(source: str) -> list:
    """Why ``source`` fakes dimension or layout internals, if it does.

    An empty list is a script the gate accepts. The check is the
    AST, so a comment that names ``_layout`` does not fail.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [f'syntax error: {exc}']
    private = _engine_private_attrs()
    offenses = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for base in node.bases:
                name = _base_name(base)
                if _forbidden_base(name):
                    offenses.append(
                        f'line {node.lineno}: class {node.name} '
                        f'subclasses {name}'
                    )
        if isinstance(node, ast.Name) and node.id in _FORBIDDEN_NAMES:
            offenses.append(
                f'line {node.lineno}: uses {node.id}'
            )
        if isinstance(node, ast.Attribute):
            if node.attr in _FORBIDDEN_NAMES:
                offenses.append(
                    f'line {node.lineno}: uses {node.attr}'
                )
            elif (
                isinstance(node.ctx, ast.Store)
                and node.attr.startswith('_')
                and node.attr in private
            ):
                offenses.append(
                    f'line {node.lineno}: assigns {node.attr}'
                )
            if (
                isinstance(node.ctx, ast.Store)
                and _root_name(node.value) in _ENGINE_CLASSES
            ):
                offenses.append(
                    f'line {node.lineno}: monkeypatches '
                    f'{_root_name(node.value)}'
                )
        if isinstance(node, ast.Call):
            func = node.func
            is_setattr = (
                isinstance(func, ast.Name) and func.id == 'setattr'
            ) or (
                isinstance(func, ast.Attribute) and func.attr == 'setattr'
            )
            if is_setattr and node.args:
                root = _root_name(node.args[0])
                if root in _ENGINE_CLASSES:
                    offenses.append(
                        f'line {node.lineno}: monkeypatches {root}'
                    )
    return offenses


class TestShippedDrawingsDoNotPatchLayout:
    def test_every_shipped_kendraw_stays_off_engine_internals(self):
        paths = _shipped_kendraws()
        assert any(path.parent.name == 'drawings' for path in paths)
        assert (REPO / 'examples').is_dir()
        offenses = []
        for path in paths:
            for item in kendraw_engine_offenses(path.read_text(encoding='utf-8')):
                offenses.append(f'{path.relative_to(REPO)}: {item}')
        assert offenses == []

    def test_assigning_layout_fails_the_gate(self):
        offenses = kendraw_engine_offenses('ann._layout = None\n')
        assert any('_layout' in item for item in offenses)

    def test_subclassing_linear_dimension_fails_the_gate(self):
        offenses = kendraw_engine_offenses(
            'class Fake(LinearDimension):\n    pass\n'
        )
        assert any('LinearDimension' in item for item in offenses)


def _tests_on_path():
    import sys
    folder = str(Path(__file__).parent)
    if folder not in sys.path:
        sys.path.insert(0, folder)


def _hole_note_leaders(drawing):
    """Diameter and hole-callout leaders. A through-line is not one."""
    from kenforma.drawing.annotation.hole_callout import HoleCallout
    from kenforma.drawing.annotation.radial import (
        DiametralDimension,
        ThroughLineDimension,
    )

    found = []
    for ann in drawing.annotations:
        if isinstance(ann, ThroughLineDimension):
            continue
        if isinstance(ann, (DiametralDimension, HoleCallout)):
            found.append(ann)
    return found


def _resolve_hole_note(ann, drawing):
    backend = _Lines()
    if ann.__class__.__name__ == 'HoleCallout':
        return ann._resolve(backend)
    return ann._resolve(backend, drawing)


def _sheet_hole_note_groups(svg_text):
    """Circular-dimension groups that are diameter or hole notes.

    Line and polygon coordinates are sheet millimetres. The root
    group flips Y for the viewer; these attributes are written in
    the sheet frame, before that flip.
    """
    import xml.etree.ElementTree as ET

    _tests_on_path()
    from test_drawing_sheet_collisions import _local

    root = ET.fromstring(svg_text)
    groups = []

    def walk(element):
        classes = (element.get('class') or '').split()
        if (_local(element.tag) == 'g'
                and 'circular-dimension' in classes
                and 'through-line' not in classes
                and ('diametral' in classes or 'hole' in classes)):
            polygons = []
            lines = []
            for node in element:
                kind = _local(node.tag)
                if kind == 'polygon':
                    raw = node.get('points') or ''
                    nums = [float(n) for n in raw.replace(',', ' ').split()]
                    pts = [
                        (nums[i], nums[i + 1])
                        for i in range(0, len(nums) - 1, 2)
                    ]
                    if pts:
                        polygons.append(pts)
                elif kind == 'line':
                    lines.append((
                        float(node.get('x1') or 0.0),
                        float(node.get('y1') or 0.0),
                        float(node.get('x2') or 0.0),
                        float(node.get('y2') or 0.0),
                    ))
            groups.append((polygons, lines))
            return
        for child in list(element):
            walk(child)

    walk(root)
    return groups


def _callout_texts(svg_text):
    """Glyph boxes of linear and circular dimensions, sheet millimetres."""
    import xml.etree.ElementTree as ET

    _tests_on_path()
    from test_drawing_sheet_collisions import (
        _IDENT, _collect_text, _local, _mul, _transforms,
    )

    root = ET.fromstring(svg_text)
    texts = []

    def walk(element, matrix, in_callout):
        matrix = _mul(matrix, _transforms(element.get('transform')))
        classes = set((element.get('class') or '').split())
        here = in_callout or bool(
            classes & {'linear-dimension', 'circular-dimension'})
        if here and _local(element.tag) == 'text':
            _collect_text(element, matrix, texts)
        for child in list(element):
            walk(child, matrix, here)

    walk(root, _IDENT, False)
    return texts


def _assert_centre_beyond_the_tip(tip, bend, centre, where=''):
    """The centre lies on the tip-to-bend line, on the far side of the tip.

    ``|cross(bend-tip, centre-tip)| / |bend-tip|`` is the distance
    from the centre to that line. A negative dot puts the centre
    past the tip, opposite the bend.
    """
    vx = bend[0] - tip[0]
    vy = bend[1] - tip[1]
    wx = centre[0] - tip[0]
    wy = centre[1] - tip[1]
    span = math.hypot(vx, vy)
    assert span > 1e-6, where
    cross = abs(vx * wy - vy * wx) / span
    assert cross <= 0.05, f'{where} centre is {cross} mm off the run'
    assert vx * wx + vy * wy < 0.0, where


@pytest.mark.occ
def test_every_hole_note_leader_stops_on_the_circle(tmp_path):
    """Arrow tip on the rim, and a horizontal shoulder at the note.

    Checked on every regenerated sheet, not on one mug placement.
    """
    pytest.importorskip('OCC')
    _tests_on_path()
    from test_drawing_sheet_collisions import load_drawing, render_sheet_svg

    drawings = sorted((REPO / 'drawings').glob('*.kendraw'))
    assert drawings
    checked = 0
    for path in drawings:
        drawing = load_drawing(path)
        notes = _hole_note_leaders(drawing)
        if not notes:
            continue
        svg_path = tmp_path / f'{path.stem}.svg'
        render_sheet_svg(drawing, svg_path)
        groups = _sheet_hole_note_groups(svg_path.read_text(encoding='utf-8'))
        resolved = []
        for ann in notes:
            geom, _text = _resolve_hole_note(ann, drawing)
            if geom is None or geom.through_line:
                continue
            resolved.append(geom)
        assert len(groups) == len(resolved), path.name
        for geom, (polygons, lines) in zip(resolved, groups):
            assert polygons, path.name
            tip = polygons[0][0]
            assert math.dist(tip, geom.centre) == pytest.approx(
                geom.radius, abs=0.1), path.name
            assert math.dist(tip, geom.arrow_tip) == pytest.approx(0.0, abs=0.1)
            shoulders = [
                run for run in lines
                if abs(run[1] - run[3]) <= 0.05 and abs(run[0] - run[2]) >= 2.0
            ]
            assert shoulders, path.name
            landed = False
            for run in shoulders:
                for end in ((run[0], run[1]), (run[2], run[3])):
                    if math.dist(end, geom.leader_end) <= 0.1:
                        landed = True
            assert landed, path.name
            bend = None
            for run in shoulders:
                a = (run[0], run[1])
                b = (run[2], run[3])
                if math.dist(a, geom.leader_end) <= 0.1:
                    bend = b
                elif math.dist(b, geom.leader_end) <= 0.1:
                    bend = a
            assert bend is not None, path.name
            _assert_centre_beyond_the_tip(
                tip, bend, geom.centre, path.name)
            for vertex in polygons[0][1:]:
                assert math.dist(vertex, geom.centre) >= geom.radius, (
                    path.name)
            checked += 1
    assert checked >= 1


@pytest.mark.occ
def test_coffee_mug_callouts_keep_two_millimetres(tmp_path):
    """No two callout texts on the mug sit closer than 2 mm.

    Round 10 measured 1.26 mm between 66.04 and ⌀16.51 THRU.
    """
    pytest.importorskip('OCC')
    _tests_on_path()
    from test_drawing_sheet_collisions import (
        _box_gap, load_drawing, render_sheet_svg,
    )

    path = REPO / 'drawings' / 'coffee_mug.kendraw'
    drawing = load_drawing(path)
    svg_path = tmp_path / 'coffee_mug.svg'
    render_sheet_svg(drawing, svg_path)
    texts = _callout_texts(svg_path.read_text(encoding='utf-8'))
    handle = [box for box in texts if box[4] == '66.04']
    hole = [
        box for box in texts
        if '16.51' in box[4] and 'THRU' in box[4]
    ]
    assert len(handle) == 1
    assert len(hole) == 1
    assert _box_gap(handle[0], hole[0]) >= 2.0
