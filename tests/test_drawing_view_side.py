"""
tests/test_drawing_view_side.py
===============================
Every canonical view shows **its own side** of the part.

What was wrong
--------------
``HLRAlgo_Projector`` puts the eye on the **+ side** of its frame's main
direction and hides whatever that eye cannot see. ``projector_for``
handed it ``look_dir`` — the direction the camera *looks*, per
``project_part``'s own signature — which stands the camera behind the
part. So every one of the six principal views showed the far side:

- a boss proud on **+Z** came out as a **hidden** line in the ``top``
  view and a visible one in ``bottom``;
- a blind pocket in the **+Y** face was hidden in ``front``, visible in
  ``back``;
- a blind pocket in the **+X** face was hidden in ``left``, visible in
  ``right``.

That is not a convention question and this file does not settle one. It
does not matter which world axis the project calls the part's front:
whichever view is taken from the +Z side must show what is proud on +Z,
and ``top`` and ``bottom`` cannot both be looking down. Six of six views
were inverted, all in the same direction, which is what a single sign
error looks like rather than a table entered wrong.

Why the sheets did not scream
-----------------------------
An orthographic view of a part symmetric about its own view plane is
identical either way. ``bracket`` is such a part in ``top``, and until
2026-09 every shipped sheet was ``bracket``, ``bracket_gdt`` or a single
view of the mug. ``bracket``'s sheets do not move by one pixel under the
fix; ``coffee_mug``, ``gusset_weldment``, ``sae_manifold`` and
``starfighter_wing`` all do.

The probe part
--------------
Deliberately asymmetric about all three principal planes, so each view
has exactly one right answer and a reader can check it by hand from the
coordinates below. The three features carry **different radii** (6, 4,
3 mm) so a projected circle names which feature it came from without
any face binding: a plain box has no circular edges to be confused with.

Blind pockets, not through holes, and that is the point of them: a hole
straight through is visible from both sides and could not tell ``front``
from ``back``. The first draft of this probe used one and proved
nothing.

The same handedness error, one layer down
-----------------------------------------
``docs/drawing-view-frame-2026-09-07.md`` found this frame is
right-handed about ``+look`` where a sheet frame is right-handed about
``−look``, and corrected it downstream by negating y in ``_to_sheet``.
That fixed the picture and could not have fixed the visibility, which is
decided inside OCC before any 2D coordinate is born. Building the frame
about ``−look`` fixes both at the source: ``_to_sheet`` is now the
identity and ``tests/test_drawing_view_frame.py`` — which pins the
picture — did not move.

``docs/drawings-view-convention.md`` §"Which side each view shows" is
the write-up.
"""

from __future__ import annotations

import pytest

pytest.importorskip('OCC.Core', reason='HLR visibility comes from pythonocc')

from kenforma.drawing.view._hidden_line import _project_compound   # noqa: E402
from kenforma.drawing.view.orthographic import (                   # noqa: E402
    PROJECTION_DIRECTIONS,
)


pytestmark = pytest.mark.occ


# ── The probe part ────────────────────────────────────────────────────────────

#: mm. Plate spans x -30..30, y -20..20, z 0..12.
_PLATE = ((-30.0, -20.0, 0.0), (30.0, 20.0, 12.0))

#: Feature radius → (label, the world direction the feature is open to).
#: The direction is the outward normal of the face the feature is on, so
#: a view whose camera stands on that side sees it.
FEATURES = {
    6.0: ('boss on +Z',           (0.0, 0.0, 1.0)),
    4.0: ('blind pocket in +Y',   (0.0, 1.0, 0.0)),
    3.0: ('blind pocket in +X',   (1.0, 0.0, 0.0)),
}

_VISIBLE = ('visible_sharp', 'visible_smooth', 'visible_outline')
_HIDDEN = ('hidden_sharp', 'hidden_smooth')


