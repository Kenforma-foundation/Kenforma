"""
spikes/k1_sdf_rounding_probe.py
===============================
Reproduces every number in ``docs/phase-k1-step5-sdf-design.md``.

Why a spike and not a test: nothing in the tree emits these fields yet.
This script builds the candidate SDFs in Python, next to the OCC solid
the kernel already builds from the same feature list, and reports how
far apart they are. The implementation PR turns §3's table into an
OCC-marked test that runs the *emitted GLSL* instead of this transcript
of it; until then, this is what makes the design doc's claims checkable
rather than asserted.

Needs pythonocc-core (conda-forge). Run:

    python spikes/k1_sdf_rounding_probe.py
"""

from __future__ import annotations

import math

import numpy as np

from kenforma.export.step import FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm

# ── The reference: OCC's own distance to the solid the kernel builds ─────────


def occ_signed_distance(solid):
    """A signed distance function backed by OpenCASCADE, in metres.

    ``BRepExtrema_DistShapeShape`` answers magnitude and
    ``BRepClass3d_SolidClassifier`` answers sign. Kenforma's OCC solids
    are in millimetres, so both ends convert.
    """
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.TopAbs import TopAbs_IN

    classifier = BRepClass3d_SolidClassifier(solid)

    def signed(point):
        p_mm = gp_Pnt(*[c * 1000.0 for c in point])
        extrema = BRepExtrema_DistShapeShape(
            solid, BRepBuilderAPI_MakeVertex(p_mm).Vertex())
        extrema.Perform()
        classifier.Perform(p_mm, 1e-9)
        inside = classifier.State() == TopAbs_IN
        return (-1.0 if inside else 1.0) * extrema.Value() / 1000.0

    return signed


# ── The candidate operators, as §2 of the design doc defines them ────────────


def sdf_intersect(a, b):
    """Exact intersection of two perpendicular constraints."""
    return math.hypot(max(a, 0.0), max(b, 0.0)) + min(max(a, b), 0.0)


def sdf_round_intersect(a, b, r):
    """Intersection with the a-b seam rounded by ``r``, and only that seam."""
    return (math.hypot(max(a + r, 0.0), max(b + r, 0.0))
            + min(max(a + r, b + r), 0.0) - r)


def sdf_chamfer_intersect(a, b, d):
    """Intersection with the a-b seam chamfered at 45 degrees by ``d``.

    The ``max`` form, not ``sdf_intersect`` against the chamfer plane.
    The latter reads more naturally and **overestimates**, which punctures
    geometry under sphere tracing; ``check_chamfer_form`` below is the
    measurement that rejected it.
    """
    return max(sdf_intersect(a, b), (a + b + d) * math.sqrt(0.5))


# ── The parts ────────────────────────────────────────────────────────────────

L, H, R = 0.0508, 0.0254, 0.003          # 2in square, 1in tall, 3mm rounding
RC, HC, RCYL = 0.0254, 0.0127, 0.002     # 1in radius, 0.5in tall, 2mm rounding


def _part():
    return Part(units=UnitSystem(length=inch, angle=degree),
                name='probe', material=Material.aluminum())


