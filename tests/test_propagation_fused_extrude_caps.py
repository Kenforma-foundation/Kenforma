"""
tests/test_propagation_fused_extrude_caps.py
============================================
An extrude cap a neighbour welds over becomes INTERIOR.

The through-cut probe class is done (#468, #475). What remains of the
plane-phantoms is fusion-consumed extrude/sweep bottoms: material on
both sides of a fused interface, which a probe past the plane cannot
see. The mark is INTERIOR at fusion, the way stacked-sweep caps already
retire, not another binder through-test
(``docs/fusion-interior-2026-09-13.md``).

This file pins the vertical slice that shipped: two one-directional
extrudes, coplanar caps, opposing outward normals, the contained
profile proven from the feature tree. Only the contained cap is
retired. Cuts are not visited. A concave host is readable — even-odd
inclusion plus a proper-crossing test — so a strake on a kinked
planform is the same weld as a boss on a disc.

Sound rather than complete. Half of this file is therefore about what
the rule deliberately does **not** retire, because a false INTERIOR is
the expensive direction — it retires a face that is really on the
boundary (a bolt-head washer face, a gusset near side, a cut floor).

Pure Python. The kernel has no OCC, which is why the proof has to come
from the feature tree at all.

Run with:
    pytest tests/test_propagation_fused_extrude_caps.py -v
"""

from __future__ import annotations

from pathlib import Path

from kenforma.color import ColorRegistry
from kenforma.geometry.face import FaceStatus
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm


EXAMPLES = Path(__file__).parent.parent / 'examples'


def _part(name: str = 'fused') -> Part:
    return Part(name=name, units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())


def _status(part, identifier: str):
    face = part._face_registry.get(identifier)
    assert face is not None, identifier
    return face.status


def _disk_then_boss(*, disk_r=20.0, disk_thick=5.0, boss_r=4.0,
                    boss_h=8.0, boss_c=(0.0, 0.0), gap_mm=0.0):
    """A circular disk, then a smaller circular boss on its top.

    ``gap_mm`` lifts the boss off the disk so the caps no longer meet.
    """
    part = _part()

    @part.sketch(part.XY_plane, name='disk_sk')
    def disk_sk(sk):
        sk.circle(sk.point(0.0 * mm, 0.0 * mm, name='o'),
                  disk_r * mm, name='disk')
        return sk

    part.extrude(disk_sk, depth=disk_thick * mm, name='Disk')

    plane = part.offset_plane(part.XY_plane,
                              offset=(disk_thick + gap_mm) * mm)

    @part.sketch(plane, name='boss_sk')
    def boss_sk(sk):
        sk.circle(sk.point(boss_c[0] * mm, boss_c[1] * mm, name='c'),
                  boss_r * mm, name='boss')
        return sk

    part.extrude(boss_sk, depth=boss_h * mm, name='Boss')
    return part


def _annulus_then_ellipse(*, r_out=50.0, r_in=20.0, thick=5.0,
                          vane_r=35.0, vane_a=8.0, vane_b=2.0):
    """turbine_vane's shape: annular disk, elliptical vane on its top."""
    part = _part()

    @part.sketch(part.XY_plane, name='disk_sk')
    def disk_sk(sk):
        o = sk.point(0.0 * mm, 0.0 * mm, name='o')
        sk.circle(o, r_out * mm, name='outer')
        sk.circle(o, r_in * mm, name='inner')
        return sk

    part.extrude(disk_sk, depth=thick * mm, name='Disk')

    top = part.offset_plane(part.XY_plane, offset=thick * mm)

    @part.sketch(top, name='vane_sk')
    def vane_sk(sk):
        sk.ellipse(sk.point(vane_r * mm, 0.0 * mm, name='c'),
                   semi_major=vane_a * mm, semi_minor=vane_b * mm,
                   angle=15.0 * degree, name='vane')
        return sk

    part.extrude(vane_sk, depth=10.0 * mm, name='Vane')
    return part


