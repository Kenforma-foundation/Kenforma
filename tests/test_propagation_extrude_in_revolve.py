"""
tests/test_propagation_extrude_in_revolve.py
===========================================
An extrude cap buried in a revolved solid becomes INTERIOR.

The extrude-on-extrude slice (#491) closed eighteen vane bottoms
whose host was another extrude. What it refused, and documented as
the next slice, is a start-cap whose host is a revolve:
``Handle.bottom``, ``RootPad.bottom`` (seed + pattern clones).
Material sits on both sides of the cap plane, so a through-cut
probe cannot see the gap. The mark is INTERIOR at fusion, the same
lever, with the revolved profile evaluated in the cap plane
(``docs/fusion-interior-2026-09-13.md``).

Sound rather than complete. A cap that only partly overlaps the
revolve — a canopy blister, a vane standing off a hub — stays
ACTIVE. A false INTERIOR retires a face a drawing can dimension.

Pure Python. The kernel has no OCC; the proof comes from the
feature tree.

Run with:
    pytest tests/test_propagation_extrude_in_revolve.py -v
"""

from __future__ import annotations

from pathlib import Path

from kenforma.color import ColorRegistry
from kenforma.geometry.face import FaceStatus
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm

EXAMPLES = Path(__file__).parent.parent / 'examples'


def _part(name: str = 'buried') -> Part:
    return Part(name=name, units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())


def _status(part, identifier: str):
    face = part._face_registry.get(identifier)
    assert face is not None, identifier
    return face.status


def _cylinder_then_pad(*, body_r=20.0, body_h=40.0,
                       pad_w=8.0, pad_len=12.0, bury=4.0,
                       pad_z=20.0, gap_mm=0.0):
    """A revolved cylinder about Z, then a rectangular pad buried in +Y.

    The pad sketch sits on an XZ plane at ``y = body_r - bury``
    (buried) or ``y = body_r + gap`` when ``gap_mm > 0`` so the
    cap is in the air outside the wall.
    """
    part = _part()

    @part.sketch(part.XZ_plane, name='body_sk')
    def body_sk(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (body_r * mm, 0.0 * mm),
            (body_r * mm, body_h * mm),
            (0.0 * mm, body_h * mm),
        ], name='body')
        return sk

    part.revolve(body_sk, axis=part.axis.Z, angle=360 * degree, name='Body')

    y0 = (body_r + gap_mm) if gap_mm > 0.0 else (body_r - bury)
    plane = part.offset_plane(part.XZ_plane, offset=y0 * mm)

    @part.sketch(plane, name='pad_sk')
    def pad_sk(sk):
        half = pad_w / 2.0
        lo, hi = pad_z - pad_len / 2.0, pad_z + pad_len / 2.0
        sk.polyline([
            (-half * mm, lo * mm),
            ( half * mm, lo * mm),
            ( half * mm, hi * mm),
            (-half * mm, hi * mm),
        ], name='pad')
        return sk

    part.extrude(pad_sk, depth=(bury + 6.0) * mm, name='Pad')
    return part


class TestABuriedPadCapIsInterior:
    def test_the_pad_bottom_is_retired(self):
        part = _cylinder_then_pad()
        assert _status(part, 'Pad.bottom') == FaceStatus.INTERIOR

    def test_the_pad_top_stays_active(self):
        """The far face stands off the body."""
        part = _cylinder_then_pad()
        assert _status(part, 'Pad.top') == FaceStatus.ACTIVE

    def test_the_revolve_faces_stay_active(self):
        part = _cylinder_then_pad()
        for ident in ('Body.lateral_0', 'Body.lateral_1', 'Body.lateral_2'):
            face = part._face_registry.get(ident)
            if face is None:
                continue
            assert face.status == FaceStatus.ACTIVE, ident

    def test_provenance_names_the_host(self):
        part = _cylinder_then_pad()
        assert 'Body' in part._face_registry.get('Pad.bottom').provenance

    def test_the_retired_face_is_still_listed(self):
        part = _cylinder_then_pad()
        ids = {f.identifier for f in part._face_registry.all_faces()}
        assert 'Pad.bottom' in ids
        assert part._face_registry.get('Pad.bottom').status == (
            FaceStatus.INTERIOR)


