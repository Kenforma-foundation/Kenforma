"""Write a synthetic assembly the solver unit can reuse.

Default size is 501 instances and 1001 mates. Every block is a
separate ``Assembly.insert`` of the same file, which is how a bolt
stack is written today: each insert runs the part file again.
``ComponentPattern`` clones are the other spelling, and they share
one Part. This generator does not use them, so a load pays the
per-instance rebuild.

::

    python tests/fixtures/gen_scale_assembly.py --out /tmp/scale
    python tests/fixtures/gen_scale_assembly.py --out /tmp/shapes --shapes 50

``--shapes N`` writes N distinct parts (different radii, one instance
each, every instance ``mate_fixed``). The files are not examples and
are not committed. This branch does not time a cold open of them.
"""

from __future__ import annotations

import argparse
from pathlib import Path

N_PINS = 500
DEPTH_MM = 10.0
# One instance per distinct part. The radii differ so the parts do
# not compile to the same text. 10, 50, 150, 300 is the size ladder.
SHAPE_COUNTS = (10, 50, 150, 300)

_BLOCK = """\
from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='scale_block', units=units, material=Material.steel())

@part.sketch(part.XY_plane)
def profile(sk):
    ctr = sk.point(0.0 * mm, 0.0 * mm, name='ctr')
    sk.circle(ctr, radius=4.0 * mm, name='disk')
    sk.constrain(sk.fixed_point(ctr))
    return sk

part.extrude(profile, depth={depth} * mm, name='Body')
"""

_ASSEMBLY = """\
# Synthetic scale assembly. Each block is its own insert of
# scale_block.kenforma, so the runner rebuilds that part once per
# instance. Poses already satisfy the mates (block -Z on base +Z,
# shared Z axis). The dense solver still runs.

from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm

units = UnitSystem('mm', 'degree')
assembly = Assembly(name='scale_assembly', units=units)

base = assembly.insert('scale_block.kenforma', name='base')
assembly.mate_fixed(base, name='base_fixed')

for i in range({n_pins}):
    block = assembly.insert('scale_block.kenforma', name=f'block_{{i:03d}}')
    block.translate(0.0 * mm, 0.0 * mm, {depth} * mm)
    assembly.mate_concentric(
        base.axis('Z'), block.axis('Z'), name=f'axis_{{i:03d}}')
    assembly.mate_coincident(
        base.face('+Z'), block.face('-Z'), name=f'face_{{i:03d}}')
"""


_SHAPE = """\
from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='shape_{index:03d}', units=units, material=Material.steel())

@part.sketch(part.XY_plane)
def profile(sk):
    ctr = sk.point(0.0 * mm, 0.0 * mm, name='ctr')
    sk.circle(ctr, radius={radius} * mm, name='disk')
    sk.constrain(sk.fixed_point(ctr))
    return sk

part.extrude(profile, depth={depth} * mm, name='Body')
"""

_DISTINCT = """\
# Distinct-shape ladder. One instance per file. Radii differ so the
# compiled text differs.
# Every instance is mate_fixed, so the dense solver has nothing free.

from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm

units = UnitSystem('mm', 'degree')
assembly = Assembly(name='scale_shapes', units=units)

for i in range({n_shapes}):
    inst = assembly.insert(
        f'shape_{{i:03d}}.kenforma', name=f'shape_{{i:03d}}')
    inst.translate((i * 12.0) * mm, 0.0 * mm, 0.0 * mm)
    assembly.mate_fixed(inst, name=f'fix_{{i:03d}}')
"""


def generate_distinct(dest, n_shapes: int) -> dict:
    """Write ``n_shapes`` different parts and an assembly of one each.

    The circle radius steps by 0.05 mm, so two files do not compile
    to the same GLSL. Every instance is ``mate_fixed``.
    """
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    n = int(n_shapes)
    if n < 1:
        raise ValueError('n_shapes must be at least 1')
    parts = []
    for i in range(n):
        radius = f'{2.0 + i * 0.05:.4f}'
        path = dest / f'shape_{i:03d}.kenforma'
        path.write_text(
            _SHAPE.format(index=i, radius=radius, depth=DEPTH_MM),
            encoding='utf-8',
        )
        parts.append(path)
    assembly = dest / 'scale_shapes.kenforma'
    assembly.write_text(
        _DISTINCT.format(n_shapes=n),
        encoding='utf-8',
    )
    return {
        'directory': dest,
        'assembly': assembly,
        'parts': parts,
        'n_shapes': n,
        'n_instances': n,
        'n_mates': n,
    }


def generate(dest, n_pins: int = N_PINS) -> dict:
    """Write the part and the assembly under ``dest``. Return counts."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    block = dest / 'scale_block.kenforma'
    assembly = dest / 'scale_assembly.kenforma'
    block.write_text(_BLOCK.format(depth=DEPTH_MM), encoding='utf-8')
    assembly.write_text(
        _ASSEMBLY.format(n_pins=int(n_pins), depth=DEPTH_MM),
        encoding='utf-8',
    )
    pins = int(n_pins)
    return {
        'directory': dest,
        'block': block,
        'assembly': assembly,
        'n_pins': pins,
        'n_instances': 1 + pins,
        'n_mates': 1 + 2 * pins,
        'n_inserts': 1 + pins,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, help='directory to write')
    parser.add_argument('--pins', type=int, default=N_PINS)
    parser.add_argument(
        '--shapes', type=int, default=0,
        help='write this many distinct parts (one instance each) '
             'instead of the repeated-pin stack')
    args = parser.parse_args(argv)
    if args.shapes:
        info = generate_distinct(args.out, n_shapes=args.shapes)
        print(
            f"wrote {info['assembly']}  "
            f"shapes={info['n_shapes']}  instances={info['n_instances']}  "
            f"mates={info['n_mates']}"
        )
        return 0
    info = generate(args.out, n_pins=args.pins)
    print(
        f"wrote {info['assembly']}  "
        f"instances={info['n_instances']}  mates={info['n_mates']}  "
        f"inserts={info['n_inserts']}"
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
