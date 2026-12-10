"""A .kenforma script can use ``um`` without importing it (#4406 Kernel LOW-1).

``mm``, ``cm`` and ``inch`` are bound in the default namespace of
``execute_kenforma_source``; ``um`` joined ``kenforma.units`` in #4406
and is bound the same way.
"""

from __future__ import annotations

import pytest

from kenforma import units
from kenforma.units import execute_kenforma_source, um


def test_bare_um_runs_without_an_import():
    ns = execute_kenforma_source('x = 5 * um\n')
    assert ns['x'].to('m').magnitude == pytest.approx(5e-6)


def test_um_is_the_same_unit_as_the_import():
    ns = execute_kenforma_source('x = 1 * um\n')
    assert ns['um'] is um


@pytest.mark.parametrize('name', ['mm', 'cm', 'meter', 'inch', 'ft', 'yard', 'um'])
def test_every_exported_length_unit_is_bound(name):
    assert name in units.__all__
    ns = execute_kenforma_source('pass\n')
    assert ns[name] is getattr(units, name)