def _l_then_pad(*, pad=None, gap_mm=0.0):
    """An L-shaped slab (concave at the inner corner), then a pad on top.

    ``pad`` is a list of ``(x, y)`` mm vertices. Default sits in the
    long arm, fully inside. The L is 20×20 mm with an 12×12 mm
    notch in the +x/+y corner.
    """
    part = _part()

    @part.sketch(part.XY_plane, name='l_sk')
    def l_sk(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (20.0 * mm, 0.0 * mm),
            (20.0 * mm, 8.0 * mm),
            (8.0 * mm, 8.0 * mm),
            (8.0 * mm, 20.0 * mm),
            (0.0 * mm, 20.0 * mm),
        ], name='l')
        return sk

    part.extrude(l_sk, depth=5.0 * mm, name='Body')

    plane = part.offset_plane(part.XY_plane, offset=(5.0 + gap_mm) * mm)
    verts = pad if pad is not None else [
        (2.0, 2.0), (16.0, 2.0), (16.0, 6.0), (2.0, 6.0),
    ]

    @part.sketch(plane, name='pad_sk')
    def pad_sk(sk):
        sk.polyline([(x * mm, y * mm) for x, y in verts], name='pad')
        return sk

    part.extrude(pad_sk, depth=4.0 * mm, name='Pad')
    return part


class TestAContainedBossCapIsInterior:
    def test_the_boss_bottom_is_retired(self):
        part = _disk_then_boss()
        assert _status(part, 'Boss.bottom') == FaceStatus.INTERIOR

    def test_the_disk_top_stays_active(self):
        """The vane covers a patch, not the disk."""
        part = _disk_then_boss()
        assert _status(part, 'Disk.top') == FaceStatus.ACTIVE

    def test_the_outer_caps_stay_active(self):
        part = _disk_then_boss()
        assert _status(part, 'Disk.bottom') == FaceStatus.ACTIVE
        assert _status(part, 'Boss.top') == FaceStatus.ACTIVE

    def test_the_retired_face_is_still_listed(self):
        part = _disk_then_boss()
        ids = {f.identifier for f in part._face_registry.all_faces()}
        assert 'Boss.bottom' in ids
        assert part._face_registry.get('Boss.bottom').status == (
            FaceStatus.INTERIOR)

    def test_provenance_names_the_host(self):
        part = _disk_then_boss()
        assert 'Disk' in part._face_registry.get('Boss.bottom').provenance

    def test_order_in_the_feature_list_does_not_matter(self):
        """The junction is geometric; which extrude was declared first isn't."""
        forward = _disk_then_boss()
        part = _part()

        top = part.offset_plane(part.XY_plane, offset=5.0 * mm)

        @part.sketch(top, name='boss_sk')
        def boss_sk(sk):
            sk.circle(sk.point(0.0 * mm, 0.0 * mm, name='c'),
                      4.0 * mm, name='boss')
            return sk

        part.extrude(boss_sk, depth=8.0 * mm, name='Boss')

        @part.sketch(part.XY_plane, name='disk_sk')
        def disk_sk(sk):
            sk.circle(sk.point(0.0 * mm, 0.0 * mm, name='o'),
                      20.0 * mm, name='disk')
            return sk

        part.extrude(disk_sk, depth=5.0 * mm, name='Disk')

        assert _status(part, 'Boss.bottom') == _status(forward, 'Boss.bottom')
        assert _status(part, 'Disk.top') == _status(forward, 'Disk.top')


class TestEqualCapsRetireBoth:
    def test_two_equal_discs_weld_both_caps(self):
        """Stacked pipe: the interface vanishes from both sides."""
        part = _disk_then_boss(disk_r=10.0, boss_r=10.0)
        assert _status(part, 'Disk.top') == FaceStatus.INTERIOR
        assert _status(part, 'Boss.bottom') == FaceStatus.INTERIOR


class TestALargerChildKeepsItsCap:
    def test_the_bolt_head_washer_face_stays(self):
        """Head on a smaller shank: Head.bottom is the washer face.

        The shank's top is the one that is gone. Retiring the head
        cap would destroy a real floor — the same class of mistake
        the same-plane span union made with HingeBore.
        """
        part = _part()

        @part.sketch(part.XY_plane, name='shank_sk')
        def shank_sk(sk):
            sk.circle(sk.point(0.0 * mm, 0.0 * mm, name='o'),
                      5.0 * mm, name='shank')
            return sk

        part.extrude(shank_sk, depth=20.0 * mm, name='Shank')

        head_plane = part.offset_plane(part.XY_plane, offset=20.0 * mm)

        @part.sketch(head_plane, name='head_sk')
        def head_sk(sk):
            sk.circle(sk.point(0.0 * mm, 0.0 * mm, name='o'),
                      10.0 * mm, name='head')
            return sk

        part.extrude(head_sk, depth=6.0 * mm, name='Head')

        assert _status(part, 'Head.bottom') == FaceStatus.ACTIVE
        assert _status(part, 'Shank.top') == FaceStatus.INTERIOR
        assert _status(part, 'Head.top') == FaceStatus.ACTIVE
        assert _status(part, 'Shank.bottom') == FaceStatus.ACTIVE


