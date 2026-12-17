"""#3367 / #3381: guided-loft fuse/cut chain builds; inclusion Common is clipped.

Fails on main cb2e1a6c: Hub+guided Blade fuse (attached or patterned
Copies) raises ``boolean fuse silently dropped an operand`` even when
BRepCheck is valid and Common retains the blade. Bore is never built.

#3381: pattern-of-pattern evaluate Common'd each cheap-False operand
against the whole result. Inclusion Common now clips the result to
the operand AABB; a clip under the 5 % floor refuses without a
second Common. A face-product above 200 is not a drop — Common
still runs. Refusal text is unchanged.
"""

from __future__ import annotations

import pytest

pytestmark = [pytest.mark.occ, pytest.mark.timeout(600)]

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from tests.inclusion_clip_timing import CLIP_MAX_RATIO, time_inclusion_clip
from tests.test_gl_loft_fallback import (
    attached_hub_patterned_guided_blades,
    guided_pipe_loft,
    off_axis_hole_one_guided_blade,
)


def _volume(shape):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _n_faces(shape):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    count = 0
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        count += 1
        explorer.Next()
    return count


def _evaluate(part):
    evaluator = FeatureEvaluator(part, posed=False)
    _compound, shapes = evaluator.evaluate(use_cache=False)
    assert shapes, 'evaluate produced no solid'
    return evaluator, shapes[0]


def test_attached_guided_loft_bore_is_in_the_evaluated_solid():
    """Hub r=40 touches the blade roots; later bore removes volume.

    Not a viewport mesh-count pin. Fails on cb2e1a6c at the Blade
    fuse (cheap mesh OUT, Common unused).
    """
    ev0, solid0 = _evaluate(attached_hub_patterned_guided_blades(bore=False))
    ev1, solid1 = _evaluate(attached_hub_patterned_guided_blades(bore=True))
    volume0 = _volume(solid0)
    volume1 = _volume(solid1)
    # Bore r=8 mm from z=0 through the hub (z=0..12) is π·64·12 ≈ 2413 mm³.
    assert volume1 < volume0 - 2000.0, (volume0, volume1, volume0 - volume1)
    assert _n_faces(solid1) > _n_faces(solid0)
    names = [node.name for node in ev1._part.features]
    assert names[-1] == 'Bore'
    assert ev1._lookup_seed('Bore') is not None


def test_off_axis_hole_cuts_one_guided_loft_copy_only():
    """Hole through the +Y blade is absent on the other three copies."""
    ev, solid = _evaluate(off_axis_hole_one_guided_blade())
    states = ev._classify_points(
        solid,
        [(0.0, 47.0, 3.0), (47.0, 0.0, 3.0),
         (0.0, -47.0, 3.0), (-47.0, 0.0, 3.0)],
    )
    assert states[0] == 'out', states
    assert states[1] == 'in', states
    assert states[2] == 'in', states
    assert states[3] == 'in', states


def _rotate_z(shape, deg):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf

    trsf = gp_Trsf()
    trsf.SetRotation(
        gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        deg * 3.141592653589793 / 180.0,
    )
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def _pipe_and_ring():
    """One guided pipe and the Ring×4 solid. Pipe volume is 4105.024 mm³."""
    seed_part = guided_pipe_loft()
    seed = FeatureEvaluator(seed_part, posed=False).evaluate()[1][0]
    ring_part = guided_pipe_loft()
    ring_part.pattern_circular(
        ring_part.get_feature('Reducer'),
        axis=ring_part.axis.Z, count=4, name='Ring')
    ring = FeatureEvaluator(ring_part, posed=False).evaluate()[1][0]
    return seed, ring


@pytest.fixture(scope='module')
def pipe_and_ring():
    return _pipe_and_ring()


def test_guided_pipe_volume_is_the_repro_operand(pipe_and_ring):
    """The #3381 repro names 4105.024 mm³ — one Reducer pipe."""
    seed, _ring = pipe_and_ring
    assert f'{_volume(seed):.3f}' == '4105.024'


def test_rows_dropped_rotated_pipe_refusal_text(pipe_and_ring):
    """Byte-identical product refusal, smaller equivalent of the repro.

    Ring×4 + a 30° pipe is the cheap-False drop the 12-copy Rows
    fuse hits, without the 12-copy Fuse. Prefix is ``Rows``.
    """
    seed, ring = pipe_and_ring
    moved = _rotate_z(seed, 30.0)
    ev = FeatureEvaluator(guided_pipe_loft(), posed=False)
    ev._part._building_feature = 'Rows'
    v_pipe = ev._solid_volume(moved)
    v_result = ev._solid_volume(ring)
    with pytest.raises(FeatureBuildError) as caught:
        ev._validate_boolean_result('fuse', ring, ring, moved)
    assert str(caught.value) == (
        f"'Rows': boolean fuse silently dropped an operand "
        f"({v_pipe:.3f} mm3 not in the result "
        f"{v_result:.3f} mm3). The operands do not "
        f"share a valid solid, or a prior feature "
        f"overshot its end section."
    )
    assert f'{v_pipe:.3f}' == '4105.024'


