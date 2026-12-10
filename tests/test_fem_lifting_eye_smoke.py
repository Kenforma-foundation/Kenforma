"""
CI smoke for the FEM lifting-eye linear-static slice.

MOOSE is not in hosted CI and is not assumed on the laptop
hardware job either. This file checks the study contract, the
MOOSE input, the Exodus write path, and that the mesh was
consumed from ``examples/lifting_eye.kenforma``. The real
solve is a laptop command in ``fem/README.md``.

Owned by the FEM seat. Pure Python; no marker.
"""

from __future__ import annotations

import importlib.util
import os
import re
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parent.parent
FEM = REPO / 'fem'
STUDY = REPO / 'docs' / 'fem-lifting-eye-linear-static-2026-09-20.md'
STACK = REPO / 'docs' / 'fem-moose-libmesh-2026-09-19.md'
README = FEM / 'README.md'
INPUT = FEM / 'lifting_eye' / 'lifting_eye_linear_static.i'
MESH = FEM / 'lifting_eye' / 'mesh' / 'lifting_eye.msh'
GENERATOR = FEM / 'lifting_eye' / 'mesh' / 'generate_lifting_eye_mesh.py'
MESH_NOTE = FEM / 'lifting_eye' / 'mesh' / 'README.md'
PIPE = FEM / 'pipe_expansion_loop' / 'README.md'
PHASE2 = REPO / 'docs' / 'fem-pipe-expansion-loop-phase2-2026-09-20.md'
EXAMPLE = REPO / 'examples' / 'lifting_eye.kenforma'

CAD_BINDS = (
    'Flange.bottom',
    'mount_face',
    'Bolt1.wall',
    'Bolt2.wall',
    'Bolt3.wall',
    'Bolt4.wall',
    'HoistBore.wall',
    'hoist_bore',
)
SIDESETS = ('mount_face', 'bolt_1', 'bolt_2', 'bolt_3', 'bolt_4', 'hoist_bore')


