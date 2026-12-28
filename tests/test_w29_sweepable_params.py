"""Tests for Wave 29 PR 1/4: Part.param() sweepable parameters & --param CLI overrides."""

from __future__ import annotations

from pathlib import Path
import sys
import pytest

from kenforma import runner as kf_runner
from kenforma.color import ColorRegistry
from kenforma.parameters import (
    DesignParam,
    param_override_scope,
    parse_param_override,
    parse_param_overrides,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm

PARAM_PART_SRC = """# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='ParamBlock',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

w = part.param('width', 40.0 * mm, bounds=(10.0 * mm, 200.0 * mm), description='Block width')
h = part.param('height', 25.0 * mm, bounds=(5.0 * mm, 100.0 * mm))
depth = part.param('depth', 10.0 * mm, bounds=(2.0 * mm, 80.0 * mm))
ribs = part.param('count', 2, bounds=(1, 10))
angle = part.param('draft_angle', 5.0 * degree, bounds=(0.0 * degree, 45.0 * degree))

@part.sketch(part.XY_plane)
def base_sk(sk):
    sk.polyline([(0.0 * mm, 0.0 * mm), (w, 0.0 * mm), (w, h), (0.0 * mm, h)], name='outline')
    return sk

part.extrude(base_sk, depth=depth, name='Block')
"""


def _invoke_cli(monkeypatch: pytest.MonkeyPatch, argv: list[str], capsys) -> tuple[int, str, str]:
    monkeypatch.setattr(sys, 'argv', ['kenforma'] + argv)
    with pytest.raises(SystemExit) as exc:
        kf_runner.main()
    cap = capsys.readouterr()
    return int(exc.value.code), cap.out, cap.err


def test_parse_param_override_units_and_scalars() -> None:
    assert parse_param_override('boss_r=15mm')[0] == 'boss_r'
    assert parse_param_override('boss_r=15mm')[1].to('mm').magnitude == pytest.approx(15.0)
    assert parse_param_override('w=0.5in')[1].to('mm').magnitude == pytest.approx(12.7)
    assert parse_param_override('angle=45deg')[1].to('degree').magnitude == pytest.approx(45.0)
    assert parse_param_override('count=6') == ('count', 6)
    assert parse_param_override('ratio=0.75') == ('ratio', 0.75)
    assert parse_param_override('shrouded=true') == ('shrouded', True)

    merged = parse_param_overrides(['w=2in', 'count=4'])
    assert merged['w'].to('mm').magnitude == pytest.approx(50.8)
    assert merged['count'] == 4

    with pytest.raises(ValueError, match='KEY=VAL'):
        parse_param_override('missing_equals')
    with pytest.raises(ValueError, match='Unknown unit'):
        parse_param_override('x=10bogusunit')


def test_part_param_defaults_overrides_unit_conversion_and_bounds() -> None:
    p = Part(name='UnitTest', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())
    assert p.param('r', 12.0 * mm, bounds=(5.0 * mm, 50.0 * mm), description='Radius') == 12.0 * mm
    dp = p.design_params()
    assert isinstance(dp['r'], DesignParam)
    assert dp['r'].overridden is False
    assert dp['r'].description == 'Radius'

    with param_override_scope({'r': 1.0 * inch, 'n': 4}):
        p2 = Part(name='Overridden', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())
        val_r = p2.param('r', 12.0 * mm, bounds=(5.0 * mm, 50.0 * mm))
        val_n = p2.param('n', 2, bounds=(1, 8))
        assert val_r.to('mm').magnitude == pytest.approx(25.4)
        assert val_n == 4
        assert p2.design_params()['r'].overridden is True

    # Bounds and unit-compatibility validation
    with param_override_scope({'r': 100.0 * mm}):
        with pytest.raises(ValueError, match='exceeds upper bound'):
            p.param('r', 12.0 * mm, bounds=(5.0 * mm, 50.0 * mm))

    with param_override_scope({'r': 45.0 * degree}):
        with pytest.raises(ValueError, match='incompatible'):
            p.param('r', 12.0 * mm)

    with param_override_scope({'r': 20.0}):
        with pytest.raises(TypeError, match='Pint Quantity'):
            p.param('r', 12.0 * mm)


def test_runner_and_cli_param_overrides_end_to_end(tmp_path: Path, monkeypatch, capsys) -> None:
    src = tmp_path / 'param_block.kenforma'
    src.write_text(PARAM_PART_SRC, encoding='utf-8')

    runner = kf_runner.KenformaRunner()
    res_default = runner.run(str(src))
    assert res_default.success and res_default.part is not None
    assert res_default.part.design_params()['width'].value.to('mm').magnitude == pytest.approx(40.0)

    res_override = runner.run(str(src), params=parse_param_overrides(['width=2in', 'depth=20mm', 'count=5']))
    assert res_override.success and res_override.part is not None
    dp = res_override.part.design_params()
    assert dp['width'].value.to('mm').magnitude == pytest.approx(50.8)
    assert dp['depth'].value.to('mm').magnitude == pytest.approx(20.0)
    assert dp['count'].value == 5
    assert dp['width'].overridden is True

    # CLI check with --param
    code_chk, _, err_chk = _invoke_cli(
        monkeypatch, ['check', str(src), '--param', 'width=80mm', '--param', 'count=4'], capsys
    )
    assert code_chk == 0, err_chk

    # CLI run with --param
    code_run, out_run, err_run = _invoke_cli(
        monkeypatch, ['run', str(src), '--param', 'width=75mm', '--param', 'draft_angle=15deg'], capsys
    )
    assert code_run == 0, err_run
    assert 'ParamBlock' in out_run

    # CLI export with --param
    out_glb = tmp_path / 'param_block.glb'
    code_exp, _, err_exp = _invoke_cli(
        monkeypatch,
        ['export', str(src), '--format', 'glb', '--out', str(out_glb), '--param', 'width=100mm'],
        capsys,
    )
    assert code_exp == 0, err_exp
    assert out_glb.is_file() and out_glb.stat().st_size > 50

    # CLI check fails cleanly with exit 2 on out-of-bounds --param
    code_bad, _, _ = _invoke_cli(
        monkeypatch, ['check', str(src), '--param', 'width=500mm'], capsys
    )
    assert code_bad == 2
