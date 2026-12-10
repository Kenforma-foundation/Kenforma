"""Shipped sheets against the placed title-block rectangle.

The frame is 190 mm by 92 mm. Every backend draws it inset by
``TITLE_BLOCK_MARGIN_MM`` from the lower-right corner, so on the
sheet the rectangle is

    (width - 190 - margin, margin,
     width - margin,       margin + 92)

That is the block that grew 10 mm to the left. Title-block lettering
is the block. A view, dimension, or other annotation enters it when
its sheet rectangle meets that one. Touching an edge does not.

An orthographic view whose projected bounding box misses the block
is clear: the box contains the view. When the box meets the block
and the view plane carries a sketch polyline, the outline is that
polyline (a wing's bounding box has an empty corner). A view with
no polyline on that plane is the box, which an axis-aligned plate
fills. A detail view is the part's bounding box clipped to the
magnification circle, scaled, and centred on ``pos``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.config import searching_from
from kenforma.drawing.backend._styles import SHEET_OUTLINE_STYLE
from kenforma.drawing.layout.auto import M_TO_MM
from kenforma.drawing.layout.title_block import (
    TITLE_BLOCK_HEIGHT_MM,
    TITLE_BLOCK_WIDTH_MM,
)
from kenforma.drawing.sheet import Sheet
from kenforma.drawing.view.detail import DetailView
from kenforma.drawing.view.section import SectionView

_ROOT = Path(__file__).resolve().parents[1]
_SHEETS = (
    *sorted((_ROOT / 'drawings').glob('*.kendraw')),
    _ROOT / 'docs' / 'first-hour' / 'first_hour.kendraw',
)

_PLANE = {
    'front': 'XZ', 'back': 'XZ',
    'top': 'XY', 'bottom': 'XY',
    'right': 'YZ', 'left': 'YZ',
}


def _load(path: Path):
    namespace = {'__name__': '__main__', '__file__': str(path)}
    source = path.read_text(encoding='utf-8')
    try:
        with searching_from(path):
            exec(compile(source, str(path), 'exec'), namespace)  # noqa: S102
    except Exception:
        pass
    drawing = namespace.get('d') or namespace.get('drawing')
    assert drawing is not None, path.name
    return drawing


def _block(sheet) -> tuple:
    from kenforma.drawing.layout.sheet_format import title_block_origin
    x0, y0 = title_block_origin(sheet)
    return (x0, y0, x0 + TITLE_BLOCK_WIDTH_MM, y0 + TITLE_BLOCK_HEIGHT_MM)


def _meets(a, b) -> bool:
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def _mm_box(part):
    (lo, hi) = part.bbox_si()
    return tuple(v * M_TO_MM for v in (*lo, *hi))


def _transform_corner(transform, x, y, z) -> tuple:
    """World-space corner. ``PartInstance.transform`` is SI, like ``bbox_si``."""
    if transform is None:
        return (x, y, z)
    return (
        float(transform[0][0]) * x + float(transform[0][1]) * y
        + float(transform[0][2]) * z + float(transform[0][3]),
        float(transform[1][0]) * x + float(transform[1][1]) * y
        + float(transform[1][2]) * z + float(transform[1][3]),
        float(transform[2][0]) * x + float(transform[2][1]) * y
        + float(transform[2][2]) * z + float(transform[2][3]),
    )


def _assembly_mm_box(assembly) -> tuple:
    """World AABB of every resolved instance, in millimetres.

    The renderer centres the projected box on ``view.pos``. An
    ``AssemblyView`` has no ``part``, so this is the same frame from
    the assembly's instance transforms and each part's ``bbox_si``.
    """
    big = 1e18
    lo = [big, big, big]
    hi = [-big, -big, -big]
    for inst in getattr(assembly, 'instances', ()) or ():
        part = getattr(inst, 'part', None)
        if part is None or not hasattr(part, 'bbox_si'):
            continue
        (plo, phi) = part.bbox_si()
        transform = getattr(inst, 'transform', None)
        for x in (plo[0], phi[0]):
            for y in (plo[1], phi[1]):
                for z in (plo[2], phi[2]):
                    wx, wy, wz = _transform_corner(transform, x, y, z)
                    if wx < lo[0]:
                        lo[0] = wx
                    if wy < lo[1]:
                        lo[1] = wy
                    if wz < lo[2]:
                        lo[2] = wz
                    if wx > hi[0]:
                        hi[0] = wx
                    if wy > hi[1]:
                        hi[1] = wy
                    if wz > hi[2]:
                        hi[2] = wz
    if lo[0] > hi[0]:
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    return tuple(v * M_TO_MM for v in (*lo, *hi))


def _view_mm_box(view) -> tuple:
    """The 3D millimetre box the renderer centres on ``view.pos``.

    A part view stays on ``part.bbox_si``. An ``AssemblyView`` has
    ``part is None`` and is measured from the assembly instead. That
    is the only extra branch; a part view is unchanged.
    """
    part = getattr(view, 'part', None)
    if part is not None:
        return _mm_box(part)
    assembly = getattr(view, 'assembly', None)
    if assembly is not None:
        return _assembly_mm_box(assembly)
    raise AttributeError(
        f'{type(view).__name__} has neither part nor assembly to measure'
    )


def _axes(projection):
    if projection in ('front', 'back'):
        return (0, 2)
    if projection in ('top', 'bottom'):
        return (0, 1)
    if projection in ('right', 'left'):
        return (1, 2)
    return None


def _centre(box, iu, iv):
    return ((box[iu] + box[iu + 3]) / 2.0, (box[iv] + box[iv + 3]) / 2.0)


def _place(view, u, v, box):
    axes = _axes(view.projection)
    cu, cv = _centre(box, *axes)
    scale = float(view.effective_scale)
    px, py = view.pos
    return ((u - cu) * scale + px, (v - cv) * scale + py)


def _aabb_on_sheet(view, box=None) -> tuple:
    frame = _view_mm_box(view)
    box = frame if box is None else box
    iu, iv = _axes(view.projection)
    u0, u1 = box[iu], box[iu + 3]
    v0, v1 = box[iv], box[iv + 3]
    corners = [_place(view, u, v, frame)
               for u in (u0, u1) for v in (v0, v1)]
    xs = [p[0] for p in corners]
    ys = [p[1] for p in corners]
    return (min(xs), min(ys), max(xs), max(ys))


def _plane_name(sketch) -> str:
    plane = getattr(sketch, 'plane', None)
    name = getattr(plane, 'name', None) or getattr(plane, 'value', '')
    text = str(name)
    for token in ('XY', 'XZ', 'YZ'):
        if token in text:
            return token
    return text


def _polylines(part, projection):
    want = _PLANE.get(projection)
    if want is None:
        return []
    found = []
    for feature in part.features:
        if getattr(feature, 'kind', None) != 'sketch':
            continue
        sketch = feature.params.get('sketch')
        if sketch is None or _plane_name(sketch) != want:
            continue
        for poly in getattr(sketch, '_polylines', {}).values():
            found.append(poly._points_si)
    return found


def _point_in_poly(x, y, poly) -> bool:
    inside = False
    j = len(poly) - 1
    for i, (xi, yi) in enumerate(poly):
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)
                and x < (xj - xi) * (y - yi) / (yj - yi) + xi):
            inside = not inside
        j = i
    return inside


def _cross(a, b, c, d) -> bool:
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def _poly_meets(poly, rect) -> bool:
    x0, y0, x1, y1 = rect
    if any(x0 < x < x1 and y0 < y < y1 for x, y in poly):
        return True
    edges = (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)),
             ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0)))
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        if any(_cross(a, b, c, d) for c, d in edges):
            return True
    return any(_point_in_poly(x, y, poly)
               for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))


def _feature_sheet_box(view, feature):
    bb = view.part.feature_bbox_si(feature, include_subtractive=False)
    if bb is None:
        return None
    (lo, hi) = bb
    box = tuple(v * M_TO_MM for v in (*lo, *hi))
    return _aabb_on_sheet(view, box)


def _owned_by_plane_sketch(part, feature, projection) -> bool:
    """An extrude of a polyline already tested on this view plane.

    The feature stores the sketch's name. That polyline is the
    silhouette, so the feature's own box is not a second outline.
    """
    want = _PLANE.get(projection)
    token = feature.params.get('sketch')
    if not isinstance(token, str) or want is None:
        return False
    for node in part.features:
        if getattr(node, 'kind', None) != 'sketch' or node.name != token:
            continue
        sketch = node.params.get('sketch')
        return sketch is not None and _plane_name(sketch) == want
    return False


def _view_hits(view, block) -> bool:
    if isinstance(view, DetailView):
        return _meets(_detail_box(view), block)
    if _axes(view.projection) is None:
        return False
    box = _aabb_on_sheet(view)
    if not _meets(box, block):
        return False
    if isinstance(view, SectionView):
        return True
    part = getattr(view, 'part', None)
    if part is None:
        # AssemblyView: the projected assembly AABB is the silhouette.
        return True
    polys = _polylines(part, view.projection)
    if not polys:
        return True
    part_box = _mm_box(part)
    for points in polys:
        # Polyline (u, v) is already the view plane: front is XZ,
        # top is XY, right is YZ.
        sheet_poly = [
            _place(view, u * M_TO_MM, v * M_TO_MM, part_box)
            for u, v in points
        ]
        if _poly_meets(sheet_poly, block):
            return True
    for feature in part.features:
        if getattr(feature, 'kind', None) == 'sketch':
            continue
        if _owned_by_plane_sketch(part, feature, view.projection):
            continue
        feature_box = _feature_sheet_box(view, feature)
        if feature_box is not None and _meets(feature_box, block):
            return True
    return False


def _detail_box(view) -> tuple:
    iu, iv = _axes(view.projection)
    box = _mm_box(view.part)
    centre = view.center_3d
    cu, cv = centre[iu], centre[iv]
    radius = float(view.radius_3d)
    u0 = max(box[iu], cu - radius)
    u1 = min(box[iu + 3], cu + radius)
    v0 = max(box[iv], cv - radius)
    v1 = min(box[iv + 3], cv + radius)
    scale = float(view.effective_scale)
    half_u = (u1 - u0) * scale / 2.0
    half_v = (v1 - v0) * scale / 2.0
    px, py = view.pos
    return (px - half_u, py - half_v, px + half_u, py + half_v)


def _annotation_boxes(ann):
    pos = getattr(ann, 'pos', None)
    name = type(ann).__name__
    if name == 'DatumFeatureSymbol' and pos is not None:
        from kenforma.drawing.annotation.datum_symbol import DATUM_BOX_SIZE_MM
        half = DATUM_BOX_SIZE_MM / 2.0
        x, y = pos
        return [(x - half, y - half, x + half, y + half)]
    if name == 'FeatureControlFrame' and pos is not None:
        from kenforma.drawing.annotation.gdt import compute_frame_geometry
        frame = compute_frame_geometry(ann, origin=(0.0, 0.0))
        x, y = pos
        return [(x - frame.width / 2.0, y - frame.height / 2.0,
                 x + frame.width / 2.0, y + frame.height / 2.0)]
    if name == 'RevisionBlock':
        from kenforma.drawing.annotation.revision_block import (
            compute_revision_block_geometry,
        )
        return [compute_revision_block_geometry(ann).bbox]
    if name == 'PartsList':
        from kenforma.drawing.annotation.parts_list import (
            compute_parts_list_geometry,
        )
        return [compute_parts_list_geometry(ann).bbox]
    if pos is not None:
        x, y = (float(pos[0]), float(pos[1]))
        return [(x, y, x, y)]
    return []


def _intrusions(path: Path) -> list:
    drawing = _load(path)
    found = []
    for face in drawing.sheets:
        block = _block(face.sheet)
        for index, view in enumerate(face.views):
            if _view_hits(view, block):
                label = getattr(view, 'projection', None) or type(view).__name__
                box = (_detail_box(view) if isinstance(view, DetailView)
                       else _aabb_on_sheet(view))
                shown = tuple(round(v, 2) for v in box)
                found.append(
                    f'{path.name} view {index} {type(view).__name__} '
                    f'{label} {shown}')
        for index, ann in enumerate(face.annotations):
            for box in _annotation_boxes(ann):
                if _meets(box, block):
                    found.append(
                        f'{path.name} annotation {index} {type(ann).__name__} {box}')
                    break
    return found


# Pre-existing ink that already entered the block. strict=True: when
# the ink moves clear, this XPASS and the mark has to be deleted.
# Not a skip and not an exclusion. Empty after the first_hour front
# view and its two dimension anchors were moved above the 92 mm block.
_PREEXISTING: dict = {}


def _sheet_params():
    params = []
    for path in _SHEETS:
        reason = _PREEXISTING.get(path.stem)
        marks = ([pytest.mark.xfail(strict=True, reason=reason)]
                 if reason is not None else [])
        params.append(pytest.param(path, marks=marks, id=path.stem))
    return params


@pytest.mark.parametrize('path', _sheet_params())
def test_ten_sheets_stay_out_of_the_title_block(path):
    """No view, dimension, or annotation on this sheet meets the block."""
    assert len(_SHEETS) == 10
    intrusions = _intrusions(path)
    assert not intrusions, '\n'.join(intrusions)


def test_first_hour_front_and_top_keep_the_view_gap():
    """Front and top stay ``VIEW_GAP_MM`` apart on the first-hour sheet.

    ``_aabb_on_sheet`` is the same box the title-block intrusion
    walk uses. No OCC.
    """
    from kenforma.drawing.layout.auto import VIEW_GAP_MM

    path = next(item for item in _SHEETS if item.stem == 'first_hour')
    drawing = _load(path)
    face = drawing.sheets[0]
    boxes = {
        view.projection: _aabb_on_sheet(view)
        for view in face.views
    }
    top = boxes['top']
    front = boxes['front']
    assert top[1] - front[3] >= VIEW_GAP_MM - 1e-9
    assert front[1] > 104.7
    assert top[3] < face.sheet.height_mm


def test_assembly_view_sheet_measures_from_the_assembly_bbox():
    """An AssemblyView has ``part is None``; measure it anyway.

    ``_aabb_on_sheet`` used to read ``view.part.bbox_si`` and raise
    ``AttributeError``. The renderer centres the projected assembly
    box on ``view.pos``; this fixture is that path, on a small sheet
    that stays clear of the title block.
    """
    path = (
        _ROOT / 'tests' / 'fixtures' / 'drawing_assembly_view_sheet'
        / 'sheet.kendraw'
    )
    drawing = _load(path)
    assert drawing.views, path
    view = drawing.views[0]
    assert type(view).__name__ == 'AssemblyView'
    assert view.part is None
    box = _aabb_on_sheet(view)
    assert box[2] > box[0] and box[3] > box[1]
    assert not _intrusions(path)


def _frame_inset_mm() -> float:
    """Inner edge of the sheet outline, millimetres in from the paper.

    PDF and LaTeX draw that outline on a path inset by half
    ``SHEET_OUTLINE_STYLE``'s stroke, and a stroke is centred on its
    path, so the inner edge is one stroke width in. SVG and DXF put
    the path on the sheet edge, so their inner edge is half a stroke
    in. The block has to clear the edge that sits further in. Both
    distances are that stroke width; neither is a chosen inset.
    """
    stroke = float(SHEET_OUTLINE_STYLE['stroke_width'])
    pdf_inner = stroke / 2.0 + stroke / 2.0
    svg_inner = stroke / 2.0
    return max(pdf_inner, svg_inner)


def _frame(sheet) -> tuple:
    """Sheet-frame rectangle the placed block has to lie inside."""
    inset = _frame_inset_mm()
    return (
        inset,
        inset,
        sheet.width_mm - inset,
        sheet.height_mm - inset,
    )


def _inside(inner, outer) -> bool:
    return (inner[0] >= outer[0] and inner[1] >= outer[1]
            and inner[2] <= outer[2] and inner[3] <= outer[3])


def _spares(block, frame) -> tuple:
    """Clearance from the placed block to the frame, mm.

    Order is left, right, bottom, top. Negative means the block
    crosses that side.
    """
    return (
        block[0] - frame[0],
        frame[2] - block[2],
        block[1] - frame[1],
        frame[3] - block[3],
    )


_REQUIRED_FACTORIES = frozenset({
    'A', 'B', 'C', 'D', 'E', 'A4', 'A3', 'A2', 'A1', 'A0',
})


def _factory_cases():
    """Both orientations of every named size factory. ``custom`` is not one."""
    cases = []
    for name, value in vars(Sheet).items():
        if name.startswith('_') or name == 'custom':
            continue
        if not isinstance(value, classmethod):
            continue
        native = getattr(Sheet, name)()
        width, height = native.width_mm, native.height_mm
        for landscape in (False, True):
            if landscape:
                wide, tall = max(width, height), min(width, height)
            else:
                wide, tall = min(width, height), max(width, height)
            orient = 'landscape' if landscape else 'portrait'
            sheet = (native if (wide, tall) == (width, height)
                     else Sheet.custom(wide, tall))
            cases.append(pytest.param(sheet, id=f'{name}-{orient}'))
    return cases


def test_named_sheet_factories_are_covered():
    """A through E and A4 through A0, each in both orientations."""
    ids = {param.id for param in _factory_cases()}
    found = {item.rsplit('-', 1)[0] for item in ids}
    assert _REQUIRED_FACTORIES <= found
    for name in _REQUIRED_FACTORIES:
        assert f'{name}-landscape' in ids
        assert f'{name}-portrait' in ids


@pytest.mark.parametrize('sheet', _factory_cases())
def test_title_block_fits_inside_the_frame(sheet):
    """The placed block, margin included, lies inside the sheet frame.

    Landscape and portrait of every ``Sheet`` size factory. A size
    that does not fit fails here. It is not an xfail, and the width
    stays where it is.
    """
    frame = _frame(sheet)
    block = _block(sheet)
    spare = tuple(round(v, 2) for v in _spares(block, frame))
    assert _inside(block, frame), (
        f'frame {tuple(round(v, 2) for v in frame)} '
        f'block {tuple(round(v, 2) for v in block)} '
        f'spare left,right,bottom,top {spare}'
    )
