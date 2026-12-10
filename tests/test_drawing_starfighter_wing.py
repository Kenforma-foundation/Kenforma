"""
tests/test_drawing_starfighter_wing.py
=======================================
``drawings/starfighter_wing.kendraw`` — the project's first two-view
sheet, and the things about it that would break silently.

The sweep in ``tests/test_drawings_sweep.py`` already asserts that every
shipped drawing renders to every backend with nothing skipped. This file
asserts what is particular to this one:

* **The two views are in third-angle relationship.** They share a screen
  axis, so a feature's span station is at the same place on the sheet in
  both. That is the whole reason the sheet is possible — before
  ``docs/drawing-view-frame-2026-09-07.md`` no two canonical views
  shared an axis and nothing could line up.
* **The span reads 406.400, not the 410.2 diagonal.** The wing is swept,
  so a straight-line dimension between the ribs' mid-chords measures the
  hypotenuse. The sheet uses a ``BaselineDimension`` on one axis for
  exactly that reason, and a well-meaning change back to
  ``LinearDimension`` would still render, still look plausible, and be
  wrong by 3.8 mm.
* **The position frame's datums are declared on the part.** D5-3, and
  ``Drawing.release()`` refuses a frame naming a datum the part never
  declared — but only at release, so a sheet can sit wrong in the tree
  until someone tries to ship it.
* **HingeBoss is not dimensioned.** #2818 binds the two coaxial
  bands; the sheet still has no anchor on that name.

Marked ``occ``: the sheet builds a real part and runs HLR.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required to render')

from kenforma.drawing._runner import draw_kendraw_file    # noqa: E402


KENDRAW = Path(__file__).parent.parent / 'drawings' / 'starfighter_wing.kendraw'

#: From examples/starfighter_wing.kenforma: SPAN = 16.00 in.
SPAN_MM = 406.4

#: SWEEP = 2.20 in. The tip's mid-chord sits this far aft of the root's,
#: which is what makes the diagonal longer than the span.
SWEEP_MM = 55.88


@pytest.fixture(scope='module')
def rendered(tmp_path_factory):
    out = tmp_path_factory.mktemp('wing') / 'wing.svg'
    result = draw_kendraw_file(KENDRAW, out=out, backend='svg')
    assert result.success, result.errors
    assert result.warnings == [], result.warnings
    return result, out


class TestItIsTwoViewsInProjection:

    def test_there_are_two_views(self, rendered):
        result, _ = rendered
        assert len(result.drawing.views) == 2

    def test_the_two_views_share_a_screen_axis(self, rendered):
        """What makes it a projection rather than two pictures.

        Both views must place a given span station at the same sheet x,
        or the section is merely near the planform rather than above it.
        Measured on the ribs, which are the two ends of the span.
        """
        result, _ = rendered
        planform, section = result.drawing.views

        part = result.drawing.part_refs[0].part
        root = part.named_face('WingRoot')
        tip = part.named_face('WingTip')

        for face, edge in ((root, 1), (tip, 2)):
            in_planform = planform.to_sheet(
                planform._resolve_geom_point(face.edges[edge], 'midpoint'))
            in_section = section.to_sheet(
                section._resolve_geom_point(face.edges[edge], 'midpoint'))
            assert in_planform[0] == pytest.approx(in_section[0], abs=0.01), (
                f'{face.identifier} sits at a different sheet x in the two '
                f'views, so they are not in projection and the sheet cannot '
                f'be read as one.')

    def test_the_section_is_above_the_planform(self, rendered):
        """Third angle. Below it would be a bottom view, which is a
        different drawing of the same part."""
        result, _ = rendered
        planform, section = result.drawing.views
        assert section.pos[1] > planform.pos[1]


class TestTheSpanIsTheSpanAndNotTheDiagonal:

    def test_the_rendered_value_is_the_span(self, rendered):
        _, out = rendered
        assert f'{SPAN_MM:.3f}' in out.read_text(encoding='utf-8')

    def test_the_diagonal_would_have_been_a_different_number(self):
        """The trap, stated so the next author sees why the sheet uses a
        baseline dimension.

        A LinearDimension between the ribs' mid-chords measures the
        straight line, and the wing is swept, so that is the hypotenuse
        of the span and the sweep — 410.2 mm, wrong by 3.8 mm and
        entirely plausible on a sheet.
        """
        diagonal = math.hypot(SPAN_MM, SWEEP_MM)
        assert diagonal == pytest.approx(410.22, abs=0.01)
        assert abs(diagonal - SPAN_MM) > 3.0

    def test_the_span_dimension_measures_along_one_axis(self, rendered):
        from kenforma.drawing.annotation import BaselineDimension

        result, _ = rendered
        spans = [a for a in result.drawing.annotations
                 if isinstance(a, BaselineDimension)]
        assert len(spans) == 1
        assert spans[0].axis == 'x'


class TestTheFeatureControlFrame:

    def test_it_references_a_and_b(self, rendered):
        from kenforma.drawing.annotation import (
            Characteristic, FeatureControlFrame,
        )

        result, _ = rendered
        frames = [a for a in result.drawing.annotations
                  if isinstance(a, FeatureControlFrame)]
        assert len(frames) == 1
        frame = frames[0]
        assert frame.characteristic is Characteristic.POSITION
        assert [d.letter for d in frame.datums] == ['A', 'B']

    def test_both_datums_are_declared_on_the_part(self, rendered):
        """D5-3: the part owns the datum table, so two drawings of one
        wing cannot disagree about which face is A.

        ``Drawing.release()`` enforces this, but only at release — a
        sheet naming an undeclared datum renders happily until someone
        tries to ship it, which is too late to find out.
        """
        result, _ = rendered
        part = result.drawing.part_refs[0].part
        assert set(part.datums) >= {'A', 'B'}
        # A is the WingRoot face, whichever planform segment that is:
        # it was side_3 until the leading edge gained a kink. Comparing
        # against the alias asserts the thing that matters — that datum
        # A and the alias name one face — rather than a segment index.
        assert part.datums['A'].face_id == part.aliases()['WingRoot']
        assert part.datums['B'].face_id == 'Panel.bottom'

    def test_the_zone_is_diametral_at_mmc(self, rendered):
        from kenforma.drawing.annotation import FeatureControlFrame, Modifier

        result, _ = rendered
        frame = next(a for a in result.drawing.annotations
                     if isinstance(a, FeatureControlFrame))
        assert frame.zone.diametral is True
        assert frame.zone.modifier is Modifier.MMC


class TestItCarriesItsRevisionHistory:
    """D6 item 5. The history is declared in the ``.kendraw`` rather
    than written back into it by ``release()`` — git already carries the
    file's own history, and a generated block inside a source file is
    noise a reviewer cannot tell from an edit."""

    def test_the_sheet_is_at_revision_a(self, rendered):
        result, _ = rendered
        assert [r.letter for r in result.drawing.revisions] == ['A']
        assert result.drawing.current_revision() == 'A'

    def test_the_block_is_drawn_in_the_upper_right(self, rendered):
        from kenforma.drawing.annotation import (
            RevisionBlock, compute_revision_block_geometry,
        )

        result, _ = rendered
        blocks = [a for a in result.drawing.annotations
                  if isinstance(a, RevisionBlock)]
        assert len(blocks) == 1

        from kenforma.drawing.layout.sheet_format import format_margin_mm

        sheet = result.drawing.sheet
        margin = format_margin_mm(sheet)
        xmin, _ymin, xmax, ymax = compute_revision_block_geometry(
            blocks[0]).bbox
        assert xmax == pytest.approx(sheet.width_mm - margin), (
            'the block should line up with the title block\'s right edge')
        assert ymax == pytest.approx(sheet.height_mm - margin)
        assert xmin > sheet.width_mm / 2, 'not in the right-hand half'


def test_the_sheet_does_not_dimension_the_boss(rendered):
    """``HingeBoss`` (``Boss.lateral``) names a real ACTIVE face.

    The panel splits the boss into two coaxial bands. #2818 groups
    those bands, so the name now binds. The sheet still does not
    dimension it — no anchor asks for ``HingeBoss``.
    """
    result, _ = rendered
    part = result.drawing.part_refs[0].part
    planform = result.drawing.views[0]
    boss = part.named_face('HingeBoss')
    data = planform.hidden_line_data()
    assert boss in data.face_to_occ_face
    # The name appears in the file's own comment saying why it is not
    # dimensioned, so "absent from the source" is the wrong check — it
    # failed on the explanation. What matters is that no anchor asks
    # for it.
    assert "named_face('HingeBoss')" not in KENDRAW.read_text(encoding='utf-8')
