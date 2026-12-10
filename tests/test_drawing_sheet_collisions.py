"""Text on a sheet must not touch a rule, another text, or geometry.

Renders every ``.kendraw`` under ``drawings/`` and ``examples/`` to
SVG and compares text bounding boxes with linework. The boxes use the face the title block fits with (DejaVu, bold
when the row is bold): capital 0.731 em, descender 0.21 em, and
``stringWidth`` for the advance. A layout that clears the fitter
clears here.

A gap under 0.15 mm counts as a touch. ``coffee_mug`` must be at
0. The other shipped sheets are recorded in
``tests/fixtures/sheet_collision_baseline.json``. Each count may
only go down: a sheet that exceeds its count fails, and a count
the sheet no longer reaches fails until the file is lowered.
Issue #2619 drives those remainders to 0, including ellipsized
titles.

Without pythonocc the views do not project, so the recorded
counts (they include hatch crossings) are not compared. The test
still renders every sheet, and ``coffee_mug`` must still be at 0.
Geometry collisions are what a machine with pythonocc adds.
"""

from __future__ import annotations

import json
import math
import runpy
from contextlib import contextmanager
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

REPO = Path(__file__).parent.parent

#: Gap, in sheet mm, below which two pieces of ink count as touching.
TOUCH_MM = 0.15

#: The sheet this change takes to zero. Not a baseline row.
MUST_BE_CLEAN = frozenset({'coffee_mug'})

#: Shrink-only remainders. Issue #2619 (Drawings, HIGH).
BASELINE_PATH = (
    REPO / 'tests' / 'fixtures' / 'sheet_collision_baseline.json')
BASELINE_ISSUE = 2619

_DIAMETER = '\u2300'


def _sheet_paths():
    found = []
    for folder in ('drawings', 'examples'):
        root = REPO / folder
        if root.is_dir():
            found.extend(sorted(root.glob('*.kendraw')))
    return found


@contextmanager
def _edges_if_unbound():
    """Let a sheet that indexes ``edges[n]`` load without a B-rep.

    With pythonocc the real edges come back and this is a no-op.
    Without it, ``NamedFace.edges`` is ``[]`` and those sheets raise
    ``IndexError`` before they build a drawing. Eight placeholders
    are enough for the indices the shipped sheets use; render then
    skips the annotation, the same way a missing kernel skips a view.
    """
    from kenforma.drawing.view._hidden_line import _occ_available
    if _occ_available():
        yield
        return
    from kenforma.geometry.face import NamedFace
    original = NamedFace.edges

    class _Placeholder:
        def __init__(self, face, index):
            self.parent_face = face
            self.index = index
            ident = getattr(face, 'identifier', 'face')
            self.identifier = f'{ident}.edge_{index}'

    def edges(self):
        found = original.fget(self)
        if found:
            return found
        return [_Placeholder(self, i) for i in range(8)]

    NamedFace.edges = property(edges)
    try:
        yield
    finally:
        NamedFace.edges = original


def load_drawing(path: Path):
    from kenforma.config import searching_from
    from kenforma.drawing._runner import _locate_drawing

    with _edges_if_unbound():
        with searching_from(path):
            namespace = runpy.run_path(str(path), run_name='__main__')
    drawing = _locate_drawing(namespace)
    if drawing is None:
        raise AssertionError(f'{path} did not build a Drawing')
    return drawing


def render_sheet_svg(drawing, out_path: Path) -> None:
    """SVG for the gate.

    A missing kernel raises ``HLRUnavailableError`` from a view,
    which ``Backend.render`` does not swallow — a blank sheet would
    hide the title block this gate exists to check. Views and
    annotations that need the kernel are skipped here, and the
    title block is still drawn. With the kernel, this is a normal
    render.
    """
    from kenforma.drawing.backend._backend_base import (
        _skippable_exceptions,
        _view_skippable_exceptions,
    )
    from kenforma.drawing.backend._styles import dim_text_height_for
    from kenforma.drawing.backend.svg import SVGBackend
    from kenforma.drawing.view._hidden_line import (
        HLRUnavailableError,
        _occ_available,
    )

    backend = SVGBackend()
    backend.dim_text_height = dim_text_height_for(drawing.sheet)
    backend.skipped = []
    backend.begin_drawing(drawing, out_path)
    backend.render_sheet(drawing.sheet)
    # Same hook as Backend._render_face: border, zones, revision
    # table, tolerance block, notes, sign-off, projection symbol.
    from kenforma.drawing.layout.sheet_format import draw_sheet_format
    draw_sheet_format(backend, drawing)
    view_catch = _view_skippable_exceptions()
    ann_catch = _skippable_exceptions()
    if not _occ_available():
        view_catch = view_catch + (
            HLRUnavailableError, ImportError, ModuleNotFoundError,
        )
        ann_catch = ann_catch + (
            HLRUnavailableError, ImportError, ModuleNotFoundError,
            RuntimeError,
        )
    for view in drawing.views:
        try:
            backend.render_view(view)
        except view_catch as exc:
            backend._record_skip(view, exc)
    for annotation in drawing.annotations:
        try:
            backend.render_annotation(annotation, drawing)
        except ann_catch as exc:
            backend._record_skip(annotation, exc)
    backend.render_title_block(drawing)
    from kenforma.drawing.layout.sheet_format import draw_projection_symbol
    draw_projection_symbol(backend, drawing)
    backend.finalize(out_path)


# ── SVG ink ──────────────────────────────────────────────────────────────────

_NS = '{http://www.w3.org/2000/svg}'
_CAPITAL_PER_EM = 0.731
_DESCENDER_PER_EM = 0.21
_ADVANCE_PER_EM = 0.6
_IDENT = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _mul(left, right):
    a, b, c, d, e, f = left
    A, B, C, D, E, F = right
    return (
        a * A + c * B, b * A + d * B,
        a * C + c * D, b * C + d * D,
        a * E + c * F + e, b * E + d * F + f,
    )


def _apply(matrix, x, y):
    a, b, c, d, e, f = matrix
    return (a * x + c * y + e, b * x + d * y + f)


def _scale_of(matrix):
    """Uniform scale of an SVG matrix, for paper stroke from view-local."""
    a, b, _c, _d, _e, _f = matrix
    return math.hypot(a, b)


