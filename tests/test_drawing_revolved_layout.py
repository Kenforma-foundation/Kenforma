"""Default sheet for a revolved part.

A revolve in the feature tree — not the example's name — is what
selects the section, the end-on view, and the centreline. A box
extrude still gets the single front view ``front_only`` always did.
"""

from __future__ import annotations

import ast
import runpy
from datetime import date
from pathlib import Path

import pytest

from kenforma.drawing import Drawing, Sheet, DrawingMetadata
from kenforma.drawing.annotation.centerline import Centerline
from kenforma.drawing.layout.auto import standard_layout
from kenforma.drawing.layout.revolved import (
    layout_revolved_part,
    part_has_hidden_interior,
    part_is_revolved,
    plan_revolved_views,
)
from kenforma.drawing.view.orthographic import OrthographicView
from kenforma.drawing.view.section import SectionView

REPO = Path(__file__).parent.parent


def _mug():
    ns = runpy.run_path(str(REPO / 'examples' / 'coffee_mug.kenforma'))
    return ns['part']


def _drawing():
    return Drawing(
        sheet=Sheet.B(scale='1:1'),
        metadata=DrawingMetadata(
            title='revolved',
            drawing_number='T-1',
            date=date(2026, 5, 16),
        ),
    )


class TestCoffeeMugIsTheRevolvedDefault:
    def test_the_feature_tree_says_so(self):
        part = _mug()
        assert part_is_revolved(part)
        assert part_has_hidden_interior(part)

    def test_front_only_sections_the_bore_and_adds_the_end_view(self):
        part = _mug()
        drawing = _drawing()
        views = standard_layout(drawing, 'front_only', part)
        assert len(views) == 2
        profile, end_on = views
        assert isinstance(profile, SectionView)
        assert profile.projection == 'front'
        # One full section through the axis: no letter and no caption.
        assert profile.label is None
        assert profile.caption() == ''
        assert profile.plane_letter() is None
        assert isinstance(end_on, OrthographicView)
        assert end_on.projection == 'top'
        # Third angle: the end-on view sits above the profile, and
        # both share a centre so the sheet is balanced.
        assert end_on.pos[0] == profile.pos[0]
        assert end_on.pos[1] > profile.pos[1]

    def test_the_axis_is_a_centreline_and_a_centre_mark(self):
        part = _mug()
        drawing = _drawing()
        profile, end_on = layout_revolved_part(drawing, part)
        marks = [a for a in drawing.annotations if isinstance(a, Centerline)]
        assert any(a.kind == 'line' and a.view is profile for a in marks)
        assert any(a.kind == 'mark' and a.view is end_on for a in marks)

    def test_the_views_sit_above_the_title_block(self):
        from kenforma.drawing.backend.svg import TITLE_BLOCK_MARGIN_MM
        from kenforma.drawing.layout.title_block import TITLE_BLOCK_HEIGHT_MM

        part = _mug()
        drawing = _drawing()
        profile, end_on = layout_revolved_part(drawing, part)
        keep_out = TITLE_BLOCK_MARGIN_MM + TITLE_BLOCK_HEIGHT_MM
        assert profile.pos[1] > keep_out
        assert end_on.pos[1] > keep_out

    def test_the_shipped_sheet_records_the_planned_positions(self):
        """A drag rewrites a named pair. The pair tracks the plan.

        The 190 mm block's left edge is 10 mm left of the 180 mm one,
        so the shipped pair is that 10 mm left of the revolved plan.
        """
        source = (REPO / 'drawings' / 'coffee_mug.kendraw').read_text(encoding='utf-8')
        consts = {}
        for node in ast.parse(source).body:
            if (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)):
                name = node.targets[0].id
                if name in ('FRONT_POS', 'TOP_POS'):
                    consts[name] = ast.literal_eval(node.value)
        profile, end_on = plan_revolved_views(_mug(), _drawing().sheet)
        # x is 10 mm left of the plan so the 1:2 base OD clears the
        # 190 mm block. y stays the shipped coffee-mug layout.
        assert consts['FRONT_POS'][0] == pytest.approx(
            profile.pos[0] - 10.0, abs=1e-3)
        assert consts['TOP_POS'][0] == pytest.approx(
            end_on.pos[0] - 10.0, abs=1e-3)
        assert consts['FRONT_POS'][1] == pytest.approx(152.6)
        assert consts['TOP_POS'][1] == pytest.approx(232.225)

        ns = runpy.run_path(
            str(REPO / 'drawings' / 'coffee_mug.kendraw'),
            run_name='__kendraw__',
        )
        views = ns['d'].views
        assert len(views) == 2
        assert isinstance(views[0], SectionView)
        assert isinstance(views[1], OrthographicView)
        assert views[0].pos == pytest.approx(consts['FRONT_POS'])
        assert views[1].pos == pytest.approx(consts['TOP_POS'])


class TestEndViewFollowsTheProjectionPair:
    """Third angle. Side-by-side views share y. Stacked views share x."""

    def test_z_revolve_puts_the_end_view_above(self):
        from kenforma.drawing.layout.revolved import _end_view_offset
        ox, oy = _end_view_offset('front', 'top', 40, 80, 40, 40, 12)
        assert ox == 0
        assert oy > 0

    def test_x_revolve_puts_the_end_view_to_the_right(self):
        from kenforma.drawing.layout.revolved import _end_view_offset
        ox, oy = _end_view_offset('front', 'right', 40, 80, 30, 80, 12)
        assert oy == 0
        assert ox > 0

    def test_y_revolve_puts_the_profile_above_the_end_view(self):
        from kenforma.drawing.layout.revolved import _end_view_offset
        ox, oy = _end_view_offset('top', 'front', 40, 40, 40, 80, 12)
        assert ox == 0
        assert oy < 0


class TestABoxIsNotARevolve:
    def test_no_features_is_not_revolved(self):
        class _Part:
            features = []

        assert part_is_revolved(_Part()) is False
        assert part_has_hidden_interior(_Part()) is False
