"""#4488 follow-ups: catalogue packaging, user parts are not seats, and the
washer refusal is counterbore-only (QA2 7233320801 NIT / LOW K1 / NIT K2).

No OpenCASCADE; pose checks use named-face frames after ``solve``.
"""

from __future__ import annotations

import ast
import fnmatch
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma import fasteners
from tests.test_fasteners_insert import (
    _FLOOR_Z_M, _plane_gap_mm, _plate_assembly,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _package_data():
    tree = ast.parse((REPO_ROOT / 'setup.py').read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == 'package_data':
            return ast.literal_eval(node.value)
    raise AssertionError('setup.py has no package_data')


def test_setup_py_ships_every_catalog_file():
    globs = _package_data().get('kenforma.fasteners', [])
    pkg = REPO_ROOT / 'kenforma' / 'fasteners'
    files = sorted(p.relative_to(pkg).as_posix()
                   for p in (pkg / 'catalog').glob('*.kenforma'))
    assert len(files) == 4
    unshipped = [f for f in files
                 if not any(fnmatch.fnmatch(f, g) for g in globs)]
    assert unshipped == []


def test_a_user_part_concentric_to_the_hole_is_not_a_seat(tmp_path):
    # LOW K1: a non-catalogue instance mated concentric with the hole axis
    # used to become the seat target.
    asm, plate = _plate_assembly(tmp_path)
    other = asm.insert('plate.kenforma', name='other')
    asm.mate_concentric(other.hole_axis('H1'), plate.hole_axis('H1'),
                        name='other_on_h1')
    assert fasteners._previous_fastener_on_hole(asm, plate, 'H1') is None
    screw = asm.insert_fastener(
        'ISO4762', size='M3', length=10, hole=(plate, 'H1'), name='screw')
    other.fixed()
    asm.mate_fixed(other)
    result = asm.solve(backend='sparse')
    assert result.converged, result.message
    assert _plane_gap_mm(screw.face('under_head'),
                         plate.hole_entry_face('H1')) == pytest.approx(
        0.0, abs=1e-6)
    assert float(screw.face('under_head').point_world[2]) == pytest.approx(
        _FLOOR_Z_M, abs=1e-9)


def test_a_catalog_washer_is_still_the_seat(tmp_path):
    asm, plate = _plate_assembly(tmp_path)
    washer = asm.insert_fastener(
        'ISO7092', size='M3', hole=(plate, 'H1'), name='washer')
    assert fasteners._previous_fastener_on_hole(asm, plate, 'H1') is washer


@pytest.mark.parametrize('params', [{}, {'hole_counterbore_dia_si': None}])
def test_a_hole_without_a_counterbore_never_refuses_a_washer(params):
    # NIT K2: only a counterbore bounds the washer.
    node = SimpleNamespace(params=params)
    host = SimpleNamespace(part=SimpleNamespace(get_feature=lambda n: node))
    row = fasteners.resolve('ISO7089', 'M3', None)
    assert fasteners._refuse_washer_wider_than_counterbore(
        row, host, 'H1') is None