def _transforms(value):
    """SVG transform list. The rightmost function applies first."""
    import re
    matrix = _IDENT
    if not value:
        return matrix
    for match in re.finditer(r'([a-zA-Z]+)\s*\(([^)]*)\)', value):
        name = match.group(1)
        nums = [float(n) for n in re.findall(
            r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?', match.group(2))]
        if name == 'translate':
            tx = nums[0] if nums else 0.0
            ty = nums[1] if len(nums) > 1 else 0.0
            step = (1, 0, 0, 1, tx, ty)
        elif name == 'scale':
            sx = nums[0] if nums else 1.0
            sy = nums[1] if len(nums) > 1 else sx
            step = (sx, 0, 0, sy, 0, 0)
        elif name == 'rotate':
            import math
            angle = math.radians(nums[0] if nums else 0.0)
            cos, sin = math.cos(angle), math.sin(angle)
            step = (cos, sin, -sin, cos, 0, 0)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                step = _mul(_mul((1, 0, 0, 1, cx, cy), step),
                            (1, 0, 0, 1, -cx, -cy))
        elif name == 'matrix' and len(nums) >= 6:
            step = tuple(nums[:6])
        else:
            continue
        matrix = _mul(matrix, step)
    return matrix


def _local(tag):
    if tag.startswith(_NS):
        return tag[len(_NS):]
    return tag


def _float_attr(element, name, default=None):
    raw = element.get(name)
    if raw is None or raw == '':
        return default
    return float(str(raw).replace('mm', '').strip())


#: A linear dimension's extension or dimension line. A leader on a
#: circle (``circular-dimension``) is a callout, not one of these.
_DIM_CLASS = 'linear-dimension'
#: Projected part ink a dimension line must not cross.
_GEOM_CLASSES = frozenset({
    'visible_sharp', 'visible_smooth', 'visible_outline', 'hatching',
})
#: A witness that stops this far from its own end is the extension
#: gap or an arrow tip, not a line through the part.
_END_PAD_MM = 0.8


def _parse_sheet_svg(svg_text: str):
    """Texts, stroked segments, and which dimension groups are narrow.

    A segment is ``(x0, y0, x1, y1, stroke, role, dim_id, classes)``.
    ``role`` is ``centerline`` for a centreline (exempt from the
    extension-reach and hatch checks), ``dimension`` inside a linear
    dimension, ``geometry`` for projected part ink. A text is
    ``(xmin, ymin, xmax, ymax, string, dim_id, font_size, in_title)``.
    """
    root = ET.fromstring(svg_text)
    texts = []
    segments = []
    narrow = set()
    dim_serial = 0

    def walk(element, matrix, stroke, dim_id, geom, in_title=False,
             inherited=frozenset()):
        nonlocal dim_serial
        local = _transforms(element.get('transform'))
        matrix = _mul(matrix, local)
        own = _float_attr(element, 'stroke-width')
        if own is not None:
            stroke = own
        # View groups write view-local width (sheet mm / scale). The
        # current matrix scale turns that back into a paper millimetre.
        paper = (stroke or 0.0) * _scale_of(matrix)
        classes = set((element.get('class') or '').split())
        marked = set(inherited) | classes
        if classes & {
                'title-block-wrapper', 'title-block', 'projection-symbol'}:
            # The cone is painted inside the PROJECTION cell after the
            # block fills. Treat it as title-block ink so #2697's
            # "Third Angle" / "First Angle" caption is not a sheet hit.
            in_title = True
        if _DIM_CLASS in classes and dim_id is None:
            dim_serial += 1
            dim_id = dim_serial
            if 'narrow-span' in classes:
                narrow.add(dim_id)
        if classes & _GEOM_CLASSES:
            geom = True
        name = _local(element.tag)
        if 'centerline' in classes:
            role = 'centerline'
        elif dim_id is not None:
            role = 'dimension'
        elif geom:
            role = 'geometry'
        else:
            role = 'other'
        if in_title:
            marked.add('title-block')
        if name == 'text':
            _collect_text(element, matrix, texts, dim_id, in_title=in_title)
        elif name == 'line':
            x1 = _float_attr(element, 'x1', 0.0)
            y1 = _float_attr(element, 'y1', 0.0)
            x2 = _float_attr(element, 'x2', 0.0)
            y2 = _float_attr(element, 'y2', 0.0)
            segments.append((*_apply(matrix, x1, y1),
                             *_apply(matrix, x2, y2), paper,
                             role, dim_id, frozenset(marked)))
        elif name == 'rect':
            x = _float_attr(element, 'x', 0.0)
            y = _float_attr(element, 'y', 0.0)
            w = _float_attr(element, 'width', 0.0)
            h = _float_attr(element, 'height', 0.0)
            corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
            pts = [_apply(matrix, px, py) for px, py in corners]
            for i in range(4):
                a, b = pts[i], pts[(i + 1) % 4]
                segments.append((*a, *b, paper, role, dim_id,
                                 frozenset(marked)))
        elif name in ('polyline', 'polygon'):
            raw = element.get('points') or ''
            nums = [float(n) for n in raw.replace(',', ' ').split()]
            pts = [_apply(matrix, nums[i], nums[i + 1])
                   for i in range(0, len(nums) - 1, 2)]
            for i in range(len(pts) - 1):
                segments.append((*pts[i], *pts[i + 1], paper,
                                 role, dim_id, frozenset(marked)))
            if name == 'polygon' and len(pts) > 2:
                segments.append((*pts[-1], *pts[0], paper,
                                 role, dim_id, frozenset(marked)))
        elif name == 'path':
            for a, b in _path_segments(element.get('d') or '', matrix):
                segments.append((*a, *b, paper, role, dim_id,
                                 frozenset(marked)))
        if name in ('title', 'desc'):
            return
        passed = frozenset(marked)
        for child in list(element):
            if _local(child.tag) in ('title', 'desc'):
                continue
            walk(child, matrix, stroke, dim_id, geom, in_title, passed)

    walk(root, _IDENT, 0.0, None, False)
    return texts, segments, narrow


def _is_zone_letter(text: str) -> bool:
    """A single zone letter or digit in the format band."""
    return len(text) == 1 and text.isalnum()


def collision_hits(svg_text: str) -> list:
    """``(kind, detail)`` for every touch in ``svg_text``.

    ``line`` is a stroke through text. ``text`` is two texts touching.
    ``geometry`` is a linear dimension's extension or dimension line
    crossing projected visible geometry or hatching. The crossing has
    to be in the interior of the dimension segment: an endpoint that
    merely meets an outline is the extension gap, not a hit.
    A centreline is not a dimension stroke, so it may cross hatching.
    Title-block ink against title-block ink is exempt. A zone letter
    or format tick is exempt only when it does not overlap title text.
    """
    texts, segments, _narrow = _parse_sheet_svg(svg_text)

    labels = {}
    for box in texts:
        if box[5] is not None:
            labels.setdefault(box[5], box[4])

    hits = []
    for i, box in enumerate(texts):
        for j in range(i + 1, len(texts)):
            if box[7] and texts[j][7]:
                continue
            # Zone letters sit in the format band the block abuts.
            # Skip only when the glyph does not overlap title text.
            if (box[7] or texts[j][7]) and (
                    _is_zone_letter(box[4]) or _is_zone_letter(texts[j][4])):
                if not _boxes_overlap(box, texts[j]):
                    continue
            if _box_gap(box, texts[j]) < TOUCH_MM:
                hits.append(('text', f'{box[4]!r} / {texts[j][4]!r}'))
        for seg in segments:
            x0, y0, x1, y1, width = seg[:5]
            if box[7] and 'title-block' in seg[7]:
                continue
            if box[7] and 'sheet-format' in seg[7]:
                # Format ticks. Count only an overlap of the glyph.
                if not _segment_hits_box(x0, y0, x1, y1, box, 0.5 * width):
                    continue
            pad = TOUCH_MM + 0.5 * width
            if _segment_hits_box(x0, y0, x1, y1, box, pad):
                hits.append(('line', box[4]))
    seen_geom = set()
    dim_segs = [seg for seg in segments if seg[5] == 'dimension']
    geom_segs = [seg for seg in segments if seg[5] == 'geometry']
    for dim in dim_segs:
        label = labels.get(dim[6], '')
        for geom in geom_segs:
            if not _crosses_interior(dim, geom, _END_PAD_MM):
                continue
            key = (label, round(dim[0], 2), round(dim[1], 2),
                   round(dim[2], 2), round(dim[3], 2))
            if key in seen_geom:
                continue
            seen_geom.add(key)
            hits.append(('geometry', label or 'dimension'))
            break
    return hits


#: An extension's feature end must land this close to an edge.
#: A centreline counts only when the witness lies on it.
_REACH_MM = 2.0
#: A witness this close to a dimension-line end cuts the value off
#: its line. An unbroken crossing farther in is allowed.
_LINE_END_MM = 1.0
#: Collinear ink closer than this is the same line.
_COLINEAR_MM = 0.4


def _seg_len(seg) -> float:
    return ((seg[2] - seg[0]) ** 2 + (seg[3] - seg[1]) ** 2) ** 0.5


def _point_seg_dist(px, py, seg) -> float:
    x0, y0, x1, y1 = seg[:4]
    dx, dy = x1 - x0, y1 - y0
    len2 = dx * dx + dy * dy
    if len2 < 1e-12:
        return ((px - x0) ** 2 + (py - y0) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / len2))
    qx, qy = x0 + t * dx, y0 + t * dy
    return ((px - qx) ** 2 + (py - qy) ** 2) ** 0.5


def _parallel(a, b) -> bool:
    ax, ay = a[2] - a[0], a[3] - a[1]
    bx, by = b[2] - b[0], b[3] - b[1]
    la, lb = _seg_len(a), _seg_len(b)
    if la < 1e-9 or lb < 1e-9:
        return False
    return abs(ax * by - ay * bx) / (la * lb) < 0.15


def _separation(a, b) -> float:
    length = _seg_len(a)
    if length < 1e-9:
        return 0.0
    nx = -(a[3] - a[1]) / length
    ny = (a[2] - a[0]) / length
    return abs((b[0] - a[0]) * nx + (b[1] - a[1]) * ny)


def _extension_lines(lines) -> list:
    """Witnesses of one linear dimension.

    New sheets mark them ``extension``. The 67de037f sheet does not,
    so a parallel pair longer than an arrowhead, and not collinear,
    is the witness pair.
    """
    classed = [
        line for line in lines
        if 'extension' in line[7] and _seg_len(line) >= 1.0
    ]
    if classed:
        return classed
    long = [line for line in lines if _seg_len(line) > 3.5]
    found = []
    seen = set()
    for i, left in enumerate(long):
        for right in long[i + 1:]:
            if not (_parallel(left, right) and _separation(left, right) > 1.0):
                continue
            for line in (left, right):
                key = tuple(round(value, 3) for value in line[:4])
                if key in seen:
                    continue
                seen.add(key)
                found.append(line)
    return found


def _witness_groups(lines) -> list:
    """Collinear pieces of one witness stay one witness."""
    groups = []
    for line in _extension_lines(lines):
        placed = False
        for group in groups:
            if (_parallel(line, group[0])
                    and _separation(line, group[0]) < 0.4):
                group.append(line)
                placed = True
                break
        if not placed:
            groups.append([line])
    return groups


def _seg_seg_dist(a, b) -> float:
    """Shortest distance between two segments."""
    if _crosses_interior(a, b, 0.0):
        return 0.0
    return min(
        _point_seg_dist(a[0], a[1], b),
        _point_seg_dist(a[2], a[3], b),
        _point_seg_dist(b[0], b[1], a),
        _point_seg_dist(b[2], b[3], a),
    )


def _on_feature_centreline(group, near, centreline, geometry) -> bool:
    """The witness lies on a centreline that meets the part.

    An unrelated centreline, including one 50 mm from every edge,
    does not excuse the witness. The centreline has to be the hole
    axis or the part axis: collinear with the witness, the near end
    within 2 mm of it, and the centreline itself on the geometry.
    """
    witness = group[0]
    if not _parallel(witness, centreline):
        return False
    if _separation(witness, centreline) > _COLINEAR_MM:
        return False
    if _point_seg_dist(near[0], near[1], centreline) > _REACH_MM:
        return False
    return any(
        _seg_seg_dist(centreline, edge) <= _REACH_MM + 1e-6
        for edge in geometry
    )


def extension_reach_flags(svg_text: str) -> list:
    """Labels whose witness starts more than 2 mm from the geometry.

    The near end is the endpoint farther from the value. A model edge
    or a vertex of that edge counts. A centreline counts only when the
    witness is collinear with it, the near end is within 2 mm of it,
    and that centreline meets the part (the hole axis or the part
    axis). Centreline strokes are not witnesses. With no projected
    geometry the check stays quiet.
    """
    texts, segments, _narrow = _parse_sheet_svg(svg_text)
    geometry = [seg for seg in segments if seg[5] == 'geometry']
    centrelines = [seg for seg in segments if seg[5] == 'centerline']
    if not geometry and not centrelines:
        return []
    by_dim = {}
    for seg in segments:
        if seg[5] == 'dimension' and seg[6] is not None:
            by_dim.setdefault(seg[6], []).append(seg)
    labels = {}
    centres = {}
    for box in texts:
        if box[5] is None:
            continue
        labels.setdefault(box[5], box[4])
        centres.setdefault(
            box[5], (0.5 * (box[0] + box[2]), 0.5 * (box[1] + box[3])))
    flags = []
    for dim_id, lines in by_dim.items():
        centre = centres.get(dim_id)
        if centre is None:
            continue
        label = labels.get(dim_id, '')
        for group in _witness_groups(lines):
            ends = [
                (line[i], line[i + 1])
                for line in group for i in (0, 2)
            ]
            near = max(
                ends,
                key=lambda point: (point[0] - centre[0]) ** 2
                + (point[1] - centre[1]) ** 2,
            )
            if geometry:
                dist = min(
                    _point_seg_dist(near[0], near[1], edge)
                    for edge in geometry)
            else:
                dist = float('inf')
            if dist <= _REACH_MM + 1e-6:
                continue
            if any(
                _on_feature_centreline(group, near, line, geometry)
                for line in centrelines
            ):
                continue
            flags.append(f'{label} ({dist:.2f} mm)')
            break
    return flags


def narrow_span_flags(svg_text: str) -> list:
    """Narrow-span values whose paper span holds the text.

    Andrew, 2026-09-13: the outside form is legal only when the text
    is wider than the span. Arrowheads are not reserved. Dropping
    the dimension line on a span that holds the text is a failure.
    """
    from kenforma.drawing.annotation.dimension import (
        _estimated_text_width_mm,
    )

    texts, segments, narrow = _parse_sheet_svg(svg_text)
    by_dim = {}
    for seg in segments:
        if seg[5] == 'dimension' and seg[6] in narrow:
            by_dim.setdefault(seg[6], []).append(seg)
    labels = {}
    sizes = {}
    for box in texts:
        if box[5] not in narrow:
            continue
        labels.setdefault(box[5], box[4])
        sizes.setdefault(box[5], box[6] if len(box) > 6 else 0.0)
    flags = []
    for dim_id, lines in by_dim.items():
        groups = _witness_groups(lines)
        if len(groups) < 2:
            continue
        span = _separation(groups[0][0], groups[1][0])
        label = labels.get(dim_id, '')
        em = sizes.get(dim_id) or 0.0
        capital = em * _CAPITAL_PER_EM if em else 3.5
        width = _estimated_text_width_mm(label, capital)
        if span + 1e-6 >= width:
            flags.append(f'{label} (span {span:.2f} mm)')
    return flags


def _perpendicular(a, b) -> bool:
    ax, ay = a[2] - a[0], a[3] - a[1]
    bx, by = b[2] - b[0], b[3] - b[1]
    la, lb = _seg_len(a), _seg_len(b)
    if la < 1e-9 or lb < 1e-9:
        return False
    return abs(ax * bx + ay * by) / (la * lb) < 0.2


def _dimension_line_runs(lines) -> list:
    """The dimension-line pieces, without witnesses or arrowheads.

    The dimension line is perpendicular to the witnesses. Arrowhead
    edges are not. With no witness, the longest stroke is the line.
    """
    witnesses = _extension_lines(lines)
    witness_keys = {
        tuple(round(value, 3) for value in line[:4])
        for line in witnesses
    }
    strokes = [
        line for line in lines
        if _seg_len(line) > 0.5
        and 'extension' not in line[7]
        and 'centerline' not in line[7]
        and tuple(round(value, 3) for value in line[:4]) not in witness_keys
    ]
    if not strokes:
        return []
    if witnesses:
        runs = [
            line for line in strokes if _perpendicular(line, witnesses[0])
        ]
        if runs:
            return runs
    axis = max(strokes, key=_seg_len)
    return [
        line for line in strokes
        if _parallel(line, axis) and _separation(line, axis) < _COLINEAR_MM
    ]


def _on_the_same_edge(witness, extensions) -> bool:
    """A witness that lies on the other dimension's own extension.

    Two sizes that share a feature edge are not one cutting the
    other's text off its line.
    """
    return any(
        _parallel(witness, ext) and _separation(witness, ext) < _COLINEAR_MM
        for ext in extensions
    )


def _text_gaps(runs) -> list:
    """Open spans between collinear dimension-line pieces."""
    if len(runs) < 2:
        return []
    axis = max(runs, key=_seg_len)
    length = _seg_len(axis)
    ux = (axis[2] - axis[0]) / length
    uy = (axis[3] - axis[1]) / length
    origin = axis[0] * ux + axis[1] * uy

    def projection(line):
        return sorted((
            line[0] * ux + line[1] * uy,
            line[2] * ux + line[3] * uy,
        ))

    spans = sorted(projection(line) for line in runs)

    def point(t):
        along = t - origin
        return (axis[0] + ux * along, axis[1] + uy * along)

    gaps = []
    end = spans[0][1]
    for start, stop in spans[1:]:
        if start - end > 0.5:
            gaps.append((*point(end), *point(start)))
        end = max(end, stop)
    return gaps


def _on_segment(t, tol_mm, length) -> bool:
    if length < 1e-9:
        return False
    return -tol_mm / length <= t <= 1.0 + tol_mm / length


def _line_params(host, other):
    """``(t, u)`` of the crossing, ``t`` along ``host`` and ``u`` along
    ``other``. ``None`` when the lines are parallel.
    """
    x0, y0, x1, y1 = host[:4]
    x2, y2, x3, y3 = other[:4]
    denom = (x0 - x1) * (y2 - y3) - (y0 - y1) * (x2 - x3)
    if abs(denom) < 1e-12:
        return None
    t = ((x0 - x2) * (y2 - y3) - (y0 - y2) * (x2 - x3)) / denom
    u = ((x0 - x2) * (y0 - y1) - (y0 - y2) * (x0 - x1)) / denom
    return t, u


def _cuts_text_off_the_line(witness, runs) -> bool:
    """A witness in the text gap, or within 1 mm of a line end.

    A crossing more than 1 mm inside a continuous piece is allowed.
    """
    length_of = _seg_len
    for gap in _text_gaps(runs):
        params = _line_params(gap, witness)
        if params is None:
            continue
        t, u = params
        if _on_segment(t, 0.05, length_of(gap)) and _on_segment(
                u, 0.05, length_of(witness)):
            return True
    for run in runs:
        params = _line_params(run, witness)
        if params is None:
            continue
        t, u = params
        run_len = length_of(run)
        wit_len = length_of(witness)
        if not _on_segment(u, 0.05, wit_len):
            continue
        along = t * run_len
        if along < 0.0:
            end_gap = -along
        elif along > run_len:
            end_gap = along - run_len
        else:
            end_gap = min(along, run_len - along)
            if end_gap > _LINE_END_MM:
                continue
        if end_gap <= _LINE_END_MM + 1e-6:
            return True
    return False


def extension_crossing_warnings(svg_text: str) -> list:
    """A witness that cuts another value off its dimension line.

    An unbroken crossing of a continuous dimension line is allowed.
    A witness within 1 mm of a dimension-line end, or through the gap
    where the line breaks for the text, counts.
    """
    texts, segments, _narrow = _parse_sheet_svg(svg_text)
    labels = {}
    for box in texts:
        if box[5] is not None:
            labels.setdefault(box[5], box[4])
    by_dim = {}
    for seg in segments:
        if seg[5] == 'dimension' and seg[6] is not None:
            by_dim.setdefault(seg[6], []).append(seg)
    warnings = []
    for left, left_lines in by_dim.items():
        exts = _extension_lines(left_lines)
        for right, right_lines in by_dim.items():
            if right == left:
                continue
            runs = _dimension_line_runs(right_lines)
            if not runs:
                continue
            others = _extension_lines(right_lines)
            if any(
                _cuts_text_off_the_line(ext, runs)
                and not _on_the_same_edge(ext, others)
                for ext in exts
            ):
                warnings.append(
                    f'{labels.get(left, "")} extension crosses '
                    f'{labels.get(right, "")}'
                )
    return warnings


def _crosses_interior(dim, geom, end_pad: float) -> bool:
    """True when the dimension segment cuts the geometry away from its ends."""
    x0, y0, x1, y1 = dim[:4]
    x2, y2, x3, y3 = geom[:4]

    def cross(ax, ay, bx, by, cx, cy):
        return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)

    d1 = cross(x2, y2, x3, y3, x0, y0)
    d2 = cross(x2, y2, x3, y3, x1, y1)
    d3 = cross(x0, y0, x1, y1, x2, y2)
    d4 = cross(x0, y0, x1, y1, x3, y3)
    if d1 * d2 >= 0 or d3 * d4 >= 0:
        return False
    denom = (x0 - x1) * (y2 - y3) - (y0 - y1) * (x2 - x3)
    if abs(denom) < 1e-12:
        return False
    t = ((x0 - x2) * (y2 - y3) - (y0 - y2) * (x2 - x3)) / denom
    length = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    if length < 1e-9:
        return False
    return min(t, 1.0 - t) * length > end_pad


