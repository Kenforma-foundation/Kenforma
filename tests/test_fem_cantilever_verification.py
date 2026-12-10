"""Analytic Timoshenko cantilever verification of the FEM path.

A steel box beam, L = 200 mm, b = h = 20 mm, is fixed on the
x = 0 face (alias ``root``) and loaded by P = 1 kN in −z on the
x = L face (alias ``tip``). The tip-face mean ``u_z`` is a
``SideAverageValue`` postprocessor. Expected value:

    δ = P L³ / (3 E I) + P L / (κ G A)

with κ = 5/6 (rectangle), G = E / (2 (1 + ν)), I = b h³ / 12.
Pins: |err| ≤ 2 % at 5 mm; |err(5 mm)| < |err(10 mm)| and the
meshes differ; sign negative; |u_x| and |u_y| < 1 % of |u_z|.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.fem import Force, LinearStaticStudy
from kenforma.fem.moose_input import (
    blocks_of_type,
    parse_hit,
    read_postprocessor_csv,
    render_input,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm
from tests._fem_hw import require_fem_hw


L_MM = 200.0
B_MM = 20.0
H_MM = 20.0
E_PA = 210.0e9
NU = 0.30
P_N = 1000.0
KAPPA = 5.0 / 6.0
REL_TOL_5MM = 0.02

_SOLVES: dict[float, dict] = {}


def timoshenko_tip_uz(
    *,
    p_n: float = P_N,
    length_m: float = L_MM * 1.0e-3,
    width_m: float = B_MM * 1.0e-3,
    height_m: float = H_MM * 1.0e-3,
    youngs: float = E_PA,
    nu: float = NU,
    kappa: float = KAPPA,
) -> float:
    """Tip u_z (metres). Load is −z, so the value is negative."""
    area = width_m * height_m
    inertia = width_m * height_m ** 3 / 12.0
    shear = youngs / (2.0 * (1.0 + nu))
    bending = p_n * length_m ** 3 / (3.0 * youngs * inertia)
    shear_defl = p_n * length_m / (kappa * shear * area)
    return -(bending + shear_defl)


def _beam():
    part = Part(
        name='cantilever',
        units=UnitSystem('mm', 'degree'),
        material=Material.steel(),
    )
    width = B_MM * mm
    height = H_MM * mm
    length = L_MM * mm
    zero = 0.0 * mm

    @part.sketch(part.YZ_plane)
    def section(sk):
        sk.polyline(
            [
                (zero, zero),
                (width, zero),
                (width, height),
                (zero, height),
            ],
            name='section',
        )
        return sk

    part.extrude(section, depth=length, direction='+X', name='Beam')
    part.rename_face('Beam.bottom', 'root')
    part.rename_face('Beam.top', 'tip')
    return part


def _study(part, mesh_mm):
    return LinearStaticStudy(
        part,
        material=(E_PA, NU),
        fixed=['root'],
        loads=[Force('tip', (0.0, 0.0, -P_N))],
        mesh_size=mesh_mm * mm,
        element_order=2,
    )


def _csv_from_written(written, directory):
    csv_path = written.get('csv')
    if csv_path is None or not Path(csv_path).is_file():
        matches = list(Path(directory).glob('linear_static*.csv'))
        assert matches, f'MOOSE wrote no CSV in {directory}'
        csv_path = matches[0]
    return csv_path


def _pin_tip_side_average(input_path):
    """The study's own deck, not a hand-built string that also
    matches NeumannBC ``boundary = 'tip'``."""
    tree = parse_hit(Path(input_path).read_text(encoding='utf-8'))
    block = tree['Postprocessors']['load_0_disp_z']
    assert block['type'] == 'SideAverageValue', block
    assert block['variable'] == 'disp_z', block
    assert block['boundary'] == 'tip', block
    return block


def _solve(directory, mesh_mm) -> dict:
    key = float(mesh_mm)
    cached = _SOLVES.get(key)
    if cached is not None:
        return cached
    part = _beam()
    assert part.named_face('root').identifier == 'Beam.bottom'
    assert part.named_face('tip').identifier == 'Beam.top'
    study = _study(part, mesh_mm)
    written = study.run(directory)
    _pin_tip_side_average(written['input'])
    csv_path = _csv_from_written(written, directory)
    vals = read_postprocessor_csv(csv_path, required=('load_0_disp_z',))
    expected = timoshenko_tip_uz()
    uz = vals['load_0_disp_z']
    err = (uz - expected) / expected
    result = {
        'mesh_mm': key,
        'vals': vals,
        'u_x': vals['load_0_disp_x'],
        'u_y': vals['load_0_disp_y'],
        'u_z': uz,
        'expected': expected,
        'error': err,
        'input': written['input'],
        'mesh_size_used': study.mesh_size_used,
        'n_volume': study.mesh_report.n_volume,
    }
    _SOLVES[key] = result
    return result


def test_timoshenko_formula_and_postprocessor_csv(tmp_path):
    expected = timoshenko_tip_uz()
    assert expected < 0.0
    # Euler–Bernoulli P L³/(3 E I) = 9.52381e-4 m; shear adds 7.43e-6 m.
    assert expected == pytest.approx(-9.598095238e-4, rel=1e-9)
    path = tmp_path / 'linear_static.csv'
    path.write_text(
        'time,load_0_disp_x,load_0_disp_y,load_0_disp_z\n'
        '1,1.0e-8,-2.0e-8,-7.40e-5\n',
        encoding='utf-8',
    )
    vals = read_postprocessor_csv(path)
    assert vals['load_0_disp_z'] == pytest.approx(-7.40e-5)
    empty = tmp_path / 'empty.csv'
    empty.write_text('', encoding='utf-8')
    with pytest.raises(ValueError, match='empty'):
        read_postprocessor_csv(empty)
    header_only = tmp_path / 'header.csv'
    header_only.write_text('time,load_0_disp_z\n', encoding='utf-8')
    with pytest.raises(ValueError, match='no data row'):
        read_postprocessor_csv(header_only)


def test_read_postprocessor_csv_uses_the_steady_result_row(tmp_path):
    """MOOSE Steady writes t=0 then the result; last row wins.

    Fails on 1d4e734e if the helper returns ``lines[1]``.
    """
    path = tmp_path / 'steady.csv'
    path.write_text(
        'time,load_0_disp_x,load_0_disp_y,load_0_disp_z\n'
        '0,0,0,0\n'
        '1,1.0e-8,-2.0e-8,-7.40e-5\n',
        encoding='utf-8',
    )
    vals = read_postprocessor_csv(path)
    assert vals['time'] == pytest.approx(1.0)
    assert vals['load_0_disp_z'] == pytest.approx(-7.40e-5)


def test_read_postprocessor_csv_strips_header_cells(tmp_path):
    path = tmp_path / 'spaces.csv'
    path.write_text(
        ' time , load_0_disp_z \n'
        '1, -7.40e-5\n',
        encoding='utf-8',
    )
    vals = read_postprocessor_csv(path)
    assert 'load_0_disp_z' in vals
    assert ' load_0_disp_z ' not in vals
    assert vals['load_0_disp_z'] == pytest.approx(-7.40e-5)


def test_read_postprocessor_csv_required_column_is_named(tmp_path):
    path = tmp_path / 'partial.csv'
    path.write_text(
        'time,load_0_disp_x\n'
        '1,0.0\n',
        encoding='utf-8',
    )
    with pytest.raises(ValueError) as exc:
        read_postprocessor_csv(path, required=('load_0_disp_z',))
    assert str(exc.value) == (
        "postprocessor CSV is missing required column 'load_0_disp_z'."
    )


def test_read_postprocessor_csv_row_length_mismatch_is_named(tmp_path):
    path = tmp_path / 'short.csv'
    path.write_text(
        'time,load_0_disp_z\n'
        '1\n',
        encoding='utf-8',
    )
    with pytest.raises(ValueError) as exc:
        read_postprocessor_csv(path)
    assert str(exc.value) == (
        f'postprocessor CSV row length 1 != header 2 in {path}'
    )


def test_read_postprocessor_csv_nan_cell_is_named(tmp_path):
    path = tmp_path / 'nan.csv'
    path.write_text(
        'time,load_0_disp_z\n'
        '1,nan\n',
        encoding='utf-8',
    )
    with pytest.raises(ValueError) as exc:
        read_postprocessor_csv(path)
    assert str(exc.value) == (
        "postprocessor CSV column 'load_0_disp_z' is not a finite "
        "number ('nan')."
    )


def test_read_postprocessor_csv_refuses_a_missing_file(tmp_path):
    with pytest.raises(OSError):
        read_postprocessor_csv(tmp_path / 'gone.csv')


def test_cantilever_deck_has_side_average_on_tip():
    text = render_input(
        part_name='cantilever',
        youngs_modulus=E_PA,
        poissons_ratio=NU,
        fixed_names=['root'],
        loads=[('traction', 'tip', (0.0, 0.0, -P_N / (B_MM * H_MM * 1.0e-6)))],
        mesh_size_m=5.0e-3,
        element_order=2,
    )
    tree = parse_hit(text)
    block = tree['Postprocessors']['load_0_disp_z']
    assert block['type'] == 'SideAverageValue'
    assert block['variable'] == 'disp_z'
    assert block['boundary'] == 'tip'
    averages = blocks_of_type(tree, 'SideAverageValue')
    assert any(
        item.get('boundary') == 'tip' and item.get('variable') == 'disp_z'
        for item in averages
    )


def _assert_sign_and_laterals(result):
    uz = result['u_z']
    assert uz < 0.0, result
    assert abs(result['u_x']) < 0.01 * abs(uz), result
    assert abs(result['u_y']) < 0.01 * abs(uz), result


def _print_cantilever(result):
    print(
        f"cantilever mesh={result['mesh_mm']:.0f} mm "
        f"u_z={result['u_z']:.6e} m "
        f"expected={result['expected']:.6e} m "
        f"error={100.0 * result['error']:.3f}%"
    )


@pytest.mark.occ
def test_cantilever_timoshenko_10mm(tmp_path):
    require_fem_hw(moose=True)
    result = _solve(tmp_path, 10.0)
    _print_cantilever(result)
    _assert_sign_and_laterals(result)


@pytest.mark.occ
def test_cantilever_timoshenko_5mm(tmp_path):
    require_fem_hw(moose=True)
    result = _solve(tmp_path, 5.0)
    _print_cantilever(result)
    _assert_sign_and_laterals(result)
    assert abs(result['error']) <= REL_TOL_5MM, (
        f"5 mm tip u_z {result['u_z']:.6e} m vs Timoshenko "
        f"{result['expected']:.6e} m "
        f"(error {100.0 * result['error']:.3f}%, pin {100.0 * REL_TOL_5MM:.0f}%)"
    )


@pytest.mark.occ
def test_cantilever_mesh_converges(tmp_path):
    require_fem_hw(moose=True)
    coarse = _solve(tmp_path / 'mesh_10mm', 10.0)
    fine = _solve(tmp_path / 'mesh_5mm', 5.0)
    _print_cantilever(coarse)
    _print_cantilever(fine)
    _assert_sign_and_laterals(coarse)
    _assert_sign_and_laterals(fine)
    assert coarse['mesh_size_used'] == pytest.approx(0.010)
    assert fine['mesh_size_used'] == pytest.approx(0.005)
    assert fine['n_volume'] > coarse['n_volume'], (
        f"fine n_volume={fine['n_volume']} "
        f"coarse n_volume={coarse['n_volume']}"
    )
    assert abs(fine['error']) < abs(coarse['error']), (
        f"|err(5 mm)|={abs(fine['error']):.4e} "
        f">= |err(10 mm)|={abs(coarse['error']):.4e}"
    )
