"""In-process synthetic for G26 dense-part pick identity.

``make_dense_pick_part(64)`` is 130 features / 65 leaves / 70 placeable
named faces. Not castle, not ``dense_plate``, not the 1M path.
"""

from __future__ import annotations

import math

import numpy as np

from kenforma.color import ColorRegistry
from kenforma.gpu.face_pick import MM_PER_M
from kenforma.gpu.feature_bvh import publishing_leaf_count
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

DENSE_PICK_NAME = 'dense_pick_plate'


def _new_part(name: str) -> Part:
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


def make_dense_pick_part(n_holes: int = 64, *, thick: float = 8.0):
    """One plate sketch+extrude, then ``n_holes`` sketch+``cut_extrude`` pairs.

    ``thick`` is millimetres. The default 8 mm is the identity fixture.
    GPU C2 uses 20 mm so a 20° outward draft overhangs the 5.1 mm pad.
    """
    if n_holes < 1:
        raise ValueError(f'n_holes must be >= 1, got {n_holes}')
    n_cols = max(1, int(math.ceil(math.sqrt(n_holes))))
    n_rows = max(1, int(math.ceil(n_holes / n_cols)))
    hole_r, pitch, margin = 2.0, 8.0, 6.0
    width = 2.0 * margin + max(0, n_cols - 1) * pitch
    height = 2.0 * margin + max(0, n_rows - 1) * pitch
    part = _new_part(DENSE_PICK_NAME)
    zero = 0.0 * mm

    @part.sketch(part.XY_plane, name='plate')
    def plate(sk):
        sk.polyline(
            [(zero, zero), (width * mm, zero),
             (width * mm, height * mm), (zero, height * mm)],
            name='outline',
        )
        return sk

    part.extrude(plate, depth=thick * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=thick * mm)
    for k in range(n_holes):
        col, row = k % n_cols, k // n_cols
        x = margin + col * pitch
        y = margin + row * pitch
        n = k + 1

        @part.sketch(top, name=f'hole_{n}')
        def hole(sk, x=x, y=y):
            sk.circle(sk.point(x * mm, y * mm, name='c'),
                      hole_r * mm, name='h')
            return sk

        part.cut_extrude(hole, depth=thick * mm, name=f'Cut_{n}')
    return part


def make_drafted_dense_pick_part():
    """Kernel B1: 64-hole plate plus a later draft of ``Plate.side_0``."""
    part = make_dense_pick_part(64)
    part.draft(
        'Plate.side_0',
        -40 * degree,
        direction='+Z',
        neutral='Plate.bottom',
        name='Taper',
    )
    return part


def drafted_side_point_m(part, identifier: str, z_mm: float, x_mm=None):
    """A point on the (possibly drafted) plane at ``z=z_mm``.

    Default ``x`` is the face sample (interior). ``x=0`` is the
    ``side_0``/``side_3`` corner and is linearly ambiguous.
    """
    from kenforma.drawing.binding.expected import expected_attrs

    face = next(item for item in part.named_faces()
                if item.identifier == identifier)
    attrs = expected_attrs(face, part)
    if attrs.get('kind') != 'plane':
        return None
    pt = np.asarray(attrs.get('point') or attrs.get('location'), dtype=np.float64)
    normal = np.asarray(attrs['normal'], dtype=np.float64)
    if abs(normal[1]) < 1e-12:
        return None
    if x_mm is None:
        x_mm = float(pt[0])
    y_mm = (pt[1]
            - (normal[0] * (x_mm - pt[0]) + normal[2] * (z_mm - pt[2]))
            / normal[1])
    return np.array([x_mm, y_mm, z_mm], dtype=np.float64) / MM_PER_M


def make_plate_plus_boss():
    """40×40×8 plate and a 12 mm boss — Kernel D1 clamp / rollback case."""
    part = _new_part('plate_plus_boss')
    size, thick, boss, zero = 40.0 * mm, 8.0 * mm, 12.0 * mm, 0.0 * mm

    @part.sketch(part.XY_plane, name='plate')
    def plate(sk):
        sk.polyline([(zero, zero), (size, zero), (size, size), (zero, size)],
                    name='outline')
        return sk

    part.extrude(plate, depth=thick, name='Plate')

    @part.sketch(part.offset_plane(part.XY_plane, offset=thick), name='boss')
    def boss_sk(sk):
        sk.polyline([(14 * mm, 14 * mm), (26 * mm, 14 * mm),
                     (26 * mm, 26 * mm), (14 * mm, 26 * mm)], name='b')
        return sk

    part.extrude(boss_sk, depth=boss, name='Boss')
    return part


