"""OCC proofs for per-feature disk checkpoints.

Invalidation: an upstream edit misses every later prefix; a downstream
edit resumes from the last unchanged prefix.

Exact match: a checkpointed rebuild equals a cold rebuild on volume,
face count and ``part_geometry_hash`` for the turbojet compressor and
two other shipped examples.
"""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.color import ColorRegistry
from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.geometry import disk_cache as disk_cache_mod
from kenforma.geometry.disk_cache import (
    CACHE_DIR_ENV,
    checkpoint_hits,
    checkpoint_stores,
    disk_cache_key,
    disk_checkpoint_key,
    drop_pending_checkpoints,
    entry_paths,
    flush_pending_checkpoints,
    last_checkpoint_resume,
    pending_checkpoints,
    reset_stats,
)
from kenforma.geometry.hashing import (
    part_geometry_hash,
    prefix_geometry_hash,
    prefix_geometry_hashes,
)
from kenforma.part import FeatureNode, Material, Part
from kenforma.part.active import _NON_SOLID_KINDS
from kenforma.part.surfaces import BODY_KIND_SURFACE, DEFAULT_KNIT_TOLERANCE_SI
from kenforma.part.feature_names import occurrence_of
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, mm

#: KR-A P1 / N2: absolute deferred-flush bound, not apply+flush 1.60.
#: Turbojet queues 3 prefixes. Real BinTools is ~6–19 ms each. A
#: 0.5 s sleep per write is ~1.5 s and must fail this budget.
COLD_FLUSH_MAX_S = 0.40
COLD_FLUSH_MIN_WRITES = 3
INJECTED_WRITE_SLEEP_S = 0.5


REPO = Path(__file__).resolve().parent.parent

TURBOJET = (
    REPO / 'examples' / 'micro_turbojet' / 'micro_turbojet_compressor.kenforma'
)
FILLETED = REPO / 'examples' / 'filleted_block.kenforma'
OPEN_BOX = REPO / 'examples' / 'open_box.kenforma'

_SI_KEYS = ('radius_si', 'depth_si', 'distance_si')


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    root = tmp_path / 'brep'
    monkeypatch.setenv(CACHE_DIR_ENV, str(root))
    reset_stats()
    return root


def _block(*, depth=40.0, radius=3.0) -> Part:
    part = Part(
        name='block',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    size = 40.0 * mm
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(zero, zero), (size, zero), (size, size), (zero, size)],
            name='outline',
        )
        return sk

    part.extrude(outline, depth=depth * mm, name='Block')
    part.fillet(
        part.named_face('Block.top'), radius=radius * mm, name='TopRound',
    )
    return part


def _block_hole_fillet(*, depth=40.0, hole=10.0, radius=3.0) -> Part:
    """Block, then a through cut ``Hole``, then ``TopRound``.

    Three solids so the first evaluate stores a Hole checkpoint. The
    two-solid ``_block`` fixture never does — the last active solid
    is not written — and a rollback or suppress of TopRound then has
    nothing past the active set to resume by mistake.
    """
    part = Part(
        name='block',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    size = 40.0 * mm
    zero = 0.0 * mm
    inset = (40.0 - hole) / 2.0 * mm
    extent = inset + hole * mm

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(zero, zero), (size, zero), (size, size), (zero, size)],
            name='outline',
        )
        return sk

    part.extrude(outline, depth=depth * mm, name='Block')

    @part.sketch(part.plane_from_face('Block.top'))
    def hole_profile(sk):
        sk.polyline(
            [(inset, inset), (extent, inset),
             (extent, extent), (inset, extent)],
            name='hole',
        )
        return sk

    part.cut_extrude(
        hole_profile, depth=(depth + 1.0) * mm, name='Hole',
    )
    part.fillet(
        part.named_face('Block.top'), radius=radius * mm, name='TopRound',
    )
    return part