def box_solid(selector=None, kind='fillet'):
    p = _part()

    @p.sketch(p.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                     (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    p.extrude(sk_, depth=1.0 * inch, name='Box')
    if selector is not None:
        face = p.named_face(selector)
        if kind == 'fillet':
            p.fillet(face, radius=3.0 * mm, name='X')
        else:
            p.chamfer(face, distance=3.0 * mm, name='X')
    return FeatureEvaluator(p).evaluate()[1][0]


def cylinder_solid(selector=None, kind='fillet'):
    p = _part()

    @p.sketch(p.XY_plane, name='sk')
    def sk_(sk):
        sk.circle(sk.point(0 * inch, 0 * inch), radius=1.0 * inch)
        return sk

    p.extrude(sk_, depth=0.5 * inch, name='Cyl')
    if selector is not None:
        face = p.named_face(selector)
        if kind == 'fillet':
            p.fillet(face, radius=2.0 * mm, name='X')
        else:
            p.chamfer(face, distance=2.0 * mm, name='X')
    return FeatureEvaluator(p).evaluate()[1][0]


# ── The candidate fields ─────────────────────────────────────────────────────


def _rect2d(x, y):
    qx, qy = abs(x - L / 2) - L / 2, abs(y - L / 2) - L / 2
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0)


def _side_plane(i, p):
    """Outward signed distance to side ``i`` of the square, in profile order."""
    return (-p[1], p[0] - L, p[1] - L, -p[0])[i]


def _box_rest_without(i, p):
    """The box's other five constraints, sharp-intersected."""
    others = [_side_plane(j, p) for j in range(4) if j != i]
    others += [p[2] - H, -p[2]]
    d = others[0]
    for o in others[1:]:
        d = sdf_intersect(d, o)
    return d


def box_top(op, size):
    def field(p):
        return sdf_intersect(op(_rect2d(p[0], p[1]), p[2] - H, size), -p[2])
    return field


def box_side(i, op, size):
    def field(p):
        return op(_side_plane(i, p), _box_rest_without(i, p), size)
    return field


def cyl_top(op, size):
    def field(p):
        lateral = math.hypot(p[0], p[1]) - RC
        return sdf_intersect(op(lateral, p[2] - HC, size), -p[2])
    return field


def round_by_offset(p):
    """sdRoundBox — what the outline proposed, rounding all twelve edges."""
    qx = abs(p[0] - L / 2) - (L / 2 - R)
    qy = abs(p[1] - L / 2) - (L / 2 - R)
    qz = abs(p[2] - H / 2) - (H / 2 - R)
    return (math.sqrt(max(qx, 0.0) ** 2 + max(qy, 0.0) ** 2 + max(qz, 0.0) ** 2)
            + min(max(qx, max(qy, qz)), 0.0) - R)


# ── The measurements ─────────────────────────────────────────────────────────


def _cloud(lo, hi, n, seed):
    return np.random.default_rng(seed).uniform(lo, hi, size=(n, 3))


def compare(label, field, solid, cloud):
    occ = occ_signed_distance(solid)
    err, sign_bad = [], 0
    for point in cloud:
        p = tuple(point)
        reference, candidate = occ(p), field(p)
        err.append(candidate - reference)
        if abs(reference) > 1e-9 and (candidate > 0) != (reference > 0):
            sign_bad += 1
    err = np.asarray(err)
    print(f'  {label:34s} max|err| {np.abs(err).max() * 1000:8.5f} mm   '
          f'overestimates {int((err > 1e-6).sum()):4d}   '
          f'wrong side {sign_bad:4d} / {len(cloud)}')
    return err


def volumes():
    """§1's table: how much material each construction removes."""
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    def count(shape, kind):
        seen, walk = TopTools_IndexedMapOfShape(), TopExp_Explorer(shape, kind)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        return seen.Size()

    def volume(shape):
        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        return props.Mass()

    plain = box_solid()
    whole_face = box_solid('Box.top', 'fillet')

    edges = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(plain, TopAbs_EDGE)
    while walk.More():
        edges.Add(walk.Current())
        walk.Next()
    builder = BRepFilletAPI_MakeFillet(plain)
    for i in range(1, edges.Size() + 1):
        builder.Add(R * 1000.0, topods.Edge(edges.FindKey(i)))
    builder.Build()
    every_edge = builder.Shape()

    print('\nSection 1 - what each construction actually is')
    base = volume(plain)
    for label, shape in (('plain box', plain),
                         ("fillet('Box.top', 3mm)", whole_face),
                         ('every edge filleted', every_edge)):
        print(f'  {label:26s} faces {count(shape, TopAbs_FACE):3d}   '
              f'edges {count(shape, TopAbs_EDGE):3d}   '
              f'volume {volume(shape):12.3f} mm3   '
              f'removed {base - volume(shape):8.3f}')


def sign_sweep(n=20000, seed=1):
    """Section 3's headline: does the candidate describe the same solid?"""
    cloud = _cloud([-0.004, -0.004, -0.004],
                   [L + 0.004, L + 0.004, H + 0.004], n, seed)
    occ = occ_signed_distance(box_solid('Box.top', 'fillet'))
    candidate = box_top(sdf_round_intersect, R)
    bad_candidate = bad_offset = 0
    for point in cloud:
        p = tuple(point)
        reference = occ(p)
        if abs(reference) < 1e-9:
            continue
        if (candidate(p) > 0) != (reference > 0):
            bad_candidate += 1
        if (round_by_offset(p) > 0) != (reference > 0):
            bad_offset += 1
    print(f'\nSection 3 - sign sweep over {n} points')
    print(f'  seam-rounded intersection    wrong side {bad_candidate:5d} / {n}')
    print(f'  round-by-offset              wrong side {bad_offset:5d} / {n}')


def zero_set_accuracy(n=600, seed=3):
    """Section 3's other headline: is the candidate's surface the B-rep's?

    Gradient-descends onto the candidate's own zero set from random
    starts, then asks OCC how far that landing point is from the solid.
    """
    occ = occ_signed_distance(box_solid('Box.top', 'fillet'))
    field = box_top(sdf_round_intersect, R)
    landings = []
    for start in _cloud([-0.004, -0.004, -0.004],
                        [L + 0.004, L + 0.004, H + 0.004], n, seed):
        q = list(start)
        for _ in range(80):
            d = field(tuple(q))
            if abs(d) < 1e-9:
                break
            h = 1e-7
            g = [(field((q[0] + h, q[1], q[2])) - d) / h,
                 (field((q[0], q[1] + h, q[2])) - d) / h,
                 (field((q[0], q[1], q[2] + h)) - d) / h]
            norm = max(math.sqrt(sum(c * c for c in g)), 1e-12)
            q = [q[i] - d * g[i] / norm for i in range(3)]
        if abs(field(tuple(q))) < 1e-8:
            landings.append(abs(occ(tuple(q))))
    landings = np.asarray(landings)
    print(f'\nSection 3 - candidate zero set vs the B-rep surface, '
          f'{len(landings)} landings')
    print(f'  max {landings.max() * 1e6:.4f} um   '
          f'mean {landings.mean() * 1e6:.4f} um')


def corner_locality(cloud):
    """Section 3's third claim: the deviation lives at the corner blends.

    Reports, for every point where the candidate differs from the B-rep
    by more than a micron, how far it is from the nearest top corner of
    the box — the vertices where three faces meet and OCC builds a blend
    patch a two-argument operator does not model.
    """
    occ = occ_signed_distance(box_solid('Box.top', 'fillet'))
    field = box_top(sdf_round_intersect, R)
    far = []
    for point in cloud:
        p = tuple(point)
        if abs(field(p) - occ(p)) <= 1e-6:
            continue
        cx = 0.0 if p[0] < L / 2 else L
        cy = 0.0 if p[1] < L / 2 else L
        far.append(math.dist(p, (cx, cy, H)))
    print(f'\nSection 3 - where the deviation lives, over {len(cloud)} points')
    print(f'  points off by more than 1 um: {len(far)}')
    if far:
        print(f'  furthest such point from a top corner: {max(far) * 1000:.2f} mm')


def check_chamfer_form(cloud):
    """Why the chamfer uses ``max`` and not a second ``sdf_intersect``."""
    def pythagorean(p):
        lateral = math.hypot(p[0], p[1]) - RC
        cap = p[2] - HC
        plane = (lateral + cap + RCYL) * math.sqrt(0.5)
        return sdf_intersect(sdf_intersect(sdf_intersect(lateral, cap), plane),
                             -p[2])
    print('\nSection 3 - the chamfer form that was rejected')
    compare('chamfer, Pythagorean form', pythagorean,
            cylinder_solid('Cyl.top', 'chamfer'), cloud)


def main():
    volumes()

    box_cloud = _cloud([-0.006, -0.006, -0.006],
                       [L + 0.006, L + 0.006, H + 0.006], 4000, seed=7)
    cyl_cloud = _cloud([-RC - 0.004, -RC - 0.004, -0.004],
                       [RC + 0.004, RC + 0.004, HC + 0.004], 3000, seed=2)

    print('\nSection 3 - the candidate against the B-rep')
    compare('box Box.top    fillet', box_top(sdf_round_intersect, R),
            box_solid('Box.top', 'fillet'), box_cloud)
    compare('box Box.top    chamfer', box_top(sdf_chamfer_intersect, R),
            box_solid('Box.top', 'chamfer'), box_cloud)
    compare('box Box.side_0 fillet', box_side(0, sdf_round_intersect, R),
            box_solid('Box.side_0', 'fillet'), box_cloud)
    compare('box Box.side_0 chamfer', box_side(0, sdf_chamfer_intersect, R),
            box_solid('Box.side_0', 'chamfer'), box_cloud)
    compare('cyl Cyl.top    fillet', cyl_top(sdf_round_intersect, RCYL),
            cylinder_solid('Cyl.top', 'fillet'), cyl_cloud)
    compare('cyl Cyl.top    chamfer', cyl_top(sdf_chamfer_intersect, RCYL),
            cylinder_solid('Cyl.top', 'chamfer'), cyl_cloud)
    compare('box round-by-offset', round_by_offset,
            box_solid('Box.top', 'fillet'), box_cloud)

    sign_sweep()
    corner_locality(box_cloud)
    zero_set_accuracy()
    check_chamfer_form(cyl_cloud)


if __name__ == '__main__':
    main()
