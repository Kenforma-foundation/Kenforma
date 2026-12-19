"""Regression tests for Issue #172: kenforma render FeatureBuildError surfacing & non-origin sweep spine."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.export._step.errors import FeatureBuildError
from kenforma.part import Material, Part
from kenforma.sheet_metal._runner_issue70 import run_render_subcommand
from kenforma.units import UnitSystem, mm


_SIMPLE_BOX_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name="simple_box",
    units=UnitSystem("mm", "degree"),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def BoxSk(sk):
    sk.polyline([(0*mm, 0*mm), (40*mm, 0*mm), (40*mm, 20*mm), (0*mm, 20*mm)], name="o")
    return sk

part.extrude(BoxSk, depth=10*mm, name="Box")
"""

_BROKEN_INTERSECTION_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name="broken_disjoint_intersection",
    units=UnitSystem("mm", "degree"),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def SkA(sk):
    sk.polyline([(0*mm, 0*mm), (20*mm, 0*mm), (20*mm, 20*mm), (0*mm, 20*mm)], name="a")
    return sk

@part.sketch(part.XY_plane)
def SkB(sk):
    sk.polyline([(100*mm, 0*mm), (120*mm, 0*mm), (120*mm, 20*mm), (100*mm, 20*mm)], name="b")
    return sk

a = part.extrude(SkA, depth=10*mm, name="BodyA")
b = part.extrude(SkB, depth=10*mm, name="BodyB")
part.intersection(a, b, name="EmptyIntersect")
"""


def test_render_subcommand_surfaces_feature_build_error_plain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    part_path = tmp_path / "box.kenforma"
    part_path.write_text(_SIMPLE_BOX_SRC, encoding="utf-8")
    metrics_path = tmp_path / "metrics.json"

    def _boom(*_args, **_kwargs):
        raise FeatureBuildError("'BadFeat': synthetic B-Rep failure")

    monkeypatch.setattr("kenforma.export.glb_multimaterial.tessellate_part_occ_mm", _boom)

    class _Args:
        part = str(part_path)
        views = "front_34"
        overlay = None
        out = None
        metrics_json = str(metrics_path)
        mode = "silhouette"
        include_interior_edges = False
        no_tight_crop = False

    rc = run_render_subcommand(_Args())
    assert rc == 1
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False
    assert "BadFeat" in out["error"]
    saved = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert saved["ok"] is False
    assert "BadFeat" in saved["error"]


@pytest.mark.occ
def test_cli_render_exits_nonzero_with_ok_false_on_live_feature_build_error(tmp_path: Path) -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    bad_path = tmp_path / "broken_part.kenforma"
    bad_path.write_text(_BROKEN_INTERSECTION_SRC, encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, "-m", "kenforma.runner", "render", str(bad_path), "--views", "front_34"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1, f"Expected rc=1 on FeatureBuildError, got {proc.returncode}: {proc.stdout}\n{proc.stderr}"
    payload = json.loads(proc.stdout)
    assert payload["ok"] is False
    assert "EmptyIntersect" in payload["error"]


@pytest.mark.occ
def test_non_origin_sweep_spine_aligns_origin_circle_to_spine_start() -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from kenforma.export._step.evaluator import FeatureEvaluator

    part = Part(
        name="control_arm_leg",
        units=UnitSystem("mm", "degree"),
        material=Material.steel(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def SpineSk(sk):
        a = sk.point(-150.0 * mm, 0.0 * mm)
        b = sk.point(0.0 * mm, 320.0 * mm)
        sk.line(a, b)
        return sk

    @part.sketch(part.XZ_plane)
    def ProfSk(sk):
        c = sk.point(0.0 * mm, 0.0 * mm)
        sk.circle(c, 12.0 * mm)
        return sk

    part.sweep(ProfSk, spine=SpineSk, name="FrontLeg")

    ev = FeatureEvaluator(part)
    comp, _shapes = ev.evaluate()
    bb = Bnd_Box()
    brepbndlib.AddOptimal(comp, bb, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bb.Get()

    # Spine runs (-150, 0, 0) -> (0, 320, 0) with R=12 mm tube; must start at X ≈ -150 mm, NOT X = 0 mm
    assert xmin < -145.0, f"Expected sweep to start near X=-150 mm, got xmin={xmin:.2f}"
    assert xmax < 20.0, f"Expected sweep to end near X=0 mm (plus radius), got xmax={xmax:.2f}"
    assert ymin < 5.0 and ymax > 315.0
    assert abs(zmin + 12.0) < 0.5 and abs(zmax - 12.0) < 0.5
    assert not any("off the spine" in w.lower() for w in ev.warnings)