def _text_advance(text, em, weight) -> float:
    """Ink width at the em the SVG wrote, on the face the fitter measured."""
    try:
        from kenforma.drawing.layout.title_block import (
            title_block_text_width_mm,
        )
        bold = str(weight or '').strip().lower() == 'bold'
        return title_block_text_width_mm(
            text, float(em), capital=False, bold=bold)
    except Exception:
        return len(text) * float(em) * _ADVANCE_PER_EM


def _collect_text(element, matrix, texts, dim_id=None, *, in_title=False):
    raw = element.text or ''
    text = ' '.join(raw.split())
    if not text:
        return
    size = _float_attr(element, 'font-size', 0.0) or 0.0
    if size <= 0:
        return
    x = _float_attr(element, 'x', 0.0)
    y = _float_attr(element, 'y', 0.0)
    width = _text_advance(text, size, element.get('font-weight'))
    anchor = (element.get('text-anchor') or 'start').strip()
    if anchor == 'middle':
        left = x - width / 2.0
    elif anchor == 'end':
        left = x - width
    else:
        left = x
    capital = _CAPITAL_PER_EM * size
    descender = _DESCENDER_PER_EM * size
    corners = (
        (left, y - capital),
        (left + width, y - capital),
        (left, y + descender),
        (left + width, y + descender),
    )
    mapped = [_apply(matrix, px, py) for px, py in corners]
    xs = [p[0] for p in mapped]
    ys = [p[1] for p in mapped]
    texts.append(
        (min(xs), min(ys), max(xs), max(ys), text, dim_id, size, in_title))


