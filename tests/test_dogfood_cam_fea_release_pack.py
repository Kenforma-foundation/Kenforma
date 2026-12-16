"""Wave 11A Item 4: End-to-End Billet CAM + Coupled FEA + Release-Gate Pack Dogfood."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
HOUSING_KENFORMA = REPO_ROOT / 'tests' / 'fixtures' / 'dogfood_cast_cnc_housing.kenforma'
HOUSING_KENDRAW = REPO_ROOT / 'tests' / 'fixtures' / 'dogfood_cast_cnc_housing.kendraw'

ANALYZE_MODES = ('cnc_cycle', 'bolted_joint', 'fracture', 'dfm', 'release-gate')


def _run_cli_analyze(mode: str, *, use_occ: bool = False) -> tuple[int, dict]:
    from kenforma.runner import main as cli_main

    argv = ['kenforma', 'analyze', str(HOUSING_KENFORMA), '--mode', mode, '--json']
    if use_occ:
        argv.append('--use-occ')
    buf_out, buf_err = io.StringIO(), io.StringIO()
    old_argv = sys.argv
    sys.argv = argv
    try:
        with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
            rc = cli_main()
    except SystemExit as exc:
        rc = exc.code if isinstance(exc.code, int) else 0
    finally:
        sys.argv = old_argv
    raw = buf_out.getvalue().strip()
    assert raw, f'Empty stdout for mode={mode}, stderr={buf_err.getvalue()!r}'
    return int(rc), json.loads(raw)


def test_dogfood_cam_fea_release_cli_plain():
    assert HOUSING_KENFORMA.is_file()
    assert HOUSING_KENDRAW.is_file()
    for mode in ANALYZE_MODES:
        rc, payload = _run_cli_analyze(mode, use_occ=False)
        assert rc == 0, f'analyze --mode {mode} exited {rc}'
        assert isinstance(payload, dict) and payload


def test_rectangular_housing_bcd_exceeding_min_span_regression():
    """Regression for Bug #1: rectangular housing where BCD > min(dx, dy) must not crash."""
    from kenforma.analysis.geom_engine_bridge import (
        CylindricalHoleInfo,
        LiveBRepFeatures,
        run_geometry_coupled_analysis,
    )

    feats = LiveBRepFeatures(
        part_name='rect_housing',
        material='aluminum_6061',
        is_valid=True,
        volume_mm3=250_000.0,
        surface_area_mm2=55_000.0,
        mass_kg=0.675,
        bbox_size_mm=(120.0, 90.0, 50.0),
        center_of_mass_mm=(0.0, 0.0, 25.0),
        planar_face_count=24,
        cylindrical_face_count=10,
        bolt_holes=(
            CylindricalHoleInfo(diameter_mm=6.6, center_xy_mm=(-44.0, -29.0), radial_offset_mm=52.7),
            CylindricalHoleInfo(diameter_mm=6.6, center_xy_mm=(44.0, -29.0), radial_offset_mm=52.7),
            CylindricalHoleInfo(diameter_mm=6.6, center_xy_mm=(44.0, 29.0), radial_offset_mm=52.7),
            CylindricalHoleInfo(diameter_mm=6.6, center_xy_mm=(-44.0, 29.0), radial_offset_mm=52.7),
        ),
        bolt_circle_diameter_mm=105.4,
        min_wall_thickness_mm=5.0,
    )
    bundle = run_geometry_coupled_analysis(feats)
    assert bundle.flange_result is not None
    assert bundle.fair_passed is True


@pytest.mark.occ
def test_dogfood_cam_fea_release_pack_occ(tmp_path):
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from kenforma.cam.coupled_five_axis_collision import (
        FiveAxisToolSpec,
        ToolPosePoint,
        check_brep_five_axis_collisions,
    )
    from kenforma.drawing import Drawing
    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.runner import KenformaRunner

    # 1. All 5 live OCC CLI analyze modes succeed with real geometric payloads
    results: dict[str, dict] = {}
    for mode in ANALYZE_MODES:
        rc, payload = _run_cli_analyze(mode, use_occ=True)
        assert rc == 0, f'analyze --mode {mode} --use-occ exited {rc}'
        results[mode] = payload

    assert float(results['cnc_cycle']['part_volume_cm3']) > 200.0
    assert float(results['cnc_cycle']['machining_cost_usd']) > 0.0
    assert int(results['bolted_joint']['bolt_count']) >= 2
    assert float(results['fracture']['critical_crack_mm']) > 0.0
    assert results['release-gate']['use_occ'] is True
    assert int(results['release-gate']['checks']) >= 3

    # 2. Direct Part.analyze('release-gate', use_occ=True) + 5-axis holder collision check
    run_res = KenformaRunner().run(str(HOUSING_KENFORMA))
    assert run_res.success and run_res.part is not None
    part = run_res.part

    gate = part.analyze('release-gate', use_occ=True)
    assert gate.total_checks >= 3

    _comp, shapes = FeatureEvaluator(part).evaluate(use_cache=False)
    assert len(shapes) == 1
    solid = shapes[0]

    poses = (
        ToolPosePoint('cavity_center', (0.0, 0.0, 22.0), (0.0, 0.0, 1.0)),
        ToolPosePoint('cavity_wall_pos_x', (48.0, 0.0, 24.0), (0.0, 0.0, 1.0)),
        ToolPosePoint('top_flange_rim', (56.0, 0.0, 52.0), (0.0, 0.0, 1.0)),
    )
    cam_report = check_brep_five_axis_collisions(
        solid,
        poses,
        spec=FiveAxisToolSpec(tool_radius_mm=3.0, flute_length_mm=28.0, holder_radius_mm=16.0),
    )
    assert cam_report.pose_count == 3
    assert len(cam_report.poses) == 3
    assert any(p.collision_free for p in cam_report.poses)

    # 3. STEP export + shop-ready SVG drawing export
    step_path = tmp_path / 'dogfood_release_pack.step'
    step_res = part.export_step(step_path)
    assert step_res.success, step_res.errors
    assert step_path.stat().st_size > 2048
    assert b'ISO-10303-21;' in step_path.read_bytes()

    ns: dict[str, object] = {'__file__': str(HOUSING_KENDRAW)}
    exec(compile(HOUSING_KENDRAW.read_text(encoding='utf-8'), str(HOUSING_KENDRAW), 'exec'), ns)
    drawing = next((v for v in ns.values() if isinstance(v, Drawing)), None)
    assert drawing is not None
    svg_path = tmp_path / 'dogfood_release_pack.svg'
    svg_res = drawing.export(str(svg_path), backend='svg')
    assert svg_path.is_file() and svg_path.stat().st_size > 2048
    assert '<svg' in svg_path.read_text(encoding='utf-8')
    assert len(getattr(svg_res, 'skipped', ()) or ()) == 0