class TestAnEllipseOnAnAnnulus:
    def test_the_vane_bottom_is_retired(self):
        part = _annulus_then_ellipse()
        assert _status(part, 'Vane.bottom') == FaceStatus.INTERIOR

    def test_the_disk_top_stays(self):
        part = _annulus_then_ellipse()
        assert _status(part, 'Disk.top') == FaceStatus.ACTIVE

    def test_a_vane_over_the_hole_is_left_alone(self):
        """Circumcircle reaches into the inner hole: not proven."""
        part = _annulus_then_ellipse(vane_r=20.0, vane_a=8.0)
        assert _status(part, 'Vane.bottom') == FaceStatus.ACTIVE

    def test_a_vane_past_the_rim_is_left_alone(self):
        part = _annulus_then_ellipse(vane_r=48.0, vane_a=8.0)
        assert _status(part, 'Vane.bottom') == FaceStatus.ACTIVE


class TestWhatTheRuleRefuses:
    def test_a_gap_retires_nothing(self):
        part = _disk_then_boss(gap_mm=2.0)
        assert _status(part, 'Boss.bottom') == FaceStatus.ACTIVE
        assert _status(part, 'Disk.top') == FaceStatus.ACTIVE

    def test_a_partial_overlap_retires_nothing(self):
        """Boss hanging off the rim: part of the cap survives."""
        part = _disk_then_boss(disk_r=10.0, boss_r=4.0, boss_c=(9.0, 0.0))
        assert _status(part, 'Boss.bottom') == FaceStatus.ACTIVE

    def test_same_side_starts_are_a_merge_not_a_weld(self):
        """Two prisms leaving z = 0 together: the underside stays."""
        part = _part()

        @part.sketch(part.XY_plane, name='disk_sk')
        def disk_sk(sk):
            sk.circle(sk.point(0.0 * mm, 0.0 * mm, name='o'),
                      20.0 * mm, name='disk')
            return sk

        part.extrude(disk_sk, depth=5.0 * mm, name='Disk')

        @part.sketch(part.XY_plane, name='boss_sk')
        def boss_sk(sk):
            sk.circle(sk.point(0.0 * mm, 0.0 * mm, name='c'),
                      4.0 * mm, name='boss')
            return sk

        part.extrude(boss_sk, depth=12.0 * mm, name='Boss')
        assert _status(part, 'Boss.bottom') == FaceStatus.ACTIVE
        assert _status(part, 'Disk.bottom') == FaceStatus.ACTIVE

    def test_a_cut_floor_is_not_visited(self):
        """HingeBore's class: a cut floor is not an extrude cap."""
        part = _part()

        @part.sketch(part.XY_plane, name='body_sk')
        def body_sk(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (30.0 * mm, 0.0 * mm),
                (30.0 * mm, 20.0 * mm),
                (0.0 * mm, 20.0 * mm),
            ], name='body')
            return sk

        part.extrude(body_sk, depth=10.0 * mm, name='Body')

        top = part.offset_plane(part.XY_plane, offset=10.0 * mm)

        @part.sketch(top, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(15.0 * mm, 10.0 * mm, name='c'),
                      3.0 * mm, name='h')
            return sk

        part.cut_extrude(hole_sk, depth=6.0 * mm, name='Blind')
        assert _status(part, 'Blind.bottom') == FaceStatus.ACTIVE

    def test_a_suppressed_neighbour_welds_nothing(self):
        part = _disk_then_boss()
        part._feature_index['Boss'].suppressed = True
        from kenforma.geometry._propagation import propagate_all
        part._face_registry = propagate_all(part)
        assert _status(part, 'Disk.top') == FaceStatus.ACTIVE