def _evaluate(part):
    return FeatureEvaluator(part).evaluate()


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _n_faces(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    faces = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        faces.Add(walk.Current())
        walk.Next()
    return int(faces.Size())


def _metrics(part, shapes):
    solid = shapes[0]
    return _volume(solid), _n_faces(solid), part_geometry_hash(part)


def _bbox(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    return tuple(box.Get())


def _face_fingerprints(shape):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    found = []
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        props = GProp_GProps()
        brepgprop.SurfaceProperties(walk.Current(), props)
        centre = props.CentreOfMass()
        found.append((
            round(float(props.Mass()), 6),
            round(centre.X(), 6),
            round(centre.Y(), 6),
            round(centre.Z(), 6),
        ))
        walk.Next()
    return sorted(found)


def _named_face_metrics(part, name: str):
    face = part.named_face(name)
    occ = face.occ_face()
    assert occ is not None, name
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.SurfaceProperties(occ, props)
    centre = props.CentreOfMass()
    return float(props.Mass()), (centre.X(), centre.Y(), centre.Z())


def _assert_same_solid(part, shapes, cold_part, shapes2):
    volume, faces, digest = _metrics(part, shapes)
    volume2, faces2, digest2 = _metrics(cold_part, shapes2)
    assert faces == faces2
    assert digest == digest2
    assert volume == pytest.approx(volume2, abs=1e-6)
    assert digest == part_geometry_hash(cold_part)
    for left, right in zip(_bbox(shapes[0]), _bbox(shapes2[0])):
        assert left == pytest.approx(right, abs=1e-6)
    assert _face_fingerprints(shapes[0]) == _face_fingerprints(shapes2[0])


def _feature_index(part, kind: str) -> int:
    for index, feature in enumerate(part._features):
        if feature.kind == kind:
            return index
    raise AssertionError(f'no {kind!r} feature in {part.name}')


def _nudge_last_solid(part, factor=1.05):
    for feature in reversed(list(part._features)):
        if feature.kind in _NON_SOLID_KINDS:
            continue
        params = feature.params or {}
        for key in _SI_KEYS:
            value = params.get(key)
            if value:
                params[key] = float(value) * factor
                return feature, key, params[key]
    raise AssertionError(f'no nudgeable solid feature on {part.name}')


def _run_example(path: Path) -> Part:
    result = KenformaRunner(solve_sketches=False).run(str(path))
    assert result.success and result.part is not None, path
    return result.part


def test_downstream_edit_resumes_the_upstream_checkpoint(cache_dir):
    original = _block(depth=40.0, radius=3.0)
    _evaluate(original)
    assert checkpoint_stores() >= 1
    extrude_at = _feature_index(original, 'extrude')
    assert disk_checkpoint_key(original, extrude_at) is not None
    reset_stats()
    edited = _block(depth=40.0, radius=4.0)
    _evaluate(edited)
    assert last_checkpoint_resume() == extrude_at
    assert checkpoint_hits() == 1


def test_upstream_edit_does_not_resume_a_downstream_checkpoint(cache_dir):
    original = _block(depth=40.0, radius=3.0)
    _evaluate(original)
    reset_stats()
    edited = _block(depth=45.0, radius=3.0)
    _evaluate(edited)
    assert last_checkpoint_resume() is None
    assert checkpoint_hits() == 0
    assert checkpoint_stores() >= 1


def test_same_part_last_checkpoint_matches_cold(cache_dir, monkeypatch):
    """Delete the whole-part entry so evaluate resumes the last prefix."""
    part = _block()
    _evaluate(part)
    key = disk_cache_key(part)
    kbc, sidecar = entry_paths(key, part)
    kbc.unlink()
    sidecar.unlink()
    reset_stats()
    warm = FeatureEvaluator(part)
    _compound, shapes = warm.evaluate()
    assert checkpoint_hits() == 1
    assert last_checkpoint_resume() == _feature_index(part, 'extrude')
    monkeypatch.setenv('KENFORMA_NO_CACHE', '1')
    reset_stats()
    cold = FeatureEvaluator(part)
    _compound2, shapes2 = cold.evaluate()
    _assert_same_solid(part, shapes, part, shapes2)


@pytest.mark.parametrize('path', [TURBOJET, FILLETED, OPEN_BOX], ids=[
    'turbojet_compressor', 'filleted_block', 'open_box',
])
def test_checkpointed_edit_matches_cold_rebuild(cache_dir, monkeypatch, path):
    assert path.is_file(), path
    original = _run_example(path)
    _evaluate(original)
    edited = _run_example(path)
    _nudge_last_solid(edited)
    reset_stats()
    warm = FeatureEvaluator(edited)
    _compound, shapes = warm.evaluate()
    assert checkpoint_hits() == 1
    assert last_checkpoint_resume() is not None
    monkeypatch.setenv('KENFORMA_NO_CACHE', '1')
    reset_stats()
    cold_part = _run_example(path)
    _nudge_last_solid(cold_part)
    cold = FeatureEvaluator(cold_part)
    _compound2, shapes2 = cold.evaluate()
    _assert_same_solid(edited, shapes, cold_part, shapes2)


def test_rollback_to_extrude_warm_matches_cold(cache_dir, monkeypatch):
    """KR-A / QA2 / Kernel B1: bar after the extrude must not keep the fillet."""
    part = _block()
    _evaluate(part)
    extrude = part.get_feature('Block')
    part.rollback_to(extrude)
    bar = part.rollback_index
    assert bar == _feature_index(part, 'extrude')
    reset_stats()
    warm = FeatureEvaluator(part)
    _compound, shapes = warm.evaluate()
    resume = last_checkpoint_resume()
    assert resume == bar
    assert resume != _feature_index(part, 'fillet')
    assert _n_faces(shapes[0]) == 6
    assert _volume(shapes[0]) == pytest.approx(64000.0, abs=1.0)
    warm_area, warm_centre = _named_face_metrics(part, 'Block.bottom')
    monkeypatch.setenv('KENFORMA_NO_CACHE', '1')
    reset_stats()
    _, shapes2 = FeatureEvaluator(part).evaluate()
    _assert_same_solid(part, shapes, part, shapes2)
    cold_area, cold_centre = _named_face_metrics(part, 'Block.bottom')
    assert warm_area == pytest.approx(cold_area, abs=1e-6)
    assert warm_centre[0] == pytest.approx(cold_centre[0], abs=1e-6)
    assert warm_centre[1] == pytest.approx(cold_centre[1], abs=1e-6)
    assert warm_centre[2] == pytest.approx(cold_centre[2], abs=1e-6)


def test_suppress_topround_warm_matches_cold(cache_dir, monkeypatch):
    part = _block()
    _evaluate(part)
    part.suppress(part.get_feature('TopRound'))
    reset_stats()
    warm = FeatureEvaluator(part)
    _compound, shapes = warm.evaluate()
    resume = last_checkpoint_resume()
    assert resume == _feature_index(part, 'extrude')
    assert _n_faces(shapes[0]) == 6
    monkeypatch.setenv('KENFORMA_NO_CACHE', '1')
    reset_stats()
    _, shapes2 = FeatureEvaluator(part).evaluate()
    _assert_same_solid(part, shapes, part, shapes2)


def test_rollback_to_block_does_not_resume_hole_checkpoint(cache_dir, monkeypatch):
    """QA2 A1: a stored Hole prefix must not serve a part rolled back to Block."""
    part = _block_hole_fillet()
    _evaluate(part)
    hole = part.get_feature('Hole')
    hole_at = occurrence_of(part, hole)
    block_at = occurrence_of(part, part.get_feature('Block'))
    key = disk_checkpoint_key(part, hole_at)
    assert key is not None
    kbc, sidecar = entry_paths(key, part)
    assert flush_pending_checkpoints() >= 1
    assert kbc.is_file()
    assert sidecar.is_file()
    part.rollback_to(part.get_feature('Block'))
    bar = part.rollback_index
    assert bar == block_at
    reset_stats()
    warm = FeatureEvaluator(part)
    _compound, shapes = warm.evaluate()
    resume = last_checkpoint_resume()
    assert resume == block_at
    assert resume != hole_at
    assert kbc.is_file()
    assert sidecar.is_file()
    assert _n_faces(shapes[0]) == 6
    assert _volume(shapes[0]) == pytest.approx(64000.0, abs=1.0)
    monkeypatch.setenv('KENFORMA_NO_CACHE', '1')
    reset_stats()
    _, shapes2 = FeatureEvaluator(part).evaluate()
    _assert_same_solid(part, shapes, part, shapes2)


def test_suppress_hole_does_not_resume_hole_checkpoint(cache_dir, monkeypatch):
    """QA2 A1: suppressing the middle solid must not resume its checkpoint."""
    part = _block_hole_fillet()
    _evaluate(part)
    hole = part.get_feature('Hole')
    hole_at = occurrence_of(part, hole)
    block_at = occurrence_of(part, part.get_feature('Block'))
    part.suppress(hole)
    reset_stats()
    warm = FeatureEvaluator(part)
    _compound, shapes = warm.evaluate()
    resume = last_checkpoint_resume()
    assert resume == block_at
    assert resume != hole_at
    monkeypatch.setenv('KENFORMA_NO_CACHE', '1')
    reset_stats()
    _, shapes2 = FeatureEvaluator(part).evaluate()
    _assert_same_solid(part, shapes, part, shapes2)


def test_skip_warning_once_after_checkpoint_resume(cache_dir):
    part = Part(
        name='stack',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    zero = 0.0 * mm
    ten = 10.0 * mm
    four = 4.0 * mm

    @part.sketch(part.XY_plane)
    def base(sk):
        sk.polyline(
            [(zero, zero), (ten, zero), (ten, ten), (zero, ten)],
            name='base',
        )
        return sk

    part.extrude(base, depth=ten, name='Box')

    @part.sketch(part.plane_from_face('Box.top'))
    def boss(sk):
        sk.polyline(
            [(2.0 * mm, 2.0 * mm), (6.0 * mm, 2.0 * mm),
             (6.0 * mm, 6.0 * mm), (2.0 * mm, 6.0 * mm)],
            name='boss',
        )
        return sk

    part.extrude(boss, depth=four, name='Boss')
    part.pattern_linear(
        part.get_feature('Boss'),
        direction='+X',
        spacing=20.0 * mm,
        count=2,
        name='Copies',
    )
    _evaluate(part)
    part.suppress(part.get_feature('Boss'))
    reset_stats()
    warm = FeatureEvaluator(part)
    warm.evaluate()
    assert last_checkpoint_resume() == occurrence_of(
        part, part.get_feature('Box'),
    )
    skip = [
        warning for warning in warm.warnings
        if "Feature 'Copies'" in warning and 'skipped' in warning
    ]
    assert len(skip) == 1
    assert warm.warnings.count(skip[0]) == 1


def test_occurrence_of_matches_prefix_hash_indices():
    part = _block()
    hashes = prefix_geometry_hashes(part)
    assert len(hashes) == len(part._features)
    for index, node in enumerate(part._features):
        assert occurrence_of(part, node) == index
        assert hashes[index] == prefix_geometry_hash(part, index)


def test_cold_process_evaluate_with_a_capped_cache(cache_dir, monkeypatch):
    """Kernel nit 6: a fresh process still evaluates over a capped cache."""
    import os
    import subprocess
    import sys

    monkeypatch.setenv('KENFORMA_BREP_CACHE_BYTES', '80000')
    for offset in range(6):
        _evaluate(_block(depth=40.0 + offset, radius=3.0))
    script = (
        'from kenforma.export.step import FeatureEvaluator\n'
        'from tests.test_feature_checkpoints_occ import _block\n'
        'part = _block(depth=48.0, radius=3.0)\n'
        'FeatureEvaluator(part).evaluate()\n'
        'print("ok")\n'
    )
    env = os.environ.copy()
    env['KENFORMA_BREP_CACHE_DIR'] = str(cache_dir)
    env['KENFORMA_BREP_CACHE_BYTES'] = '80000'
    env.pop('KENFORMA_NO_CACHE', None)
    proc = subprocess.run(
        [sys.executable, '-c', script],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert 'ok' in proc.stdout


def test_hash_failure_does_not_replace_evaluate_refusal(cache_dir):
    """A NaN stored end must still be FeatureBuildError, not the hash."""
    part = _block()
    part.get_feature('TopRound').params['radius_end_si'] = float('nan')
    with pytest.raises(FeatureBuildError):
        FeatureEvaluator(part).evaluate()


def test_points_si_3_tuple_still_raises_feature_build_error(cache_dir):
    part = Part(
        name='p3',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    zero = 0.0 * mm
    ten = 10.0 * mm

    @part.sketch(part.XY_plane, name='root')
    def root(sk):
        sk.polyline(
            [(zero, zero), (ten, zero), (ten, ten), (zero, ten)], name='s',
        )
        return sk

    top = part.offset_plane(part.XY_plane, offset=ten)

    @part.sketch(top, name='tip')
    def tip(sk):
        sk.polyline(
            [(1.0 * mm, 1.0 * mm), (8.0 * mm, 1.0 * mm),
             (8.0 * mm, 8.0 * mm), (1.0 * mm, 8.0 * mm)],
            name='s',
        )
        return sk

    part.loft(root, tip, name='Box')
    next(iter(part._feature_index['tip'].params['sketch']._polylines.values())
         )._points_si = [
        (0.0, 0.0, 0.0), (0.008, 0.0, 0.0),
        (0.008, 0.008, 0.0), (0.0, 0.008, 0.0),
    ]
    with pytest.raises(FeatureBuildError, match='3-tuple'):
        FeatureEvaluator(part).evaluate()


def test_polyline_beside_a_curve_still_builds_with_checkpoints(cache_dir):
    from kenforma.units import degree, inch

    part = Part(
        name='mixed',
        units=UnitSystem('inch', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XZ_plane, name='mixed')
    def mixed(sk):
        sk.polyline(
            [(0 * inch, 0 * inch), (1 * inch, 0 * inch),
             (1 * inch, 2 * inch), (0 * inch, 2 * inch)],
            name='outline',
        )
        sk.curve_parametric(
            x=lambda t: t, y=lambda t: t * t,
            t=(0.0, 1.0), n=16, name='guide',
        )
        return sk

    part.revolve(mixed, axis='z', angle=360 * degree, name='Body')
    _compound, shapes = FeatureEvaluator(part).evaluate()
    assert _volume(shapes[0]) > 0.0
    assert _n_faces(shapes[0]) > 0


def test_store_checkpoint_does_not_bind_faces(cache_dir, monkeypatch):
    """KR-A B3: each prefix must not re-run whole-part face binding."""
    from kenforma.export import step as step_mod

    calls = []
    real = step_mod._bind_active_faces

    def wrapped(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(step_mod, '_bind_active_faces', wrapped)
    _evaluate(_block_hole_fillet())
    assert len(calls) == 1


def test_store_checkpoint_does_not_brepcheck(cache_dir, monkeypatch, tmp_path):
    """Prefix store must not BRepCheck the growing solid (GPU-host 1.9×)."""
    from kenforma.geometry import disk_cache as dc

    calls = []
    real = dc._shape_invalid

    def wrapped(shape):
        calls.append(1)
        return real(shape)

    monkeypatch.setattr(dc, '_shape_invalid', wrapped)

    def _run(checkpoints: bool) -> int:
        calls.clear()
        root = tmp_path / ('on' if checkpoints else 'off')
        root.mkdir()
        monkeypatch.setenv(CACHE_DIR_ENV, str(root))
        if checkpoints:
            monkeypatch.delenv('KENFORMA_FEATURE_CHECKPOINTS', raising=False)
        else:
            monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '0')
        reset_stats()
        _evaluate(_block_hole_fillet())
        return len(calls)

    n_on = _run(True)
    n_off = _run(False)
    assert n_on == n_off
    assert n_on >= 1


def test_one_shot_process_flushes_and_a_second_process_resumes(cache_dir):
    """KR-A B4: a one-shot evaluate persists prefixes for the next process."""
    env = os.environ.copy()
    env[CACHE_DIR_ENV] = str(cache_dir)
    env.pop('KENFORMA_FEATURE_CHECKPOINTS', None)
    env.pop('KENFORMA_NO_CACHE', None)
    env.pop('PYTEST_CURRENT_TEST', None)
    script = (
        'from tests.test_feature_checkpoints_occ import '
        '_block_hole_fillet, _evaluate\n'
        '_evaluate(_block_hole_fillet())\n'
    )
    done = subprocess.run(
        [sys.executable, '-c', script],
        cwd=str(REPO),
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    part = _block_hole_fillet()
    hole_at = occurrence_of(part, part.get_feature('Hole'))
    block_at = occurrence_of(part, part.get_feature('Block'))
    key = disk_checkpoint_key(part, hole_at)
    assert key is not None
    kbc, sidecar = entry_paths(key, part)
    assert kbc.is_file(), (kbc, done.stderr)
    assert sidecar.is_file()
    part.rollback_to(part.get_feature('Block'))
    reset_stats()
    _evaluate(part)
    assert last_checkpoint_resume() == block_at
    assert last_checkpoint_resume() != hole_at
    assert checkpoint_hits() == 1


def test_cold_evaluate_defers_checkpoint_writes(cache_dir):
    """A cold evaluate queues prefixes; BinTools wait for the next load or exit."""
    part = _block()
    _evaluate(part)
    through = _feature_index(part, 'extrude')
    key = disk_checkpoint_key(part, through)
    assert key is not None
    kbc, sidecar = entry_paths(key, part)
    assert pending_checkpoints() >= 1
    assert not kbc.is_file()
    assert not sidecar.is_file()
    assert flush_pending_checkpoints() >= 1
    assert kbc.is_file()
    assert sidecar.is_file()


def test_checkpoint_sidecar_omits_bound_faces(cache_dir):
    part = _block()
    _evaluate(part)
    through = _feature_index(part, 'extrude')
    key = disk_checkpoint_key(part, through)
    assert key is not None
    assert flush_pending_checkpoints() >= 1
    _kbc, sidecar = entry_paths(key, part)
    payload = json.loads(sidecar.read_text(encoding='utf-8'))
    assert payload['role'] == 'checkpoint'
    assert payload['faces'] == []
    assert payload['n_faces'] == 6
    assert payload['kbc_sha256']
    assert payload['surfaces'] == []


@pytest.mark.timing
def test_cold_evaluate_matches_checkpoints_off(cache_dir, monkeypatch, tmp_path):
    """KR-A B3: a cold compressor stays close to checkpoints-off.

    Separate cache dirs so an off run cannot hit an on run's
    whole-part entry. Ratio, not an absolute budget. Face binding,
    BRepCheck, and per-prefix BinTools writes were the host 9× /
    1.9× / 1.46× taxes. Prefix writes stay off the apply clock
    (queued). A single on-then-off pair under ``-n 8`` is
    apply-loop noise (OCC workers ×7: one-shot 1.23, interleaved
    N=5 median 1.00). Five interleaved pairs, same process; the
    apply-only median must stay under 1.15. Each on trial then
    times the deferred flush so a write regression cannot hide
    behind the queue (KR-A B4 / P1). The flush median is an
    absolute budget (``COLD_FLUSH_MAX_S``), not apply+flush 1.60:
    0.5 s per write on three prefixes passed 1.60 and only
    failed at 3 s/write.
    """
    assert TURBOJET.is_file(), TURBOJET
    _evaluate(_block())  # OCC warmup
    # Compressor loft/pattern first-use is not the checkpoint tax.
    warm = tmp_path / 'warm'
    warm.mkdir()
    monkeypatch.setenv(CACHE_DIR_ENV, str(warm))
    monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '0')
    reset_stats()
    _evaluate(_run_example(TURBOJET))
    monkeypatch.delenv('KENFORMA_FEATURE_CHECKPOINTS', raising=False)

    def _cold(checkpoints: bool, root: Path):
        root.mkdir()
        monkeypatch.setenv(CACHE_DIR_ENV, str(root))
        if checkpoints:
            monkeypatch.delenv('KENFORMA_FEATURE_CHECKPOINTS', raising=False)
        else:
            monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '0')
        drop_pending_checkpoints()
        reset_stats()
        part = _run_example(TURBOJET)
        start = time.perf_counter()
        _evaluate(part)
        elapsed = time.perf_counter() - start
        flush_s = 0.0
        written = 0
        if checkpoints:
            assert checkpoint_stores() >= 1
            assert pending_checkpoints() >= 1
            flush_start = time.perf_counter()
            written = flush_pending_checkpoints()
            flush_s = time.perf_counter() - flush_start
            assert written >= COLD_FLUSH_MIN_WRITES, written
        return elapsed, flush_s, written

    apply_ratios = []
    flush_times = []
    for trial in range(5):
        on_root = tmp_path / f'on-{trial}'
        off_root = tmp_path / f'off-{trial}'
        if trial % 2 == 0:
            on_s, flush_s, written = _cold(True, on_root)
            off_s, _, _ = _cold(False, off_root)
        else:
            off_s, _, _ = _cold(False, off_root)
            on_s, flush_s, written = _cold(True, on_root)
        assert off_s > 0
        apply_ratios.append(on_s / off_s)
        flush_times.append(flush_s)
        assert written >= COLD_FLUSH_MIN_WRITES, written
    apply_median = statistics.median(apply_ratios)
    flush_median = statistics.median(flush_times)
    print(
        f'cold-flush apply ratios {apply_ratios} median {apply_median:.3f} '
        f'flush {flush_times} median {flush_median:.4f}s '
        f'bound {COLD_FLUSH_MAX_S}',
        flush=True,
    )
    assert apply_median < 1.15, (apply_ratios, apply_median)
    assert flush_median < COLD_FLUSH_MAX_S, (flush_times, flush_median)


@pytest.mark.timing
def test_flush_bound_fails_at_half_second_per_write(
        cache_dir, monkeypatch, tmp_path):
    """KR-A P1: 0.5 s injected per BinTools write must miss the flush bound."""
    assert TURBOJET.is_file(), TURBOJET
    real_write = disk_cache_mod._bintools_write

    def _slow_write(shape, path):
        time.sleep(INJECTED_WRITE_SLEEP_S)
        return real_write(shape, path)

    monkeypatch.setattr(disk_cache_mod, '_bintools_write', _slow_write)
    monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'inject'))
    monkeypatch.delenv('KENFORMA_FEATURE_CHECKPOINTS', raising=False)
    drop_pending_checkpoints()
    reset_stats()
    _evaluate(_run_example(TURBOJET))
    n_pending = pending_checkpoints()
    assert n_pending >= COLD_FLUSH_MIN_WRITES, n_pending
    start = time.perf_counter()
    written = flush_pending_checkpoints()
    flush_s = time.perf_counter() - start
    assert written >= COLD_FLUSH_MIN_WRITES, written
    print(
        f'inject-flush {flush_s:.3f}s for {written} writes '
        f'(sleep {INJECTED_WRITE_SLEEP_S}s each) bound {COLD_FLUSH_MAX_S}',
        flush=True,
    )
    assert flush_s >= INJECTED_WRITE_SLEEP_S * written, (flush_s, written)
    assert flush_s >= COLD_FLUSH_MAX_S, (flush_s, COLD_FLUSH_MAX_S)


def _two_coincident_sheets() -> Part:
    """Two 10×10 sheets that share an edge. Knit area is 200 mm²."""
    part = Part(
        name='sheets',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    zero = 0.0 * mm
    ten = 10.0 * mm
    twenty = 20.0 * mm

    @part.sketch(part.XY_plane)
    def left_edge(sk):
        sk.polyline([(zero, zero), (ten, zero)], closed=False, name='left')
        return sk

    part.surface_extrude(left_edge, depth=ten, name='S1')

    @part.sketch(part.XY_plane)
    def right_edge(sk):
        sk.polyline([(ten, zero), (twenty, zero)], closed=False, name='right')
        return sk

    part.surface_extrude(right_edge, depth=ten, name='S2')
    return part


def _box_and_cap(*, with_replace: bool = False) -> Part:
    """10×10×10 Box plus a Cap surface at z=8. replace_face volume is 800."""
    part = Part(
        name='box',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    size = 10.0 * mm
    zero = 0.0 * mm
    z_cap = 8.0 * mm

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(zero, zero), (size, zero), (size, size), (zero, size)],
            name='outline',
        )
        return sk

    part.extrude(outline, depth=size, name='Box')

    @part.sketch(part.XZ_plane)
    def cap_edge(sk):
        sk.polyline([(zero, z_cap), (size, z_cap)], closed=False, name='cap')
        return sk

    part.surface_extrude(cap_edge, depth=size, direction='+Y', name='Cap')
    if with_replace:
        part.replace_face('Box.top', 'Cap', name='Trim')
    return part


def _add_later_pad(part) -> Part:
    """Additive pad after the surface body so Cap/S2 is not the last feature.

    Same XY outline as the 10 mm box, depth 1 mm: it sits inside the
    box and does not change the 800 mm³ replace_face volume.
    """
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane)
    def later_profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='later_outline',
        )
        return sk

    part.extrude(later_profile, depth=1.0 * mm, name='Later')
    return part


def _insert_before(part, node: FeatureNode, before_name: str) -> FeatureNode:
    anchor = part.get_feature(before_name)
    assert anchor is not None, before_name
    return part.insert_feature(node, before=anchor)


def _named_index(part, name: str) -> int:
    node = part.get_feature(name)
    assert node is not None, name
    index = occurrence_of(part, node)
    assert index is not None, name
    return index


def _eval_unposed(part):
    return FeatureEvaluator(part, posed=False).evaluate()


def _is_valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    return bool(BRepCheck_Analyzer(shape).IsValid())


def _area(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.SurfaceProperties(shape, props)
    return float(props.Mass())


def _set_checkpoints(monkeypatch, on: bool) -> None:
    if on:
        monkeypatch.delenv('KENFORMA_FEATURE_CHECKPOINTS', raising=False)
    else:
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '0')


def test_surface_checkpoint_sidecar_lists_live_bodies(cache_dir):
    host = _two_coincident_sheets()
    _eval_unposed(host)
    s1_at = _feature_index(host, 'surface_extrude')
    key = disk_checkpoint_key(host, s1_at)
    assert key is not None
    assert flush_pending_checkpoints() >= 1
    _kbc, sidecar = entry_paths(key, host)
    payload = json.loads(sidecar.read_text(encoding='utf-8'))
    names = [row['name'] for row in payload['surfaces'] if not row.get('none')]
    assert names == ['S1']


@pytest.mark.parametrize('checkpoints', ['1', '0'])
def test_knit_after_checkpoint_resume_sews_200(
        cache_dir, monkeypatch, checkpoints):
    """UI seat repro, kernel-only: evaluate S1/S2, append knit, re-evaluate."""
    _set_checkpoints(monkeypatch, checkpoints == '1')
    host = _two_coincident_sheets()
    _eval_unposed(host)
    host.knit(['S1', 'S2'], name='Knit1')
    reset_stats()
    _compound, shapes = _eval_unposed(host)
    if checkpoints == '1':
        assert last_checkpoint_resume() == _feature_index(host, 'surface_extrude')
        assert checkpoint_hits() == 1
    else:
        assert last_checkpoint_resume() is None
    assert len(shapes) == 1
    shell = shapes[0]
    assert _is_valid(shell)
    assert _area(shell) == pytest.approx(200.0, rel=1e-6)


@pytest.mark.parametrize('checkpoints', ['1', '0'])
def test_replace_face_after_checkpoint_resume_volume_800(
        cache_dir, monkeypatch, checkpoints):
    """Resume past Cap so replace_face must read the restored surface registry."""
    _set_checkpoints(monkeypatch, checkpoints == '1')
    part = _box_and_cap(with_replace=True)
    _eval_unposed(part)
    key = disk_cache_key(part, posed=False)
    kbc, sidecar = entry_paths(key, part)
    assert kbc.is_file() and sidecar.is_file()
    kbc.unlink()
    sidecar.unlink()
    reset_stats()
    _compound, shapes = _eval_unposed(part)
    if checkpoints == '1':
        assert last_checkpoint_resume() == _feature_index(part, 'surface_extrude')
        assert checkpoint_hits() == 1
    else:
        assert last_checkpoint_resume() is None
    assert len(shapes) == 1
    solid = shapes[0]
    assert _is_valid(solid)
    assert _volume(solid) == pytest.approx(800.0, rel=1e-6)


@pytest.mark.parametrize('checkpoints', ['1', '0'])
def test_knit_inserted_before_later_feature_sews_200(
        cache_dir, monkeypatch, checkpoints):
    """S2 is not last: a later pad is on the host, knit is inserted before it."""
    _set_checkpoints(monkeypatch, checkpoints == '1')
    host = _add_later_pad(_two_coincident_sheets())
    _eval_unposed(host)
    _insert_before(host, FeatureNode(
        name='Knit1',
        kind='knit',
        params={
            'surfaces': ['S1', 'S2'],
            'solid': False,
            'tolerance_si': DEFAULT_KNIT_TOLERANCE_SI,
            'body_kind': BODY_KIND_SURFACE,
        },
    ), 'Later')
    reset_stats()
    ev = FeatureEvaluator(host, posed=False)
    _compound, _shapes = ev.evaluate()
    if checkpoints == '1':
        assert last_checkpoint_resume() == _named_index(host, 'S2')
        assert checkpoint_hits() == 1
    else:
        assert last_checkpoint_resume() is None
    shell = ev._surface_bodies.get('Knit1')
    assert shell is not None
    assert _is_valid(shell)
    assert _area(shell) == pytest.approx(200.0, rel=1e-6)


@pytest.mark.parametrize('checkpoints', ['1', '0'])
def test_replace_face_inserted_before_later_feature_volume_800(
        cache_dir, monkeypatch, checkpoints):
    """Cap is not last: insert replace_face(Box.top, Cap) between Cap and Later."""
    _set_checkpoints(monkeypatch, checkpoints == '1')
    host = _add_later_pad(_box_and_cap())
    _eval_unposed(host)
    _insert_before(host, FeatureNode(
        name='ReplaceFace1',
        kind='replace_face',
        params={'face': 'Box.top', 'surface': 'Cap'},
    ), 'Later')
    reset_stats()
    _compound, shapes = _eval_unposed(host)
    if checkpoints == '1':
        assert last_checkpoint_resume() == _named_index(host, 'Cap')
        assert checkpoint_hits() == 1
    else:
        assert last_checkpoint_resume() is None
    assert len(shapes) == 1
    solid = shapes[0]
    assert _is_valid(solid)
    assert _volume(solid) == pytest.approx(800.0, rel=1e-6)


def _box_zed_alpha() -> Part:
    """Box plus two differently sized sheets. Alpha sorts before Zed by name."""
    part = Part(
        name='box',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    size = 10.0 * mm
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(zero, zero), (size, zero), (size, size), (zero, size)],
            name='outline',
        )
        return sk

    part.extrude(outline, depth=size, name='Box')

    @part.sketch(part.XY_plane)
    def zed_edge(sk):
        sk.polyline([(zero, zero), (size, zero)], closed=False, name='zed')
        return sk

    part.surface_extrude(zed_edge, depth=20.0 * mm, name='Zed')

    ox = 30.0 * mm
    aw = 6.0 * mm

    @part.sketch(part.XY_plane)
    def alpha_edge(sk):
        sk.polyline([(ox, zero), (ox + aw, zero)], closed=False, name='alpha')
        return sk

    part.surface_extrude(alpha_edge, depth=12.0 * mm, name='Alpha')
    return part