def _box_gap(a, b) -> float:
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    if dx and dy:
        return (dx * dx + dy * dy) ** 0.5
    return dx + dy


def _boxes_overlap(a, b) -> bool:
    """True when the rectangles share interior, not just a near miss."""
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _segment_hits_box(x0, y0, x1, y1, box, pad) -> bool:
    xmin, ymin, xmax, ymax = box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad
    if xmin <= x0 <= xmax and ymin <= y0 <= ymax:
        return True
    if xmin <= x1 <= xmax and ymin <= y1 <= ymax:
        return True
    # Cohen–Sutherland against the padded box.
    def code(x, y):
        c = 0
        if x < xmin:
            c |= 1
        elif x > xmax:
            c |= 2
        if y < ymin:
            c |= 4
        elif y > ymax:
            c |= 8
        return c
    c0, c1 = code(x0, y0), code(x1, y1)
    while True:
        if c0 == 0 and c1 == 0:
            return True
        if c0 & c1:
            return False
        out = c0 or c1
        if out & 8:
            x = x0 + (x1 - x0) * (ymax - y0) / (y1 - y0 or 1e-12)
            y = ymax
        elif out & 4:
            x = x0 + (x1 - x0) * (ymin - y0) / (y1 - y0 or 1e-12)
            y = ymin
        elif out & 2:
            y = y0 + (y1 - y0) * (xmax - x0) / (x1 - x0 or 1e-12)
            x = xmax
        else:
            y = y0 + (y1 - y0) * (xmin - x0) / (x1 - x0 or 1e-12)
            x = xmin
        if out == c0:
            x0, y0, c0 = x, y, code(x, y)
        else:
            x1, y1, c1 = x, y, code(x, y)


