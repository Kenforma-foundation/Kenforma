"""
tests/test_component_pattern.py
===============================
A pattern of PartInstances builds every copy and names every copy.

Nested *feature* patterns already do this inside a Part (#410). The
assembly-side counterpart — a pattern of components — did not. Four
bolts on a plate were four ``insert`` calls in a loop
(``examples/bolt_stack.kenforma``), because there was nothing else to
call.

This is that call. Instance 0 is the seed and keeps the name it was
inserted under; instances 1..n-1 are ``'<pattern>.instance_<i>'``,
placed by the same grid ``linear_pattern_extent`` / ``linear_pattern_cell``
a feature pattern uses. Placement is a transform, not a new mate kind.

**Builds and names are the same set.** A count of instances that
disagrees with the names is the #302 family, and a name whose
transform is still the seed's is a name for a copy that was never
placed. Both are asserted here against one 2 × 2, which is the grid
the bolt stack asks for by hand today.

The seed is a Part-less PartInstance — enough, because a component
pattern copies a placement, not a solid. Running a .kenforma for the
seed would test ``insert``, which already has its own file.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from kenforma.assembly import Assembly, PartInstance
from kenforma.units import UnitSystem, degree, inch

#: The bolt stack's hole grid, inches: seed at (0.75, 0.75),
#: +X by 4.5, +Y by 2.5.
GRID_IN = {
    'bolt':                (0.75, 0.75, 0.0),
    'Bolts.instance_1':    (5.25, 0.75, 0.0),
    'Bolts.instance_2':    (0.75, 3.25, 0.0),
    'Bolts.instance_3':    (5.25, 3.25, 0.0),
}


def test_pattern_of_part_instances_builds_and_names():
    units = UnitSystem(length=inch, angle=degree)
    assembly = Assembly(name='stack', units=units)
    seed = PartInstance(
        name='bolt',
        source_path=Path('bolt.kenforma'),
        part=None,
        units=units,
    )
    assembly._instances.append(seed)
    seed.translate(0.75 * inch, 0.75 * inch, 0.0 * inch)

    pattern = assembly.pattern_linear(
        seed,
        direction='+X', spacing=4.5 * inch, count=2,
        direction_2='+Y', spacing_2=2.5 * inch, count_2=2,
        name='Bolts',
    )

    by_name = {inst.name: inst for inst in assembly.instances}
    assert set(by_name) == set(GRID_IN)
    assert pattern.instance(0) is seed
    assert assembly.pattern('Bolts') is pattern

    inch_m = 0.0254
    for name, (x, y, z) in GRID_IN.items():
        inst = by_name[name]
        assert inst.part is seed.part, name
        np.testing.assert_allclose(
            inst.transform[:3, 3],
            [x * inch_m, y * inch_m, z * inch_m],
            atol=1e-12,
            err_msg=name,
        )
        assert pattern.instance(
            0 if name == 'bolt' else int(name.rsplit('_', 1)[1])
        ) is inst