def _area_centroid(shape):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.SurfaceProperties(shape, props)
    centre = props.CentreOfMass()
    return float(props.Mass()), (
        float(centre.X()), float(centre.Y()), float(centre.Z()),
    )


def _surface_metrics(evaluator) -> dict:
    cache = getattr(evaluator, '_surface_bodies', None) or {}
    return {
        str(name): _area_centroid(shape)
        for name, shape in cache.items()
        if shape is not None
    }


def _seed_metrics(evaluator, names) -> dict:
    found = {}
    for name in names:
        hit = evaluator._lookup_seed(name)
        assert hit is not None and hit[0] is not None, name
        found[name] = _area_centroid(hit[0])
    return found


def _assert_metrics_match(warm, cold, *, abs_=1e-6):
    assert warm.keys() == cold.keys()
    for name in warm:
        w_area, w_c = warm[name]
        c_area, c_c = cold[name]
        assert w_area == pytest.approx(c_area, abs=abs_), (name, w_area, c_area)
        assert w_c[0] == pytest.approx(c_c[0], abs=abs_), (name, w_c, c_c)
        assert w_c[1] == pytest.approx(c_c[1], abs=abs_), (name, w_c, c_c)
        assert w_c[2] == pytest.approx(c_c[2], abs=abs_), (name, w_c, c_c)