def test_clip_under_floor_skips_operand_common(pipe_and_ring, monkeypatch):
    """Clip volume under the 5 % floor must not Common the operand."""
    seed, ring = pipe_and_ring
    moved = _rotate_z(seed, 30.0)
    ev = FeatureEvaluator(guided_pipe_loft(), posed=False)
    seen = []
    real = FeatureEvaluator._raw_common

    def spy(a, b):
        seen.append(b)
        return real(a, b)

    monkeypatch.setattr(FeatureEvaluator, '_raw_common', staticmethod(spy))
    with pytest.raises(FeatureBuildError) as caught:
        ev._validate_boolean_result('fuse', ring, ring, moved)
    assert 'silently dropped an operand' in str(caught.value)
    assert len(seen) == 1, seen


def test_ring_pipe_face_product_is_under_two_hundred(pipe_and_ring):
    """Ring×4 is 12×3; the 12-copy Rows fuse is 144×3 (> 200)."""
    seed, ring = pipe_and_ring
    ev = FeatureEvaluator(guided_pipe_loft(), posed=False)
    assert not ev._inclusion_common_heavy(ring, seed)


def test_kept_pipe_in_ring_still_accepts(pipe_and_ring):
    """A pipe that is in the Ring fuse must still pass inclusion."""
    seed, ring = pipe_and_ring
    ev = FeatureEvaluator(guided_pipe_loft(), posed=False)
    ev._validate_boolean_result('fuse', ring, ring, seed)


def test_failed_clip_common_falls_through_like_main(pipe_and_ring, monkeypatch):
    """A failed clip Common must accept a fuse main's Common would keep.

    Monkeypatch the clip call to return None (the ``_raw_common``
    failure). The unclipped Common still retains the seed pipe.
    Restoring ``if clipped is None: return None`` refuses.
    """
    seed, ring = pipe_and_ring
    ev = FeatureEvaluator(guided_pipe_loft(), posed=False)
    vol0 = ev._solid_volume(ring)
    real = FeatureEvaluator._raw_common
    n = {'n': 0}

    def clip_fails(a, b):
        n['n'] += 1
        if n['n'] == 1:
            return None
        return real(a, b)

    monkeypatch.setattr(FeatureEvaluator, '_raw_common', staticmethod(clip_fails))
    monkeypatch.setattr(
        FeatureEvaluator, '_operand_inside_result',
        lambda *a, **k: False)
    ev._validate_boolean_result('fuse', ring, ring, seed)
    assert n['n'] == 2, n
    assert ev._solid_volume(ring) == pytest.approx(vol0, abs=1e-3)

    n['n'] = 0

    def refuse_failed_clip(self, result, operand, *, vol, drop_tol):
        result = self._copy_brep_solid(result)
        operand = self._copy_brep_solid(operand)
        box = self._bbox_box_solid(operand)
        clipped = self._raw_common(result, box)
        if clipped is None:
            return None
        common = real(clipped, operand)
        if common is None:
            return None
        return self._solid_volume(common)

    monkeypatch.setattr(
        FeatureEvaluator, '_inclusion_retained_volume', refuse_failed_clip)
    with pytest.raises(FeatureBuildError) as caught:
        ev._validate_boolean_result('fuse', ring, ring, seed)
    assert 'inclusion Common probe failed' in str(caught.value)


def _destructive_raw_common(a, b):
    """``BRepAlgoAPI_Common`` with SetNonDestructive off (the 43fb0536 path)."""
    if a is None or b is None:
        return None
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common

    try:
        op = BRepAlgoAPI_Common(a, b)
        op.Build()
        if not op.IsDone():
            return None
        shape = op.Shape()
    except Exception:
        return None
    if shape is None:
        return None
    try:
        if shape.IsNull():
            return None
    except Exception:
        return None
    return shape