def _path_segments(d, matrix):
    import re
    tokens = re.findall(
        r'[MLHVZCSQTAmlhvzcsqta]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?',
        d,
    )
    idx = 0
    cx = cy = 0.0
    sx = sy = 0.0
    command = ''
    pts = []

    def take(n):
        nonlocal idx
        vals = []
        for _ in range(n):
            vals.append(float(tokens[idx]))
            idx += 1
        return vals

    def line_to(x, y):
        nonlocal cx, cy
        pts.append((cx, cy, x, y))
        cx, cy = x, y

    while idx < len(tokens):
        token = tokens[idx]
        if token[:1].isalpha():
            command = token
            idx += 1
        relative = command.islower()
        op = command.upper()
        if op == 'M':
            x, y = take(2)
            if relative:
                x, y = cx + x, cy + y
            cx, cy = x, y
            sx, sy = x, y
            command = 'l' if relative else 'L'
        elif op == 'L':
            x, y = take(2)
            if relative:
                x, y = cx + x, cy + y
            line_to(x, y)
        elif op == 'H':
            x = take(1)[0]
            if relative:
                x += cx
            line_to(x, cy)
        elif op == 'V':
            y = take(1)[0]
            if relative:
                y += cy
            line_to(cx, y)
        elif op in ('C', 'S', 'Q', 'T', 'A'):
            count = {'C': 6, 'S': 4, 'Q': 4, 'T': 2, 'A': 7}[op]
            nums = take(count)
            x, y = nums[-2], nums[-1]
            if relative:
                x, y = cx + x, cy + y
            line_to(x, y)
        elif op == 'Z':
            line_to(sx, sy)
        else:
            idx += 1
    for x0, y0, x1, y1 in pts:
        if abs(x0 - x1) < 1e-9 and abs(y0 - y1) < 1e-9:
            continue
        yield _apply(matrix, x0, y0), _apply(matrix, x1, y1)


def counts_for(paths=None) -> dict:
    """Stem → collision count, for the PR table and the gate."""
    rows = {}
    for path in paths or _sheet_paths():
        drawing = load_drawing(path)
        svg_path = path.with_suffix('.collision.svg')
        try:
            render_sheet_svg(drawing, svg_path)
            hits = collision_hits(svg_path.read_text(encoding='utf-8'))
        finally:
            if svg_path.exists():
                svg_path.unlink()
        rows[path.stem] = len(hits)
    return rows


