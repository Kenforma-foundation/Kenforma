"""
Linear-static study from any solid part, meshed by StudyMesh.

Plain tests check the MOOSE deck and the pinned refusals. They do not
need OpenCASCADE. ``-m occ`` writes a deck that FileMeshGenerator
consumes from StudyMesh, including the lifting-eye CAD aliases.

The hw-runner solve test finds MOOSE through ``KENFORMA_MOOSE_EXE``
first, then ``PATH``. On ``KF_RUNNER_KIND=laptop`` a missing gmsh or
a missing/unset ``KENFORMA_MOOSE_EXE`` is a hard fail. Off that lane
the same gap is a skip.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.fem import Force, LinearStaticStudy, Pressure, StudyMesh
from kenforma.fem.contract import GMSH_MISSING, MIN_SICN
from kenforma.fem.mesh import read_msh
from kenforma.fem.moose_input import (
    blocks_of_type,
    parse_hit,
    read_postprocessor_csv,
)
from kenforma.fem.study import (
    KENFORMA_MOOSE_EXE,
    find_moose_executable,
    moose_hw_executable,
    read_postprocessor_csv as study_read_csv,
)
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, mm
from tests._fem_hw import (
    GMSH_MISSING as HW_GMSH_MISSING,
    MOOSE_MISSING,
    require_fem_hw,
    require_gmsh,
    require_moose_exe,
    require_occ_and_gmsh,
)


REPO = Path(__file__).resolve().parent.parent
EXAMPLE = REPO / 'examples' / 'filleted_block.kenforma'
LIFTING_EYE = REPO / 'examples' / 'lifting_eye.kenforma'
LIFTING_DECK = REPO / 'fem' / 'lifting_eye' / 'lifting_eye_linear_static.i'

LIFTING_SIDESETS = (
    'mount_face', 'bolt_1', 'bolt_2', 'bolt_3', 'bolt_4', 'hoist_bore',
)

HOIST_FORCE_N = 10000.0


def _filleted_block():
    result = KenformaRunner().run(str(EXAMPLE))
    assert result.errors == [], result.errors
    assert result.part is not None
    return result.part


def _box(size_mm=20.0, name='Block'):
    part = Part(
        name='box',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    size = size_mm * mm

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (size, 0.0 * mm),
            (size, size),
            (0.0 * mm, size),
        ])
        return sk

    part.extrude(profile, depth=size, name=name)
    return part


def _write_allowing_missing_mesher(study, directory):
    try:
        return study.write(directory)
    except RuntimeError as exc:
        message = str(exc)
        assert (
            message == GMSH_MISSING
            or 'pythonocc-core 8' in message
        ), message
        return None


def test_filleted_block_input_has_material_dirichlet_and_pressure(tmp_path):
    part = _filleted_block()
    assert part.named_face('Block.bottom').identifier == 'Block.bottom'
    study = LinearStaticStudy(
        part,
        material='Aluminum 6061-T6',
        fixed=['Block.bottom'],
        loads=[Pressure('Block.top', 1.0)],
    )
    _write_allowing_missing_mesher(study, tmp_path)
    text = (tmp_path / 'linear_static.i').read_text(encoding='utf-8')
    assert 'type = ComputeIsotropicElasticityTensor' in text
    assert 'type = ComputeLinearElasticStress' in text
    assert 'type = DirichletBC' in text
    assert "boundary = 'Block.bottom'" in text
    assert 'type = Pressure' in text
    assert "boundary = 'Block.top'" in text
    assert 'type = FileMeshGenerator' in text
    assert 'file = linear_static.msh' in text
    assert 'type = SideAverageValue' in text

    tree = parse_hit(text)
    elasticity = blocks_of_type(tree, 'ComputeIsotropicElasticityTensor')
    assert len(elasticity) == 1
    assert float(elasticity[0]['youngs_modulus']) == pytest.approx(68.9e9)
    dirichlet = blocks_of_type(tree, 'DirichletBC')
    assert len(dirichlet) == 3
    assert all(block['boundary'] == 'Block.bottom' for block in dirichlet)
    pressures = blocks_of_type(tree, 'Pressure')
    assert len(pressures) == 3
    assert {block['variable'] for block in pressures} == {
        'disp_x', 'disp_y', 'disp_z',
    }
    assert all(block['boundary'] == 'Block.top' for block in pressures)


def test_pressure_on_plus_z_face_emits_all_three_components(tmp_path):
    """Block.top is +z. One Pressure block on disp_x would apply zero load."""
    part = _box()
    study = LinearStaticStudy(
        part,
        fixed=['Block.bottom'],
        loads=[Pressure('Block.top', 1.0)],
    )
    _write_allowing_missing_mesher(study, tmp_path)
    text = (tmp_path / 'linear_static.i').read_text(encoding='utf-8')
    tree = parse_hit(text)
    pressures = blocks_of_type(tree, 'Pressure')
    assert {block['variable'] for block in pressures} == {
        'disp_x', 'disp_y', 'disp_z',
    }
    assert all(block['boundary'] == 'Block.top' for block in pressures)
    assert 'variable = disp_x' in text
    assert 'variable = disp_y' in text
    assert 'variable = disp_z' in text


def test_bare_float_mesh_size_is_refused():
    part = _box()
    with pytest.raises(TypeError) as exc:
        LinearStaticStudy(
            part,
            fixed=['Block.bottom'],
            loads=[Pressure('Block.top', 1.0)],
            mesh_size=6.0,
        )
    assert 'length Quantity' in str(exc.value)
    assert 'mm' in str(exc.value)


def test_alias_is_the_boundary_name_in_the_input(tmp_path):
    part = _box()
    part.rename_face('Block.bottom', 'mount')
    study = LinearStaticStudy(
        part,
        fixed=['mount'],
        loads=[Pressure('Block.top', 1.0)],
    )
    _write_allowing_missing_mesher(study, tmp_path)
    text = (tmp_path / 'linear_static.i').read_text(encoding='utf-8')
    assert "boundary = 'mount'" in text
    assert 'Block.bottom' not in text


def test_missing_face_is_pinned():
    part = _box()
    with pytest.raises(ValueError) as exc:
        LinearStaticStudy(part, fixed=['no-such-face'], loads=[])
    assert str(exc.value) == "No face named 'no-such-face' on this part."


def test_no_fixed_face_is_pinned():
    part = _box()
    with pytest.raises(ValueError) as exc:
        LinearStaticStudy(
            part, fixed=[], loads=[Pressure('Block.top', 1.0)],
        )
    assert str(exc.value) == 'A linear-static study needs at least one fixed face.'


def test_load_on_a_fixed_face_is_pinned():
    part = _box()
    part.rename_face('Block.bottom', 'mount')
    with pytest.raises(ValueError) as exc:
        LinearStaticStudy(
            part,
            fixed=['mount'],
            loads=[Pressure('Block.bottom', 1.0)],
        )
    assert str(exc.value) == (
        "Face 'Block.bottom' is fixed and also carries a load."
    )


def test_non_solid_part_is_pinned():
    part = Part(
        name='empty',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    with pytest.raises(ValueError) as exc:
        LinearStaticStudy(part, fixed=['Block.bottom'], loads=[])
    assert str(exc.value) == 'A linear-static study needs a solid part.'


def test_gmsh_missing_is_pinned(tmp_path, monkeypatch):
    monkeypatch.setattr('kenforma.fem.mesh.require_occ8', lambda: '8.0.1.2')
    monkeypatch.setattr('kenforma.fem.mesh.gmsh_importable', lambda: False)

    def fake_prepare(part, names):
        from kenforma.fem.mesh import Prepared
        return Prepared(
            shape=None, solids=(), groups=(), areas={},
            default_mesh_size=0.001,
        )

    monkeypatch.setattr('kenforma.fem.mesh.prepare', fake_prepare)
    part = _box()
    study = LinearStaticStudy(
        part,
        fixed=['Block.bottom'],
        loads=[Pressure('Block.top', 1.0)],
    )
    with pytest.raises(RuntimeError) as exc:
        study.write(tmp_path)
    assert str(exc.value) == GMSH_MISSING
    text = (tmp_path / 'linear_static.i').read_text(encoding='utf-8')
    assert 'type = DirichletBC' in text
    assert not (tmp_path / 'linear_static.msh').exists()


def test_run_without_moose_names_the_input(tmp_path, monkeypatch):
    def fake_write(self, path):
        from kenforma.fem.mesh import StudyMeshReport
        Path(path).write_text('', encoding='utf-8')
        report = StudyMeshReport(
            path=Path(path),
            format='gmsh22',
            order=2,
            size_m=0.005,
            n_nodes=0,
            n_volume=0,
            sidesets={name: 1 for name in self.boundaries},
            min_sicn=1.0,
            min_scaled_jacobian=1.0,
        )
        self.report = report
        return report

    monkeypatch.setattr('kenforma.fem.mesh.require_occ8', lambda: '8.0.1.2')
    monkeypatch.setattr(StudyMesh, 'write', fake_write)

    def fake_prepare(part, names):
        from kenforma.fem.mesh import Prepared
        return Prepared(
            shape=None, solids=(), groups=(), areas={},
            default_mesh_size=0.001,
        )

    monkeypatch.setattr('kenforma.fem.mesh.prepare', fake_prepare)
    monkeypatch.setattr(
        'kenforma.fem.study.find_moose_executable', lambda: None,
    )
    part = _box()
    study = LinearStaticStudy(
        part,
        fixed=['Block.bottom'],
        loads=[Pressure('Block.top', 1.0)],
    )
    with pytest.raises(RuntimeError) as exc:
        study.run(tmp_path)
    input_path = tmp_path / 'linear_static.i'
    assert str(exc.value) == (
        f'MOOSE is not installed. The input was written to {input_path}.'
    )
    assert input_path.is_file()


def test_moose_hw_path_uses_moose_dir(monkeypatch, tmp_path):
    monkeypatch.setenv('MOOSE_DIR', str(tmp_path / 'moose'))
    path = moose_hw_executable()
    assert path == tmp_path / 'moose' / 'modules' / 'solid_mechanics' / (
        'solid_mechanics-opt'
    )
    monkeypatch.delenv('MOOSE_DIR', raising=False)
    monkeypatch.setattr(
        'kenforma.fem.study.Path.home', lambda: tmp_path / 'home',
    )
    # Re-import the default through the live function: home() is
    # called inside moose_dir, which uses Path.home from pathlib
    # already bound. Check the documented default string instead.
    from kenforma.fem.study import moose_dir
    default = moose_dir()
    assert default.name == 'moose'
    assert default.parent.name == 'projects'


def test_find_moose_executable_prefers_env_over_path(monkeypatch, tmp_path):
    env_bin = tmp_path / 'from-env'
    env_bin.write_text('#!/bin/sh\n', encoding='utf-8')
    env_bin.chmod(0o755)
    path_dir = tmp_path / 'bin'
    path_dir.mkdir()
    path_bin = path_dir / 'solid_mechanics-opt'
    path_bin.write_text('#!/bin/sh\n', encoding='utf-8')
    path_bin.chmod(0o755)
    monkeypatch.setenv(KENFORMA_MOOSE_EXE, str(env_bin))
    monkeypatch.setenv('PATH', str(path_dir))
    monkeypatch.setenv('MOOSE_DIR', str(tmp_path / 'no-moose'))
    assert find_moose_executable() == str(env_bin)


def test_find_moose_executable_falls_back_to_path(monkeypatch, tmp_path):
    path_dir = tmp_path / 'bin'
    path_dir.mkdir()
    path_bin = path_dir / 'solid_mechanics-opt'
    path_bin.write_text('#!/bin/sh\n', encoding='utf-8')
    path_bin.chmod(0o755)
    monkeypatch.delenv(KENFORMA_MOOSE_EXE, raising=False)
    monkeypatch.setenv('PATH', str(path_dir))
    monkeypatch.setenv('MOOSE_DIR', str(tmp_path / 'no-moose'))
    assert find_moose_executable() == str(path_bin)


def test_find_moose_executable_set_but_missing_does_not_use_path(
    monkeypatch, tmp_path,
):
    path_dir = tmp_path / 'bin'
    path_dir.mkdir()
    path_bin = path_dir / 'solid_mechanics-opt'
    path_bin.write_text('#!/bin/sh\n', encoding='utf-8')
    path_bin.chmod(0o755)
    monkeypatch.setenv(KENFORMA_MOOSE_EXE, str(tmp_path / 'gone'))
    monkeypatch.setenv('PATH', str(path_dir))
    monkeypatch.setenv('MOOSE_DIR', str(tmp_path / 'no-moose'))
    assert find_moose_executable() is None


def test_hw_lane_missing_gmsh_is_a_hard_fail(monkeypatch):
    monkeypatch.setenv('KF_RUNNER_KIND', 'laptop')
    monkeypatch.setattr('tests._fem_hw._gmsh_available', lambda: False)
    with pytest.raises(pytest.fail.Exception, match=HW_GMSH_MISSING):
        require_gmsh()


def test_off_hw_missing_gmsh_skips(monkeypatch):
    monkeypatch.delenv('KF_RUNNER_KIND', raising=False)
    monkeypatch.delenv('KENFORMA_FEM_HW', raising=False)
    monkeypatch.setattr('tests._fem_hw._gmsh_available', lambda: False)
    with pytest.raises(pytest.skip.Exception, match=HW_GMSH_MISSING):
        require_gmsh()


def test_fem_hw_flag_missing_gmsh_is_a_hard_fail(monkeypatch):
    monkeypatch.delenv('KF_RUNNER_KIND', raising=False)
    monkeypatch.setenv('KENFORMA_FEM_HW', '1')
    monkeypatch.setattr('tests._fem_hw._gmsh_available', lambda: False)
    with pytest.raises(pytest.fail.Exception, match=HW_GMSH_MISSING):
        require_gmsh()


def test_hw_lane_unset_moose_exe_is_a_hard_fail(monkeypatch):
    monkeypatch.setenv('KF_RUNNER_KIND', 'laptop')
    monkeypatch.delenv(KENFORMA_MOOSE_EXE, raising=False)
    with pytest.raises(pytest.fail.Exception, match=MOOSE_MISSING):
        require_moose_exe()


def test_off_hw_unset_moose_exe_skips(monkeypatch):
    monkeypatch.setenv('KF_RUNNER_KIND', 'ci')
    monkeypatch.delenv(KENFORMA_MOOSE_EXE, raising=False)
    with pytest.raises(pytest.skip.Exception, match=MOOSE_MISSING):
        require_moose_exe()


@pytest.mark.occ
def test_lifting_eye_deck_consumes_studymesh_sidesets(tmp_path):
    require_occ_and_gmsh()
    deck = LIFTING_DECK.read_text(encoding='utf-8')
    for name in LIFTING_SIDESETS:
        assert name in deck
    result = KenformaRunner().run(str(LIFTING_EYE))
    assert result.errors == [], result.errors
    study = LinearStaticStudy(
        result.part,
        material=(210.0e9, 0.30),
        fixed=['mount_face', 'bolt_1', 'bolt_2', 'bolt_3', 'bolt_4'],
        loads=[Force('hoist_bore', (0.0, 0.0, HOIST_FORCE_N))],
        mesh_size=6.0 * mm,
    )
    written = study.write(tmp_path)
    parsed = read_msh(written['mesh'])
    for name in LIFTING_SIDESETS:
        assert parsed['sidesets'].get(name, 0) > 0, name
    text = written['input'].read_text(encoding='utf-8')
    assert "boundary = 'mount_face bolt_1 bolt_2 bolt_3 bolt_4'" in text
    assert "boundary = 'hoist_bore'" in text
    assert 'type = FileMeshGenerator' in text
    assert 'file = linear_static.msh' in text
    assert 'type = NeumannBC' in text
    assert 'type = SideAverageValue' in text
    averages = blocks_of_type(parse_hit(text), 'SideAverageValue')
    assert any(
        block.get('boundary') == 'hoist_bore'
        and block.get('variable') == 'disp_z'
        for block in averages
    )
    report = study.mesh_report
    assert report.min_sicn >= MIN_SICN


@pytest.mark.occ
def test_hw_runner_moose_solve_lifting_eye(tmp_path):
    """MOOSE linear-static on the StudyMesh lifting-eye.

    On the hw lane a missing gmsh or unset ``KENFORMA_MOOSE_EXE``
    is a hard fail. Off that lane the same gap is a skip.

    Displacement bound under 10 kN +Z on ``hoist_bore``, E = 210 GPa:

    * Lug stretch FL/EA: L = 16 mm (bore centre z=22 mm to plate
      top z=6 mm), A = (80−20)×22 mm² = 1.32e-3 m²,
      FL/EA ≈ 10000×0.016/(210e9×1.32e-3) ≈ 5.8e-7 m.
    * Bore bearing ovalisation σ_b·r/E:
      (10 kN / (20×22 mm²))×10 mm / 210 GPa ≈ 1.1e-6 m.

    Expect about 1–2 µm on the load face. Bound is 10× either way:
    ``2e-7 m < load_0_disp_z < 2e-5 m``. Sign is +Z. The part is
    symmetric about x=0 and y=0, so |ux| and |uy| ≪ uz
    (``< 0.1 · u_z``), read from the same CSV columns
    ``load_0_disp_x`` / ``load_0_disp_y`` / ``load_0_disp_z``.
    """
    require_fem_hw(moose=True)
    result = KenformaRunner().run(str(LIFTING_EYE))
    assert result.errors == [], result.errors
    study = LinearStaticStudy(
        result.part,
        material=(210.0e9, 0.30),
        fixed=['mount_face', 'bolt_1', 'bolt_2', 'bolt_3', 'bolt_4'],
        loads=[Force('hoist_bore', (0.0, 0.0, HOIST_FORCE_N))],
        mesh_size=6.0 * mm,
    )
    written = study.run(tmp_path)
    exodus = written.get('exodus')
    if exodus is None or not Path(exodus).is_file():
        matches = list(tmp_path.glob('linear_static*.e'))
        assert matches, f'MOOSE wrote no Exodus file in {tmp_path}'
    csv_path = written.get('csv')
    if csv_path is None or not Path(csv_path).is_file():
        matches = list(tmp_path.glob('linear_static*.csv'))
        assert matches, f'MOOSE wrote no CSV in {tmp_path}'
        csv_path = matches[0]
    vals = read_postprocessor_csv(csv_path, required=('load_0_disp_z',))
    assert vals == study_read_csv(csv_path)
    uz = vals['load_0_disp_z']
    ux = abs(vals['load_0_disp_x'])
    uy = abs(vals['load_0_disp_y'])
    print(
        f'lifting_eye hoist u_z={uz:.6e} m '
        f'u_x={vals["load_0_disp_x"]:.6e} m '
        f'u_y={vals["load_0_disp_y"]:.6e} m'
    )
    assert uz > 0.0, vals
    assert 2.0e-7 < uz < 2.0e-5, vals
    assert ux < 0.1 * uz, vals
    assert uy < 0.1 * uz, vals