class TestANonConvexHost:
    def test_a_pad_in_the_arm_is_retired(self):
        part = _l_then_pad()
        assert _status(part, 'Pad.bottom') == FaceStatus.INTERIOR
        assert _status(part, 'Body.top') == FaceStatus.ACTIVE
        assert _status(part, 'Pad.top') == FaceStatus.ACTIVE
        assert 'Body' in part._face_registry.get('Pad.bottom').provenance

    def test_a_pad_in_the_notch_stays(self):
        """The notch is outside the L; that cap is on the boundary."""
        part = _l_then_pad(pad=[
            (10.0, 10.0), (18.0, 10.0), (18.0, 18.0), (10.0, 18.0),
        ])
        assert _status(part, 'Pad.bottom') == FaceStatus.ACTIVE

    def test_a_pad_that_crosses_the_notch_stays(self):
        """An edge through the dent is a proper crossing, not contained."""
        part = _l_then_pad(pad=[
            (4.0, 4.0), (16.0, 4.0), (16.0, 16.0), (4.0, 16.0),
        ])
        assert _status(part, 'Pad.bottom') == FaceStatus.ACTIVE

    def test_a_micrometre_overhang_stays(self):
        part = _l_then_pad(pad=[
            (2.0, 2.0), (20.001, 2.0), (20.001, 6.0), (2.0, 6.0),
        ])
        assert _status(part, 'Pad.bottom') == FaceStatus.ACTIVE

    def test_equal_l_shapes_weld_both_caps(self):
        part = _l_then_pad(pad=[
            (0.0, 0.0), (20.0, 0.0), (20.0, 8.0),
            (8.0, 8.0), (8.0, 20.0), (0.0, 20.0),
        ])
        assert _status(part, 'Pad.bottom') == FaceStatus.INTERIOR
        assert _status(part, 'Body.top') == FaceStatus.INTERIOR

    def test_a_gap_retires_nothing(self):
        part = _l_then_pad(gap_mm=2.0)
        assert _status(part, 'Pad.bottom') == FaceStatus.ACTIVE
        assert _status(part, 'Body.top') == FaceStatus.ACTIVE

    def test_a_disc_in_the_arm_is_retired(self):
        part = _part()

        @part.sketch(part.XY_plane, name='l_sk')
        def l_sk(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 8.0 * mm),
                (8.0 * mm, 8.0 * mm),
                (8.0 * mm, 20.0 * mm),
                (0.0 * mm, 20.0 * mm),
            ], name='l')
            return sk

        part.extrude(l_sk, depth=5.0 * mm, name='Body')
        top = part.offset_plane(part.XY_plane, offset=5.0 * mm)

        @part.sketch(top, name='boss_sk')
        def boss_sk(sk):
            sk.circle(sk.point(4.0 * mm, 4.0 * mm, name='c'),
                      3.0 * mm, name='boss')
            return sk

        part.extrude(boss_sk, depth=4.0 * mm, name='Boss')
        assert _status(part, 'Boss.bottom') == FaceStatus.INTERIOR
        assert _status(part, 'Body.top') == FaceStatus.ACTIVE

    def test_a_disc_in_the_notch_stays(self):
        part = _part()

        @part.sketch(part.XY_plane, name='l_sk')
        def l_sk(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 8.0 * mm),
                (8.0 * mm, 8.0 * mm),
                (8.0 * mm, 20.0 * mm),
                (0.0 * mm, 20.0 * mm),
            ], name='l')
            return sk

        part.extrude(l_sk, depth=5.0 * mm, name='Body')
        top = part.offset_plane(part.XY_plane, offset=5.0 * mm)

        @part.sketch(top, name='boss_sk')
        def boss_sk(sk):
            sk.circle(sk.point(14.0 * mm, 14.0 * mm, name='c'),
                      3.0 * mm, name='boss')
            return sk

        part.extrude(boss_sk, depth=4.0 * mm, name='Boss')
        assert _status(part, 'Boss.bottom') == FaceStatus.ACTIVE