def test_copy_before_common_leaves_accepted_result(pipe_and_ring, monkeypatch):
    """Live fuse volume and IsSame identity survive inclusion Common.

    Common must see a copy, not the live result. The accepted solid
    is not the clip output and its volume is unchanged. Identity
    copy (the 43fb0536 revert) makes ``live.IsSame(common_arg)``.
    """
    seed, ring = pipe_and_ring
    ev = FeatureEvaluator(guided_pipe_loft(), posed=False)
    held = ring
    vol0 = ev._solid_volume(ring)
    faces0 = _n_faces(ring)
    copied = ev._copy_brep_solid(ring)
    assert not ring.IsSame(copied)
    assert ev._solid_volume(copied) == pytest.approx(vol0, abs=1e-3)

    seen = []
    real = FeatureEvaluator._raw_common

    def spy(a, b):
        seen.append(a)
        return real(a, b)

    monkeypatch.setattr(FeatureEvaluator, '_raw_common', staticmethod(spy))
    monkeypatch.setattr(
        FeatureEvaluator, '_operand_inside_result',
        lambda *a, **k: False)
    ev._validate_boolean_result('fuse', ring, ring, seed)
    assert ring.IsSame(held)
    assert ev._solid_volume(ring) == pytest.approx(vol0, abs=1e-3)
    assert _n_faces(ring) == faces0
    assert seen
    assert all(not ring.IsSame(arg) for arg in seen)

    work = ev._copy_brep_solid(ring)
    mutant_args = []

    def spy_identity(a, b):
        mutant_args.append(a)
        return _destructive_raw_common(a, b)

    monkeypatch.setattr(
        FeatureEvaluator, '_copy_brep_solid', lambda self, shape: shape)
    monkeypatch.setattr(
        FeatureEvaluator, '_raw_common', staticmethod(spy_identity))
    ev._validate_boolean_result('fuse', work, work, seed)
    assert mutant_args
    assert any(work.IsSame(arg) for arg in mutant_args)


