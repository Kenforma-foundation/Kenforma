"""
CADFS check for G3 (Fillet edge/face) and G8 (Fillet 15-op row).

The parked CADFS Fillet row moves with Fillet (edge / face). This is
not a second fillet project. Lead 2 + Kernel accept the ``or``
reading: setback has its own Later row (roadmap L235). Both Kenforma
cells start with ``shipped`` and list the two-radius limits.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

from tests.test_fillet_two_radius import SETBACK_SENTENCE


REPO = Path(__file__).resolve().parent.parent
MATRIX = REPO / 'docs' / 'competitive-feature-matrix.md'
EXAMPLE = REPO / 'examples' / 'variable_radius_fillet.kenforma'

SHIPPED_CELL = (
    'shipped — two-radius variable (radius=(r0, r1), OCC two-radius '
    'law, one open non-chained named edge between two planar faces) '
    'and multi-point `fillet_variable` (`radii=[(u, r), ...]`, OCC '
    '(u, r) array / radius spline, one named edge); setback not '
    'supported, see the Later row'
)
LATER_ROW = 'Variable/face fillet setbacks'


def _kenforma_cell(table_line: str) -> str:
    cells = [cell.strip() for cell in table_line.strip().strip('|').split('|')]
    # Capability | SW | NX | Fusion | Kenforma | Priority
    return cells[4]


def _matrix_rows():
    feature = None
    cadfs = None
    in_cadfs = False
    for line in MATRIX.read_text(encoding='utf-8').splitlines():
        if 'Model depth cross-check' in line:
            in_cadfs = True
        if not line.startswith('|'):
            continue
        cells = [cell.strip() for cell in line.strip().strip('|').split('|')]
        if not cells:
            continue
        name = cells[0]
        if name == 'Fillet (edge / face)':
            feature = _kenforma_cell(line)
        if in_cadfs and name == 'Fillet':
            cadfs = _kenforma_cell(line)
    return feature, cadfs


def _example_part():
    from kenforma.runner import KenformaRunner
    result = KenformaRunner().run(str(EXAMPLE))
    assert result.errors == []
    assert result.part is not None
    return result.part


class TestCadfsFilletRows:
    def test_g3_feature_cell_is_the_kernel_shipped_text(self):
        feature, _cadfs = _matrix_rows()
        assert feature == SHIPPED_CELL
        assert feature.startswith('shipped')
        assert not feature.lower().startswith('partial')
        assert 'linear' not in feature

    def test_g8_cadfs_cell_is_the_kernel_shipped_text(self):
        _feature, cadfs = _matrix_rows()
        assert cadfs == SHIPPED_CELL
        assert cadfs.startswith('shipped')
        assert not cadfs.lower().startswith('partial')
        assert 'linear' not in cadfs

    def test_setback_typeerror_names_the_later_row(self):
        assert LATER_ROW in SETBACK_SENTENCE

    def test_setback_stays_the_named_typeerror(self):
        part = Part(
            name='h',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane)
        def outline(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)],
                name='p',
            )
            return sk

        part.extrude(outline, depth=20 * mm, name='Box')
        try:
            part.fillet('Box.top.edge_0', radius=1 * mm, setback=1 * mm)
        except TypeError as exc:
            assert str(exc) == SETBACK_SENTENCE
            assert LATER_ROW in str(exc)
        else:
            raise AssertionError('setback= must raise the #2789 TypeError')

    def test_public_two_tuple_authors(self):
        part = Part(
            name='h',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane)
        def outline(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)],
                name='p',
            )
            return sk

        part.extrude(outline, depth=20 * mm, name='Box')
        node = part.fillet(
            'Box.top.edge_0', radius=(1 * mm, 3 * mm), name='VarRail',
        )
        assert node.params['radius_end_si'] == 0.003

    def test_shipped_example_is_the_volume_pin_case(self):
        """Cheap non-matrix proof: the example is the 1→3 mm cube pin."""
        source = EXAMPLE.read_text(encoding='utf-8')
        assert 'radius=(R_START, R_END)' in source
        part = _example_part()
        node = part.get_feature('VarRail')
        assert node.kind == 'fillet'
        assert node.params['selector'] == 'Box.top.edge_0'
        assert node.params['selector_kind'] == 'edge'
        assert node.params['radius_si'] == pytest.approx(0.001)
        assert node.params['radius_end_si'] == pytest.approx(0.003)
        assert 'setback_si' not in node.params


@pytest.mark.occ
def test_shipped_example_volume_reuses_the_occ_pin():
    """CADFS is more than matrix text: same volume pin as OCC test 1.

    Import the OCC file here, not at module load: that file
    ``importorskip``s OCC, and the matrix-cell tests must still
    run on the targeted subset. Volume does not pin law direction.
    """
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from tests.test_fillet_two_radius_occ import (
        PINNED_OCC,
        VOLUME_1_TO_3,
        _evaluate,
        _is_valid,
        _occ_version,
        _volume,
    )

    part = _example_part()
    shape, warnings = _evaluate(part)
    assert warnings == []
    assert _is_valid(shape)
    version = _occ_version()
    if version in PINNED_OCC:
        assert _volume(shape) == pytest.approx(VOLUME_1_TO_3, abs=0.01)
    else:
        assert _volume(shape) == pytest.approx(VOLUME_1_TO_3, rel=1e-5)
