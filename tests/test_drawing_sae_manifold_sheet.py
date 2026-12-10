"""
tests/test_drawing_sae_manifold_sheet.py
=========================================
The first shipped sheet to carry a radius callout on a real rounding.

PR #314 proved a ``RadialDimension`` resolves a K1 rounding face and
prints its radius, then said what was missing: no example part was
filleted, so the path from ``part.fillet(...)`` to an ``R`` on a sheet
was exercised only against a fixture. The kernel seat's edge break on
``sae_manifold`` closed the first half. ``drawings/sae_manifold.kendraw``
closes the second — the same gap ``gusset_weldment`` closed for weld
symbols, and for the same reason: a feature whose only coverage is a
test module is a feature nobody has looked at.

``tests/test_drawings_sweep.py`` already renders every shipped
``.kendraw`` to every backend and fails on a skipped annotation, so this
file does not repeat that. What it pins is the thing that would regress
*silently*: the R is on the sheet, and it is the radius the part
actually carries.

The view constraint, which is not obvious
-----------------------------------------
``RadialDimension`` refuses a face whose axis is not parallel to the
view's look direction — the projection would be an ellipse. A
whole-face fillet on ``Block.bottom`` gives four cylinders whose axes
run along the four bottom edges, two along X and two along Y, so two
resolve in the front view, the other two in the right view, and none in
a top view. A sheet that moved the callout to the wrong view would fail
at export with a clear message; this pins the split so the next author
does not have to rediscover it by trying.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.drawing._runner import draw_kendraw_file
from kenforma.drawing.view.orthographic import PROJECTION_DIRECTIONS  # noqa: F401

SHEET = Path(__file__).parent.parent / 'drawings' / 'sae_manifold.kendraw'

#: R1/8, the edge break `examples/sae_manifold.kenforma` declares.
EDGE_BREAK_MM = 0.125 * 25.4


def _render():
    """Render once, outside the fixture, for callers that are not
    parametrised through it."""
    import tempfile

    out = Path(tempfile.mkdtemp()) / 'sae_manifold.svg'
    result = draw_kendraw_file(SHEET, out=out, backend='svg')
    assert result.success, result.errors
    return result, out.read_text(encoding='utf-8')


def _rendered_drawing():
    return _render()[0].drawing


@pytest.fixture(scope='module')
def rendered(tmp_path_factory):
    out = tmp_path_factory.mktemp('sae') / 'sae_manifold.svg'
    result = draw_kendraw_file(SHEET, out=out, backend='svg')
    assert result.success, result.errors
    return result, out.read_text(encoding='utf-8')


def test_the_sheet_renders_with_nothing_skipped(rendered):
    result, _svg = rendered
    assert list(result.drawing.last_export_skips) == []


def test_the_radius_callout_is_on_the_sheet(rendered):
    """R3.175 — the value on the part, not a literal in the sheet.

    A callout that stopped resolving would render as nothing at all,
    which is the failure mode this catches: the export succeeds either
    way.

    The sheet annotates one ``RadialDimension``. The general note
    ``Break bottom edges R1/8. Port sizes per part file.`` wraps after
    ``edges``, so a title-block ``<text>`` is exactly ``R1/8. Port
    sizes per part file.`` That is the note, not a second callout.
    ``R[0-9]`` counted it. A callout is ``R`` plus a decimal millimetre
    value (``R3.175 ±0.400``).
    """
    _result, svg = rendered
    texts = re.findall(r'<text[^>]*>([^<]*)</text>', svg)
    radii = [t for t in texts if re.match(r'R\d+\.\d+', t)]
    assert len(radii) == 1, f'expected one R callout, got {radii}'
    value = float(re.match(r'R([\d.]+)', radii[0]).group(1))
    assert value == pytest.approx(EDGE_BREAK_MM, abs=1e-3)


def test_the_radius_carries_an_explicit_tolerance(rendered):
    """Left implicit it inherits ``Drawing.default_tolerance`` — ±0.005,
    five microns on an edge broken with a file. The sheet sets its own,
    and ``export`` would otherwise warn that it had not."""
    result, svg = rendered
    assert result.drawing.annotations_using_default_tolerance() == []
    assert '±0.400' in svg


def test_the_three_block_sizes_are_on_the_sheet(rendered):
    """76.2 x 50.8 x 38.1 — the 3 x 2 x 1.5 in block.

    Included because two of the three are anchored on face *edges*
    rather than centroids, and the centroid version of the width
    dimension renders as nothing: the faces it spans are perpendicular
    to the view, so both centroids project to one point and the
    dimension comes out zero-length, with no skip and no error.
    """
    _result, svg = rendered
    texts = ' '.join(re.findall(r'<text[^>]*>([^<]*)</text>', svg))
    for size in ('76.200', '50.800', '38.100'):
        assert size in texts, f'{size} missing from the sheet'


class TestTheSectionView:
    """The first shipped sheet to carry a ``SectionView``.

    D3 built section views and no drawing used one — the gap
    ``gusset_weldment`` closed for weld symbols and this sheet's R
    callout closed for radii. Three defects in that path were found and
    fixed on 2026-09-09 (#349 the cut face's wire order, #354 hatching
    in the PDF and DXF backends, #363 holes in a cut face), every one of
    them by rendering a section and looking at it. A shipped sheet is
    what keeps that path honest afterwards.
    """

    def _section(self):
        from kenforma.drawing.view.section import SectionView

        drawing = _rendered_drawing()
        sections = [v for v in drawing.views if isinstance(v, SectionView)]
        assert len(sections) == 1, 'the sheet should carry one section'
        return sections[0]

    def test_the_cut_face_is_material_and_has_no_holes(self):
        """One region: the block is solid where the plane crosses it,
        and the port is a step in the outer wire rather than an enclosed
        hole, because the plane passes through the bore's axis."""
        regions = self._section().cut_face_regions_2d()
        assert len(regions) == 1
        _outer, holes = regions[0]
        assert holes == []

    def test_the_section_is_hatched(self):
        """A section that is not hatched is not a section — it is an
        ordinary view with the near half missing, and a reader cannot
        tell material from air."""
        from kenforma.drawing.view._hatching import generate_hatch_segments

        view = self._section()
        (outer, holes), = view.cut_face_regions_2d()
        segments = generate_hatch_segments(
            outer, holes=holes,
            angle_deg=view.hatch_angle_deg,
            spacing_mm=view.hatch_spacing_mm / view.effective_scale)
        assert len(segments) > 20

    def test_the_port_depths_are_not_on_this_sheet(self):
        """Y14.5 §1.4(f): 2.540 and 17.475 live on VAS-0005-02 only.

        Both used to print here from the same cut. They are sectioned
        depths — no outside view shows the floors — so they moved to
        ``sae_manifold_section``. The unsectioned depth that stays is
        the block height, already pinned above as 38.100. A silent
        return of either port number would re-duplicate a feature of
        size across two drawing numbers.
        """
        _result, svg = _render()
        texts = ' '.join(re.findall(r'<text[^>]*>([^<]*)</text>', svg))
        assert '2.540' not in texts
        assert '17.475' not in texts
        assert '38.100' in texts

    def test_the_section_is_captioned_aa(self):
        """The letter names the plane (port axis, Y=25.4), which is
        also how sheet 2 writes it. Before this, the caption lived
        only in the notes — a note cannot show which view is A-A."""
        view = self._section()
        assert view.label == 'A'
        assert view.caption() == 'SECTION A-A'
        _result, svg = _render()
        assert 'class="section-label"' in svg
        texts = re.findall(r'<text[^>]*>([^<]*)</text>', svg)
        assert 'SECTION A-A' in texts

    def test_the_cutting_plane_line_is_on_the_parent(self):
        """The plane is edge-on in the right view. The line, the
        viewing-direction arrows, and the letter at both ends live
        there, not on the front view the section itself uses.
        """
        from kenforma.drawing.view.section import cutting_plane_geometry

        view = self._section()
        geom = cutting_plane_geometry(view)
        assert geom is not None
        assert geom['letter'] == 'A'
        assert {text for _x, _y, text in geom['texts']} == {'A'}
        assert len(geom['texts']) == 2
        assert len(geom['segments']) >= 1
        # segments[0] is the cutting line. Each end then appends
        # shaft, left barb, right barb (three). [1:7:3] is the two
        # arrow shafts.
        arrow_shafts = geom['segments'][1:7:3]
        assert len(arrow_shafts) == 2

    def test_the_section_carries_no_hidden_edges(self):
        view = self._section()
        data = view.hidden_line_data()
        assert data.hidden_sharp == []
        assert data.hidden_smooth == []
        assert data.all_hidden() == []


@pytest.mark.xfail(strict=True, reason=(
    'Drawings follow-up: SAE-08 bore limb lines are missing on the '
    'front and right views. Root cause is HLR visible_outline / '
    'OutLineVCompound in kenforma/drawing/view/_hidden_line.py '
    '(visible_outline field ~170, OutLineVCompound ~730). Drawings '
    'cannot change that file.'
))
def test_orthographic_views_show_bore_limb_outlines():
    """The SAE-08 port is a cylinder seen side-on in front and right.

    A limb pair is two silhouette strokes. HLR must put them in
    ``visible_outline``. This sheet does not, so the bores read as
    missing walls.
    """
    drawing = _rendered_drawing()
    from kenforma.drawing.view.orthographic import OrthographicView
    from kenforma.drawing.view.section import SectionView

    views = [
        view for view in drawing.views
        if isinstance(view, OrthographicView)
        and not isinstance(view, SectionView)
    ]
    # SAE-08 counterbore is Ø22.225 mm. A limb pair is two nearly
    # vertical silhouette strokes that far apart in view-local mm.
    port_dia = 22.225
    found = False
    for view in views:
        xs = []
        for pl in view.hidden_line_data().visible_outline:
            px = [p[0] for p in pl]
            py = [p[1] for p in pl]
            if max(py) - min(py) < 4.0:
                continue
            if max(px) - min(px) > 2.0:
                continue
            xs.append(sum(px) / len(px))
        for i, left in enumerate(xs):
            for right in xs[i + 1:]:
                if abs(abs(right - left) - port_dia) < 1.0:
                    found = True
    assert found, (
        'expected a pair of vertical bore limbs ~Ø22.225 mm apart '
        'on the front or right view'
    )


def test_the_callout_is_in_a_view_whose_look_direction_suits_it():
    """Two of the four rounding faces resolve in the front view and two
    in the right; none in a top view. Measured rather than asserted from
    the axis, because it is the resolver's own refusal that decides."""
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.sheet import Sheet
    from kenforma.drawing.view import OrthographicView

    example = (Path(__file__).parent.parent / 'examples'
               / 'sae_manifold.kenforma')
    resolves = {}
    for projection in ('front', 'right', 'top'):
        drawing = Drawing(sheet=Sheet.B(scale='1:1'))
        part = drawing.load_part(str(example), str(example))
        view = drawing.view(OrthographicView(part=part,
                                             projection=projection,
                                             pos=(216.0, 150.0)))
        ok = []
        for index in range(4):
            face = part.named_face(f'Block.bottom.side_{index}.fillet')
            try:
                view.circle(face).resolve()
                ok.append(index)
            except ValueError:
                pass
        resolves[projection] = ok

    assert resolves == {'front': [1, 3], 'right': [0, 2], 'top': []}