def make_mixed_kind_pick_part():
    """Pattern, mirror, drafted extrude, arc profile, up_to cut, ``occ_2``."""
    part = _new_part('mixed_pick')
    zero = 0.0 * mm

    @part.sketch(part.XY_plane, name='plate')
    def plate(sk):
        sk.polyline([(zero, zero), (80 * mm, zero),
                     (80 * mm, 50 * mm), (zero, 50 * mm)], name='pl')
        return sk

    part.extrude(plate, depth=8 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=8 * mm)

    @part.sketch(top, name='boss_sk')
    def boss_sk(sk):
        sk.polyline([(10 * mm, 10 * mm), (18 * mm, 10 * mm),
                     (18 * mm, 18 * mm), (10 * mm, 18 * mm)], name='b')
        return sk

    boss = part.extrude(boss_sk, depth=6 * mm, name='Boss')
    part.pattern_linear(boss, direction='+X', spacing=20 * mm, count=2, name='Pat')

    @part.sketch(top, name='mir_sk')
    def mir_sk(sk):
        sk.polyline([(50 * mm, 30 * mm), (58 * mm, 30 * mm),
                     (58 * mm, 38 * mm), (50 * mm, 38 * mm)], name='m')
        return sk

    seed = part.extrude(mir_sk, depth=6 * mm, name='MirSeed')
    part.mirror(seed, plane=part.YZ_plane, name='Mir')

    @part.sketch(part.XY_plane, name='draft_sk')
    def draft_sk(sk):
        sk.polyline([(70 * mm, 2 * mm), (78 * mm, 2 * mm),
                     (78 * mm, 10 * mm), (70 * mm, 10 * mm)], name='d')
        return sk

    part.extrude(draft_sk, depth=10 * mm, draft=20 * degree, name='Drafted')

    @part.sketch(part.XY_plane, name='arc_sk')
    def arc_sk(sk):
        sk.polyline([(2 * mm, 30 * mm), (10 * mm, 30 * mm),
                     (10 * mm, 38 * mm), (2 * mm, 38 * mm)], name='ap')
        sk.arc(sk.point(6 * mm, 34 * mm, name='ac'), radius=2 * mm,
               start_angle=0 * degree, sweep_angle=180 * degree, name='aa')
        return sk

    part.extrude(arc_sk, depth=6 * mm, name='ArcBoss')

    @part.sketch(top, name='upto_sk')
    def upto_sk(sk):
        sk.circle(sk.point(40 * mm, 10 * mm, name='uc'), 2 * mm, name='uh')
        return sk

    part.cut_extrude(upto_sk, up_to='next', name='UpTo')

    @part.sketch(part.XY_plane, name='rib1')
    def rib1(sk):
        sk.polyline([(20 * mm, 40 * mm), (28 * mm, 40 * mm),
                     (28 * mm, 48 * mm), (20 * mm, 48 * mm)], name='r1')
        return sk

    part.extrude(rib1, depth=12 * mm, name='Rib')

    @part.sketch(part.XY_plane, name='rib2')
    def rib2(sk):
        sk.polyline([(32 * mm, 40 * mm), (40 * mm, 40 * mm),
                     (40 * mm, 48 * mm), (32 * mm, 48 * mm)], name='r2')
        return sk

    part.extrude(rib2, depth=12 * mm, name='Rib')
    part.fillet(part.named_face('Plate.top'), radius=1 * mm, name='TopRound')
    part.chamfer(part.named_face('Plate.side_0'), distance=0.5 * mm, name='SideChamfer')
    return part


def _add_trusted_cut(part, name: str, x_mm: float, y_mm: float, *,
                     z_mm: float = 8.0, r_mm: float = 1.0, depth_mm: float = 8.0):
    plane = part.offset_plane(part.XY_plane, offset=z_mm * mm)

    @part.sketch(plane, name=f'{name}_sk')
    def hole(sk, x_mm=x_mm, y_mm=y_mm, r_mm=r_mm):
        sk.circle(sk.point(x_mm * mm, y_mm * mm, name='c'),
                  r_mm * mm, name='h')
        return sk

    return part.cut_extrude(hole, depth=depth_mm * mm, name=name)