def _probe_solid():
    """A plate with one feature on each of +Z, +Y and +X, and nothing on
    −Z, −Y or −X.

    Built from OCC primitives rather than through a ``.kenforma`` sketch
    on purpose: the part is four lines of explicit mm here, so a reader
    checking the expected answers can do it from this function alone
    without also being sure what a sketch plane's normal was. What is
    under test is which side HLR hides, and no part of that runs through
    the feature tree.
    """
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import (
        BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder,
    )
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    lo, hi = _PLATE
    shape = BRepPrimAPI_MakeBox(gp_Pnt(*lo), gp_Pnt(*hi)).Shape()

    # Proud on +Z only: sits on the plate's top face and rises 8 mm.
    boss = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(-15.0, 0.0, 12.0), gp_Dir(0.0, 0.0, 1.0)),
        6.0, 8.0).Shape()
    shape = BRepAlgoAPI_Fuse(shape, boss).Shape()

    # Blind, 6 mm deep, into the +Y face — the plate is 40 mm deep, so it
    # stops well short of the −Y face and is invisible from behind.
    pocket_y = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(10.0, 20.0, 6.0), gp_Dir(0.0, -1.0, 0.0)),
        4.0, 6.0).Shape()
    shape = BRepAlgoAPI_Cut(shape, pocket_y).Shape()

    # Blind, 6 mm deep, into the +X face. The plate is 60 mm wide.
    pocket_x = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(30.0, -10.0, 6.0), gp_Dir(-1.0, 0.0, 0.0)),
        3.0, 6.0).Shape()
    return BRepAlgoAPI_Cut(shape, pocket_x).Shape()


class _NoNamedFaces:
    """Stands in for a ``Part`` in the face-binding step only.

    ``_project_compound`` wants a part so it can pair OCC faces with
    ``NamedFace``s. It reads ``part._face_registry`` and, finding none,
    takes the branch ``_build_face_index`` documents for "parts that
    skip face naming entirely": every polyline comes back unbound and
    HLR projects exactly as it would otherwise. That is a real
    production path, not a hole poked in one — and binding happens
    *after* HLR has decided what is hidden, so it could not change an
    answer in this file either way.
    """

    name = 'view_side_probe'


@pytest.fixture(scope='module')
def probe():
    return _probe_solid()


def _circle_radii(data, categories) -> set:
    """Radii of the projected circles in ``categories``.

    A circle in the projection is one of the three features seen
    square-on; the plate contributes none. ``ProjectedCurve`` carries
    the exact circle HLR handed back, so this reads the identity rather
    than fitting one to sampled points.
    """
    found = set()
    for category in categories:
        for polyline in getattr(data, category, None) or ():
            curve = getattr(polyline, 'curve', None)
            if curve is None or getattr(curve, 'kind', None) != 'circle':
                continue
            for radius in FEATURES:
                if abs(curve.radius - radius) < 1e-6:
                    found.add(radius)
    return found


def _discriminator(look_dir: tuple) -> tuple:
    """``(radius, should_be_visible)`` for a camera looking along
    ``look_dir``.

    Exactly one of the three features has its axis along this view's
    line of sight, and only that one projects as a *circle* — the other
    two are edge-on and come back as lines and splines, which is why
    this returns one feature and not a partition of all three.

    The camera stands at ``−look_dir``. The feature is visible if it
    opens toward the camera and hidden if it opens away. One line, and
    it is the whole claim of this file.
    """
    camera_side = tuple(-c for c in look_dir)
    for radius, (_label, opens_toward) in FEATURES.items():
        dot = sum(a * b for a, b in zip(camera_side, opens_toward))
        if abs(dot) > 0.5:
            return radius, dot > 0.0
    raise AssertionError(f'No feature lies along {look_dir}.')


PRINCIPAL = ('front', 'back', 'top', 'bottom', 'right', 'left')