class TestWhatTheRuleRefuses:
    def test_a_gap_retires_nothing(self):
        part = _cylinder_then_pad(gap_mm=2.0)
        assert _status(part, 'Pad.bottom') == FaceStatus.ACTIVE

    def test_a_partial_overlap_retires_nothing(self):
        """Pad hanging past the rim: part of the cap survives."""
        part = _cylinder_then_pad(pad_z=38.0, pad_len=12.0, body_h=40.0)
        assert _status(part, 'Pad.bottom') == FaceStatus.ACTIVE

    def test_a_cut_revolve_is_not_a_host(self):
        part = _part()

        @part.sketch(part.XZ_plane, name='outer_sk')
        def outer_sk(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 30.0 * mm),
                (0.0 * mm, 30.0 * mm),
            ], name='outer')
            return sk

        part.revolve(outer_sk, axis=part.axis.Z, angle=360 * degree,
                     name='Outer')

        @part.sketch(part.XZ_plane, name='bore_sk')
        def bore_sk(sk):
            sk.polyline([
                (0.0 * mm, 2.0 * mm),
                (10.0 * mm, 2.0 * mm),
                (10.0 * mm, 28.0 * mm),
                (0.0 * mm, 28.0 * mm),
            ], name='bore')
            return sk

        part.cut_revolve(bore_sk, axis=part.axis.Z, angle=360 * degree,
                         name='Bore')

        plane = part.offset_plane(part.XZ_plane, offset=16.0 * mm)

        @part.sketch(plane, name='pad_sk')
        def pad_sk(sk):
            sk.polyline([
                (-3.0 * mm, 10.0 * mm),
                ( 3.0 * mm, 10.0 * mm),
                ( 3.0 * mm, 20.0 * mm),
                (-3.0 * mm, 20.0 * mm),
            ], name='pad')
            return sk

        part.extrude(pad_sk, depth=10.0 * mm, name='Pad')
        # Buried in Outer, not in the bore. Outer still hosts.
        assert _status(part, 'Pad.bottom') == FaceStatus.INTERIOR
        assert part._face_registry.get('Pad.bottom').provenance
        assert 'Outer' in part._face_registry.get('Pad.bottom').provenance

    def test_a_vane_standing_off_a_hub_stays(self):
        """Flush with the hub OD. The shipped vanes sit inside that OD
        so they fuse; this tangent profile stays ACTIVE."""
        part = _part()

        @part.sketch(part.XZ_plane, name='hub_sk')
        def hub_sk(sk):
            sk.polyline([
                (5.0 * mm, -10.0 * mm),
                (15.0 * mm, -10.0 * mm),
                (15.0 * mm, 10.0 * mm),
                (5.0 * mm, 10.0 * mm),
            ], name='hub')
            return sk

        part.revolve(hub_sk, axis=part.axis.Z, angle=360 * degree, name='Hub')

        @part.sketch(part.XY_plane, name='vane_sk')
        def vane_sk(sk):
            sk.polyline([
                (15.0 * mm, -2.0 * mm),
                (35.0 * mm, -2.0 * mm),
                (35.0 * mm,  2.0 * mm),
                (15.0 * mm,  2.0 * mm),
            ], name='vane')
            return sk

        part.extrude(vane_sk, depth=15.0 * mm, name='Vane')
        assert _status(part, 'Vane.bottom') == FaceStatus.ACTIVE
        assert _status(part, 'Vane.top') == FaceStatus.ACTIVE


class TestPatternClonesInheritInterior:
    def test_the_seed_status_is_what_the_clones_get(self):
        part = _cylinder_then_pad()
        part.pattern_circular(part._feature_index['Pad'],
                              axis=part.axis.Z, count=4,
                              angle=360 * degree, name='Pads')
        reg = part._face_registry
        assert reg.get('Pad.bottom').status == FaceStatus.INTERIOR
        for i in range(1, 4):
            face = reg.get(f'Pads.instance_{i}.Pad.bottom')
            assert face is not None, i
            assert face.status == FaceStatus.INTERIOR


class TestTheShippedExamples:
    def test_handle_bottom_is_interior(self):
        result = KenformaRunner().run(str(EXAMPLES / 'coffee_mug.kenforma'))
        reg = result.part._face_registry
        assert reg.get('Handle.bottom').status == FaceStatus.INTERIOR
        assert reg.get('Handle.top').status == FaceStatus.ACTIVE
        assert 'MugBody' in reg.get('Handle.bottom').provenance

    def test_root_pad_bottoms_are_interior(self):
        result = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_fuselage.kenforma'))
        reg = result.part._face_registry
        pads = [
            f.identifier for f in reg.all_faces()
            if f.identifier.endswith('RootPad.bottom')
            and f.status == FaceStatus.INTERIOR
        ]
        assert len(pads) == 4, sorted(pads)
        assert reg.get('RootPad.top').status == FaceStatus.ACTIVE

    def test_canopy_caps_stay(self):
        """The blister stands off the hull; only a patch is buried."""
        result = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_fuselage.kenforma'))
        reg = result.part._face_registry
        assert reg.get('Canopy.bottom').status == FaceStatus.ACTIVE
        assert reg.get('Canopy.top').status == FaceStatus.ACTIVE

    def test_impeller_vane_bottoms_stay(self):
        """The ellipse at z = 0 sits outside the inlet annulus."""
        result = KenformaRunner().run(
            str(EXAMPLES / 'turbopump_impeller.kenforma'))
        reg = result.part._face_registry
        vanes = [
            f.identifier for f in reg.active_faces()
            if f.identifier.endswith('Vane1.bottom')
        ]
        assert len(vanes) == 6, sorted(vanes)

    def test_transparency_vanes_stay(self):
        result = KenformaRunner().run(
            str(EXAMPLES / 'transparency_inner.kenforma'))
        reg = result.part._face_registry
        vanes = [
            f.identifier for f in reg.active_faces()
            if f.identifier.endswith('Vane0.bottom')
        ]
        assert len(vanes) == 4, sorted(vanes)

    def test_strake_and_boss_are_not_this_slice(self):
        """Not a revolve host. Strake retires on the extrude-on-extrude
        sibling (non-convex planform); Boss is a through-panel
        cylinder and stays ACTIVE."""
        result = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_wing.kenforma'))
        reg = result.part._face_registry
        assert reg.get('Strake.bottom').status == FaceStatus.INTERIOR
        assert 'Panel' in reg.get('Strake.bottom').provenance
        assert reg.get('Boss.bottom').status == FaceStatus.ACTIVE
        assert reg.get('HingeBore.bottom').status == FaceStatus.ACTIVE

    def test_assembly_hull_carries_the_same_marks(self):
        result = KenformaRunner().run(str(EXAMPLES / 'starfighter.kenforma'))
        hull = next(i.part for i in result.assembly.instances
                    if i.name == 'hull')
        pads = [
            f.identifier for f in hull._face_registry.all_faces()
            if f.identifier.endswith('RootPad.bottom')
            and f.status == FaceStatus.INTERIOR
        ]
        assert len(pads) == 4, sorted(pads)