# ── The estimate itself ──────────────────────────────────────────────────────

def test_a_baseline_on_a_rule_is_a_collision():
    svg = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <line x1="0" y1="10" x2="60" y2="10" stroke-width="0.3"/>
      <text x="2" y="10" font-size="6.84">CUSTOMER</text>
    </svg>'''
    assert collision_hits(svg)


def test_a_scaled_view_stroke_is_read_as_sheet_mm():
    """view_group_style writes view-local width; the pad is paper mm."""
    doubled = '''<svg xmlns="http://www.w3.org/2000/svg">
      <g transform="scale(2)">
        <line x1="0" y1="0" x2="10" y2="0" stroke-width="0.3"/>
      </g>
    </svg>'''
    _texts, segments, _narrow = _parse_sheet_svg(doubled)
    assert segments[0][4] == pytest.approx(0.6)
    halved = '''<svg xmlns="http://www.w3.org/2000/svg">
      <g transform="scale(0.5)">
        <line x1="0" y1="0" x2="10" y2="0" stroke-width="1.2"/>
      </g>
    </svg>'''
    _texts, segments, _narrow = _parse_sheet_svg(halved)
    assert segments[0][4] == pytest.approx(0.6)


def test_a_millimetre_of_clearance_is_not_a_collision():
    # Cap top of a 6.84 em is 5.0 mm above the baseline. The rule
    # sits 6 mm above that baseline: 1 mm clear, past the touch gap.
    svg = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <line x1="0" y1="4" x2="60" y2="4" stroke-width="0.3"/>
      <text x="2" y="10" font-size="6.84">CUSTOMER</text>
    </svg>'''
    assert collision_hits(svg) == []


def test_diameter_text_against_a_path_is_a_collision():
    """A detector test: diameter text sitting on a path is a hit.

    The path data has spaces between commands. Those spaces must not
    be tokens — ``float(' ')`` is what used to crash the gate once
    pythonocc emitted real view geometry.
    """
    svg = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <path d="M 8 10 L 50 10" stroke-width="0.6"/>
      <text x="12" y="10" font-size="5">⌀76.20</text>
    </svg>'''
    kinds = [kind for kind, _detail in collision_hits(svg)]
    assert 'line' in kinds


def test_an_extension_through_visible_geometry_is_a_collision():
    """An extension that crosses another view's outline is a hit.

    The crossing is in the interior of the extension. A witness that
    only meets the outline at its end is the extension gap.
    """
    crossed = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <g class="visible_sharp">
        <line x1="0" y1="20" x2="40" y2="20" stroke-width="0.6"/>
      </g>
      <g class="linear-dimension">
        <line x1="10" y1="0" x2="10" y2="36" stroke-width="0.3"/>
        <text x="14" y="8" font-size="3.5">16.51</text>
      </g>
    </svg>'''
    details = [detail for kind, detail in collision_hits(crossed)
               if kind == 'geometry']
    assert any('16.51' in detail for detail in details)


def test_a_line_through_dimension_text_is_a_collision():
    """Text struck by a line, including the dimension's own stroke."""
    struck = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <g class="linear-dimension">
        <line x1="0" y1="12" x2="50" y2="12" stroke-width="0.3"/>
        <text x="20" y="12" font-size="4" text-anchor="middle">30.48</text>
      </g>
    </svg>'''
    lines = [detail for kind, detail in collision_hits(struck)
             if kind == 'line']
    assert any('30.48' in detail for detail in lines)


def test_a_dimension_line_through_hatching_is_a_collision():
    """The gate sees projected geometry, not only text boxes.

    A linear-dimension extension that crosses a hatching line in its
    interior is a finding. A line that merely stops on the outline is
    the extension gap and is not.
    """
    crossed = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <g class="hatching">
        <line x1="0" y1="20" x2="40" y2="20" stroke-width="0.25"/>
      </g>
      <g class="linear-dimension">
        <line x1="10" y1="0" x2="10" y2="36" stroke-width="0.3"/>
        <text x="14" y="8" font-size="3.5">50.80</text>
      </g>
    </svg>'''
    details = [detail for kind, detail in collision_hits(crossed)
               if kind == 'geometry']
    assert any('50.80' in detail for detail in details)
    clear = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <g class="visible_sharp">
        <line x1="0" y1="20" x2="40" y2="20" stroke-width="0.6"/>
      </g>
      <g class="linear-dimension">
        <line x1="10" y1="20" x2="10" y2="36" stroke-width="0.3"/>
        <text x="14" y="34" font-size="3.5">50.80</text>
      </g>
    </svg>'''
    assert [hit for hit in collision_hits(clear) if hit[0] == 'geometry'] == []


@pytest.mark.occ
def test_the_old_coffee_mug_placement_crosses_the_part():
    """The cd91e264 sheet is the regression for projected geometry.

    Extension lines through the section are findings. The reach
    span cannot hold its text and both arrowheads, so that value
    is drawn outside and is not struck. The shipped sheet is not
    that placement.
    """
    from kenforma.drawing.view._hidden_line import _occ_available
    if not _occ_available():
        pytest.skip('projected geometry needs pythonocc')
    old = REPO / 'tests' / 'fixtures' / 'coffee_mug_cd91e264.kendraw'
    drawing = load_drawing(old)
    svg_path = old.with_suffix('.collision.svg')
    try:
        render_sheet_svg(drawing, svg_path)
        hits = collision_hits(svg_path.read_text(encoding='utf-8'))
    finally:
        if svg_path.exists():
            svg_path.unlink()
    geometry = [detail for kind, detail in hits if kind == 'geometry']
    lines = [detail for kind, detail in hits if kind == 'line']
    # The 2026-09-27 named-view turn flips this frozen placement's
    # picture. 16.51 and 50.80 no longer cross; 66.04 and 57.15 do.
    for needle in ('66.04', '57.15', '7.62', '17.78', '88.90', '30.48'):
        assert any(needle in detail for detail in geometry), (
            f'{needle} extension was not flagged: {geometry[:12]}'
        )
    assert not any('30.48' in detail for detail in lines), lines[:12]


@pytest.mark.occ
def test_the_shipped_coffee_mug_reach_is_not_struck():
    """The flagship 30.48 is clear of its own extension line.

    The cd91e264 placement is the case above. This sheet is the
    one that ships.
    """
    from kenforma.drawing.view._hidden_line import _occ_available
    if not _occ_available():
        pytest.skip('projected geometry needs pythonocc')
    path = REPO / 'drawings' / 'coffee_mug.kendraw'
    drawing = load_drawing(path)
    svg_path = path.with_suffix('.collision.svg')
    try:
        render_sheet_svg(drawing, svg_path)
        hits = collision_hits(svg_path.read_text(encoding='utf-8'))
    finally:
        if svg_path.exists():
            svg_path.unlink()
    struck = [
        detail for kind, detail in hits
        if kind == 'line' and '30.48' in detail
    ]
    assert struck == []
    crossed = [
        detail for kind, detail in hits
        if kind == 'geometry' and '30.48' in detail
    ]
    assert crossed == []


def test_the_67de037f_layout_fails_extension_reach_and_narrow_span():
    """The sheet the critique blocked, frozen as SVG.

    Re-rendering the kendraw would apply the paper-span rule and
    draw 57.15 and 66.04 with dimension lines, so this reads the
    SVG from that layout. G1 flags the three short witnesses.
    G2 flags a span that holds its text and was drawn without a
    dimension line. Under the 09-13 rule that is 57.15, 66.04, and
    30.48: 30.48's paper span holds the text once arrowheads are
    not reserved.
    """
    svg = (
        REPO / 'tests' / 'fixtures' / 'coffee_mug_67de037f.svg'
    ).read_text(encoding='utf-8')
    reach = extension_reach_flags(svg)
    narrow = narrow_span_flags(svg)
    for needle in ('57.15', '30.48', '7.62'):
        assert any(needle in item for item in reach), (needle, reach)
    for needle in ('57.15', '66.04', '30.48'):
        assert any(needle in item for item in narrow), (needle, narrow)
    for needle in ('7.62', '17.78', '5.08', '10.16'):
        assert not any(item.startswith(needle) for item in narrow), (
            needle, narrow)


def test_an_unrelated_centreline_does_not_excuse_a_witness():
    """A centreline 50 mm from the part is not the feature axis.

    The witness ends on that centreline, so a check that accepts any
    centreline stays quiet. The witness is not collinear with a
    centreline that meets the geometry, and the reach is the finding.
    """
    svg = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 80">
      <g class="visible_sharp">
        <line x1="0" y1="0" x2="30" y2="0" stroke-width="0.6"/>
      </g>
      <line class="centerline" x1="40" y1="50" x2="70" y2="50" stroke-width="0.3"/>
      <g class="linear-dimension">
        <line class="extension" x1="50" y1="8" x2="50" y2="50" stroke-width="0.3"/>
        <line class="extension" x1="80" y1="8" x2="80" y2="20" stroke-width="0.3"/>
        <text x="65" y="6" font-size="3.5">99.99</text>
      </g>
    </svg>'''
    flags = extension_reach_flags(svg)
    assert any(item.startswith('99.99') for item in flags), flags
    bare = svg.replace(
        '<line class="centerline" x1="40" y1="50" x2="70" y2="50" stroke-width="0.3"/>',
        '',
    )
    assert any(item.startswith('99.99') for item in extension_reach_flags(bare))
    # Collinear, and still 50 mm from the part: not the feature axis.
    collinear = svg.replace(
        'x1="40" y1="50" x2="70" y2="50"',
        'x1="50" y1="48" x2="50" y2="80"',
    )
    flags = extension_reach_flags(collinear)
    assert any(item.startswith('99.99') for item in flags), flags


