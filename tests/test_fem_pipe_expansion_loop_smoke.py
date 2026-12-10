"""
CI smoke for the FEM pipe expansion-loop phase-2 pair.

MOOSE is not in hosted CI and is not assumed on the laptop
hardware job either. This file checks the study contract, both
MOOSE inputs, both Exodus write paths, and that the meshes were
consumed from ``examples/pipe_expansion_loop.kenforma``. The
real solves are laptop commands in ``fem/README.md``.

Owned by the FEM seat. Pure Python; no marker.
"""

from __future__ import annotations

import importlib.util
import math
import os
import re
import subprocess
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parent.parent
FEM = REPO / 'fem'
STUDY = REPO / 'docs' / 'fem-pipe-expansion-loop-phase2-2026-09-20.md'
STACK = REPO / 'docs' / 'fem-moose-libmesh-2026-09-19.md'
README = FEM / 'README.md'
NOTE = FEM / 'pipe_expansion_loop' / 'README.md'
PATH_A = FEM / 'pipe_expansion_loop' / 'path_a_shell_linear_static.i'
PATH_B = FEM / 'pipe_expansion_loop' / 'path_b_solid_thermal.i'
MESH_DIR = FEM / 'pipe_expansion_loop' / 'mesh'
SHELL_MESH = MESH_DIR / 'pipe_expansion_loop_shell.msh'
SOLID_MESH = MESH_DIR / 'pipe_expansion_loop_solid.msh'
GENERATOR = MESH_DIR / 'generate_pipe_expansion_loop_meshes.py'
MESH_NOTE = MESH_DIR / 'README.md'
EXAMPLE = REPO / 'examples' / 'pipe_expansion_loop.kenforma'
WORKFLOW = REPO / '.github' / 'workflows' / 'moose-laptop-proof.yml'

CAD_BINDS = (
    'Loop.bottom',
    'anchor_inlet',
    'Loop.top',
    'anchor_outlet',
    'Bore.lateral',
    'inner_bore',
    'Loop.lateral',
    'outer_od',
)
ANCHORS = ('anchor_inlet', 'anchor_outlet')
SOLID_SIDESETS = (*ANCHORS, 'inner_bore', 'outer_od')


def _tracked_fem_exodus():
    """Exodus products under fem/ that git is still tracking."""
    proc = subprocess.run(
        ['git', 'ls-files', '--', 'fem'],
        cwd=REPO, capture_output=True, text=True, check=True,
    )
    return [
        line for line in proc.stdout.splitlines()
        if line.endswith('.e') or line.endswith('.exo')
    ]