def _drop_whole_part(part) -> None:
    key = disk_cache_key(part, posed=False)
    kbc, sidecar = entry_paths(key, part)
    if kbc.is_file():
        kbc.unlink()
    if sidecar.is_file():
        sidecar.unlink()


def _rewrite_checkpoint_sidecar(part, name, mutator) -> Path:
    through = _named_index(part, name)
    key = disk_checkpoint_key(part, through)
    assert key is not None
    kbc, sidecar = entry_paths(key, part)
    payload = json.loads(sidecar.read_text(encoding='utf-8'))
    mutator(payload, kbc)
    sidecar.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + '\n', encoding='utf-8',
    )
    return kbc


def test_distinct_sheet_resume_matches_cold_area_and_centroid(
        cache_dir, monkeypatch, tmp_path):
    """Zed and Alpha differ in size. A name-swap or seed/surface swap misses.

    Knit consumes Zed so Alpha is not last; resume must restore both
    sheets by name before Knit1 runs.
    """
    def _make():
        part = _box_zed_alpha()
        part.knit(['Zed'], name='Knit1')
        return part

    _set_checkpoints(monkeypatch, True)
    warm_part = _make()
    _eval_unposed(warm_part)
    _drop_whole_part(warm_part)
    reset_stats()
    warm_ev = FeatureEvaluator(warm_part, posed=False)
    warm_ev.evaluate()
    assert last_checkpoint_resume() == _named_index(warm_part, 'Alpha')
    assert checkpoint_hits() == 1

    monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '0')
    monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'cold'))
    reset_stats()
    cold_part = _make()
    cold_ev = FeatureEvaluator(cold_part, posed=False)
    cold_ev.evaluate()
    assert last_checkpoint_resume() is None

    warm_surf = _surface_metrics(warm_ev)
    cold_surf = _surface_metrics(cold_ev)
    assert set(warm_surf) == {'Alpha', 'Knit1'}
    _assert_metrics_match(warm_surf, cold_surf)
    seed_names = ('Box', 'Zed', 'Alpha', 'Knit1')
    _assert_metrics_match(
        _seed_metrics(warm_ev, seed_names),
        _seed_metrics(cold_ev, seed_names),
    )
    warm_total = sum(area for area, _c in warm_surf.values())
    cold_total = sum(area for area, _c in cold_surf.values())
    assert warm_total == pytest.approx(cold_total, abs=1e-6)
    assert warm_surf['Alpha'][0] == pytest.approx(72.0, abs=1e-6)
    assert warm_surf['Knit1'][0] == pytest.approx(200.0, abs=1e-6)
    zed_seed = _seed_metrics(warm_ev, ('Zed',))['Zed'][0]
    assert zed_seed == pytest.approx(200.0, abs=1e-6)
    assert zed_seed != pytest.approx(warm_surf['Alpha'][0], abs=1.0)


