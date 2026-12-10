"""
tests/test_propagation_held_false_interior.py
=============================================
The remaining plane-phantoms after #563 are not an honest INTERIOR
cluster.

After the through-cut class and three fusion-INTERIOR slices
(#491 contained caps, #546 buried-in-revolve, #563 non-convex host)
the binder census is 66 bound / **7** phantom / 64 nonexistent.
``named_faces()`` still offers 73 plane ``.bottom`` names. A probe
of every ACTIVE extrude cap against every extrude and revolve host
finds **no** remaining name that the existing rules would be right
to retire:

* opposing + contained (extrude-on-extrude) — already INTERIOR
* every over-approx sample inside the revolved meridian — already
  INTERIOR

What is left, and why each stay is a hold rather than a next slice:

| Cluster | ACTIVE names | Why INTERIOR would be false |
|---|---:|---|
| ``Boss.bottom`` (wing + 4 assembly) | 5 | XY cylinder through the panel. Different UV from ``Panel`` / ``Strake``. The end cap is on the boundary — a drawing can dimension the hinge-boss face. |
| ``turbopump_impeller`` ``Vane1.bottom`` × 6 | 6 | Ellipse at z = 0 sits *outside* the inlet annulus. 0 of 17 over-approx samples fall in ``ImpellerBody``. |
| ``transparency_inner`` / ``transparency_demo:inner`` ``Vane0.bottom`` × 8 | 8 | Rectangle rooted 2 mm inside the hub OD; same-side start. 3 of 9 samples in ``Hub`` (the inner edge). Partial overlap. |
| ``Canopy.bottom`` (fuselage + hull) | 2 | Blister; 3 of 13 samples in ``Hull``. Already refused by #546. |

Claiming any of these would retire a face that is on the boundary.
The 7 phantoms sit among these ACTIVE names (and the rest of the
73). Without OCC this file cannot split bound from phantom; it
pins that none of them is an honest INTERIOR miss. The census
stays at 7 in ``tests/test_through_cut_floor_baseline.py``.

Do not reopen a through-cut test for any of these. The volute
same-side pair (``ScrollBody.bottom`` / ``FrontRing.bottom``) now
has a product decision and shares one face; these held clusters
do not — they are not a proven merge.

Pure Python. The kernel has no OCC; the proof is the feature tree.

Run with:
    pytest tests/test_propagation_held_false_interior.py -v
"""

from __future__ import annotations

from pathlib import Path

from kenforma.drawing.binding.expected import _peel_wrappers
from kenforma.geometry.face import FaceStatus
from kenforma.geometry._propagation import (
    _FUSION_ALIGN,
    _FUSION_TOL_SI,
    _cap_inside_revolve,
    _cap_profile_samples_uv,
    _extrude_cap_offset_si,
    _extrude_cap_records,
    _frames_share_uv,
    _lift_sketch,
    _point_in_meridian,
    _profile_contained,
    _revolve_axis_si,
    _revolve_meridian_si,
    _world_to_rt,
)
from kenforma.runner import KenformaRunner


EXAMPLES = Path(__file__).parent.parent / 'examples'

HELD_BOSS = 5
HELD_IMPELLER_VANES = 6
HELD_TRANSPARENCY_VANES = 8
HELD_CANOPY = 2

#: Measured on latest ``main`` (after #563). Circumcircle of the
#: impeller ellipse, sixteen boundary points plus the centre.
IMPELLER_SAMPLES_IN = 0
IMPELLER_SAMPLES = 17

#: Rectangle vertices, edge midpoints, centroid. The three hits are
#: the inner edge, 2 mm inside the hub OD. The rest is outside.
TRANSPARENCY_SAMPLES_IN = 3
TRANSPARENCY_SAMPLES = 9

#: Canopy polygon samples against the hull meridian.
CANOPY_SAMPLES_IN = 3
CANOPY_SAMPLES = 13


def _status(part, identifier: str):
    face = part._face_registry.get(identifier)
    assert face is not None, identifier
    return face.status


def _source_extrude(part, identifier: str):
    _ops, src_feature, suffix = _peel_wrappers(identifier, part)
    if src_feature is None or suffix != 'bottom':
        return None
    node = part._feature_index.get(src_feature)
    if node is None or getattr(node, 'kind', None) != 'extrude':
        return None
    return node


