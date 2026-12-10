"""
tests/test_drawing_view_auxiliary_occ.py
========================================
The auxiliary view on the solid the sheet actually draws.

The parent is the front view. That is the triangle: the gusset's
hypotenuse is edge-on there. The top view is on the sheet as well.
The auxiliary view is partial, so it draws that face and its boundary,
hinged on the edge, at true size.

``gusset_weldment``'s hypotenuse is a right triangle, 2.5 in of run by
3.0 in of rise, 0.375 in thick. The auxiliary view looks along the
face normal, so the long edge measures hypot(2.5, 3.0) inches and the
short edge measures 0.375 inches.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from kenforma.drawing.view._hidden_line import _occ_available

pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_available(),
        reason='pythonocc-core not available; auxiliary view OCC paths skipped.',
    ),
]

from kenforma.drawing import Drawing, OrthographicView, Sheet
from kenforma.drawing.annotation._svg_helpers import svg_font_size
from kenforma.drawing.layout.auto import (
    _bbox_overlap,
    _title_block_keep_out,
)
from kenforma.drawing.backend._styles import (
    FOLD_LINE_WIDTH_MM,
    LINE_WIDTH_VISIBLE_OUTLINE,
)
from kenforma.drawing.view.auxiliary import (
    AUXILIARY_LABEL_FONT_MM,
    AUXILIARY_LABEL_GAP_MM,
    _ARROW_STROKE_MM,
    _box_edges,
)
from kenforma.drawing.view.detail import DETAIL_LABEL_FONT_MM
from kenforma.drawing.view.section import SECTION_LABEL_FONT_MM
from kenforma.units import execute_kenforma_source


REPO = Path(__file__).parent.parent
INCH_MM = 25.4
TRUE_LENGTH_MM = math.hypot(2.5, 3.0) * INCH_MM
THICKNESS_MM = 0.375 * INCH_MM
#: Gap between the outlines' centrelines along the placement direction,
#: perpendicular to the face line, from the parent's extreme outline on
#: the side where the view is placed to VIEW A's outline, sheet mm. At
#: 0.6 mm strokes, 35.4 mm of clear paper remains. Third-angle that
#: extreme is the face line. First-angle it is the parent's far outline.
DISTANCE_MM = 36.0


def _gusset():
    source = (REPO / 'examples' / 'gusset_weldment.kenforma').read_text(encoding='utf-8')
    return execute_kenforma_source(source)['part']


def _inclined_name(part) -> str:
    from kenforma.drawing.binding.expected import expected_attrs
    from kenforma.drawing.view.orthographic import PROJECTION_DIRECTIONS

    found = []
    for face in part.named_faces():
        attrs = expected_attrs(face, part)
        if attrs.get('kind') != 'plane' or not attrs.get('normal'):
            continue
        normal = tuple(float(c) for c in attrs['normal'])
        length = math.sqrt(sum(c * c for c in normal))
        normal = tuple(c / length for c in normal)
        if all(
            abs(sum(a * b for a, b in zip(
                normal, PROJECTION_DIRECTIONS[name]))) < 1.0 - 1e-6
            for name in ('front', 'back', 'top', 'bottom', 'right', 'left')
        ):
            found.append(face.identifier)
    assert len(found) == 1, found
    return found[0]


def _tutorial(*, angle='third_angle', partial=True, fold_line=False,
              with_top=True):
    """The sheet a drafter would read.

    Front (the triangle) is the parent. Top sits above it on a
    third-angle sheet. The auxiliary view is partial unless a test
    asks for the whole part.
    """
    part = _gusset()
    name = _inclined_name(part)
    if angle == 'third_angle':
        front_pos = (520.0, 360.0)
        top_pos = (520.0, 700.0)
    else:
        front_pos = (280.0, 620.0)
        top_pos = (280.0, 300.0)
    drawing = Drawing(sheet=Sheet.E(projection=angle))
    front = drawing.view(OrthographicView(
        part, projection='front', pos=front_pos))
    top = None
    if with_top:
        top = drawing.view(OrthographicView(
            part, projection='top', pos=top_pos))
    aux = drawing.auxiliary_view(
        front, face=name, distance=DISTANCE_MM, label='A',
        partial=partial, fold_line=fold_line)
    return drawing, front, top, aux, part.named_face(name)


def _projected_length(view, edge) -> float:
    start = view.endpoint(edge, 'start').resolve()
    end = view.endpoint(edge, 'end').resolve()
    return math.hypot(start[0] - end[0], start[1] - end[1])


def _sheet_rect(view):
    data = view.hidden_line_data()
    assert data.bbox is not None
    xmin, ymin, xmax, ymax = data.bbox
    corners = (
        (xmin, ymin), (xmin, ymax), (xmax, ymin), (xmax, ymax),
    )
    points = [view.to_sheet(corner) for corner in corners]
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return (min(xs), min(ys), max(xs), max(ys))


def _hits(drawing):
    keep_out = _title_block_keep_out(drawing.sheet)
    rects = [_sheet_rect(view) for view in drawing.views]
    hits = []
    for index, rect in enumerate(rects):
        if _bbox_overlap(rect, keep_out):
            hits.append(('title-block', index))
    for i in range(len(rects)):
        for j in range(i + 1, len(rects)):
            if _bbox_overlap(rects[i], rects[j]):
                hits.append(('views', i, j))
    return hits


def _dot2(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _unit2(vector):
    length = math.hypot(vector[0], vector[1])
    return (vector[0] / length, vector[1] / length)


def _sheet_point(view, point3):
    from OCC.Core.gp import gp_Pnt

    from kenforma.drawing.view._hidden_line import _project_point

    local = _project_point(view.projector(), gp_Pnt(*point3))
    return view.to_sheet(local)


def _face_vertices(face):
    found = []
    for edge in face.edges:
        for point in (edge.start, edge.end):
            if all(math.dist(point, kept) > 0.01 for kept in found):
                found.append(point)
    return found


def _segments(points):
    return list(zip(points, points[1:]))


def _distance_to_segment(point, start, end):
    vx = end[0] - start[0]
    vy = end[1] - start[1]
    length_sq = vx * vx + vy * vy
    if length_sq < 1e-18:
        return math.hypot(point[0] - start[0], point[1] - start[1])
    t = ((point[0] - start[0]) * vx + (point[1] - start[1]) * vy) / length_sq
    t = min(1.0, max(0.0, t))
    return math.hypot(point[0] - (start[0] + t * vx),
                      point[1] - (start[1] + t * vy))


def _segments_cross(a, b, c, d):
    """True when the closed segments AB and CD properly cross or touch."""
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    def on_box(p, q, r):
        return (min(p[0], q[0]) - 1e-6 <= r[0] <= max(p[0], q[0]) + 1e-6
                and min(p[1], q[1]) - 1e-6 <= r[1] <= max(p[1], q[1]) + 1e-6)

    s1 = side(a, b, c)
    s2 = side(a, b, d)
    s3 = side(c, d, a)
    s4 = side(c, d, b)
    if s1 * s2 < 0 and s3 * s4 < 0:
        return True
    if abs(s1) <= 1e-6 and on_box(a, b, c):
        return True
    if abs(s2) <= 1e-6 and on_box(a, b, d):
        return True
    if abs(s3) <= 1e-6 and on_box(c, d, a):
        return True
    if abs(s4) <= 1e-6 and on_box(c, d, b):
        return True
    return False


def _parent_polylines(parent):
    return _outline_segments(parent)


def _outline_segments(view):
    data = view.hidden_line_data()
    segments = []
    for polyline in data.all_visible():
        points = [view.to_sheet((point[0], point[1])) for point in polyline]
        segments.extend(_segments(points))
    return segments


def _face_line(parent, face, fold):
    """The edge-on face as one segment in the parent's sheet frame.

    Independent of the placement code: the face vertices, projected
    through the parent, from one extreme along the fold to the other.
    """
    points = [_sheet_point(parent, point) for point in _face_vertices(face)]
    assert len(points) >= 2

    def along(point):
        return point[0] * fold[0] + point[1] * fold[1]

    ordered = sorted(points, key=along)
    return [(ordered[0], ordered[-1])]


def _outline_gap(left, right) -> float:
    """True segment distance. Zero when two segments cross in the middle.

    Endpoint-to-segment distance misses that crossing: the four ends
    can all sit clear of the other segment while the lines cut.
    """
    from kenforma.drawing.view.auxiliary import _segment_distance

    return min(
        _segment_distance(a, b, c, d)
        for a, b in left for c, d in right
    )


def _ink_gap(left, right, left_half, right_half) -> float:
    """Centreline distance minus half of each stroke. Glyphs use half 0."""
    return _outline_gap(left, right) - left_half - right_half


def _outlines_cross(left, right) -> bool:
    return any(
        _segments_cross(a, b, c, d)
        for a, b in left for c, d in right
    )


def _corridor(segments, fold):
    """Fold span of an outline: the stations the view occupies."""
    values = [_dot2(point, fold) for start, end in segments for point in (start, end)]
    assert values
    return (min(values), max(values))


def _placement_in_span(segments, fold, place, span, want_max):
    """Extreme placement coordinate of ink inside a fold-coordinate span.

    Independent of the placement code. A segment that only crosses the
    span is clipped to the boundary, so a corner outside the projectors
    does not count.
    """
    lo, hi = span
    best = None
    for start, end in segments:
        fa = _dot2(start, fold)
        fb = _dot2(end, fold)
        candidates = []
        if lo - 1e-6 <= fa <= hi + 1e-6:
            candidates.append(start)
        if lo - 1e-6 <= fb <= hi + 1e-6:
            candidates.append(end)
        delta = fb - fa
        if abs(delta) > 1e-12:
            for bound in (lo, hi):
                t = (bound - fa) / delta
                if -1e-9 <= t <= 1.0 + 1e-9:
                    t = min(1.0, max(0.0, t))
                    candidates.append((
                        start[0] + t * (end[0] - start[0]),
                        start[1] + t * (end[1] - start[1]),
                    ))
        for point in candidates:
            value = _dot2(point, place)
            if best is None or (value > best if want_max else value < best):
                best = value
    assert best is not None
    return best


def _clip_to_span(segments, fold, span):
    """Portions of ``segments`` whose fold coordinate lies in ``span``."""
    lo, hi = span
    clipped = []
    for start, end in segments:
        fa = _dot2(start, fold)
        fb = _dot2(end, fold)

        def at(t, start=start, end=end):
            return (
                start[0] + t * (end[0] - start[0]),
                start[1] + t * (end[1] - start[1]),
            )

        if abs(fb - fa) < 1e-12:
            if lo - 1e-6 <= fa <= hi + 1e-6:
                clipped.append((start, end))
            continue
        t_lo = (lo - fa) / (fb - fa)
        t_hi = (hi - fa) / (fb - fa)
        if t_lo > t_hi:
            t_lo, t_hi = t_hi, t_lo
        t0 = max(0.0, t_lo)
        t1 = min(1.0, t_hi)
        if t1 >= t0 - 1e-9:
            clipped.append((at(t0), at(t1)))
    return clipped


def _projection_gap(parent_ink, aux_ink, fold, place):
    """Clear gap along ``place`` from the parent's extreme outline.

    The corridor is the auxiliary outline. Third-angle the extreme is
    the edge-on face line. First-angle it is the far outline.
    """
    span = _corridor(aux_ink, fold)
    parent_hi = _placement_in_span(parent_ink, fold, place, span, True)
    aux_lo = _placement_in_span(aux_ink, fold, place, span, False)
    return aux_lo - parent_hi, parent_hi, span


def _view_groups(svg_text):
    """Each ``class="view"`` group's sheet-mm points, in draw order.

    The path data is view-local. The group's own transform is the one
    ``to_sheet`` applies, so the points come out in sheet millimetres.
    """
    root = ET.fromstring(svg_text)
    groups = []
    for element in root.iter():
        if not element.tag.endswith('g'):
            continue
        if 'view' not in (element.get('class') or '').split():
            continue
        transform = element.get('transform') or ''
        numbers = [float(n) for n in re.findall(
            r'[-+]?(?:\d+\.\d*|\d*\.\d+|\d+)(?:[eE][-+]?\d+)?', transform)]
        assert len(numbers) >= 5, transform
        px, py, scale, tx, ty = numbers[:5]
        points = []
        for path in element.iter():
            if not path.tag.endswith('path'):
                continue
            for match in re.finditer(
                    r'[ML]\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)',
                    path.get('d') or ''):
                x = float(match.group(1)) + tx
                y = float(match.group(2)) + ty
                points.append((x * scale + px, y * scale + py))
        groups.append(points)
    return groups


def _near(points, target, tol):
    return any(math.hypot(point[0] - target[0], point[1] - target[1]) <= tol
               for point in points)


class TestTrueLength:
    def test_an_edge_of_the_face_is_the_same_view(self):
        _drawing, parent, _top, aux, face = _tutorial()
        edge = face.edges[0]
        other = Drawing(sheet=Sheet.E())
        other_parent = other.view(OrthographicView(
            parent.part, projection='front', pos=parent.pos))
        by_edge = other.auxiliary_view(
            other_parent, edge=edge, distance=DISTANCE_MM, label='B',
            partial=True)
        assert by_edge.face_name == aux.face_name
        assert by_edge.look_dir == pytest.approx(aux.look_dir, abs=1e-9)
        assert by_edge.caption() == 'VIEW B'

    def test_the_partial_view_is_the_face_at_true_size(self):
        _drawing, parent, _top, aux, face = _tutorial()
        lengths = [_projected_length(aux, edge) for edge in face.edges]
        assert lengths, 'the inclined face has no edges'
        assert max(lengths) == pytest.approx(TRUE_LENGTH_MM, abs=1e-4)
        assert min(lengths) == pytest.approx(THICKNESS_MM, abs=1e-4)
        data = aux.hidden_line_data()
        assert data.hidden_sharp == []
        assert data.hidden_smooth == []
        assert len(data.visible_sharp) == len(face.edges)
        # The front view shows the hypotenuse, not the thickness.
        parent_lengths = [_projected_length(parent, edge) for edge in face.edges]
        assert max(parent_lengths) == pytest.approx(TRUE_LENGTH_MM, abs=1e-3)
        assert min(parent_lengths) < 1.0

    def test_a_full_view_still_omits_hidden_lines(self):
        _drawing, _parent, _top, aux, face = _tutorial(partial=False)
        data = aux.hidden_line_data()
        assert data.hidden_sharp == []
        assert data.hidden_smooth == []
        assert len(data.all_visible()) > len(face.edges)


class TestOrientationAndProjectors:
    def test_the_hypotenuse_stays_along_the_fold(self):
        """Thickness comes out across the fold. The hypotenuse does not turn."""
        _drawing, _parent, _top, aux, face = _tutorial()
        aux.hidden_line_data()
        fold = aux.fold_direction
        long_edge = max(face.edges, key=lambda edge: edge.length)
        short_edge = min(face.edges, key=lambda edge: edge.length)
        long_dir = _unit2((
            _sheet_point(aux, long_edge.end)[0] - _sheet_point(aux, long_edge.start)[0],
            _sheet_point(aux, long_edge.end)[1] - _sheet_point(aux, long_edge.start)[1],
        ))
        short_dir = _unit2((
            _sheet_point(aux, short_edge.end)[0] - _sheet_point(aux, short_edge.start)[0],
            _sheet_point(aux, short_edge.end)[1] - _sheet_point(aux, short_edge.start)[1],
        ))
        assert abs(_dot2(long_dir, fold)) == pytest.approx(1.0, abs=1e-6)
        assert abs(_dot2(short_dir, fold)) == pytest.approx(0.0, abs=1e-6)
        assert 'ROTATED' not in aux.caption()

    def test_projectors_meet_on_the_svg(self, tmp_path):
        """Each face vertex and its image lie on one fold-perpendicular.

        Measured on the SVG: the view-group transform is the sheet
        frame, and the path vertices are the projected points.
        """
        drawing, parent, _top, aux, face = _tutorial()
        out = tmp_path / 'aux.svg'
        drawing.export(str(out), backend='svg')
        groups = _view_groups(out.read_text(encoding='utf-8'))
        # front, top, auxiliary — draw order.
        assert len(groups) >= 3
        parent_ink, aux_ink = groups[0], groups[2]
        fold = aux.fold_direction
        for vertex in _face_vertices(face):
            on_parent = _sheet_point(parent, vertex)
            on_aux = _sheet_point(aux, vertex)
            slip = abs(_dot2(
                (on_aux[0] - on_parent[0], on_aux[1] - on_parent[1]),
                fold))
            assert slip <= 0.1, slip
            assert _near(parent_ink, on_parent, 0.05)
            assert _near(aux_ink, on_aux, 0.05)

    def test_third_angle_and_first_angle_place_opposite_ways(self):
        third, _front, _top, aux, _face = _tutorial(angle='third_angle')
        first, _front_b, _top_b, aux_b, _face_b = _tutorial(
            angle='first_angle', with_top=False)
        aux.hidden_line_data()
        aux_b.hidden_line_data()
        outward = aux.outward_direction

        def along(view, parent):
            return _dot2(
                (view.pos[0] - parent.pos[0], view.pos[1] - parent.pos[1]),
                outward)

        assert along(aux, third.views[0]) > 0.0
        assert along(aux_b, first.views[0]) < 0.0
        assert third.sheet.projection == 'third_angle'
        assert first.sheet.projection == 'first_angle'
        assert aux.caption() == 'VIEW A'
        assert aux_b.caption() == 'A'


class TestTheArrow:
    def test_the_arrow_is_outside_the_outline_and_points_at_the_edge(self):
        """The head is within 6 mm of the edge. The letter is ``A``.

        The hypotenuse of this weldment lies inside the front view's
        axis-aligned box, in the empty pocket beside the triangle. The
        arrow sits in that pocket. It does not cross the part outline.
        A point within 6 mm of the edge cannot also clear that box:
        the edge is about 90 mm inside it. The outline is the boundary
        that matters.
        """
        _drawing, parent, _top, aux, face = _tutorial()
        geom = _drawing.annotations[-1]._geometry()
        assert geom is not None
        tip, tail = geom['tip'], geom['tail']
        letter = geom['parent_label']
        assert letter[2] == 'A'
        assert geom['view_label'][2] == 'VIEW A'
        outward = aux.outward_direction
        toward_face = (tip[0] - tail[0], tip[1] - tail[1])
        assert _dot2(toward_face, outward) < 0
        edge_points = []
        for edge in face.edges:
            edge_points.append(_sheet_point(parent, edge.start))
            edge_points.append(_sheet_point(parent, edge.end))
        # The edge-on face is one segment. Distance from the tip to it.
        fold = aux.fold_direction

        def along(point):
            return _dot2(point, fold)

        ordered = sorted(edge_points, key=along)
        start, end = ordered[0], ordered[-1]
        assert _distance_to_segment(tip, start, end) <= 6.0
        assert _distance_to_segment(tip, start, end) > 1.0
        outline = _parent_polylines(parent)
        for segment in ((tail, tip),):
            for other in outline:
                assert not _segments_cross(segment[0], segment[1], other[0], other[1])
        for anchor in (tip, tail, (letter[0], letter[1])):
            nearest = min(_distance_to_segment(anchor, a, b) for a, b in outline)
            assert nearest > 1.0

    def test_svg_letters_the_arrow_and_captions_the_view(self, tmp_path):
        drawing, _parent, _top, _aux, _face = _tutorial()
        out = tmp_path / 'aux.svg'
        drawing.export(str(out), backend='svg')
        text = out.read_text(encoding='utf-8')
        root = ET.fromstring(text)
        strings = []
        sizes = []
        for element in root.iter():
            if element.tag.endswith('text') and element.text:
                strings.append(element.text)
                sizes.append(element.get('font-size'))
        assert 'A' in strings
        assert 'VIEW A' in strings
        assert svg_font_size(AUXILIARY_LABEL_FONT_MM) in sizes
        assert AUXILIARY_LABEL_FONT_MM == SECTION_LABEL_FONT_MM
        assert AUXILIARY_LABEL_FONT_MM == DETAIL_LABEL_FONT_MM
        assert AUXILIARY_LABEL_FONT_MM == 4.0
        assert 'auxiliary-arrow' in text
        assert 'class="view"' in text


def _expected_caption_xy(view):
    """Caption baseline the four backends have to hit.

    ISO sits the label gap above the sheet bbox. ASME sits under the
    view: ``to_sheet((cx, ymin))`` minus the same gap (Y14.3).
    """
    data = view.hidden_line_data()
    xmin, ymin, xmax, ymax = data.bbox
    cx = (xmin + xmax) / 2.0
    if view.sheet_projection == 'first_angle':
        sx, sy = view.to_sheet((cx, ymax))
        return (sx, sy + AUXILIARY_LABEL_GAP_MM)
    sx, sy = view.to_sheet((cx, ymin))
    return (sx, sy - AUXILIARY_LABEL_GAP_MM)


def _caption_box(view):
    """Sheet box of the caption: baseline, capital height, string width.

    The baseline is the lowest point of the capitals. ``VIEW A`` and
    ``A`` have no descenders, so the box is that baseline up to the
    capital line, centred on the view.
    """
    from reportlab.pdfbase.pdfmetrics import stringWidth

    from kenforma.drawing.backend._styles import lettering_em_size

    cx, baseline = view.label_sheet_xy()
    size = AUXILIARY_LABEL_FONT_MM
    width = stringWidth(view.caption(), 'Helvetica-Bold', lettering_em_size(size))
    return (cx - width / 2.0, baseline, cx + width / 2.0, baseline + size)


def _svg_text_anchors(svg_text):
    """``(x, y, text)`` for each text in the auxiliary-view group."""
    root = ET.fromstring(svg_text)
    found = []
    for group in root.iter():
        if not group.tag.endswith('g'):
            continue
        if 'auxiliary-view' not in (group.get('class') or '').split():
            continue
        for element in group.iter():
            if not element.tag.endswith('g'):
                continue
            transform = element.get('transform') or ''
            match = re.search(
                r'translate\(\s*([-+0-9.eE]+)\s*,\s*([-+0-9.eE]+)\s*\)'
                r'\s*scale\(1,-1\)',
                transform)
            if not match:
                continue
            x, y = float(match.group(1)), float(match.group(2))
            for child in element.iter():
                if child.tag.endswith('text') and (child.text or '').strip():
                    found.append((x, y, child.text.strip()))
    return found


def _dxf_text_anchors(path):
    """``(x, y, text)`` for each TEXT, at the alignment point."""
    import ezdxf

    doc = ezdxf.readfile(str(path))
    found = []
    for entity in doc.modelspace():
        if entity.dxftype() != 'TEXT':
            continue
        if int(entity.dxf.halign or 0) or int(entity.dxf.valign or 0):
            point = entity.dxf.align_point
        else:
            point = entity.dxf.insert
        found.append((float(point.x), float(point.y), entity.dxf.text))
    return found


def _tex_text_anchors(text):
    """``(x, y, text)`` for each TikZ node."""
    found = []
    for match in re.finditer(
            r'\\node\[.*?\] at \(([-+0-9.eE]+),([-+0-9.eE]+)\) \{([^{}]*)\};',
            text):
        found.append((
            float(match.group(1)), float(match.group(2)), match.group(3)))
    return found


def _pdf_text_anchors(stream):
    """``(x, y, text)`` baselines from the page content stream, in mm.

    ``pdf_draw_text`` translates to the anchor, then draws. A middle
    anchor shifts the text matrix to the string start, so the baseline
    centre is that translation.
    """
    found = []
    for match in re.finditer(r'\(([^)]*)\) Tj', stream):
        window = stream[max(0, match.start() - 500):match.start()]
        cms = re.findall(
            r'([-+0-9.eE]+) ([-+0-9.eE]+) ([-+0-9.eE]+) '
            r'([-+0-9.eE]+) ([-+0-9.eE]+) ([-+0-9.eE]+) cm',
            window)
        if not cms:
            continue
        found.append((float(cms[-1][4]), float(cms[-1][5]), match.group(1)))
    return found


def _pick_caption(anchors, caption, center_x):
    matches = [item for item in anchors if item[2] == caption]
    assert matches, anchors
    chosen = min(matches, key=lambda item: abs(item[0] - center_x))
    assert abs(chosen[0] - center_x) < 1.0, chosen
    return chosen


def _pdf_drawing_text(path):
    """The page content stream. Reportlab wraps it in ASCII85 and flate."""
    import base64
    import zlib

    raw = Path(path).read_bytes()
    match = re.search(
        rb'/Filter \[ /ASCII85Decode /FlateDecode \] /Length (\d+)\n>>\nstream\n',
        raw)
    blob = raw[match.end():match.end() + int(match.group(1))].strip()
    if blob.endswith(b'~>'):
        blob = blob[:-2]
    return zlib.decompress(base64.a85decode(blob, adobe=False)).decode('latin1')


class TestBackends:
    def test_pdf_draws_the_caption(self, tmp_path):
        pdfium = pytest.importorskip('pypdfium2')
        drawing, _parent, _top, _aux, _face = _tutorial()
        out = tmp_path / 'aux.pdf'
        drawing.export(str(out), backend='pdf')
        page = pdfium.PdfDocument(str(out))[0]
        text = page.get_textpage().get_text_bounded()
        assert 'VIEW A' in text

    def test_dxf_draws_the_letter(self, tmp_path):
        ezdxf = pytest.importorskip('ezdxf')
        drawing, _parent, _top, _aux, _face = _tutorial()
        out = tmp_path / 'aux.dxf'
        drawing.export(str(out), backend='dxf')
        raw = out.read_bytes()
        doc = ezdxf.readfile(str(out))
        texts = [entity.dxf.text
                 for entity in doc.modelspace()
                 if entity.dxftype() == 'TEXT']
        assert 'A' in texts
        assert 'VIEW A' in texts
        assert b'FOLD' not in raw

    def test_caption_position_follows_the_projection_on_every_backend(
            self, tmp_path):
        """ISO baseline is the bbox top plus the gap. ASME stays under.

        Pinned to ``to_sheet((cx, ymin))`` minus the gap on SVG, PDF,
        DXF and TikZ. The arrow letter is the other ``A`` on a
        first-angle sheet; the caption is the one centred on the view.
        """
        pytest.importorskip('ezdxf')
        for angle in ('third_angle', 'first_angle'):
            drawing, _parent, _top, aux, _face = _tutorial(
                angle=angle, with_top=False)
            expected = _expected_caption_xy(aux)
            placed = aux.label_sheet_xy()
            rect = _sheet_rect(aux)
            assert placed == pytest.approx(expected, abs=1e-9)
            if angle == 'first_angle':
                assert placed[1] > rect[3]
            else:
                assert placed[1] < rect[1]
            caption = aux.caption()

            svg = tmp_path / f'cap-{angle}.svg'
            drawing.export(str(svg), backend='svg')
            svg_anchor = _pick_caption(
                _svg_text_anchors(svg.read_text(encoding='utf-8')),
                caption, expected[0])

            pdf = tmp_path / f'cap-{angle}.pdf'
            drawing.export(str(pdf), backend='pdf')
            pdf_anchor = _pick_caption(
                _pdf_text_anchors(_pdf_drawing_text(pdf)),
                caption, expected[0])

            dxf = tmp_path / f'cap-{angle}.dxf'
            drawing.export(str(dxf), backend='dxf')
            dxf_anchor = _pick_caption(
                _dxf_text_anchors(dxf), caption, expected[0])

            tex = tmp_path / f'cap-{angle}.tex'
            drawing.export(str(tex), backend='latex')
            tex_anchor = _pick_caption(
                _tex_text_anchors(tex.read_text(encoding='utf-8')),
                caption, expected[0])

            for name, anchor in (
                ('svg', svg_anchor),
                ('pdf', pdf_anchor),
                ('dxf', dxf_anchor),
                ('tikz', tex_anchor),
            ):
                assert anchor[0] == pytest.approx(expected[0], abs=1e-3), (
                    angle, name, anchor, expected)
                assert anchor[1] == pytest.approx(expected[1], abs=1e-3), (
                    angle, name, anchor, expected)

    def test_a_fold_line_is_the_same_dash_on_every_backend(self, tmp_path):
        """ASME thin phantom and ISO 05.1, one string per standard."""
        from reportlab.lib.rl_accel import fp_str

        from kenforma.drawing.annotation._latex_helpers import dash_pattern
        from kenforma.drawing.backend._styles import fold_dasharray
        from kenforma.drawing.backend.dxf import _dxf_pattern
        from kenforma.drawing.view.auxiliary import _FOLD_LINETYPE

        ezdxf = pytest.importorskip('ezdxf')
        cases = (
            ('third_angle', 'VIEW A', True),
            ('first_angle', 'A', False),
        )
        for angle, caption, expect_view_word in cases:
            dash = fold_dasharray(angle)
            if angle == 'first_angle':
                # ISO 128-20 at d = 0.18: 24d 3d 0.5d 3d 0.5d 3d.
                assert dash == '4.32 0.54 0.09 0.54 0.09 0.54'
            drawing, _parent, _top, aux, _face = _tutorial(
                angle=angle, fold_line=True, with_top=angle == 'third_angle')
            assert aux.caption() == caption
            svg = tmp_path / f'fold-{angle}.svg'
            drawing.export(str(svg), backend='svg')
            svg_text = svg.read_text(encoding='utf-8')
            assert 'auxiliary-fold' in svg_text
            assert f'stroke-dasharray="{dash}"' in svg_text
            assert ('VIEW A' in svg_text) is expect_view_word

            pdf = tmp_path / f'fold-{angle}.pdf'
            drawing.export(str(pdf), backend='pdf')
            page = _pdf_drawing_text(pdf)
            assert '.18 w' in page
            assert f'[{fp_str([float(v) for v in dash.split()])}] 0 d' in page
            assert '.35 w' in page

            dxf = tmp_path / f'fold-{angle}.dxf'
            drawing.export(str(dxf), backend='dxf')
            doc = ezdxf.readfile(str(dxf))
            # Raw acad.lin inches are already scaled into the pattern.
            # $LTSCALE stays 1 so the hidden line is not scaled again.
            assert doc.header['$LTSCALE'] == 1.0
            pattern = [
                tag.value
                for tag in doc.linetypes.get(_FOLD_LINETYPE).pattern_tags.tags
                if tag.code in (40, 49)]
            assert pattern == pytest.approx(_dxf_pattern(dash))
            used = {
                entity.dxf.linetype
                for entity in doc.modelspace()
                if entity.dxf.hasattr('linetype') and entity.dxf.linetype
            }
            assert _FOLD_LINETYPE in used

            tex = tmp_path / f'fold-{angle}.tex'
            drawing.export(str(tex), backend='latex')
            assert dash_pattern(dash) in tex.read_text(encoding='utf-8')


_OUTLINE_HALF_MM = LINE_WIDTH_VISIBLE_OUTLINE / 2.0
_ARROW_HALF_MM = _ARROW_STROKE_MM / 2.0
_FOLD_HALF_MM = FOLD_LINE_WIDTH_MM / 2.0


class TestTheOutlineGap:
    def test_distance_is_the_ink_gap_on_both_angles(self):
        """25–40 mm along the placement direction, both angles.

        The gap is the true segment distance from the parent's extreme
        outline, inside the fold corridor, to VIEW A's outline.
        Third-angle that extreme is the edge-on face line. First-angle
        it is the far outline. On the third-angle sheet the ASME caption
        counts as VIEW A ink, so the view slides 0.196 mm further along
        the placement direction and the corridor is 36.196 mm. First-angle
        stays at ``distance``, 36.000 mm. Both stay inside 25–40 mm.
        A base-plate corner outside the corridor stays nearer than 25 mm
        on third-angle; that corner is not the gap. The outlines do not
        cross.
        """
        for angle, with_top in (('third_angle', True), ('first_angle', False)):
            drawing, parent, _top, aux, face = _tutorial(
                angle=angle, with_top=with_top)
            fold = aux.fold_direction
            place = aux.placement_direction
            face_line = _face_line(parent, face, fold)
            parent_ink = _outline_segments(parent)
            aux_ink = _outline_segments(aux)
            gap, parent_hi, span = _projection_gap(
                parent_ink, aux_ink, fold, place)
            face_at = _placement_in_span(face_line, fold, place, span, True)
            corridor = _outline_gap(_clip_to_span(parent_ink, fold, span), aux_ink)
            assert 25.0 <= corridor <= 40.0
            assert not _outlines_cross(parent_ink, aux_ink)
            nearest = _outline_gap(parent_ink, aux_ink)
            if angle == 'third_angle':
                assert gap == pytest.approx(36.196, abs=0.01)
                assert corridor == pytest.approx(36.196, abs=0.01)
                assert parent_hi == pytest.approx(face_at, abs=0.05)
                assert nearest == pytest.approx(23.172, abs=0.01)
                assert nearest < 25.0
            else:
                assert gap == pytest.approx(DISTANCE_MM, abs=0.05)
                assert corridor == pytest.approx(DISTANCE_MM, abs=0.05)
                assert parent_hi > face_at + 1.0
                assert nearest == pytest.approx(DISTANCE_MM, abs=0.05)
            assert _ink_gap(
                parent_ink, aux_ink, _OUTLINE_HALF_MM, _OUTLINE_HALF_MM,
            ) >= 3.0
            keep_out = _title_block_keep_out(drawing.sheet)
            assert not _bbox_overlap(_sheet_rect(aux), keep_out)
            assert not _bbox_overlap(_sheet_rect(parent), keep_out)


def _arrowhead_edges(geom):
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_HALF_WIDTH,
        DIM_ARROWHEAD_LENGTH,
    )

    tip = geom['tip']
    inward = geom['u_inward']
    perp = geom['u_perp']
    base = (
        tip[0] + DIM_ARROWHEAD_LENGTH * inward[0],
        tip[1] + DIM_ARROWHEAD_LENGTH * inward[1],
    )
    left = (
        base[0] + DIM_ARROWHEAD_HALF_WIDTH * perp[0],
        base[1] + DIM_ARROWHEAD_HALF_WIDTH * perp[1],
    )
    right = (
        base[0] - DIM_ARROWHEAD_HALF_WIDTH * perp[0],
        base[1] - DIM_ARROWHEAD_HALF_WIDTH * perp[1],
    )
    return ((tip, left), (left, right), (right, tip))


def _letter_box(geom):
    from kenforma.drawing.view.auxiliary import _text_box

    x, y, text = geom['parent_label']
    return _text_box((x, y), text)


class TestTheFoldLine:
    def test_the_fold_line_keeps_one_millimetre_of_ink(self):
        """Parallel to the fold, at least two dash periods, 1 mm of ink.

        Clearance is the true segment distance minus half of each
        stroke width, against the front view, the top view, VIEW A,
        the arrow, both letters, and the caption. A crossing is 0.
        """
        from kenforma.drawing.backend._styles import fold_dasharray

        for angle in ('third_angle', 'first_angle'):
            drawing, parent, top, aux, _face = _tutorial(
                angle=angle, fold_line=True, with_top=True)
            geom = drawing.annotations[-1]._geometry()
            assert geom is not None and geom['fold_line'] is not None
            start, end = geom['fold_line']
            length = math.hypot(end[0] - start[0], end[1] - start[1])
            period = sum(float(part) for part in fold_dasharray(angle).split())
            direction = (
                (end[0] - start[0]) / length,
                (end[1] - start[1]) / length,
            )
            assert abs(_dot2(direction, aux.fold_direction)) == pytest.approx(
                1.0, abs=1e-6)
            assert length + 1e-6 >= 2.0 * period
            if angle == 'first_angle':
                assert fold_dasharray(angle) == '4.32 0.54 0.09 0.54 0.09 0.54'
            line = ((start, end),)
            groups = (
                (_outline_segments(parent), _OUTLINE_HALF_MM),
                (_outline_segments(top), _OUTLINE_HALF_MM),
                (_outline_segments(aux), _OUTLINE_HALF_MM),
                (((geom['tail'], geom['tip']),), _ARROW_HALF_MM),
                (_arrowhead_edges(geom), 0.0),
                (_box_edges(_letter_box(geom)), 0.0),
                (_box_edges(_caption_box(aux)), 0.0),
            )
            for segments, half in groups:
                ink = _ink_gap(line, segments, _FOLD_HALF_MM, half)
                assert ink >= 1.0 - 1e-6, (angle, ink)
            parent_ink = _outline_segments(parent)
            aux_ink = _outline_segments(aux)
            gap, parent_hi, _span = _projection_gap(
                parent_ink, aux_ink, aux.fold_direction, aux.placement_direction)
            mid = ((start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0)
            mid_place = _dot2(mid, aux.placement_direction)
            assert parent_hi < mid_place < parent_hi + gap


def _assert_parent_clears_view_a(drawing, parent, top, aux):
    """Parent ink and VIEW A ink do not cross. The caption is included.

    Every pair keeps 3 mm of ink, on both projection angles. The
    caption is VIEW A ink in that check. On an ASME sheet it sits
    under the view. On an ISO sheet the letter stays above the view.
    The fold line moves to keep its own 1 mm. The caption does not.
    """
    geom = drawing.annotations[-1]._geometry()
    parent_groups = [
        ('front', _outline_segments(parent), _OUTLINE_HALF_MM),
    ]
    if top is not None:
        parent_groups.append(
            ('top', _outline_segments(top), _OUTLINE_HALF_MM))
    parent_groups.extend((
        ('arrow', ((geom['tail'], geom['tip']),), _ARROW_HALF_MM),
        ('arrowhead', _arrowhead_edges(geom), 0.0),
        ('letter', _box_edges(_letter_box(geom)), 0.0),
    ))
    view_groups = (
        ('outline', _outline_segments(aux), _OUTLINE_HALF_MM),
        ('caption', _box_edges(_caption_box(aux)), 0.0),
    )
    for left_name, left, left_half in parent_groups:
        for right_name, right, right_half in view_groups:
            assert not _outlines_cross(left, right)
            ink = _ink_gap(left, right, left_half, right_half)
            assert ink >= 3.0 - 1e-6, (left_name, right_name, ink)


class TestCollisionOnTheProjectedSheet:
    def test_third_angle_keeps_the_title_block_and_the_face_line_gap(self):
        """Blank sheet, then the tutorial sheet. The title block stays clear.

        The ink gap is the corridor distance from the face line. The ASME
        caption slide makes that corridor 36.196 mm, still inside 25–40 mm.
        View rectangles on a diagonal layout can overlap when the ink
        does not; this test does not treat those rectangles as hits.
        """
        blank = Drawing(sheet=Sheet.E())
        baseline = _hits(blank)
        drawing, parent, _top, aux, face = _tutorial()
        fold = aux.fold_direction
        place = aux.placement_direction
        face_line = _face_line(parent, face, fold)
        parent_ink = _outline_segments(parent)
        aux_ink = _outline_segments(aux)
        gap, parent_hi, span = _projection_gap(
            parent_ink, aux_ink, fold, place)
        face_at = _placement_in_span(face_line, fold, place, span, True)
        assert baseline == []
        assert not _bbox_overlap(
            _sheet_rect(aux), _title_block_keep_out(drawing.sheet))
        assert not _outlines_cross(parent_ink, aux_ink)
        assert parent_hi == pytest.approx(face_at, abs=0.05)
        assert gap == pytest.approx(36.196, abs=0.01)
        corridor = _outline_gap(_clip_to_span(parent_ink, fold, span), aux_ink)
        assert corridor == pytest.approx(36.196, abs=0.01)
        assert 25.0 <= corridor <= 40.0

    def test_parent_ink_clears_view_a_by_three_millimetres(self):
        """Front, top, arrow and letter against VIEW A's outline and caption.

        Both angles. Clearance is true segment distance minus half of
        each stroke width. Glyphs and the arrowhead contribute no
        half-width. Nothing crosses. Every pair, outline and caption,
        keeps 3 mm. On the third-angle sheet the caption sits under
        the view. On the first-angle sheet the letter stays above it.
        """
        for angle in ('third_angle', 'first_angle'):
            drawing, parent, top, aux, _face = _tutorial(
                angle=angle, with_top=True)
            _assert_parent_clears_view_a(drawing, parent, top, aux)
            caption = _caption_box(aux)
            assert not _bbox_overlap(
                caption, _title_block_keep_out(drawing.sheet))


def _deep_wedge():
    """A right triangle deeper along the projectors than ``distance``.

    The legs are 120 mm, so the altitude to the hypotenuse is
    120/√2 mm, about 84.9 mm. That is the depth from the edge-on face
    line to the far outline.
    """
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    units = UnitSystem('mm', 'degree')
    part = Part(
        name='wedge', units=units, material=Material.steel(),
        registry=ColorRegistry())

    @part.sketch(part.XZ_plane)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (120 * mm, 0 * mm),
            (0 * mm, 120 * mm),
        ], name='outline')
        return sk

    part.extrude(profile, depth=8 * mm, name='Wedge')
    return part


def _wedge_sheet(angle):
    part = _deep_wedge()
    name = _inclined_name(part)
    pos = (520.0, 400.0) if angle == 'third_angle' else (400.0, 520.0)
    drawing = Drawing(sheet=Sheet.E(projection=angle))
    parent = drawing.view(OrthographicView(
        part, projection='front', pos=pos))
    aux = drawing.auxiliary_view(
        parent, face=name, distance=DISTANCE_MM, label='A', partial=True)
    return drawing, parent, aux, part.named_face(name)


class TestADeeperPart:
    def test_a_part_deeper_than_distance_does_not_cross(self):
        """The body extends further along the projectors than ``distance``.

        A gap measured from the face line would run through that body
        on a first-angle sheet. The gap is measured from the extreme
        outline on the side where the view is placed, so the full
        outlines do not cross on either angle. First-angle keeps the
        example's 36.000 mm gap, inside 25–40 mm. On third-angle the
        ASME caption is VIEW A ink and reaches a parent vertex, so the
        outline gap opens to 54.849 mm until that box keeps 3 mm.
        """
        altitude = 120.0 / math.sqrt(2.0)
        assert altitude > DISTANCE_MM
        for angle in ('third_angle', 'first_angle'):
            drawing, parent, aux, face = _wedge_sheet(angle)
            fold = aux.fold_direction
            place = aux.placement_direction
            face_line = _face_line(parent, face, fold)
            parent_ink = _outline_segments(parent)
            aux_ink = _outline_segments(aux)
            gap, parent_hi, span = _projection_gap(
                parent_ink, aux_ink, fold, place)
            parent_lo = _placement_in_span(
                parent_ink, fold, place, span, False)
            face_at = _placement_in_span(face_line, fold, place, span, True)
            depth = parent_hi - parent_lo
            assert depth == pytest.approx(altitude, abs=0.5)
            assert depth > DISTANCE_MM
            corridor = _outline_gap(
                _clip_to_span(parent_ink, fold, span), aux_ink)
            assert not _outlines_cross(parent_ink, aux_ink)
            assert _ink_gap(
                parent_ink, aux_ink, _OUTLINE_HALF_MM, _OUTLINE_HALF_MM,
            ) >= 3.0
            _assert_parent_clears_view_a(drawing, parent, None, aux)
            if angle == 'third_angle':
                assert gap == pytest.approx(54.849, abs=0.01)
                assert corridor == pytest.approx(54.849, abs=0.01)
                assert parent_hi == pytest.approx(face_at, abs=0.05)
            else:
                assert gap == pytest.approx(DISTANCE_MM, abs=0.05)
                assert corridor == pytest.approx(DISTANCE_MM, abs=0.05)
                assert 25.0 <= corridor <= 40.0
                assert parent_hi > face_at + DISTANCE_MM


def _short_rib():
    """A short inclined edge, so ``VIEW A`` is wider than the view.

    The legs are 8 mm. The edge-on hypotenuse is 8√2 mm, about 11.3 mm.
    The plate is 12 mm thick. The ASME caption is wider than that edge
    along the fold, so the placement cannot be a weldment-only slide.
    """
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    units = UnitSystem('mm', 'degree')
    part = Part(
        name='rib', units=units, material=Material.steel(),
        registry=ColorRegistry())

    @part.sketch(part.XZ_plane)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (8 * mm, 0 * mm),
            (0 * mm, 8 * mm),
        ], name='outline')
        return sk

    part.extrude(profile, depth=12 * mm, name='Rib')
    return part


def _rib_sheet(angle):
    part = _short_rib()
    name = _inclined_name(part)
    pos = (520.0, 400.0) if angle == 'third_angle' else (400.0, 520.0)
    drawing = Drawing(sheet=Sheet.E(projection=angle))
    parent = drawing.view(OrthographicView(
        part, projection='front', pos=pos))
    aux = drawing.auxiliary_view(
        parent, face=name, distance=DISTANCE_MM, label='A', partial=True)
    return drawing, parent, aux, part.named_face(name)


class TestAWiderCaption:
    def test_a_caption_wider_than_the_view_keeps_three_millimetres(self):
        """The caption overhangs the view. Both angles still clear 3 mm.

        ``VIEW A`` is wider along the fold than the auxiliary outline.
        Placement counts that box as VIEW A ink and pushes only as far
        as the parent clearance needs. On third-angle that corridor is
        38.795 mm. First-angle stays at ``distance``. Both stay inside
        25–40 mm. The ISO letter stays above the view.
        """
        for angle in ('third_angle', 'first_angle'):
            drawing, parent, aux, _face = _rib_sheet(angle)
            fold = aux.fold_direction
            place = aux.placement_direction
            parent_ink = _outline_segments(parent)
            aux_ink = _outline_segments(aux)
            _gap, _parent_hi, span = _projection_gap(
                parent_ink, aux_ink, fold, place)
            view_span = span[1] - span[0]
            if angle == 'third_angle':
                caption_span = _corridor(
                    _box_edges(_caption_box(aux)), fold)
                assert caption_span[1] - caption_span[0] > view_span
            corridor = _outline_gap(
                _clip_to_span(parent_ink, fold, span), aux_ink)
            assert 25.0 <= corridor <= 40.0
            if angle == 'third_angle':
                assert corridor == pytest.approx(38.795, abs=0.01)
            else:
                assert corridor == pytest.approx(DISTANCE_MM, abs=0.05)
            _assert_parent_clears_view_a(drawing, parent, None, aux)
            data = aux.hidden_line_data()
            xmin, ymin, xmax, ymax = data.bbox
            cx = (xmin + xmax) / 2.0
            anchor = aux.label_sheet_xy()
            if angle == 'first_angle':
                _sx, sy = aux.to_sheet((cx, ymax))
                assert anchor[1] > sy
                assert aux.caption() == 'A'
            else:
                _sx, sy = aux.to_sheet((cx, ymin))
                assert anchor[1] < sy
                assert aux.caption() == 'VIEW A'