@pytest.mark.parametrize('kind', ['missing', 'unreadable'])
def test_checkpoint_missing_surface_rebuilds_cold(
        cache_dir, monkeypatch, kind):
    """A missing or unreadable surface entry is a miss, not an exception."""
    _set_checkpoints(monkeypatch, True)
    host = _two_coincident_sheets()
    _eval_unposed(host)
    assert flush_pending_checkpoints() >= 1

    def _missing(payload, _kbc):
        rows = list(payload.get('surfaces') or [])
        rows.append({'name': 'Ghost', 'none': False})
        payload['surfaces'] = rows

    def _unreadable(_payload, kbc):
        kbc.write_bytes(b'not-a-bintools-checkpoint')

    _rewrite_checkpoint_sidecar(
        host, 'S1', _missing if kind == 'missing' else _unreadable)
    _drop_whole_part(host)
    host.knit(['S1', 'S2'], name='Knit1')
    reset_stats()
    _compound, shapes = _eval_unposed(host)
    assert last_checkpoint_resume() is None
    assert len(shapes) == 1
    assert _is_valid(shapes[0])
    assert _area(shapes[0]) == pytest.approx(200.0, rel=1e-6)


def test_v2_sidecar_at_v3_key_is_a_miss_on_current_none(
        cache_dir, monkeypatch):
    """current_none prefixes also reject format 2 at a v3 key."""
    _set_checkpoints(monkeypatch, True)
    host = _two_coincident_sheets()
    _eval_unposed(host)
    assert flush_pending_checkpoints() >= 1

    def _v2(payload, _kbc):
        payload['format'] = 2

    _rewrite_checkpoint_sidecar(host, 'S1', _v2)
    _drop_whole_part(host)
    host.knit(['S1', 'S2'], name='Knit1')
    reset_stats()
    _compound, shapes = _eval_unposed(host)
    assert last_checkpoint_resume() is None
    assert len(shapes) == 1
    assert _is_valid(shapes[0])
    assert _area(shapes[0]) == pytest.approx(200.0, rel=1e-6)
