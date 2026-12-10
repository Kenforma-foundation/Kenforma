"""
scripts/verify_autodim_rules.py
================================
D4.2.b–d verification: run all three deterministic auto-dim rules
on a .kenforma part and print the assembled intents and notes.

This is the end-to-end smoke check before D4.2.e wraps the same
machinery in a real CLI. If anything in the output looks wrong
(missing dimensions, incorrect counts, wrong face IDs), report
before D4.2.e ships.

Usage::

    python scripts/verify_autodim_rules.py examples/bracket.kenforma

For the bracket, expected output is roughly:

    === diametral: 1 intents, 0 notes ===
      4× ⌀9.525 mm cylindrical feature (face: Cut1.wall)
      <suggested_code for DiametralDimension>

    === linear: 1 intents, 2 notes ===
      Z-axis bbox dimension (6.350 mm) between Boss1.bottom and Boss1.top
      <suggested_code for LinearDimension>
      [info] Part has a 152.400 mm X-axis footprint but ...
      [info] Part has a 101.600 mm Y-axis footprint but ...

    === baseline: 3 intents, 0 notes ===
      X-axis hole-pattern position (hole 2 of 4, 38.100 mm from origin Cut1.wall)
      <suggested_code for BaselineDimension level=0>
      X-axis hole-pattern position (hole 3 of 4, 76.200 mm from origin Cut1.wall)
      <suggested_code for BaselineDimension level=1>
      X-axis hole-pattern position (hole 4 of 4, 114.300 mm from origin Cut1.wall)
      <suggested_code for BaselineDimension level=2>

Requires OCC.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

from kenforma.runner import KenformaRunner
from kenforma.drawing.autodim import (
    build_feature_catalog,
    diametral_rule,
    linear_rule,
    baseline_rule,
)


def main():
    if len(sys.argv) != 2:
        print(f'Usage: {sys.argv[0]} <path/to/part.kenforma>', file=sys.stderr)
        sys.exit(2)

    part_path = sys.argv[1]
    if not Path(part_path).is_file():
        print(f'No such file: {part_path}', file=sys.stderr)
        sys.exit(2)

    result = KenformaRunner().run(part_path)
    if not result.success or result.part is None:
        print(f'Failed to load part: {result.errors}', file=sys.stderr)
        sys.exit(1)

    catalog = build_feature_catalog(result.part)
    print(f'Part: {result.part.name}')
    print(f'Catalog summary: {len(catalog.cylinders)} cylinders, '
          f'{len(catalog.linear_edges)} linear edges, '
          f'{len(catalog.hole_patterns)} hole patterns')

    # Stub views for the auto-dim pass. The real CLI (D4.2.e) will
    # introspect the .kendraw's namespace for actual view variable
    # names; here we hard-code two stub views and pretend the user
    # named them 'top' and 'front'.
    top   = SimpleNamespace(projection='top',   pos=(216, 220))
    front = SimpleNamespace(projection='front', pos=(216,  80))
    drawing = SimpleNamespace(views=[top, front])
    view_var_map = {id(top): 'top', id(front): 'front'}

    rules = [
        ('diametral', diametral_rule),
        ('linear',    linear_rule),
        ('baseline',  baseline_rule),
    ]

    for rule_name, rule in rules:
        intents, notes = rule(
            catalog, drawing=drawing, view_var_map=view_var_map,
        )
        print()
        print('=' * 70)
        print(f'=== {rule_name}: {len(intents)} intents, {len(notes)} notes ===')
        print('=' * 70)
        for intent in intents:
            print()
            print(f'  Intent: {intent.rationale}')
            print(f'  view={intent.view_name}, priority={intent.priority}, '
                  f'pos={intent.suggested_pos}')
            print(f'  feature_refs={intent.feature_refs}')
            print('  Suggested code:')
            for line in intent.suggested_code.split('\n'):
                print(f'    {line}')
        for note in notes:
            print()
            print(f'  Note [{note.severity}]: {note.message}')


if __name__ == '__main__':
    main()
