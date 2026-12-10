"""The occ_face_attrs memo misses when UpdateFace swaps the surface.

``BRep_Builder.UpdateFace`` keeps the TShape and replaces the
surface. A memo keyed only on TShape, location and orientation
returns the radius from before the swap. Step import reads face
attributes, then ``_canonicalize_offset_revolution_faces`` rewrites
imported faces in place, so that stale hit is reachable.
"""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')


def test_update_face_from_r5_to_r6_is_not_served_from_the_memo():
    """Cylinder r=5, then UpdateFace to r=6, must return 6.0.

    OCC's repro on 7.9 and 8.0.1 (review 5315731598): without the
    surface pointer the second read still returned 5.0.
    """
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.Geom import Geom_CylindricalSurface
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

    from kenforma.drawing.binding.occ_attrs import occ_face_attrs

    origin = gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    face = BRepBuilderAPI_MakeFace(
        Geom_CylindricalSurface(origin, 5.0),
        0.0, 2.0 * math.pi, 0.0, 10.0, 1.0e-7,
    ).Face()
    assert occ_face_attrs(face)['radius'] == 5.0

    BRep_Builder().UpdateFace(
        face,
        Geom_CylindricalSurface(origin, 6.0),
        face.Location(),
        1.0e-7,
    )
    assert occ_face_attrs(face)['radius'] == 6.0


def test_same_face_at_two_locations_hits_and_keeps_each_placement():
    """A moved copy shares the TShape and must not share the memo entry.

    ``BRep_Tool.Surface(face)`` builds a new located surface on every
    call, so a key on that pointer never hits. The memo keys the
    un-located handle plus the composed location. The second read of
    each placement is a hit, and each placement keeps its own point
    and bbox.
    """
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.Geom import Geom_CylindricalSurface
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
    from OCC.Core.TopLoc import TopLoc_Location

    from kenforma.drawing.binding import occ_attrs
    from kenforma.drawing.binding.occ_attrs import occ_face_attrs

    origin = gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    home = BRepBuilderAPI_MakeFace(
        Geom_CylindricalSurface(origin, 5.0),
        0.0, 2.0 * math.pi, 0.0, 10.0, 1.0e-7,
    ).Face()
    shift = gp_Trsf()
    shift.SetTranslation(gp_Vec(10.0, 0.0, 0.0))
    moved = home.Moved(TopLoc_Location(shift))

    occ_attrs._OCC_FACE_ATTRS_CACHE.clear()
    home_attrs = occ_face_attrs(home)
    moved_attrs = occ_face_attrs(moved)

    assert home_attrs['kind'] == 'cylinder'
    assert moved_attrs['kind'] == 'cylinder'
    assert home_attrs['radius'] == 5.0
    assert moved_attrs['radius'] == 5.0
    assert moved_attrs['point'][0] == pytest.approx(home_attrs['point'][0] + 10.0)
    assert moved_attrs['point'][1] == pytest.approx(home_attrs['point'][1])
    assert moved_attrs['point'][2] == pytest.approx(home_attrs['point'][2])
    assert moved_attrs['bbox'][0] == pytest.approx(home_attrs['bbox'][0] + 10.0)
    assert moved_attrs['bbox'][3] == pytest.approx(home_attrs['bbox'][3] + 10.0)
    assert moved_attrs['bbox'][1] == pytest.approx(home_attrs['bbox'][1])

    calls = {'n': 0}
    real = occ_attrs._occ_face_attrs_uncached

    def _count(face):
        calls['n'] += 1
        return real(face)

    occ_attrs._occ_face_attrs_uncached = _count
    try:
        home_again = occ_face_attrs(home)
        moved_again = occ_face_attrs(moved)
    finally:
        occ_attrs._occ_face_attrs_uncached = real

    assert calls['n'] == 0
    assert home_again == home_attrs
    assert moved_again == moved_attrs
    assert home_again['point'] != moved_again['point']


@pytest.mark.xfail(
    reason=(
        'A tolerance-only BRep_Builder.UpdateFace(face, tol) leaves '
        'the cached bbox stale. Nothing in kenforma calls that '
        'overload, and the memo does not key on the tolerance.'
    ),
    strict=True,
)
def test_tolerance_only_update_face_refreshes_the_cached_bbox():
    """The bbox padding tracks the face tolerance. The memo does not.

    This is the limitation, not a fix: the assertion is the behaviour
    a tolerance change should have, and it fails while the first
    read's bbox stays cached.
    """
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.Geom import Geom_CylindricalSurface
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

    from kenforma.drawing.binding import occ_attrs
    from kenforma.drawing.binding.occ_attrs import occ_face_attrs

    origin = gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    face = BRepBuilderAPI_MakeFace(
        Geom_CylindricalSurface(origin, 5.0),
        0.0, 2.0 * math.pi, 0.0, 10.0, 1.0e-7,
    ).Face()
    occ_attrs._OCC_FACE_ATTRS_CACHE.clear()
    first = occ_face_attrs(face)
    BRep_Builder().UpdateFace(face, 1.0)
    cached = occ_face_attrs(face)
    fresh = occ_attrs._occ_face_attrs_uncached(face)
    assert cached['bbox'] == pytest.approx(fresh['bbox'])
    assert cached['bbox'] != pytest.approx(first['bbox'])