def _revolve_hits(node, part, other) -> tuple[int, int] | None:
    """``(inside, n)`` of over-approx cap samples in ``other``'s meridian."""
    caps = _extrude_cap_records(node, part)
    if caps is None:
        return None
    axis = _revolve_axis_si(other)
    if axis is None:
        return None
    axis_point, axis_dir = axis
    ring = _revolve_meridian_si(other, part, axis_point, axis_dir)
    if ring is None:
        return None
    profile = caps['caps'][0][1]['profile']
    samples = _cap_profile_samples_uv(profile)
    if not samples:
        return None
    w = _extrude_cap_offset_si(node, 'bottom')
    frame = caps['frame']
    inside = sum(
        _point_in_meridian(*_world_to_rt(
            _lift_sketch(frame, u, v, w), axis_point, axis_dir), ring)
        for u, v in samples
    )
    return inside, len(samples)


def _opposing_contained(node, part) -> list[str]:
    """Hosts that the extrude-on-extrude rule would retire this cap on."""
    caps = _extrude_cap_records(node, part)
    if caps is None:
        return []
    this_cap = dict(caps['caps'])['bottom']
    hits = []
    for other in part._features:
        if other is node or getattr(other, 'suppressed', False):
            continue
        if getattr(other, 'kind', None) != 'extrude':
            continue
        that = _extrude_cap_records(other, part)
        if that is None:
            continue
        if not _frames_share_uv(caps['frame'], that['frame']):
            continue
        for that_suffix, that_cap in that['caps']:
            if abs(this_cap['pos'] - that_cap['pos']) > _FUSION_TOL_SI:
                continue
            if (sum(a * b for a, b in zip(this_cap['outward'],
                                          that_cap['outward']))
                    > -1.0 + _FUSION_ALIGN):
                continue
            if _profile_contained(this_cap['profile'], that_cap['profile']):
                hits.append(f'{other.name}.{that_suffix}')
    return hits


def _fully_in_a_revolve(node, part) -> list[str]:
    caps = _extrude_cap_records(node, part)
    if caps is None:
        return []
    profile = caps['caps'][0][1]['profile']
    frame = caps['frame']
    hits = []
    for other in part._features:
        if other is node or getattr(other, 'suppressed', False):
            continue
        if getattr(other, 'kind', None) != 'revolve':
            continue
        if (other.params or {}).get('hollow'):
            continue
        axis = _revolve_axis_si(other)
        if axis is None:
            continue
        axis_point, axis_dir = axis
        ring = _revolve_meridian_si(other, part, axis_point, axis_dir)
        if _cap_inside_revolve(node, 'bottom', profile, frame,
                               axis_point, axis_dir, ring):
            hits.append(other.name)
    return hits


def _active_plane_extrude_bottoms(part):
    for face in part.named_faces():
        if not face.identifier.endswith('.bottom'):
            continue
        if face.status != FaceStatus.ACTIVE:
            continue
        node = _source_extrude(part, face.identifier)
        if node is None:
            continue
        yield face.identifier, node


def _shipped_parts():
    for path in sorted(EXAMPLES.glob('*.kenforma')):
        result = KenformaRunner().run(str(path))
        if result.errors:
            continue
        if result.part is not None:
            yield path.stem, result.part
        else:
            for inst in result.assembly.instances:
                yield f'{path.stem}:{inst.name}', inst.part


class TestNoHonestInteriorRemains:
    def test_no_active_extrude_bottom_is_fully_contained(self):
        """If this fails, a shipped cap is an honest INTERIOR the
        existing rules missed. That is the next cluster. Do not
        quiet it by widening a refusal."""
        missed = []
        for label, part in _shipped_parts():
            for ident, node in _active_plane_extrude_bottoms(part):
                weld = _opposing_contained(node, part)
                bury = _fully_in_a_revolve(node, part)
                if weld or bury:
                    missed.append((f'{label}|{ident}', weld, bury))
        assert missed == []


