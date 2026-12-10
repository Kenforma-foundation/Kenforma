"""
tests/test_thread_hole_occ.py
=============================
Tapped holes have to reach material.

examples/tapped_flange.kenforma shipped for months with four M6 holes
that removed nothing: the bore sketches sat on ``part.XY_plane`` at
offset 0, and ``thread_hole`` cuts along the sketch plane's negative
normal, so the tools travelled *down* from z=0 while the disc occupied
z = 0 .. 8. The part exported as a plain disc.

Nothing caught it because ``thread_hole``'s unit tests assert on the
feature node's parameters, and a cut that misses the body is a perfectly
well-formed feature node. This file asserts on the solid instead.

**Round ten adds the other half of the same lesson.** Those four holes
reached material, and then declared themselves *blind* — ``blind=True``
with a 6 mm thread depth in an 8 mm plate. They were not blind and could
not have been: ``thread_hole`` bores a blind hole to the thread depth
plus 1.5 x major diameter so a tap can reach the depth, which for M6 is
9 mm of allowance on its own. No thread depth fits that in 8 mm of
plate. The cut came out 15 mm, went straight through, and the feature
still carried ``thread_blind=True`` for STEP export to read.

So the example asked for something no plate that thin can have, and the
solid was right while the metadata was wrong. The holes are tapped
through now, which is what an 8 mm flange really does. The classes at
the end of this file pin the arithmetic that made blind impossible, so
the example cannot quietly go back.

Requires pythonocc-core; skipped where OCC isn't installed.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for solid checks')


from kenforma.export.step import FeatureEvaluator
from kenforma.units import execute_kenforma_source


REPO_ROOT = Path(__file__).parent.parent

# From examples/tapped_flange.kenforma.
OD_MM      = 60.0
THICK_MM   = 8.0
N_BOLTS    = 4
PCD_MM     = 40.0


def _solid(part_name: str):
    source = (REPO_ROOT / 'examples' / f'{part_name}.kenforma').read_text(encoding='utf-8')
    part = execute_kenforma_source(source)['part']
    compound, _ = FeatureEvaluator(part).evaluate()
    return compound


def _surface_kinds(shape) -> dict[str, int]:
    """Count faces by analytic surface kind."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    counts: dict[str, int] = {}
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        kind = BRepAdaptor_Surface(explorer.Current()).GetType()
        label = {GeomAbs_Cylinder: 'cylinder',
                 GeomAbs_Plane:    'plane'}.get(kind, 'other')
        counts[label] = counts.get(label, 0) + 1
        explorer.Next()
    return counts