class TestTheShippedExamples:
    def test_turbine_vane_bottoms_are_interior(self):
        result = KenformaRunner().run(str(EXAMPLES / 'turbine_vane.kenforma'))
        reg = result.part._face_registry
        assert reg.get('Vane1.bottom').status == FaceStatus.INTERIOR
        patterned = [
            f.identifier for f in reg.all_faces()
            if f.identifier.endswith('Vane1.bottom')
            and f.status == FaceStatus.INTERIOR
        ]
        assert len(patterned) == 18
        assert reg.get('Disk.top').status == FaceStatus.ACTIVE
        assert reg.get('Disk.bottom').status == FaceStatus.ACTIVE
        assert reg.get('Vane1.top').status == FaceStatus.ACTIVE

    def test_the_bolt_washer_face_stays(self):
        result = KenformaRunner().run(str(EXAMPLES / 'bolt.kenforma'))
        reg = result.part._face_registry
        assert reg.get('HeadBody.bottom').status == FaceStatus.ACTIVE
        assert reg.get('ShankBody.top').status == FaceStatus.INTERIOR

    def test_handle_bottom_is_not_this_slice(self):
        """Handle fuses into a revolve. This function refuses it; the
        sibling ``_mark_extrude_cap_buried_in_revolve`` is what
        retires the cap (see
        ``tests/test_propagation_extrude_in_revolve.py``)."""
        result = KenformaRunner().run(str(EXAMPLES / 'coffee_mug.kenforma'))
        # Still INTERIOR on the shipped part — the revolve-host rule
        # runs from the same ``propagate_extrude``. This test only
        # pins that the extrude-on-extrude function is not the one
        # that would have to change if Handle regressed to ACTIVE.
        assert (result.part._face_registry.get('Handle.bottom').status
                == FaceStatus.INTERIOR)

    def test_gusset_near_face_stays(self):
        """Gusset.bottom is the exposed near side, not a weld cap."""
        result = KenformaRunner().run(
            str(EXAMPLES / 'gusset_weldment.kenforma'))
        assert (result.part._face_registry.get('Gusset.bottom').status
                == FaceStatus.ACTIVE)

    def test_sae_manifold_block_and_port_floors_stay(self):
        """Cut floors and the mounting face are not extrude-on-extrude welds."""
        result = KenformaRunner().run(str(EXAMPLES / 'sae_manifold.kenforma'))
        reg = result.part._face_registry
        assert reg.get('Block.bottom').status == FaceStatus.ACTIVE
        port_floors = [
            f.identifier for f in reg.active_faces()
            if 'Port' in f.identifier and f.identifier.endswith('.bottom')
        ]
        assert port_floors, 'the SAE port still names a floor'
        assert all(reg.get(i).status == FaceStatus.ACTIVE
                   for i in port_floors)

    def test_hingebore_keeps_its_floor(self):
        result = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_wing.kenforma'))
        assert (result.part._face_registry.get('HingeBore.bottom').status
                == FaceStatus.ACTIVE)

    def test_strake_bottom_is_interior(self):
        """Kinked planform: concave host, child still inside the arm."""
        result = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_wing.kenforma'))
        reg = result.part._face_registry
        assert reg.get('Strake.bottom').status == FaceStatus.INTERIOR
        assert 'Panel' in reg.get('Strake.bottom').provenance
        assert reg.get('Panel.top').status == FaceStatus.ACTIVE
        assert reg.get('Strake.top').status == FaceStatus.ACTIVE
        assert reg.get('Boss.bottom').status == FaceStatus.ACTIVE

    def test_assembly_wings_carry_the_same_strake_mark(self):
        result = KenformaRunner().run(str(EXAMPLES / 'starfighter.kenforma'))
        wings = [i.part for i in result.assembly.instances
                 if i.name.startswith('wing_')]
        assert len(wings) == 4
        for wing in wings:
            assert wing._face_registry.get('Strake.bottom').status == (
                FaceStatus.INTERIOR)
            assert wing._face_registry.get('Boss.bottom').status == (
                FaceStatus.ACTIVE)

    def test_root_pad_is_not_this_slice(self):
        """Buried into a revolve, not standing on an extrude cap.

        The extrude-on-extrude rule still refuses this; the
        revolve-host sibling retires it.
        """
        result = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_fuselage.kenforma'))
        assert (result.part._face_registry.get('RootPad.bottom').status
                == FaceStatus.INTERIOR)


class TestPatternClonesInheritInterior:
    def test_the_seed_status_is_what_the_clones_get(self):
        part = _annulus_then_ellipse()
        part.pattern_circular(part._feature_index['Vane'],
                              axis=part.axis.Z, count=4,
                              angle=360 * degree, name='VanePattern')
        reg = part._face_registry
        assert reg.get('Vane.bottom').status == FaceStatus.INTERIOR
        for i in range(1, 4):
            face = reg.get(f'VanePattern.instance_{i}.Vane.bottom')
            assert face is not None, i
            assert face.status == FaceStatus.INTERIOR