def _load_generator():
    spec = importlib.util.spec_from_file_location(
        'generate_pipe_expansion_loop_meshes', GENERATOR
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_required_files_exist():
    for path in (
        STUDY, STACK, README, NOTE, PATH_A, PATH_B,
        SHELL_MESH, SOLID_MESH, GENERATOR, MESH_NOTE, EXAMPLE,
    ):
        assert path.is_file(), f'missing {path.relative_to(REPO)}'
    assert not WORKFLOW.is_file(), 'one-shot moose-laptop-proof.yml should be gone'
    assert not (FEM / 'pipe_expansion_loop' / 'OUTLINE.md').is_file()
    # Laptop solves write *.e next to the decks. Those files are
    # gitignored (fem/**/*.e). The invariant is that none are
    # tracked — rglob would go red after a local Path A run.
    assert not _tracked_fem_exodus()


def test_study_contract_names_both_paths():
    text = STUDY.read_text(encoding='utf-8')
    for needle in (
        'SI',
        'steel',
        'Path A',
        'Path B',
        '2D shell',
        'thin-wall',
        '3D solid',
        'conduction',
        'pressure',
        'convective',
        'thermal',
        'rectangular',
        'same',
        'Exodus',
        'VisIt',
        '2.10',
        'examples/pipe_expansion_loop.kenforma',
        'MID_R',
        'WALL',
        'solid_mechanics-opt',
        'combined-opt',
        'HeatConduction',
        'ComputeThermalExpansionEigenstrain',
        'ADDistributedLoadShell',
        'ADStressDivergenceShell',
        *CAD_BINDS,
    ):
        assert needle in text, f'study contract missing {needle!r}'
    assert 'Outline only' not in text
    assert 'STATUS.md' in text
    assert 'CalculiX' in text
    assert 'deal.II' in text


def test_example_and_notes_share_the_cad_binds():
    example = EXAMPLE.read_text(encoding='utf-8')
    notes = MESH_NOTE.read_text(encoding='utf-8')
    study_note = NOTE.read_text(encoding='utf-8')
    for needle in CAD_BINDS:
        assert needle in example, f'example missing {needle!r}'
        assert needle in notes, f'mesh notes missing {needle!r}'
    assert "rename_face('Loop.bottom',  'anchor_inlet')" in example
    assert "rename_face('Loop.top',     'anchor_outlet')" in example
    assert "rename_face('Bore.lateral', 'inner_bore')" in example
    assert "rename_face('Loop.lateral', 'outer_od')" in example
    assert 'Path A' in study_note and 'Path B' in study_note
    assert 'docs/fem-pipe-expansion-loop-phase2-2026-09-20.md' in study_note


def test_path_a_is_shell_linear_static_without_heat():
    text = PATH_A.read_text(encoding='utf-8')
    for needle in (
        'FileMeshGenerator',
        'mesh/pipe_expansion_loop_shell.msh',
        'ADStressDivergenceShell',
        'ADComputeIncrementalShellStrain',
        'ADComputeIsotropicElasticityTensorShell',
        'ADComputeShellStress',
        'ADDistributedLoadShell',
        'project_load_to_normal = true',
        'inner_bore',
        'anchor_inlet',
        'anchor_outlet',
        'thickness = 3.9116e-3',
        'function = 1.0e6',
        'exodus = true',
        'file_base = path_a_shell_linear_static',
        'disp_x',
        'disp_y',
        'disp_z',
        'vonmises_stress',
        '2.10e11',
        'examples/pipe_expansion_loop.kenforma',
        'solid_mechanics-opt',
    ):
        assert needle in text, f'Path A missing {needle!r}'
    for banned in (
        'HeatConduction',
        'ConvectiveHeatFluxBC',
        'ComputeThermalExpansionEigenstrain',
        'HeatConductionMaterial',
        'variable = T',
        '[T]',
        '*ELASTIC',
        '*STEP',
    ):
        assert banned not in text, f'Path A should not contain {banned!r}'


def test_path_b_is_3d_heat_and_thermal_stress():
    text = PATH_B.read_text(encoding='utf-8')
    for needle in (
        'FileMeshGenerator',
        'mesh/pipe_expansion_loop_solid.msh',
        'Physics',
        'SolidMechanics',
        'QuasiStatic',
        'strain = SMALL',
        'ComputeIsotropicElasticityTensor',
        'ComputeLinearElasticStress',
        'ComputeThermalExpansionEigenstrain',
        'HeatConduction',
        'HeatConductionMaterial',
        'ConvectiveHeatFluxBC',
        'eigenstrain_names = thermal_expansion',
        'anchor_inlet',
        'anchor_outlet',
        'inner_bore',
        'outer_od',
        'variable = T',
        'type = Steady',
        'exodus = true',
        'file_base = path_b_solid_thermal',
        'disp_x',
        'disp_y',
        'disp_z',
        'vonmises_stress',
        '2.10e11',
        'combined-opt',
        'examples/pipe_expansion_loop.kenforma',
    ):
        assert needle in text, f'Path B missing {needle!r}'
    for banned in (
        'ADStressDivergenceShell',
        'ADDistributedLoadShell',
        'ADComputeIncrementalShellStrain',
        '*ELASTIC',
        '*STEP',
    ):
        assert banned not in text, f'Path B should not contain {banned!r}'


def _documented_binary_tokens(text: str, binary: str) -> list[str]:
    """Path tokens in a doc that name a MOOSE binary."""
    found = []
    for line in text.splitlines():
        for token in line.replace('\\', ' ').split():
            cleaned = token.strip('`"\'')
            if binary in cleaned and ('/' in cleaned or cleaned.startswith('$')):
                found.append(cleaned)
    return found


#: A committed ``/home/<user>/...`` path. ``$HOME`` and ``$MOOSE_DIR``
#: do not match. The expanded home is not accepted as equivalent.
_LITERAL_HOME = re.compile(r'^/home/[^/$]+/')
_LITERAL_HOME_ANYWHERE = re.compile(r'/home/[^/$\s\'"`]+/')


def _assert_no_literal_home_paths(text: str, where: str) -> None:
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for match in _LITERAL_HOME_ANYWHERE.finditer(line):
            hits.append(f'{where}:{lineno}:{match.group(0)}')
    assert not hits, (
        'repo-tracked FEM decks and docs must not contain a literal '
        f'account home path (/home/<user>/): {hits}'
    )


def _path_resolves_under_home_or_repo(token: str) -> Path:
    """Expand a documented path and require it under $HOME or the repo.

    A literal ``/home/<user>/`` token is refused even when it equals
    the current ``$HOME``. Use ``$HOME`` or ``$MOOSE_DIR``.
    ``${VAR:-default}`` uses the documented default.
    """
    raw = token.strip().strip('`"\'').rstrip('\\').strip()
    assert not _LITERAL_HOME.match(raw), (
        f'{token!r} is a literal /home/<user>/ path; use $HOME or '
        f'$MOOSE_DIR (default $HOME/projects/moose)'
    )
    home = Path(os.environ.get('HOME') or Path.home())
    raw = re.sub(
        r'\$\{[A-Za-z_][A-Za-z0-9_]*:-([^}]*)\}',
        lambda match: match.group(1),
        raw,
    )
    raw = raw.replace('${HOME}', str(home)).replace('$HOME', str(home))
    raw = os.path.expanduser(os.path.expandvars(raw))
    path = Path(raw)
    if not path.is_absolute():
        path = (REPO / path).resolve()
    else:
        path = path.resolve()
    home_resolved = home.resolve()
    repo_resolved = REPO.resolve()
    under_home = path == home_resolved or home_resolved in path.parents
    under_repo = path == repo_resolved or repo_resolved in path.parents
    assert under_home or under_repo, (
        f'{token!r} resolves to {path}, outside $HOME ({home_resolved}) '
        f'and the repo ({repo_resolved})'
    )
    return path


def test_readme_has_laptop_commands_for_both_paths():
    text = README.read_text(encoding='utf-8')
    for needle in (
        'conda activate moose',
        'solid_mechanics-opt',
        'combined-opt',
        'lifting_eye_linear_static.i',
        'path_a_shell_linear_static.i',
        'path_b_solid_thermal.i',
        'test_fem_pipe_expansion_loop_smoke',
        'ncdump',
        'anchor_inlet',
        'inner_bore',
        'MOOSE_DIR',
    ):
        assert needle in text, f'fem README missing {needle!r}'
    assert 'moose-laptop-proof.yml' not in text
    assert 'modules/combined' in text
    assert 'HeatTransferApp' in text or 'HeatConduction' in text
    for binary in ('solid_mechanics-opt', 'combined-opt'):
        bins = _documented_binary_tokens(text, binary)
        assert bins, f'fem README missing a {binary} path'
        for token in bins:
            resolved = _path_resolves_under_home_or_repo(token)
            assert resolved.name == binary


def test_literal_home_path_token_is_refused():
    home = Path(os.environ.get('HOME') or Path.home())
    token = (
        f'{home}/projects/moose/modules/solid_mechanics/solid_mechanics-opt'
    )
    with pytest.raises(AssertionError, match='literal'):
        _path_resolves_under_home_or_repo(token)
    with pytest.raises(AssertionError, match='literal'):
        _assert_no_literal_home_paths(
            f'run {token}\n', 'synthetic',
        )


def test_tracked_decks_and_docs_have_no_literal_home_path():
    visit = REPO / 'docs' / 'fem-visit-smoke-2026-09-20.md'
    for path in (STUDY, README, NOTE, PATH_A, PATH_B, visit):
        _assert_no_literal_home_paths(
            path.read_text(encoding='utf-8'),
            path.relative_to(REPO).as_posix(),
        )


def test_committed_meshes_consume_the_example():
    gen = _load_generator()
    geom = gen.load_example_geometry(EXAMPLE)
    shell_stats = gen.parse_msh(SHELL_MESH)
    solid_stats = gen.parse_msh(SOLID_MESH)
    assert shell_stats['n_nodes'] > 50
    assert shell_stats['n_quad'] > 50
    assert shell_stats['n_hex'] == 0
    assert shell_stats['physical_names'] >= {'steel', *ANCHORS}
    assert shell_stats['blocks']['steel'] == shell_stats['n_quad']
    for name in ANCHORS:
        assert shell_stats['sidesets'][name] > 0, name
    assert 'inner_bore' not in shell_stats['sidesets']

    assert solid_stats['n_nodes'] > 100
    assert solid_stats['n_hex'] > 100
    assert solid_stats['physical_names'] >= {'steel', *SOLID_SIDESETS}
    assert solid_stats['blocks']['steel'] == solid_stats['n_hex']
    for name in SOLID_SIDESETS:
        assert solid_stats['sidesets'][name] > 0, name

    shell = gen.build_shell_mesh(EXAMPLE)
    solid = gen.build_solid_mesh(EXAMPLE)
    loop = geom['path']
    inlet_x = -geom['stub']
    outlet_x = 4.0 * geom['bend_r'] + geom['cross'] + geom['stub']
    for nid, (x, y, z) in shell._xyz.items():
        assert abs(gen.tube_radius(x, y, z, loop) - geom['mid_r']) < 1e-8
    for nids in shell.sidesets['anchor_inlet']:
        for nid in nids:
            x, y, z = shell._xyz[nid]
            # Inlet flange is YZ at x = −STUB (tangent +X, same run axis).
            assert abs(x - inlet_x) < 1e-8
            assert abs(math.hypot(y, z) - geom['mid_r']) < 1e-8
    for nids in shell.sidesets['anchor_outlet']:
        for nid in nids:
            x, y, z = shell._xyz[nid]
            assert abs(x - outlet_x) < 1e-8
            assert abs(math.hypot(y, z) - geom['mid_r']) < 1e-8

    for nids in solid.sidesets['inner_bore']:
        for nid in nids:
            x, y, z = solid._xyz[nid]
            assert abs(gen.tube_radius(x, y, z, loop) - geom['r_inner']) < 1e-8
    for nids in solid.sidesets['outer_od']:
        for nid in nids:
            x, y, z = solid._xyz[nid]
            assert abs(gen.tube_radius(x, y, z, loop) - geom['r_outer']) < 1e-8

    mid = {
        (round(x, 9), round(y, 9), round(z, 9))
        for x, y, z in shell._xyz.values()
    }
    solid_mid = {
        (round(x, 9), round(y, 9), round(z, 9))
        for x, y, z in solid._xyz.values()
        if abs(gen.tube_radius(x, y, z, loop) - geom['mid_r']) < 1e-8
    }
    assert mid == solid_mid
    assert abs(geom['wall'] - 0.154 * 0.0254) < 1e-12
    assert abs(geom['bend_r'] - 3.0 * 0.0254) < 1e-12
    assert abs(geom['stub'] - 4.0 * 0.0254) < 1e-12
    assert abs(geom['out'] - 8.0 * 0.0254) < 1e-12
    assert abs(geom['cross'] - 12.0 * 0.0254) < 1e-12
    assert len(loop.lengths) == 9
    assert abs(geom['mid_r'] - (geom['od'] + geom['id']) / 4.0) < 1e-12
    assert math.isclose(geom['od'] / geom['id'], 2.375 / 2.067, rel_tol=1e-9)


def test_generator_rebuilds_both_committed_meshes(tmp_path):
    gen = _load_generator()
    shell_out = tmp_path / 'shell.msh'
    solid_out = tmp_path / 'solid.msh'
    gen.write_shell_msh(gen.build_shell_mesh(EXAMPLE), shell_out)
    gen.write_solid_msh(gen.build_solid_mesh(EXAMPLE), solid_out)
    assert gen.parse_msh(SHELL_MESH) == gen.parse_msh(shell_out)
    assert gen.parse_msh(SOLID_MESH) == gen.parse_msh(solid_out)
    assert shell_out.read_text(encoding='utf-8') == SHELL_MESH.read_text(encoding='utf-8')
    assert solid_out.read_text(encoding='utf-8') == SOLID_MESH.read_text(encoding='utf-8')