def _volume_mm3(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _cylinder_radii_mm(shape) -> list[float]:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    radii = []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        surf = BRepAdaptor_Surface(explorer.Current())
        if surf.GetType() == GeomAbs_Cylinder:
            radii.append(surf.Cylinder().Radius())
        explorer.Next()
    return sorted(radii)


class TestTappedFlangeSolid:

    def test_bores_appear_as_cylindrical_faces(self):
        """One cylinder for the rim, one wall per tapped hole."""
        counts = _surface_kinds(_solid('tapped_flange'))
        assert counts.get('cylinder', 0) == N_BOLTS + 1, (
            f"expected {N_BOLTS} bore walls plus the rim, got {counts}"
        )

    def test_bores_removed_material(self):
        """The solid is lighter than the disc it was cut from."""
        volume = _volume_mm3(_solid('tapped_flange'))
        disc = math.pi * (OD_MM / 2.0) ** 2 * THICK_MM

        assert volume < disc, (
            f"solid is {volume:.3f} mm^3, the full disc is {disc:.3f} mm^3 — "
            "the tapped holes removed nothing"
        )
        # Four bores through 8 mm of aluminium, at a tap drill somewhere
        # between the M6 minor (4.917) and major (6.0) diameter.
        removed = disc - volume
        lo = N_BOLTS * math.pi * (4.917 / 2.0) ** 2 * THICK_MM
        hi = N_BOLTS * math.pi * (6.000 / 2.0) ** 2 * THICK_MM
        assert lo <= removed <= hi, (
            f"removed {removed:.3f} mm^3, expected between {lo:.3f} and {hi:.3f}"
        )

    def test_bore_radii_are_the_tap_drill_not_the_rim(self):
        """The four small cylinders are bores, the large one is the rim."""
        radii = _cylinder_radii_mm(_solid('tapped_flange'))
        assert len(radii) == N_BOLTS + 1
        *bores, rim = radii
        assert abs(rim - OD_MM / 2.0) < 1e-6
        for r in bores:
            assert 4.917 / 2.0 <= r <= 6.0 / 2.0, f"bore radius {r} mm"

    def test_bores_sit_on_the_bolt_circle(self):
        """Each bore axis is PCD/2 from the part axis."""
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer

        offsets = []
        explorer = TopExp_Explorer(_solid('tapped_flange'), TopAbs_FACE)
        while explorer.More():
            surf = BRepAdaptor_Surface(explorer.Current())
            if surf.GetType() == GeomAbs_Cylinder:
                cyl = surf.Cylinder()
                if cyl.Radius() < OD_MM / 4.0:      # a bore, not the rim
                    axis = cyl.Axis().Location()
                    offsets.append(math.hypot(axis.X(), axis.Y()))
            explorer.Next()

        assert len(offsets) == N_BOLTS
        for d in offsets:
            assert abs(d - PCD_MM / 2.0) < 1e-6, f"bore {d} mm from axis"


# ── The metadata describes the holes the solid has ───────────────────────────

#: ``thread_hole``'s blind allowance: the bore runs this much past the
#: functional thread depth so a tap can reach it. Read from the helper
#: rather than written down, so a change to the rule fails here loudly
#: instead of making the arithmetic below quietly wrong.
BLIND_ALLOWANCE_MULTIPLE = 1.5
M6_MAJOR_MM = 6.0


def _feature(part_name: str, feature_name: str):
    source = (REPO_ROOT / 'examples' / f'{part_name}.kenforma').read_text(encoding='utf-8')
    part = execute_kenforma_source(source)['part']
    return part, part.get_feature(feature_name)


class TestTheFlangeIsTooThinToTapBlind:
    """The measurement the example's fix rests on.

    Not "6 mm of thread does not fit in 8 mm of plate" — that would fit.
    The allowance alone does not fit, so *no* thread depth would have
    made these holes blind. That is what makes this a design error in
    the example rather than a number to tune.
    """

    def test_the_allowance_alone_exceeds_the_plate(self):
        allowance = BLIND_ALLOWANCE_MULTIPLE * M6_MAJOR_MM
        assert allowance > THICK_MM, (
            f'{allowance} mm of blind allowance in a {THICK_MM} mm plate'
        )

    def test_so_no_thread_depth_could_have_been_blind(self):
        """Solved rather than asserted: the deepest thread depth whose
        bore still fits is negative."""
        deepest = THICK_MM - BLIND_ALLOWANCE_MULTIPLE * M6_MAJOR_MM
        assert deepest < 0.0

    def test_the_helper_still_uses_that_rule(self):
        """If the allowance rule changes, the two tests above stop
        meaning what they say — so read it back off a real blind hole in
        a plate thick enough to hold one."""
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='thick', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='slab')
        def slab(sk):
            sk.circle(sk.point(0 * mm, 0 * mm, name='o'), 30 * mm, name='c')
            return sk

        part.extrude(slab, depth=40 * mm, name='Slab')
        bore = part.thread_hole(
            plane=part.offset_plane(part.XY_plane, offset=40 * mm),
            center=(0 * mm, 0 * mm), spec='M6', depth=6 * mm,
            blind=True, name='Blind',
        )
        expected = 6.0 + BLIND_ALLOWANCE_MULTIPLE * M6_MAJOR_MM
        assert bore.params['depth_si'] * 1000.0 == pytest.approx(expected)
        assert bore.params['thread_blind'] is True


class TestTheExampleTapsThrough:

    def test_the_metadata_says_through(self):
        _, bore = _feature('tapped_flange', 'M6_hole_1')
        assert bore.params['thread_through'] is True
        assert bore.params['thread_blind'] is False

    def test_the_cut_clears_the_plate(self):
        _, bore = _feature('tapped_flange', 'M6_hole_1')
        assert bore.params['depth_si'] * 1000.0 > THICK_MM

    def test_all_four_agree(self):
        for i in range(1, N_BOLTS + 1):
            _, bore = _feature('tapped_flange', f'M6_hole_{i}')
            assert bore.params['thread_through'] is True, i
            assert bore.params['thread_blind'] is False, i

    def test_the_solid_did_not_change(self):
        """The fix is to the description, not the geometry: the holes
        were already through-bores. Volume to the analytic value —
        the disc less four tap-drill cylinders through its full
        thickness."""
        from kenforma.thread import thread_spec

        tap = thread_spec('M6').tap_drill_mm
        disc = math.pi * (OD_MM / 2.0) ** 2 * THICK_MM
        expected = disc - N_BOLTS * math.pi * (tap / 2.0) ** 2 * THICK_MM
        assert _volume_mm3(_solid('tapped_flange')) == pytest.approx(
            expected, rel=1e-6)

    def test_a_through_bore_has_no_floor_in_the_solid(self):
        """The consequence PR #79 measured from the other side: these
        four cuts predict a floor that is not there. A blind hole would
        have one."""
        counts = _surface_kinds(_solid('tapped_flange'))
        # Two disc faces, and nothing else planar: no bore floors.
        assert counts.get('plane', 0) == 2, counts