def _load_generator():
    spec = importlib.util.spec_from_file_location(
        'generate_lifting_eye_mesh', GENERATOR
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_required_files_exist():
    for path in (
        STUDY, STACK, PHASE2, README, INPUT, MESH, GENERATOR, MESH_NOTE, PIPE,
        EXAMPLE,
    ):
        assert path.is_file(), f'missing {path.relative_to(REPO)}'


def test_study_contract_names_the_case():
    text = STUDY.read_text(encoding='utf-8')
    for needle in (
        'SI',
        'steel',
        'mount_face',
        'hoist_bore',
        'bolt_1',
        'Exodus',
        'VisIt',
        '2.10',
        '10',
        'examples/lifting_eye.kenforma',
        'ComputeLinearElasticStress',
        *CAD_BINDS,
    ):
        assert needle in text, f'study contract missing {needle!r}'
    assert 'STATUS.md' in text
    assert 'CalculiX' in text
    assert 'deal.II' in text


def test_example_and_mesh_notes_share_the_cad_binds():
    example = EXAMPLE.read_text(encoding='utf-8')
    notes = MESH_NOTE.read_text(encoding='utf-8')
    deck = INPUT.read_text(encoding='utf-8')
    for needle in CAD_BINDS:
        assert needle in example, f'example missing {needle!r}'
        assert needle in notes, f'mesh notes missing {needle!r}'
    for name in SIDESETS:
        assert name in deck, f'MOOSE input missing boundary {name!r}'
    assert "rename_face('Flange.bottom', 'mount_face')" in example
    assert "rename_face('HoistBore.wall', 'hoist_bore')" in example
    assert "rename_face('Bolt1.wall', 'bolt_1')" in example
    assert "rename_face('Bolt4.wall', 'bolt_4')" in example


def test_moose_input_is_linear_static_solid_mechanics():
    text = INPUT.read_text(encoding='utf-8')
    for needle in (
        'FileMeshGenerator',
        'mesh/lifting_eye.msh',
        'Physics',
        'SolidMechanics',
        'QuasiStatic',
        'strain = SMALL',
        'ComputeIsotropicElasticityTensor',
        'ComputeLinearElasticStress',
        'mount_face',
        'bolt_1',
        'bolt_2',
        'bolt_3',
        'bolt_4',
        'hoist_bore',
        'NeumannBC',
        'type = Steady',
        'exodus = true',
        'file_base = lifting_eye_linear_static',
        'disp_x',
        'disp_y',
        'disp_z',
        'vonmises_stress',
        '2.10e11',
        'examples/lifting_eye.kenforma',
    ):
        assert needle in text, f'MOOSE input missing {needle!r}'
    assert '*ELASTIC' not in text
    assert '*STEP' not in text
    assert 'type = FileMeshGenerator' in text
    assert 'boundary = pad_base' not in text
    assert 'boundary = eye_bore' not in text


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


def test_readme_has_laptop_solve_command():
    text = README.read_text(encoding='utf-8')
    for needle in (
        'conda activate moose',
        'solid_mechanics-opt',
        'lifting_eye_linear_static.i',
        'visit -o lifting_eye_linear_static.e',
        'test_fem_lifting_eye_smoke',
        'mount_face',
        'hoist_bore',
        'MOOSE_DIR',
    ):
        assert needle in text, f'fem README missing {needle!r}'
    assert 'moose-laptop-proof.yml' not in text
    bins = _documented_binary_tokens(text, 'solid_mechanics-opt')
    assert bins, 'fem README missing a solid_mechanics-opt path'
    for token in bins:
        resolved = _path_resolves_under_home_or_repo(token)
        assert resolved.name == 'solid_mechanics-opt'


def test_tracked_decks_and_docs_have_no_literal_home_path():
    for path in (STUDY, README, INPUT, MESH_NOTE):
        _assert_no_literal_home_paths(
            path.read_text(encoding='utf-8'),
            path.relative_to(REPO).as_posix(),
        )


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


def test_committed_mesh_consumes_the_example():
    gen = _load_generator()
    geom = gen.load_example_geometry(EXAMPLE)
    stats = gen.parse_msh(MESH)
    assert stats['n_nodes'] > 100
    assert stats['n_hex'] > 100
    assert stats['physical_names'] >= {'steel', *SIDESETS}
    for name in SIDESETS:
        assert stats['sidesets'][name] > 0, name
    mesh = gen.build_mesh(EXAMPLE)
    xs, ys, zs = zip(*mesh._xyz.values())
    assert min(xs) == 0.0 and abs(max(xs) - geom['pad_w']) < 1e-12
    assert min(ys) == 0.0 and abs(max(ys) - geom['pad_d']) < 1e-12
    assert min(zs) == 0.0
    assert abs(max(zs) - (geom['pad_t'] + geom['eye_h'])) < 1e-12
    for nids in mesh.sidesets['hoist_bore']:
        for nid in nids:
            x, _y, z = mesh._xyz[nid]
            radius = ((x - geom['bore_x']) ** 2 + (z - geom['bore_z']) ** 2) ** 0.5
            assert abs(radius - geom['bore_r']) < 1e-8
    for cx, cy, name in geom['bolts']:
        for nids in mesh.sidesets[name]:
            for nid in nids:
                x, y, _z = mesh._xyz[nid]
                radius = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
                assert abs(radius - geom['hole_r']) < 1e-8


def test_generator_rebuilds_the_committed_mesh(tmp_path):
    gen = _load_generator()
    rebuilt = tmp_path / 'lifting_eye.msh'
    mesh = gen.build_mesh(EXAMPLE)
    gen.write_msh(mesh, rebuilt)
    committed = gen.parse_msh(MESH)
    fresh = gen.parse_msh(rebuilt)
    assert committed == fresh
    assert rebuilt.read_text(encoding='utf-8') == MESH.read_text(encoding='utf-8')


def test_pipe_expansion_loop_phase2_is_implemented():
    target = PHASE2.read_text(encoding='utf-8')
    pointer = PIPE.read_text(encoding='utf-8')
    for needle in (
        'examples/pipe_expansion_loop.kenforma',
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
    ):
        assert needle in target, f'phase-2 contract missing {needle!r}'
    assert 'Outline only' not in target
    assert 'docs/fem-pipe-expansion-loop-phase2-2026-09-20.md' in pointer
    assert 'Path A' in pointer and 'Path B' in pointer
    assert (FEM / 'pipe_expansion_loop' / 'path_a_shell_linear_static.i').is_file()
    assert (FEM / 'pipe_expansion_loop' / 'path_b_solid_thermal.i').is_file()