class TestEachViewShowsItsOwnSide:
    """The measurement. Every one of these failed before the fix, and
    failed the same way: visible and hidden exactly swapped."""

    @pytest.mark.parametrize('projection', PRINCIPAL)
    def test_the_feature_on_this_view_s_own_side_is_visible(
            self, projection, probe):
        look = PROJECTION_DIRECTIONS[projection]
        radius, should_see = _discriminator(look)
        if not should_see:
            pytest.skip(f'{projection} looks at the back of this feature; '
                        f'its own side is covered by the other three views')
        data = _project_compound(_NoNamedFaces(), probe, look)
        label = FEATURES[radius][0]
        assert radius in _circle_radii(data, _VISIBLE), (
            f'{projection} (look {look}, camera at '
            f'{tuple(-c for c in look)}) does not draw the {label} as a '
            f'solid line. A view that cannot see what is proud on its own '
            f'side is looking at the part from behind.')

    @pytest.mark.parametrize('projection', PRINCIPAL)
    def test_the_feature_on_the_far_side_is_hidden(self, projection, probe):
        look = PROJECTION_DIRECTIONS[projection]
        radius, should_see = _discriminator(look)
        if should_see:
            pytest.skip(f'{projection} faces this feature; the far-side '
                        f'case is the opposite view')
        data = _project_compound(_NoNamedFaces(), probe, look)
        label = FEATURES[radius][0]
        assert radius in _circle_radii(data, _HIDDEN), (
            f'{projection} (look {look}, camera at '
            f'{tuple(-c for c in look)}) does not draw the {label} as a '
            f'hidden line. It is on the far side of the part, behind '
            f'12 mm of plate.')
        assert radius not in _circle_radii(data, _VISIBLE), (
            f'{projection} draws the {label} solid as well as dashed.')

    def test_top_and_bottom_disagree_about_the_boss(self, probe):
        """The one assertion that needs no convention at all.

        Whatever ``top`` means, ``top`` and ``bottom`` look at the part
        from opposite sides, so exactly one of them can see a boss proud
        on +Z. Before the fix exactly one of them did — the wrong one.
        """
        seen = {
            view: 6.0 in _circle_radii(
                _project_compound(_NoNamedFaces(), probe,
                                  PROJECTION_DIRECTIONS[view]),
                _VISIBLE)
            for view in ('top', 'bottom')
        }
        assert seen == {'top': True, 'bottom': False}, (
            f'The boss stands proud on +Z and {seen} says which view '
            f'draws it solid. The top view looks down at +Z: it is the '
            f'one that must.')


class TestTheFeaturesAreWhereTheProbeSaysTheyAre:
    """Guards the probe itself. Every assertion above is about circles of
    radius 6, 4 and 3, and would pass vacuously against a part that had
    lost one — a fused boss that failed to fuse, a cut that missed."""

    @pytest.mark.parametrize('projection', PRINCIPAL)
    def test_exactly_the_expected_feature_projects_as_a_circle(
            self, projection, probe):
        """The feature the assertions above look for is actually there.

        A boss that failed to fuse or a cut that missed would leave the
        set empty, and ``radius not in visible`` passes against nothing
        at all. Checked as an equality on the whole set, not a
        membership: a *second* circle would mean an edge-on pocket came
        back as one and the radius no longer names a feature.
        """
        look = PROJECTION_DIRECTIONS[projection]
        radius, _ = _discriminator(look)
        data = _project_compound(_NoNamedFaces(), probe, look)
        found = _circle_radii(data, _VISIBLE) | _circle_radii(data, _HIDDEN)
        assert found == {radius}, (
            f'{projection}: projected circles {found or "{}"}, expected '
            f'exactly {{{radius}}} — the one feature whose axis lies along '
            f'this view. Anything else and the radius no longer identifies '
            f'which feature a circle came from.')

    def test_each_principal_view_has_a_discriminating_feature(self):
        """Six views, three features, each used twice — once from its
        own side and once from behind. A view with no feature along it
        would be silently untested."""
        pairs = {v: _discriminator(PROJECTION_DIRECTIONS[v])
                 for v in PRINCIPAL}
        assert sorted(pairs) == sorted(PRINCIPAL)
        assert sum(1 for _r, seen in pairs.values() if seen) == 3

    def test_a_blind_pocket_not_a_through_hole(self, probe):
        """The trap the first draft fell into: a hole straight through is
        visible from both ends, so it cannot tell ``front`` from
        ``back`` and the test passes whichever way round OCC has it."""
        front = _circle_radii(
            _project_compound(_NoNamedFaces(), probe,
                              PROJECTION_DIRECTIONS['front']), _VISIBLE)
        back = _circle_radii(
            _project_compound(_NoNamedFaces(), probe,
                              PROJECTION_DIRECTIONS['back']), _VISIBLE)
        # The pocket opens on +Y. Front now looks from −Y, so the camera
        # that stands on +Y is ``back``. Visible from one of the two and
        # not the other is the whole claim: a through hole would be
        # solid in both.
        assert 4.0 in back and 4.0 not in front, (
            'The +Y pocket reads visible from both front and back, so it '
            'is a through hole and discriminates nothing.')
