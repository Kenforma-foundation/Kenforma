"""
tests/test_drawing_view_frame.py
=================================
Every canonical view is in its drafting frame: not a mirror image, and
mutually aligned so a multi-view sheet can be laid out.

What was wrong
--------------
``PROJECTION_DIRECTIONS`` fixed each view's *look direction*. Nothing
fixed the frame the projection landed in — a look direction leaves one
degree of freedom, the rotation about it — and ``_run_hlr`` built its
projector as ``gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*look_dir))``, whose
two-argument form lets OCC pick. Two consequences, and they need
different fixes:

**Every view was a mirror image.** ``gp_Ax2`` is right-handed about its
main direction: ``X × Y = look``. A sheet frame is right-handed about the
vector pointing out of the page at the reader, ``−look``. Those differ by
a reflection, so all seven projections came out mirrored — and a mirrored
drawing is a drawing of the mirror-image part, which no amount of turning
the paper round corrects. The frame is built about ``−look``: no table,
no view convention, true for any ``look_dir`` a user passes.

**This was first fixed by negating y in ``_to_sheet``**, one layer
downstream, and on 2026-09-09 moved to the source. The picture is the
same either way and nothing in this file changed — but the same
handedness error was also telling OCC to stand the eye behind the part,
which a 2D flip could not reach. ``tests/test_drawing_view_side.py``
owns that half; this file still owns the picture.

**No two views shared a screen axis**, so nothing lined up between views
and no multi-view sheet could be laid out at any position or scale.
``screen_right`` and ``VIEW_UP`` fix that, and *those* are a convention —
which world axis is the part's front — taken from
``PROJECTION_DIRECTIONS``. As of 2026-09-27 that note says front means
"looking in +Y, from −Y" (FreeCAD / NX / Fusion). The 2026-09-07 note
said −Y, from +Y; this file's two convention assertions were rewritten
with that turn.

The two are independent. The three-argument ``gp_Ax2`` alone does not
undo the reflection, because it still gives ``X × Y = Direction``; the
main-direction sign alone leaves the views unaligned. Both are needed
and this file checks both.

And the projector had four construction sites
---------------------------------------------
HLR itself, ``_resolve_edge_point``'s NamedEdge fallback,
``_resolve_circle``, and ``SectionView``'s hatching, two of them
commented as "matching the one used by HLR" — the intent, not something
enforced. They agreed only because all four called the same constructor
with the same argument, and pinning the frame moved one and left three
behind: a back-facing face's fallback region landed 90° from the same
face's polyline region, and a section view's hatching would have filled
its outline at a different angle. ``projector_for`` is the one place, and
the last class here guards against a fifth.

``docs/drawing-view-frame-2026-09-07.md`` is the write-up, including what
the note claimed wrongly twice before it was right.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip('OCC.Core', reason='gp_Ax2 comes from pythonocc-core')

from OCC.Core.gp import gp_Pnt                          # noqa: E402

from kenforma.drawing.view._hidden_line import (        # noqa: E402
    VIEW_UP,
    _project_point,
    projector_for,
    screen_right,
)
from kenforma.drawing.view.orthographic import (        # noqa: E402
    PROJECTION_DIRECTIONS,
)


AXIS_ALIGNED = ('front', 'back', 'top', 'bottom', 'right', 'left')


def _axes(projection: str) -> dict:
    """Where world +X, +Y and +Z point on the sheet, per unit length.

    Measured through the real projector and ``_to_sheet``, not read off a
    constructor: this is what actually reaches a drawing.
    """
    proj = projector_for(PROJECTION_DIRECTIONS[projection])
    origin = _project_point(proj, gp_Pnt(0.0, 0.0, 0.0))
    out = {}
    for name, vec in (('X', (1., 0., 0.)), ('Y', (0., 1., 0.)),
                      ('Z', (0., 0., 1.))):
        p = _project_point(proj, gp_Pnt(*vec))
        out[name] = (round(p[0] - origin[0], 6), round(p[1] - origin[1], 6))
    return out


def _cross(a, b) -> tuple:
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


class TestNoViewIsAMirrorImage:
    """Handedness, on projected coordinates. The reflection half."""

    @pytest.mark.parametrize('projection', sorted(PROJECTION_DIRECTIONS))
    def test_a_counter_clockwise_triangle_stays_counter_clockwise(
            self, projection):
        """Orientation is preserved, which a reflection does not do.

        Three points counter-clockwise about the look direction: their
        winding on the sheet must stay positive. This is the assertion
        the whole change is for, and it failed for all seven views
        before ``_to_sheet``.
        """
        look = PROJECTION_DIRECTIONS[projection]
        # Two vectors spanning the plane the view looks at, ordered so
        # (u, v, -look) is right-handed — i.e. counter-clockwise to a
        # viewer on the far side of the look direction.
        u = screen_right(look)
        # v so that u x v points at the viewer (-look), which is what
        # "counter-clockwise to this viewer" means. u x (-look x u) is
        # -look; the other order gives +look and tests the opposite
        # claim, which an earlier draft did.
        v = _cross(tuple(-c for c in look), u)

        proj = projector_for(look)
        a = _project_point(proj, gp_Pnt(0.0, 0.0, 0.0))
        b = _project_point(proj, gp_Pnt(*u))
        c = _project_point(proj, gp_Pnt(*v))
        winding = ((b[0] - a[0]) * (c[1] - a[1])
                   - (b[1] - a[1]) * (c[0] - a[0]))
        assert winding > 0, (
            f'{projection} is a mirror image: a counter-clockwise triple '
            f'comes back clockwise on the sheet, which makes every '
            f'drawing using it a picture of the mirror-image part.')


class TestTheViewsAreMutuallyAligned:
    """The alignment half — what makes a multi-view sheet possible.

    Y14.3 places the top view directly above the front view *because
    they share a horizontal axis*: a feature's left-right position is the
    same in both, so a reader's eye carries it up the sheet. The right
    view sits beside the front and shares its vertical.
    """

    def test_front_and_top_share_a_horizontal(self):
        assert _axes('front')['X'] == _axes('top')['X']

    def test_front_and_bottom_share_a_horizontal(self):
        assert _axes('front')['X'] == _axes('bottom')['X']

    def test_front_and_right_share_a_vertical(self):
        assert _axes('front')['Z'] == _axes('right')['Z']

    def test_front_and_left_share_a_vertical(self):
        assert _axes('front')['Z'] == _axes('left')['Z']

    def test_the_top_and_bottom_views_are_opposite_hands_of_each_other(self):
        """Same horizontal, opposite vertical. A bottom view that agreed
        with the top view on both would be the top view drawn twice."""
        top, bottom = _axes('top'), _axes('bottom')
        assert top['X'] == bottom['X']
        assert top['Y'] == tuple(-c for c in bottom['Y'])

    def test_the_right_view_is_taken_from_plus_x(self):
        """The half of the convention that was guessed wrong, twice.

        The right-side view is the one **the front view's observer**
        gets by walking to their own right. That observer stands at −Y
        looking along +Y with Z up, so their right hand points along
        world +X — which puts the part's right side at +X, seen from
        +X, looking along −X.

        Equivalently: for the front-view observer, **+X is on their
        right**. That is the FreeCAD / NX / Fusion reading. The
        2026-09-07 observer stood at +Y, so the same walk put right at
        −X; ``docs/drawing-view-frame-2026-09-07.md`` §5 records that
        earlier argument, and ``docs/drawings-view-convention.md`` is
        where the current one lives.
        """
        # The front observer's right hand, from the frame itself.
        observers_right = tuple(
            round(c) for c in screen_right(PROJECTION_DIRECTIONS['front']))
        assert observers_right == (1, 0, 0)

        # So the right view is taken from there, looking back at the part.
        assert PROJECTION_DIRECTIONS['right'] == tuple(
            float(-c) for c in observers_right)
        assert PROJECTION_DIRECTIONS['left'] == tuple(
            float(c) for c in observers_right)

    def test_the_part_front_faces_minus_y(self):
        """The convention this all rests on, asserted where a reader of
        the table will find it.

        ``PROJECTION_DIRECTIONS`` says front means "looking in +Y, from
        −Y", so the part's front is −Y — the FreeCAD / NX / Fusion
        convention, and the thing that decides every row of ``VIEW_UP``.
        The 2026-09-07 table had the front on +Y. Andrew ruled the
        switch on 2026-09-27; it is that table turned 180° about Z.
        """
        assert PROJECTION_DIRECTIONS['front'] == (0.0, 1.0, 0.0)
        # Seen from the front, the part's own up (+Z) is up the sheet.
        assert _axes('front')['Z'] == (0.0, 1.0)

    def test_every_principal_view_has_an_up_vector(self):
        """``iso`` excluded: not a principal view, and it has no drafting
        frame to be right or wrong about. Everything else must be in
        VIEW_UP or it falls through to the general rule unnoticed."""
        named = {PROJECTION_DIRECTIONS[v] for v in AXIS_ALIGNED}
        assert set(VIEW_UP) == named

    def test_an_arbitrary_look_direction_still_gets_a_frame(self):
        """``look_dir=`` is public API, so the rule cannot be a table.
        Screen-right must be non-degenerate and perpendicular to the look
        direction for any direction, the two poles included."""
        for look in ((-0.5774, 0.5774, -0.5774), (0.5774, -0.5774, -0.5774),
                     (1, 1, 1), (0.2, 0, 0.9),
                     (0, 0, -1), (0, 0, 1), (-0.3, 0.4, 0)):
            right = screen_right(look)
            assert sum(c * c for c in right) > 1e-6, look
            assert abs(sum(r * lo for r, lo in zip(right, look))) < 1e-9, look


class TestOneProjectorForTheWholeView:
    """Every 3D→2D step in a view uses one frame, by construction rather
    than by four call sites happening to agree."""

    def test_nothing_builds_its_own_projector(self):
        """Read out of the source, because the failure mode is another
        construction site appearing — which running the existing ones
        would never reveal.

        **Scans all of ``kenforma/drawing/``, not just ``view/``.** It
        scanned only ``view/`` until 2026-09-09, and there was a fifth
        site the whole time, in ``annotation/detail_callout.py``, on the
        two-argument ``gp_Ax2``. Measured on ``bracket``'s first bolt
        hole, it put the callout circle 17.961 to 38.100 mm from the
        feature it points at. A guard that looks in one directory for a
        rule that holds across the package is a guard that reports
        clean while the thing it guards is broken — which is what this
        one did, through the whole of the frame work it was written for.
        """
        drawing_dir = Path(__file__).parent.parent / 'kenforma' / 'drawing'
        sites = []
        for path in sorted(drawing_dir.rglob('*.py')):
            for number, line in enumerate(
                    path.read_text(encoding='utf-8').splitlines(), 1):
                if 'HLRAlgo_Projector(' in line and 'import' not in line:
                    rel = path.relative_to(drawing_dir)
                    sites.append(f'{rel}:{number}')

        assert sites == [s for s in sites
                         if s.startswith('view/_hidden_line.py:')] and \
            len(sites) == 1, (
            'HLRAlgo_Projector is constructed at ' + ', '.join(sites)
            + ' — every 3D->2D step in a view has to use one frame, and a '
              'second construction site is how they drift apart. It '
              'belongs in projector_for.')

    def test_the_2d_conversion_has_one_home_too(self):
        """``_to_sheet`` is the same argument one layer down: applied at
        one of the two places 2D coordinates are born and not the other,
        the annotations and the outline they annotate end up on opposite
        sides of the sheet."""
        source = (Path(__file__).parent.parent / 'kenforma' / 'drawing'
                  / 'view' / '_hidden_line.py').read_text(encoding='utf-8')
        # One definition, and a call at each birth site.
        assert source.count('def _to_sheet(') == 1
        assert source.count('_to_sheet(') >= 4


@pytest.mark.occ
class TestTheShippedDrawingsStillRender:
    """The frame moved every view; these are the sheets that moved with
    it. The sweep in tests/test_drawings_sweep.py owns "nothing was
    skipped"; this owns "nothing left the paper"."""

    @pytest.mark.parametrize('stem', ('bracket', 'bracket_gdt', 'coffee_mug',
                                     'starfighter_wing'))
    def test_every_mark_is_on_the_sheet(self, stem, tmp_path):
        from kenforma.drawing._runner import draw_kendraw_file

        out = tmp_path / f'{stem}.svg'
        result = draw_kendraw_file(
            Path(__file__).parent.parent / 'drawings' / f'{stem}.kendraw',
            out=out, backend='svg')
        assert result.success, result.errors
        assert result.warnings == [], result.warnings

        # Each drawing's own sheet, not a hardcoded B: starfighter_wing
        # is a C sheet and a fixed size would have passed it by accident.
        # Path and line coordinates are in their group's frame. The
        # sheet frame is the accumulated transform, including the root
        # flip and each view's translate. Reading the raw numbers
        # reports the view-local origin as if it were on the paper.
        sheet = result.drawing.sheet
        import xml.etree.ElementTree as ET

        from tests.test_drawing_sheet_collisions import (
            _IDENT, _apply, _local, _mul, _path_segments, _transforms,
        )

        root = ET.fromstring(out.read_text(encoding='utf-8'))
        points = []

        def walk(element, matrix):
            matrix = _mul(matrix, _transforms(element.get('transform')))
            name = _local(element.tag)
            if name == 'path':
                for a, b in _path_segments(element.get('d') or '', matrix):
                    points.append(a)
                    points.append(b)
            elif name == 'line':
                def coord(attr):
                    raw = element.get(attr)
                    return float(raw) if raw not in (None, '') else 0.0
                points.append(_apply(matrix, coord('x1'), coord('y1')))
                points.append(_apply(matrix, coord('x2'), coord('y2')))
            for child in list(element):
                walk(child, matrix)

        walk(root, _IDENT)
        assert points, f'{stem} drew nothing'

        # The border is drawn on the paper edge. SVG rounds that
        # coordinate, and 17 in × 25.4 is not a binary 431.8, so a
        # point that sits on the border reads a few micrometres past
        # ``sheet.width_mm``. Half a millimetre covers the rounding
        # and still fails a mark that actually left the sheet.
        slack = 0.5
        outside = [p for p in points
                   if not (-slack <= p[0] <= sheet.width_mm + slack
                           and -slack <= p[1] <= sheet.height_mm + slack)]
        assert not outside, (
            f'{stem}: {len(outside)} marks fall outside the '
            f'{sheet.width_mm} x {sheet.height_mm} mm sheet, first at '
            f'{outside[0]} — an annotation position needs moving.')
