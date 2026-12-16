"""Dogfood 2: Cast + CNC-Machined Housing + Shop-Ready Drawing E2E tests."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import re

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
HOUSING_KENFORMA = REPO_ROOT / 'tests' / 'fixtures' / 'dogfood_cast_cnc_housing.kenforma'
HOUSING_KENDRAW = REPO_ROOT / 'tests' / 'fixtures' / 'dogfood_cast_cnc_housing.kendraw'


def test_dogfood_housing_check_and_run_plain():
    from kenforma.runner import KenformaRunner, kenforma_check

    assert HOUSING_KENFORMA.is_file()
    assert HOUSING_KENDRAW.is_file()
    rc = kenforma_check([str(HOUSING_KENFORMA)])
    assert rc in (0, 1), f'kenforma check failed with exit code {rc}'

    res = KenformaRunner().run(str(HOUSING_KENFORMA))
    assert res.success, f'Run errors: {res.errors}'
    assert res.part is not None
    kinds = {f.kind for f in res.part._features}
    for expected in (
        'extrude', 'draft', 'fillet', 'fillet_variable', 'shell',
        'pattern_linear', 'mounting_boss', 'revolve',
    ):
        assert expected in kinds, f'Missing feature kind {expected!r}'


def test_dogfood_housing_analyze_modes_plain():
    from kenforma.runner import KenformaRunner

    res = KenformaRunner().run(str(HOUSING_KENFORMA))
    assert res.success and res.part is not None, res.errors
    part = res.part
    for mode in ('dfm', 'cnc_cycle', 'bolted_joint', 'release-gate'):
        out = part.analyze(mode, use_occ=False)
        assert out is not None, f'Part.analyze({mode!r}) returned None'


@pytest.mark.occ
def test_dogfood_housing_occ_brep_step_and_parametric_edit(tmp_path):
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer

    from kenforma.export import export_step
    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.runner import KenformaRunner

    def _eval_volume_and_check(path: Path) -> tuple[float, object]:
        res = KenformaRunner().run(str(path))
        assert res.success and res.part is not None, res.errors
        ev = FeatureEvaluator(res.part)
        _comp, shapes = ev.evaluate(use_cache=False)
        assert len(shapes) == 1
        solid = shapes[0]
        assert BRepCheck_Analyzer(solid).IsValid()
        fb = ShapeAnalysis_FreeBounds(solid)
        free_edges = 0
        for wc in (fb.GetOpenWires(), fb.GetClosedWires()):
            exp = TopExp_Explorer(wc, TopAbs_EDGE)
            while exp.More():
                free_edges += 1
                exp.Next()
        assert free_edges == 0, f'Expected 0 free edges, found {free_edges}'
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        return float(props.Mass()), res.part

    vol_base, part_base = _eval_volume_and_check(HOUSING_KENFORMA)
    assert vol_base > 100_000.0

    # Export STEP
    step_path = tmp_path / 'dogfood_housing.step'
    step_res = export_step(part_base, str(step_path))
    assert step_res.success, step_res.errors
    assert step_path.is_file() and step_path.stat().st_size > 2048
    assert b'ISO-10303-21;' in step_path.read_bytes()

    # Upstream parametric edit: mutate housing_width +10% (120 mm -> 132 mm)
    src = HOUSING_KENFORMA.read_text(encoding='utf-8')
    edited_src = re.sub(
        r'housing_width\s*=\s*120\.0\s*\*\s*mm',
        'housing_width = 132.0 * mm',
        src,
        count=1,
    )
    assert edited_src != src
    edited_file = tmp_path / 'dogfood_housing_wider.kenforma'
    edited_file.write_text(edited_src, encoding='utf-8')

    vol_wider, _part_wider = _eval_volume_and_check(edited_file)
    assert vol_wider > vol_base * 1.05


@pytest.mark.occ
def test_dogfood_housing_drawing_svg_and_pdf(tmp_path):
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from kenforma.drawing import Drawing

    ns: dict[str, object] = {'__file__': str(HOUSING_KENDRAW)}
    exec(compile(HOUSING_KENDRAW.read_text(encoding='utf-8'), str(HOUSING_KENDRAW), 'exec'), ns)
    drawing = next((v for v in ns.values() if isinstance(v, Drawing)), None)
    assert drawing is not None

    svg_path = tmp_path / 'dogfood_housing.svg'
    svg_res = drawing.export(str(svg_path), backend='svg')
    assert svg_path.is_file() and svg_path.stat().st_size > 2048
    svg_text = svg_path.read_text(encoding='utf-8')
    assert '<svg' in svg_text and ('<path' in svg_text or '<line' in svg_text)
    skipped = getattr(svg_res, 'skipped', ()) or ()
    assert len(skipped) == 0, f'Drawing skipped annotations: {skipped}'

    if importlib.util.find_spec('reportlab') is not None:
        pdf_path = tmp_path / 'dogfood_housing.pdf'
        drawing.export(str(pdf_path), backend='pdf')
        assert pdf_path.is_file() and pdf_path.read_bytes().startswith(b'%PDF')


@pytest.mark.occ
def test_dogfood_regression_fillet_before_shell_opening():
    """Regression for Dogfood Bug #2: fillet on face before shell opens it."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    from kenforma.color import ColorRegistry
    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    part = Part(
        name='fillet_before_shell',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    z = 0.0 * mm

    @part.sketch(part.XY_plane)
    def box_sk(sk):
        sk.polyline([(z, z), (50.0 * mm, z), (50.0 * mm, 50.0 * mm), (z, 50.0 * mm)], name='b')
        return sk

    part.extrude(box_sk, depth=30.0 * mm, name='Box')
    part.fillet(part.named_face('Box.top'), radius=3.0 * mm, name='TopRound')

    @part.sketch(part.plane_from_face('Box.top'))
    def trim_sk(sk):
        sk.polyline(
            [(-5.0 * mm, -5.0 * mm), (55.0 * mm, -5.0 * mm), (55.0 * mm, 55.0 * mm), (-5.0 * mm, 55.0 * mm)],
            name='t',
        )
        return sk

    part.cut_extrude(trim_sk, depth=4.0 * mm, name='TopTrim')

    ev = FeatureEvaluator(part)
    _comp, shapes = ev.evaluate(use_cache=False)
    assert len(shapes) == 1
    assert BRepCheck_Analyzer(shapes[0]).IsValid()