def test_clip_box_contains_exact_geometry_not_coarse_mesh():
    """``_bbox_corners_mm`` is AddOptimal on the geometry.

    A coarse sphere mesh undershoots the true AABB. The clip box
    (exact + 0.05 mm) still contains a point on the surface that
    the mesh box misses.
    """
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeSphere
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Pnt

    sphere = BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, 0.0), 10.0).Solid()
    ev = FeatureEvaluator(guided_pipe_loft(), posed=False)
    exact = ev._bbox_corners_mm(sphere)
    assert exact is not None
    assert exact[0] == pytest.approx(-10.0, abs=1e-6)
    assert exact[3] == pytest.approx(10.0, abs=1e-6)

    BRepMesh_IncrementalMesh(sphere, 8.0)
    xmin = ymin = zmin = float('inf')
    xmax = ymax = zmax = float('-inf')
    walk = TopExp_Explorer(sphere, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation(face, loc)
        walk.Next()
        if tri is None:
            continue
        trsf = loc.Transformation()
        for i in range(1, tri.NbNodes() + 1):
            pnt = tri.Node(i).Transformed(trsf)
            xmin = min(xmin, pnt.X())
            ymin = min(ymin, pnt.Y())
            zmin = min(zmin, pnt.Z())
            xmax = max(xmax, pnt.X())
            ymax = max(ymax, pnt.Y())
            zmax = max(zmax, pnt.Z())
    assert xmax < exact[3]
    assert xmin > exact[0]

    after = ev._bbox_corners_mm(sphere)
    assert after[0] == pytest.approx(exact[0], abs=1e-9)
    assert after[3] == pytest.approx(exact[3], abs=1e-9)

    pad = 0.05
    surface = (10.0, 0.0, 0.0)
    assert exact[0] - pad <= surface[0] <= exact[3] + pad
    assert exact[1] - pad <= surface[1] <= exact[4] + pad
    assert exact[2] - pad <= surface[2] <= exact[5] + pad
    assert not (xmin <= surface[0] <= xmax)


def _holed_plate(nx=8, ny=8):
    """Plate with a grid of through-holes (one cylindrical face each)."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    plate = BRepPrimAPI_MakeBox(gp_Pnt(80.0, -40.0, 0.0), 80.0, 80.0, 8.0).Shape()
    builder = BRep_Builder()
    tools = TopoDS_Compound()
    builder.MakeCompound(tools)
    for iy in range(ny):
        for ix in range(nx):
            cyl = BRepPrimAPI_MakeCylinder(
                gp_Ax2(
                    gp_Pnt(90.0 + ix * 8.0, -30.0 + iy * 8.0, -1.0),
                    gp_Dir(0.0, 0.0, 1.0),
                ),
                1.5,
                10.0,
            ).Shape()
            builder.Add(tools, cyl)
    cut = BRepAlgoAPI_Cut(plate, tools)
    cut.Build()
    return cut.Shape()


def test_cheap_false_large_product_kept_pipe_evaluates(pipe_and_ring, monkeypatch):
    """Floor fails, product > 200, Common keeps the pipe.

    Ring×4 already contains the seed pipe. Union with a holed plate
    pushes the face product over 200. Growth is 0 so the volume
    floor fails. Multi-tool Fuse of those four pipes makes cheap
    inclusion True on the plate union (seed mesh all ON; volume
    and face count match pairwise). Pairwise left false OUT mesh
    nodes, so raw cheap was not True. The Common-keeps-pipe and
    drop-cap pins need that cheap-False path — force it, same as
    the sibling clip tests. Common retains 4105.024 mm³.
    Restoring the old drop-cap (return 0.0 when heavy) refuses
    the same fuse.
    """
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse

    seed, ring = pipe_and_ring
    plate = _holed_plate()
    fused = BRepAlgoAPI_Fuse(ring, plate)
    fused.Build()
    result = fused.Shape()
    ev = FeatureEvaluator(guided_pipe_loft(), posed=False)
    v_pipe = ev._solid_volume(seed)
    v_result = ev._solid_volume(result)
    assert f'{v_pipe:.3f}' == '4105.024'
    assert ev._inclusion_common_heavy(result, seed)
    assert _n_faces(result) * _n_faces(seed) > 200
    cheap = ev._operand_inside_result(result, seed)
    assert cheap is True, cheap
    # Common and the drop-cap mutant only run when cheap is not True.
    monkeypatch.setattr(
        FeatureEvaluator, '_operand_inside_result',
        lambda *a, **k: False)
    drop_tol = max(ev._boolean_volume_tol(v_result, v_pipe), 0.05 * v_pipe)
    retained = ev._inclusion_retained_volume(
        result, seed, vol=v_pipe, drop_tol=drop_tol)
    assert retained is not None
    assert retained + drop_tol >= v_pipe, (retained, v_pipe)
    ev._validate_boolean_result('fuse', result, result, seed)
    assert ev._solid_volume(result) == pytest.approx(v_result, abs=1e-3)

    real = FeatureEvaluator._inclusion_retained_volume

    def capped(self, result, operand, *, vol, drop_tol):
        if self._inclusion_common_heavy(result, operand):
            return 0.0
        return real(self, result, operand, vol=vol, drop_tol=drop_tol)

    monkeypatch.setattr(FeatureEvaluator, '_inclusion_retained_volume', capped)
    with pytest.raises(FeatureBuildError) as caught:
        ev._validate_boolean_result('fuse', result, result, seed)
    assert 'silently dropped an operand' in str(caught.value)


@pytest.mark.timing
def test_inclusion_clip_faster_than_unclipped_common(pipe_and_ring, monkeypatch):
    """Clipped inclusion / unclipped Common median ratio <= 0.60.

    Same-session, five interleaved pairs after one warm-up of each
    arm. The unclipped arm restores ``_raw_common(result, operand)``
    — the #3372 confirm that doubled evaluate on the 12-copy repro.
    """
    seed, ring = pipe_and_ring
    moved = _rotate_z(seed, 30.0)
    ev = FeatureEvaluator(guided_pipe_loft(), posed=False)

    def head():
        with pytest.raises(FeatureBuildError):
            ev._validate_boolean_result('fuse', ring, ring, moved)

    def unclipped(self, result, operand, *, vol, drop_tol):
        common = FeatureEvaluator._raw_common(result, operand)
        if common is None:
            return None
        return self._solid_volume(common)

    def base():
        with monkeypatch.context() as patch:
            patch.setattr(
                FeatureEvaluator, '_inclusion_retained_volume', unclipped)
            with pytest.raises(FeatureBuildError):
                ev._validate_boolean_result('fuse', ring, ring, moved)

    timing = time_inclusion_clip(head, base)
    printed = ', '.join(f'{ratio:.4f}' for ratio in timing.ratios)
    print(
        f'inclusion_clip median {timing.ratio:.4f} '
        f'head {list(timing.head_times)} base {list(timing.base_times)} '
        f'load {timing.loadavg} cpu {timing.cpu_count} '
        f'OCC.VERSION {timing.occ_version} ratios {printed}'
    )
    assert timing.ratio <= CLIP_MAX_RATIO, (
        f'clipped/unclipped median {timing.ratio:.3f}; '
        f'per-run {list(timing.ratios)}; '
        f'head {list(timing.head_times)}; '
        f'base {list(timing.base_times)}; max {CLIP_MAX_RATIO}')