def make_dense_pattern_pick_part():
    """Plate + 64-hole circular pattern + 2-D linear grid + mirrored boss.

    Publishing-leaf count is padded with trusted cut pairs until the
    feature BVH gate opens (``FEATURE_BVH_MIN_LEAVES``).
    """
    from kenforma.gpu.face_pick import FaceResolver
    from kenforma.gpu.feature_bvh import FEATURE_BVH_MIN_LEAVES, publishing_leaf_count

    part = _new_part('dense_pattern_pick')
    half, thick, zero = 50.0 * mm, 8.0 * mm, 0.0 * mm

    @part.sketch(part.XY_plane, name='plate')
    def plate(sk):
        sk.polyline([(-half, -half), (half, -half), (half, half), (-half, half)],
                    name='outline')
        return sk

    part.extrude(plate, depth=thick, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=thick)

    @part.sketch(top, name='hole_sk')
    def hole_sk(sk):
        sk.circle(sk.point(35 * mm, zero, name='c'), 2 * mm, name='h')
        return sk

    hole = part.cut_extrude(hole_sk, depth=thick, name='Hole')
    part.pattern_circular(hole, axis=part.axis.Z, count=64, name='BoltCircle')

    @part.sketch(top, name='boss_sk')
    def boss_sk(sk):
        sk.polyline([(-42 * mm, -42 * mm), (-38 * mm, -42 * mm),
                     (-38 * mm, -38 * mm), (-42 * mm, -38 * mm)], name='b')
        return sk

    boss = part.extrude(boss_sk, depth=4 * mm, name='Boss')
    part.pattern_linear(
        boss, direction='+X', spacing=8 * mm, count=3,
        direction_2='+Y', spacing_2=8 * mm, count_2=2, name='BossGrid',
    )

    @part.sketch(top, name='mir_sk')
    def mir_sk(sk):
        sk.polyline([(20 * mm, 30 * mm), (24 * mm, 30 * mm),
                     (24 * mm, 34 * mm), (20 * mm, 34 * mm)], name='m')
        return sk

    seed = part.extrude(mir_sk, depth=4 * mm, name='MirSeed')
    part.mirror(seed, plane=part.YZ_plane, name='Mir')

    n = 0
    while publishing_leaf_count(part) < FEATURE_BVH_MIN_LEAVES:
        n += 1
        col, row = (n - 1) % 20, (n - 1) // 20
        _add_trusted_cut(part, f'Fill_{n}', -45.0 + col * 2.0, 45.0 - row * 3.0)
    assert FaceResolver(part).uses_feature_bvh
    return part


def placeable_entries(part):
    from kenforma.drawing.binding.expected import expected_attrs
    out = []
    for face in part.named_faces():
        try:
            attrs = expected_attrs(face, part)
        except Exception:
            continue
        if attrs.get('kind') in (None, 'unknown', 'nonexistent'):
            continue
        out.append((face.identifier, attrs))
    return out


def sample_point_m(attrs):
    kind = attrs.get('kind')
    if kind == 'plane':
        pt = attrs.get('point') or attrs.get('location')
        if pt is None:
            return None
        return np.asarray(pt, dtype=np.float64) / MM_PER_M
    if kind == 'cylinder':
        axis = np.asarray(attrs['axis'], dtype=float)
        norm = np.linalg.norm(axis)
        if norm == 0:
            return None
        axis = axis / norm
        perp = np.cross(axis, [1.0, 0.0, 0.0])
        if np.linalg.norm(perp) < 1e-9:
            perp = np.cross(axis, [0.0, 1.0, 0.0])
        perp = perp / np.linalg.norm(perp)
        pt = (np.asarray(attrs.get('point') or attrs.get('location'), float)
              + axis * 1.0 + perp * float(attrs['radius']))
        return pt / MM_PER_M
    return None


def reason_class(why):
    if why is None:
        return None
    if why.startswith('ambiguous'):
        return 'ambiguous'
    if 'tolerance' in why:
        return 'tolerance'
    if 'no placeable' in why:
        return 'no placeable'
    if why == 'no named face could be placed':
        return 'no named face could be placed'
    return why


def assert_bvh_matches_linear(part, points=None, *, min_checked=1,
                              max_skipped=None, require_label=False):
    from kenforma.gpu.face_pick import FaceResolver
    linear = FaceResolver(part, use_bvh=False)
    tree = FaceResolver(part, use_bvh=True)
    if points is None:
        points = []
        for ident, attrs in placeable_entries(part):
            if attrs.get('kind') not in ('plane', 'cylinder'):
                continue
            pt = sample_point_m(attrs)
            if pt is not None:
                points.append((ident, pt))
    skipped = 0
    checked = 0
    for label, pt in points:
        got_l, why_l = linear.resolve(pt)
        # Ghosts on unbounded expected_attrs planes: linear can be
        # ambiguous; the BVH may prune. Identity is on-solid only.
        if got_l is None and reason_class(why_l) == 'ambiguous':
            skipped += 1
            continue
        checked += 1
        got_t, why_t = tree.resolve(pt)
        if got_l is None and got_t is None:
            assert reason_class(why_l) == reason_class(why_t), (why_l, why_t)
        else:
            assert got_l == got_t, (got_l, why_l, got_t, why_t)
            if require_label and got_l is not None:
                assert got_l == label, (got_l, label)
    assert checked >= min_checked, (checked, skipped)
    if max_skipped is not None:
        assert skipped <= max_skipped, skipped
    return linear, tree, checked, skipped


def dense_counts(part):
    return (len(part.features), publishing_leaf_count(part),
            len(placeable_entries(part)))


def make_one_instance_dense_pick_assembly(n_holes: int = 64):
    """1-instance assembly of ``dense_pick_plate``. The live GL hit path."""
    from pathlib import Path

    from kenforma.assembly import Assembly, PartInstance

    part = make_dense_pick_part(n_holes)
    assembly = Assembly('dense_pick_one', part.units)
    inst = PartInstance(
        part.name, Path('dense_pick_plate.kenforma'), part, part.units)
    assembly._instances.append(inst)
    return assembly, part, inst