def test_a_witness_on_the_feature_axis_still_reaches():
    """Collinear with the part axis, near end on it, axis meets the part."""
    svg = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 80">
      <g class="visible_sharp">
        <line x1="0" y1="0" x2="40" y2="0" stroke-width="0.6"/>
      </g>
      <line class="centerline" x1="10" y1="0" x2="10" y2="40" stroke-width="0.3"/>
      <g class="linear-dimension">
        <line class="extension" x1="10" y1="18" x2="10" y2="40" stroke-width="0.3"/>
        <line class="extension" x1="30" y1="0" x2="30" y2="18" stroke-width="0.3"/>
        <text x="20" y="16" font-size="3.5">40.00</text>
      </g>
    </svg>'''
    assert extension_reach_flags(svg) == []


def test_a_witness_through_the_text_gap_is_a_crossing():
    """The line is broken for the value, and the witness falls in the gap.

    It lands just past one piece, which is what cuts the text off the
    line. A continuous line crossed in its middle is not that fault.
    """
    gapped = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <g class="linear-dimension">
        <line class="extension" x1="22.883" y1="0" x2="22.883" y2="30" stroke-width="0.3"/>
        <text x="30" y="4" font-size="3.5">76.20</text>
      </g>
      <g class="linear-dimension">
        <line x1="10" y1="16" x2="22.491" y2="16" stroke-width="0.3"/>
        <line x1="40" y1="16" x2="60" y2="16" stroke-width="0.3"/>
        <text x="31" y="14" font-size="3.5">57.15</text>
      </g>
    </svg>'''
    flags = extension_crossing_warnings(gapped)
    assert any('76.20' in item and '57.15' in item for item in flags), flags
    continuous = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <g class="linear-dimension">
        <line class="extension" x1="30" y1="0" x2="30" y2="30" stroke-width="0.3"/>
        <text x="34" y="4" font-size="3.5">76.20</text>
      </g>
      <g class="linear-dimension">
        <line x1="10" y1="16" x2="60" y2="16" stroke-width="0.3"/>
        <text x="40" y="14" font-size="3.5">57.15</text>
      </g>
    </svg>'''
    assert extension_crossing_warnings(continuous) == []


def test_a_witness_within_a_millimetre_of_a_line_end_is_a_crossing():
    """No second piece: the witness passes 0.4 mm beyond the only end."""
    svg = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <g class="linear-dimension">
        <line class="extension" x1="30.4" y1="0" x2="30.4" y2="30" stroke-width="0.3"/>
        <text x="36" y="4" font-size="3.5">76.20</text>
      </g>
      <g class="linear-dimension">
        <line x1="10" y1="16" x2="30" y2="16" stroke-width="0.3"/>
        <text x="20" y="14" font-size="3.5">57.15</text>
      </g>
    </svg>'''
    flags = extension_crossing_warnings(svg)
    assert any('76.20' in item and '57.15' in item for item in flags), flags
    clear = svg.replace('x1="30.4"', 'x1="33"').replace('x2="30.4"', 'x2="33"')
    assert extension_crossing_warnings(clear) == []