class TestBossEndCapIsOnTheBoundary:
    def test_five_boss_bottoms_stay_active(self):
        result = KenformaRunner().run(str(EXAMPLES / 'starfighter_wing.kenforma'))
        assert _status(result.part, 'Boss.bottom') == FaceStatus.ACTIVE
        assembly = KenformaRunner().run(str(EXAMPLES / 'starfighter.kenforma'))
        wings = [i.part for i in assembly.assembly.instances
                 if i.name.startswith('wing_')]
        assert len(wings) == 4
        for wing in wings:
            assert _status(wing, 'Boss.bottom') == FaceStatus.ACTIVE

    def test_boss_does_not_share_uv_with_the_panel(self):
        """Cap-on-cap needs a shared sketch frame. Boss is XY along
        the hinge; Panel / Strake are XZ. Different class."""
        result = KenformaRunner().run(str(EXAMPLES / 'starfighter_wing.kenforma'))
        part = result.part
        boss = part._feature_index['Boss']
        assert _opposing_contained(boss, part) == []
        assert _fully_in_a_revolve(boss, part) == []
        boss_caps = _extrude_cap_records(boss, part)
        panel_caps = _extrude_cap_records(part._feature_index['Panel'], part)
        strake_caps = _extrude_cap_records(part._feature_index['Strake'], part)
        assert not _frames_share_uv(boss_caps['frame'], panel_caps['frame'])
        assert not _frames_share_uv(boss_caps['frame'], strake_caps['frame'])


class TestImpellerVanesSitOutsideTheInlet:
    def test_six_vane_bottoms_stay_active(self):
        result = KenformaRunner().run(
            str(EXAMPLES / 'turbopump_impeller.kenforma'))
        vanes = [
            f.identifier for f in result.part._face_registry.active_faces()
            if f.identifier.endswith('Vane1.bottom')
        ]
        assert len(vanes) == HELD_IMPELLER_VANES, sorted(vanes)

    def test_zero_of_seventeen_samples_fall_in_the_body(self):
        result = KenformaRunner().run(
            str(EXAMPLES / 'turbopump_impeller.kenforma'))
        part = result.part
        node = part._feature_index['Vane1']
        host = part._feature_index['ImpellerBody']
        hits = _revolve_hits(node, part, host)
        assert hits == (IMPELLER_SAMPLES_IN, IMPELLER_SAMPLES)
        assert _fully_in_a_revolve(node, part) == []


class TestTransparencyVanesStandOffTheHub:
    def test_eight_vane_bottoms_stay_active(self):
        inner = KenformaRunner().run(
            str(EXAMPLES / 'transparency_inner.kenforma'))
        demo = KenformaRunner().run(
            str(EXAMPLES / 'transparency_demo.kenforma'))
        inner_vanes = [
            f.identifier for f in inner.part._face_registry.active_faces()
            if f.identifier.endswith('Vane0.bottom')
        ]
        demo_inner = next(i.part for i in demo.assembly.instances
                          if i.name == 'inner')
        demo_vanes = [
            f.identifier for f in demo_inner._face_registry.active_faces()
            if f.identifier.endswith('Vane0.bottom')
        ]
        assert len(inner_vanes) + len(demo_vanes) == HELD_TRANSPARENCY_VANES

    def test_three_of_nine_samples_are_the_inner_edge(self):
        """Partial overlap. The inner edge sits 2 mm inside the hub
        OD (three samples); the rest of the rectangle is outside.
        Not contained, so the cap stays ACTIVE."""
        result = KenformaRunner().run(
            str(EXAMPLES / 'transparency_inner.kenforma'))
        part = result.part
        node = part._feature_index['Vane0']
        host = part._feature_index['Hub']
        hits = _revolve_hits(node, part, host)
        assert hits == (TRANSPARENCY_SAMPLES_IN, TRANSPARENCY_SAMPLES)
        assert _fully_in_a_revolve(node, part) == []


class TestCanopyBlisterStaysPartial:
    def test_two_canopy_bottoms_stay_active(self):
        fuse = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_fuselage.kenforma'))
        assembly = KenformaRunner().run(str(EXAMPLES / 'starfighter.kenforma'))
        hull = next(i.part for i in assembly.assembly.instances
                    if i.name == 'hull')
        assert _status(fuse.part, 'Canopy.bottom') == FaceStatus.ACTIVE
        assert _status(hull, 'Canopy.bottom') == FaceStatus.ACTIVE
        n = sum(
            1 for _label, part in (
                ('fuse', fuse.part),
                ('hull', hull),
            )
            for ident, _node in _active_plane_extrude_bottoms(part)
            if ident.endswith('Canopy.bottom')
        )
        assert n == HELD_CANOPY

    def test_three_of_thirteen_samples_fall_in_the_hull(self):
        result = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_fuselage.kenforma'))
        part = result.part
        node = part._feature_index['Canopy']
        host = part._feature_index['Hull']
        hits = _revolve_hits(node, part, host)
        assert hits == (CANOPY_SAMPLES_IN, CANOPY_SAMPLES)
        assert _fully_in_a_revolve(node, part) == []
