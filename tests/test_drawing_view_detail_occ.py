"""
tests/test_drawing_view_detail_occ.py
======================================
OCC-gated tests for ``DetailView`` and ``DetailCallout`` — the full
cylinder-clip + HLR-projection roundtrip on real Parts. Skips cleanly
when pythonocc isn't available (matching ``test_drawing_view_occ.py``
and ``test_drawing_view_section_occ.py``).

All coordinates in mm, matching the OCC compound's internal convention
(see ``_section_cut.py``'s module docstring for the rationale).
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing.view._hidden_line import _occ_available

pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_available(),
        reason='pythonocc-core not available; DetailView OCC paths skipped.',
    ),
]


# ── Imports gated past the skipif ─────────────────────────────────────────────

from kenforma.drawing.view.detail import DetailView
from kenforma.drawing.view.orthographic import OrthographicView
from kenforma.drawing.view._detail_clip import (
    clip_compound_to_cylinder,
    DetailClipError,
)
from kenforma.drawing.annotation.detail_callout import DetailCallout

from kenforma.part import Part, Material
from kenforma.units import UnitSystem, mm
from kenforma.color import ColorRegistry


# ── Fixtures ──────────────────────────────────────────────────────────────────

def _make_block(width=40.0, depth=40.0, height=20.0):
    """40×40×20 mm block, base on XY, growing in +Z."""
    units = UnitSystem('mm', 'degree')
    p = Part(name='block', units=units, material=Material.steel(),
             registry=ColorRegistry())

    @p.sketch(p.XY_plane)
    def base(sk):
        sk.polyline([
            (0*mm,     0*mm),
            (width*mm, 0*mm),
            (width*mm, depth*mm),
            (0*mm,     depth*mm),
        ], name='outline')
        return sk

    p.extrude(base, depth=height*mm, name='Block')
    return p


def _eval_compound(part):
    from kenforma.export.step import FeatureEvaluator
    compound, _ = FeatureEvaluator(part).evaluate()
    return compound


# ── clip_compound_to_cylinder ─────────────────────────────────────────────────

class TestClipCompoundToCylinder:

    def test_cylinder_clip_keeps_circular_cross_section(self):
        # 40×40×20 mm block, cylinder centred at the part's centre,
        # axis along -Y (front view's look_dir), radius 5 mm.
        # The clip should keep a cylindrical piece of the block
        # bounded by ±5 mm in X and Z from the centre.
        part = _make_block()
        compound = _eval_compound(part)
        clipped = clip_compound_to_cylinder(
            compound,
            axis_point=(20.0, 20.0, 10.0),
            axis_dir=(0.0, -1.0, 0.0),
            radius_mm=5.0,
        )
        assert clipped is not None

        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib
        bbox = Bnd_Box()
        brepbndlib.Add(clipped, bbox)
        xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
        # X extent: ±5 mm around x=20 → roughly [15, 25].
        assert math.isclose(xmin, 15.0, abs_tol=1e-2)
        assert math.isclose(xmax, 25.0, abs_tol=1e-2)
        # Z extent: ±5 mm around z=10 → roughly [5, 15].
        assert math.isclose(zmin, 5.0, abs_tol=1e-2)
        assert math.isclose(zmax, 15.0, abs_tol=1e-2)
        # Y extent: still the full depth of the block (0 to 40), since
        # the cylinder axis runs along Y and is longer than the block.
        assert math.isclose(ymin, 0.0, abs_tol=1e-2)
        assert math.isclose(ymax, 40.0, abs_tol=1e-2)

    def test_zero_radius_raises(self):
        part = _make_block()
        compound = _eval_compound(part)
        with pytest.raises(ValueError, match='radius_mm must be positive'):
            clip_compound_to_cylinder(
                compound, axis_point=(0, 0, 0),
                axis_dir=(0, 0, 1), radius_mm=0.0,
            )

    def test_negative_radius_raises(self):
        part = _make_block()
        compound = _eval_compound(part)
        with pytest.raises(ValueError, match='radius_mm must be positive'):
            clip_compound_to_cylinder(
                compound, axis_point=(0, 0, 0),
                axis_dir=(0, 0, 1), radius_mm=-1.0,
            )

    def test_zero_axis_dir_raises(self):
        part = _make_block()
        compound = _eval_compound(part)
        with pytest.raises(ValueError, match='zero-length'):
            clip_compound_to_cylinder(
                compound, axis_point=(0, 0, 0),
                axis_dir=(0, 0, 0), radius_mm=1.0,
            )

    def test_cylinder_misses_part_returns_empty(self):
        # Cylinder far outside the 40×40×20 part — intersection is
        # effectively empty (no solid in the result, just a maybe-empty
        # compound). The OCC call should succeed; we just check it
        # doesn't crash and the result's bbox is degenerate.
        part = _make_block()
        compound = _eval_compound(part)
        clipped = clip_compound_to_cylinder(
            compound,
            axis_point=(1000.0, 1000.0, 1000.0),    # 1m off
            axis_dir=(0.0, -1.0, 0.0),
            radius_mm=1.0,
        )
        # Result is not None (OCC returns an empty shape, not None).
        assert clipped is not None
        # Its bbox should be degenerate — small or "void" depending on
        # OCC version. We don't assert specific bbox values; just that
        # the operation completes.


# ── End-to-end DetailView ─────────────────────────────────────────────────────

class TestDetailViewEndToEnd:

    def test_detail_view_hidden_line_data_populates(self):
        # Detail of the centre of the front face of the block.
        # center_3d at the block's centre, radius 5 mm, looking along -Y.
        part = _make_block()
        dv = DetailView(
            part=part, projection='front',
            center_3d=(20.0, 20.0, 10.0),
            radius_3d=5.0,
            scale=4.0,
        )
        data = dv.hidden_line_data()
        # Standard HLR fields populated.
        assert data is not None
        assert data.bbox is not None
        # Visible projection should have *some* geometry — the cylinder
        # carved through the block leaves curved silhouette edges.
        assert data.n_polylines() > 0

    def test_detail_view_hlr_cache_persists(self):
        part = _make_block()
        dv = DetailView(
            part=part, projection='front',
            center_3d=(20.0, 20.0, 10.0),
            radius_3d=5.0,
        )
        data_a = dv.hidden_line_data()
        data_b = dv.hidden_line_data()
        assert data_a is data_b

    def test_detail_view_with_different_radius_gives_different_projection(self):
        # A larger cylinder captures more of the block; the projected
        # bbox should be larger. (Smoke test of the clip's effect on
        # the projection.)
        part = _make_block()
        dv_small = DetailView(
            part=part, projection='front',
            center_3d=(20.0, 20.0, 10.0), radius_3d=2.0,
        )
        dv_large = DetailView(
            part=part, projection='front',
            center_3d=(20.0, 20.0, 10.0), radius_3d=8.0,
        )
        bbox_small = dv_small.hidden_line_data().bbox
        bbox_large = dv_large.hidden_line_data().bbox
        # Both should have valid bboxes.
        assert bbox_small is not None and bbox_large is not None
        # Larger radius → larger projected extent.
        small_w = bbox_small[2] - bbox_small[0]
        large_w = bbox_large[2] - bbox_large[0]
        assert large_w > small_w


# ── DetailCallout OCC-dependent projection ────────────────────────────────────

class TestDetailCalloutProjection:
    """The callout's ``_project_centre_through_parent`` needs OCC's
    HLRAlgo_Projector to convert a 3D point to 2D in the parent's
    projection frame."""

    #: Every projection a parent view can take. The bug this class now
    #: catches was in six of these seven before #387 and in all seven
    #: after, so one view would have been a coin toss.
    ALL_PROJECTIONS = ('front', 'back', 'top', 'bottom', 'right', 'left',
                       'iso')

    @pytest.mark.parametrize('projection', ALL_PROJECTIONS)
    def test_the_centre_lands_where_the_parent_view_puts_it(self, projection):
        """**Exactly** where the parent puts it, not near it.

        This is the assertion the class was missing. What stood here
        instead checked the result was "a finite point in the tens of
        mm range", with a comment excusing the difference — "OCC's
        projector may add an internal rotation; we check that the
        projection is a valid 2D point near the expected location
        rather than asserting exact coords".

        That rotation was not OCC being unhelpful. It was this callout
        building its own projector from the two-argument ``gp_Ax2``,
        which leaves the rotation about the look direction to OCC and
        so lands in a different frame from the one the parent view's
        own geometry is drawn in. A callout circle 17.961 to 38.100 mm
        from the feature it points at passed the old check comfortably,
        because 20 mm is a finite point in the tens of mm range.

        There is nothing to tolerate: a callout and its parent are the
        same 3D point through the same look direction, so the two
        numbers are equal or one of them is wrong.
        """
        part = _make_block()
        centre = (20.0, 20.0, 10.0)
        dv = DetailView(part=part, projection=projection,
                        center_3d=centre, radius_3d=5.0)
        parent = OrthographicView(part=part, projection=projection,
                                  pos=(100, 100))
        callout = DetailCallout(detail_view=dv, parent_view=parent)

        from OCC.Core.gp import gp_Pnt
        from kenforma.drawing.view._hidden_line import (
            _project_point, projector_for,
        )
        expected = _project_point(
            projector_for(parent.effective_look_dir), gp_Pnt(*centre))

        got = callout._project_centre_through_parent()
        assert got == pytest.approx(expected, abs=1e-9), (
            f'{projection}: the callout puts the detail centre at '
            f'{got} and the parent view puts the same 3D point at '
            f'{expected}, '
            f'{math.dist(got, expected):.3f} mm apart. A callout that '
            f'does not land on its own feature is a leader pointing at '
            f'nothing.')

    def test_callout_full_render_with_real_parent(self):
        # End-to-end: build a part, run HLR on the parent (so its bbox
        # is populated), then render the callout. Verifies the SVG
        # comes out non-empty and contains the expected elements.
        part = _make_block()
        dv = DetailView(
            part=part, projection='front',
            center_3d=(20.0, 20.0, 10.0), radius_3d=5.0,
        )
        parent = OrthographicView(
            part=part, projection='front', pos=(150, 100), scale=1.0,
        )
        # Trigger parent HLR so its bbox is populated.
        parent.hidden_line_data()

        callout = DetailCallout(detail_view=dv, parent_view=parent, label='A')

        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        callout.render(backend, None)
        out = '\n'.join(backend._lines)
        assert 'class="detail-callout"' in out
        assert '<circle ' in out
        assert 'DETAIL A' in out


# ── View-title caption (DETAIL A) ─────────────────────────────────────────────

def _detail_drawing():
    """A magnified region of the 40×40×20 block — enough geometry for
    HLR to produce a bbox, so every backend has somewhere to sit the
    caption."""
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.sheet import Sheet

    part = _make_block()
    drawing = Drawing(sheet=Sheet.B(scale='1:1'))
    drawing.view(DetailView(
        part=part, projection='front',
        center_3d=(20.0, 20.0, 10.0),
        radius_3d=8.0,
        scale=2.0,
        pos=(216.0, 150.0),
    ))
    return drawing


class TestEveryBackendCaptionsTheDetail:
    """``DETAIL A`` has to land in every backend, not just SVG.

    The letter is assigned at ``Drawing.view()`` (A for the first
    unset detail), and each backend emits ``view.caption()``.
    """

    def test_the_drawing_assigns_a(self):
        drawing = _detail_drawing()
        assert drawing.views[0].label == 'A'
        assert drawing.views[0].caption() == 'DETAIL A'
        assert drawing.views[0].scale_caption() == 'SCALE 2:1'

    def test_svg_writes_the_caption(self, tmp_path):
        import re

        out = tmp_path / 'detail.svg'
        _detail_drawing().export(str(out), backend='svg')
        text = out.read_text(encoding='utf-8')
        assert 'class="detail-label"' in text
        texts = re.findall(r'<text[^>]*>([^<]*)</text>', text)
        assert 'DETAIL A' in texts
        assert 'SCALE 2:1' in texts

    def test_dxf_writes_the_caption(self, tmp_path):
        ezdxf = pytest.importorskip('ezdxf')
        out = tmp_path / 'detail.dxf'
        _detail_drawing().export(str(out), backend='dxf')
        texts = [e.dxf.text for e in ezdxf.readfile(str(out)).modelspace()
                 if e.dxftype() == 'TEXT']
        assert 'DETAIL A' in texts
        assert 'SCALE 2:1' in texts

    def test_latex_writes_the_caption(self, tmp_path):
        out = tmp_path / 'detail.tex'
        _detail_drawing().export(str(out), backend='latex')
        assert 'DETAIL A' in out.read_text(encoding='utf-8')

    def test_pdf_writes_the_caption(self, tmp_path):
        pdfium = pytest.importorskip('pypdfium2')
        out = tmp_path / 'detail.pdf'
        _detail_drawing().export(str(out), backend='pdf')
        page = pdfium.PdfDocument(str(out))[0]
        text = page.get_textpage().get_text_bounded()
        assert 'DETAIL A' in text


class TestStarfighterWingDetailCaption:
    """VAS-0003-02 writes DETAIL A on the view, not only in the notes
    and the parent-view callout."""

    def test_the_detail_is_captioned(self, tmp_path):
        from pathlib import Path
        import re
        from kenforma.drawing._runner import draw_kendraw_file

        sheet = (Path(__file__).parent.parent / 'drawings'
                 / 'starfighter_wing_detail.kendraw')
        out = tmp_path / 'caption.svg'
        result = draw_kendraw_file(sheet, out=out, backend='svg')
        details = [v for v in result.drawing.views
                   if type(v).__name__ == 'DetailView']
        assert len(details) == 1
        assert details[0].label == 'A'
        assert details[0].caption() == 'DETAIL A'
        assert details[0].scale_caption() == 'SCALE 4:1'
        svg = out.read_text(encoding='utf-8')
        assert 'class="detail-label"' in svg
        texts = re.findall(r'<text[^>]*>([^<]*)</text>', svg)
        assert 'DETAIL A' in texts
        assert 'SCALE 4:1' in texts