def test_overlapping_text_counts():
    svg = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <text x="2" y="10" font-size="5">Andrew</text>
      <text x="8" y="10" font-size="5">Duggleby</text>
    </svg>'''
    kinds = [kind for kind, _detail in collision_hits(svg)]
    assert kinds == ['text']


def test_a_hidden_line_or_leader_over_title_text_is_a_collision():
    """Drawing ink over title-block text is a hit; title ink is not.

    Hidden lines and leaders are ``role=='other'``. The gate used to
    skip every such stroke against title-block text, which hid real
    overprints. Title-block ink against itself stays exempt. A zone
    letter that merely abuts the block is not a hit; one that
    overprints title text is.
    """
    hidden = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <g class="title-block">
        <text x="2" y="10" font-size="6.84">TITLE</text>
      </g>
      <g class="hidden_sharp">
        <line x1="0" y1="10" x2="60" y2="10" stroke-width="0.35"/>
      </g>
    </svg>'''
    hidden_hits = [detail for kind, detail in collision_hits(hidden)
                   if kind == 'line']
    assert any('TITLE' in detail for detail in hidden_hits), hidden_hits

    leader = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <g class="title-block">
        <text x="2" y="10" font-size="6.84">TITLE</text>
      </g>
      <g class="leader">
        <line x1="0" y1="10" x2="60" y2="10" stroke-width="0.25"/>
      </g>
    </svg>'''
    leader_hits = [detail for kind, detail in collision_hits(leader)
                   if kind == 'line']
    assert any('TITLE' in detail for detail in leader_hits), leader_hits

    own = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <g class="title-block">
        <line x1="0" y1="10" x2="60" y2="10" stroke-width="0.3"/>
        <text x="2" y="10" font-size="6.84">TITLE</text>
      </g>
    </svg>'''
    assert collision_hits(own) == []

    # Zone C overprints TITLE. A format-band A that only abuts does not.
    over = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <g class="title-block">
        <text x="2" y="10" font-size="6.84">TITLE</text>
      </g>
      <g class="sheet-format">
        <text x="8" y="10" font-size="6.84">C</text>
      </g>
    </svg>'''
    over_hits = [detail for kind, detail in collision_hits(over)
                 if kind == 'text']
    assert any('TITLE' in detail and "'C'" in detail for detail in over_hits), (
        over_hits)

    clear = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">
      <g class="title-block">
        <text x="2" y="10" font-size="6.84">TITLE</text>
      </g>
      <g class="sheet-format">
        <text x="70" y="30" font-size="6.84">A</text>
        <line x1="68" y1="0" x2="68" y2="4" stroke-width="0.25"/>
      </g>
    </svg>'''
    assert collision_hits(clear) == []


# ── Every shipped sheet ──────────────────────────────────────────────────────

def collision_baseline() -> dict:
    """Stem → hit count. Every row is issue #2619. Counts only fall."""
    data = json.loads(BASELINE_PATH.read_text(encoding='utf-8'))
    sheets = data['sheets']
    problems = []
    if data.get('issue') != BASELINE_ISSUE:
        problems.append(f'file issue is {data.get("issue")!r}')
    for stem, row in sheets.items():
        if row.get('issue') != BASELINE_ISSUE:
            problems.append(f'{stem} issue is {row.get("issue")!r}')
        hits = row.get('hits')
        if type(hits) is not int or hits < 0:
            problems.append(f'{stem} hits {hits!r} is not a count')
    if problems:
        raise AssertionError('; '.join(problems))
    return {stem: row['hits'] for stem, row in sheets.items()}


def _svg_texts(svg_text: str) -> list:
    root = ET.fromstring(svg_text)
    return [
        ''.join(node.itertext())
        for node in root.iter(f'{_NS}text')
    ]


def _coffee_mug_bore_problems(svg_text: str) -> list:
    """Both bores are diameters. The handle height is the linear 66.04."""
    texts = _svg_texts(svg_text)
    problems = []
    if not any('78.74' in item and _DIAMETER in item for item in texts):
        problems.append('rim bore ⌀78.74 is not on the sheet')
    if not any('66.04' in item and _DIAMETER in item for item in texts):
        problems.append('base bore ⌀66.04 is not on the sheet')
    if not any('66.04' in item and _DIAMETER not in item for item in texts):
        problems.append('handle height 66.04 is missing or was drawn as a bore')
    return problems


def test_every_example_sheet_is_under_the_collision_gate(tmp_path, capsys):
    """Every shipped sheet, then one assertion.

    ``coffee_mug`` is 0 and carries both bores. The other sheets
    match the shrink-only baseline. A miss on one sheet does not
    hide the rest.
    """
    from kenforma.drawing.view._hidden_line import _occ_available

    paths = _sheet_paths()
    assert paths, 'no .kendraw sheets found'
    rows = {}
    details = {}
    svg_text = {}
    for path in paths:
        drawing = load_drawing(path)
        svg_path = tmp_path / f'{path.stem}.svg'
        render_sheet_svg(drawing, svg_path)
        text = svg_path.read_text(encoding='utf-8')
        hits = collision_hits(text)
        rows[path.stem] = len(hits)
        details[path.stem] = hits[:8]
        svg_text[path.stem] = text
    table = '\n'.join(
        f'{stem:28} {rows[stem]}' for stem in sorted(rows))
    print(table)

    problems = []
    for stem in sorted(MUST_BE_CLEAN):
        if stem not in rows:
            problems.append(f'{stem} was not rendered')
            continue
        if rows[stem] != 0:
            problems.append(
                f'{stem} has {rows[stem]} collisions: {details[stem]}')
    if _occ_available() and 'coffee_mug' in svg_text:
        problems.extend(
            _coffee_mug_bore_problems(svg_text['coffee_mug']))
        for stem in sorted(svg_text):
            reach = extension_reach_flags(svg_text[stem])
            missing = narrow_span_flags(svg_text[stem])
            if reach:
                problems.append(
                    f'{stem} extension reach: {reach[:8]}')
            if missing:
                problems.append(
                    f'{stem} missing dimension line: {missing[:8]}')
            warnings = extension_crossing_warnings(svg_text[stem])
            if warnings:
                print(f'{stem} extension crossings: {warnings[:6]}')

    # Hatch crossings need the kernel. Without it every sheet is
    # format-only and the recorded counts would look stale.
    if _occ_available():
        recorded = collision_baseline()
        if MUST_BE_CLEAN & recorded.keys():
            problems.append(
                f'baseline includes a clean sheet: '
                f'{sorted(MUST_BE_CLEAN & recorded.keys())}')
        for stem in sorted(rows):
            if stem in MUST_BE_CLEAN:
                continue
            if stem not in recorded:
                problems.append(f'{stem} has no baseline row')
                continue
            expected = recorded[stem]
            actual = rows[stem]
            if actual > expected:
                problems.append(
                    f'{stem}: {actual} collisions exceeds '
                    f'{expected}: {details[stem]}')
            elif actual < expected:
                problems.append(
                    f'{stem}: {actual} is under the recorded '
                    f'{expected}; lower the baseline')
        for stem in sorted(recorded):
            if stem not in rows:
                problems.append(f'baseline sheet {stem} is not shipped')
    else:
        collision_baseline()

    captured = capsys.readouterr()
    if 'coffee_mug' not in captured.out:
        problems.append('the table did not list coffee_mug')
    assert problems == [], table + '\n' + '\n'.join(problems)
