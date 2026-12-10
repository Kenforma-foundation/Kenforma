#!/usr/bin/env python3
"""
Generate real ``.kenforma`` assemblies for the open-scale ladder.

Two families, at caller-chosen sizes (the ladder uses 1k, 10k, 100k, 1M):

  instanced   One sketch-plus-extrude plate, inserted N times on a grid.
              A single FIXED mate anchors instance 0. No junction mates.

  distinct    About N/10 distinct plates. Width, depth and thickness
              vary with the seed so each part's geometry hash differs.
              N instances. Up to two satisfiable mates per free instance:
              concentric on the bolt axis, plus coincident (even index)
              or offset (odd index, authored as ``mate_distance``, which
              is the current spelling of ``MateType.OFFSET``).

The mate graph is the grouped topology in ``scripts/run_benchmark.py``
(sub-assemblies of ``GROUP_SIZE``, each group's first part bolted to a
fixed base, the rest stacked on their predecessor). That generator
builds ``PartInstance(part=None)`` in memory. This one writes the same
junction — concentric plus one face mate — as ``Assembly.insert`` /
``mate_*`` source an author would write, against real parts.

``mate_offset`` still exists but warns on every call. The files call
``mate_distance`` so a million junctions do not flood the run with
deprecation warnings. The constraint kind remains OFFSET.

A third mate per junction is not emitted. ``run_benchmark.py`` dropped
the old ±X register because it contradicted concentric. If the caller
asks for more than two mates per instance, the file records the cap
and the reason. Every ladder size can carry two; the cap is the mate
mix, not N.

Two spellings of the same assembly:

  explicit    One ``insert`` / ``translate`` / ``mate_*`` statement per
              instance. The natural authored form.
  loop        The same calls inside ``for i in range(n)``. Emitted
              beside the explicit file so a 1M source can be timed
              without the file itself being the only cost.

Output goes to a caller-given directory. The default is under the
system temp dir, never the repo. Nothing here is meant to be committed.

Deterministic: the same ``(family, n, seed, mates_per_instance)``
writes byte-identical sources.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import tempfile
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

# Grouped-generator constants. Imported so this file cannot drift from
# the in-memory benchmark it extends.
from run_benchmark import BOLT_RADIUS, GAP, GROUP_SIZE  # noqa: E402

#: Metres. Same deliberate misplacement ``build_synthetic_assembly`` uses
#: (``perturb=0.004``), so the solver has a residual to remove.
PERTURB_M = 0.004

#: Grid pitch for the instanced family. Wider than the largest generated
#: plate (30 mm), so neighbours do not occupy the same volume.
GRID_PITCH_M = 0.040

#: Satisfiable junction mates. See the module docstring.
MAX_MATES_PER_INSTANCE = 2

MATE_CAP_REASON = (
    'A third mate per junction contradicts concentric. '
    'scripts/run_benchmark.py dropped the ±X register because it '
    'pinned a different answer than the coaxial bolt (N=100 had no '
    'solution). The satisfiable mix is concentric plus one face mate '
    '(coincident, or offset via mate_distance). Cap is 2.'
)

INSTANCED_MATE_REASON = (
    'The instanced family is one plate inserted on a grid with a '
    'single FIXED anchor and no junction mates. mates-per-instance '
    'applies to the distinct family.'
)

FAMILIES = ('instanced', 'distinct')
FORMS = ('explicit', 'loop')
LADDER_SIZES = (1_000, 10_000, 100_000, 1_000_000)


def plate_dims_mm(index: int, seed: int) -> tuple[float, float, float]:
    """``(width, depth, thickness)`` in millimetres.

    Closed form of ``(seed, index)``. No PRNG, so the bytes do not
    depend on ``random``'s version. Thickness steps by 0.5 mm over
    2.0–4.0; width and depth step by 1 mm. Neighbouring indices differ
    in at least one of the three, which is what makes the geometry
    hashes differ.
    """
    width = 18.0 + ((seed * 17 + index * 3) % 13)
    depth = 18.0 + ((seed * 13 + index * 5) % 11)
    thick = 2.0 + ((seed * 11 + index * 7) % 5) * 0.5
    return float(width), float(depth), float(thick)


def thickness_m(index: int, seed: int) -> float:
    return plate_dims_mm(index, seed)[2] / 1000.0


def n_distinct_parts(n_instances: int) -> int:
    """About N/10, and at least one."""
    if n_instances < 1:
        raise ValueError(f'n_instances must be >= 1, got {n_instances}')
    return max(1, n_instances // 10)


def mates_applied(family: str, requested: int) -> tuple[int, str | None]:
    """``(mates_per_free_instance, cap_reason or None)``.

    ``requested`` is the caller's junction-mate count. The instanced
    family never grows junction mates. The distinct family stops at
    two, which is the satisfiable mix.
    """
    if family == 'instanced':
        return 0, INSTANCED_MATE_REASON
    if requested < 0:
        raise ValueError(
            f'mates_per_instance must be >= 0, got {requested}')
    if requested > MAX_MATES_PER_INSTANCE:
        return MAX_MATES_PER_INSTANCE, MATE_CAP_REASON
    return requested, None


def _hue(index: int, seed: int) -> float:
    return float((40 + index * 17 + seed * 3) % 360)


def plate_source(name: str, index: int, seed: int) -> str:
    """One real plate: a constrained rectangle, extruded.

    The sketch is the same shape as the flange in
    ``examples/bracket.kenforma`` (four lines, coincident to the
    origin, horizontal / vertical, two lengths) without the hole
    pattern. ``color_hue`` is written in so ``KenformaRunner`` does
    not rewrite the file on open.
    """
    width, depth, thick = plate_dims_mm(index, seed)
    hue = _hue(index, seed)
    return (
        '# Classification: UNCONTROLLED\n'
        '# Generated by scripts/gen_scale_assembly.py\n'
        f'# part={name} index={index} seed={seed}\n'
        '# Do not commit this file.\n'
        'from kenforma.units import UnitSystem, mm\n'
        'from kenforma.part import Part\n'
        '\n'
        "units = UnitSystem('mm', 'degree')\n"
        f'part = Part(name={name!r}, units=units, color_hue={hue:.1f})\n'
        '\n'
        f'W = {width:.4f} * mm\n'
        f'D = {depth:.4f} * mm\n'
        f'T = {thick:.4f} * mm\n'
        '\n'
        '@part.sketch(part.XY_plane)\n'
        'def profile(sk):\n'
        '    A = sk.point(0.0 * mm, 0.0 * mm)\n'
        '    B = sk.point(W, 0.0 * mm)\n'
        '    C = sk.point(W, D)\n'
        '    Dp = sk.point(0.0 * mm, D)\n'
        '    L1 = sk.line(A, B)\n'
        '    L2 = sk.line(B, C)\n'
        '    L3 = sk.line(C, Dp)\n'
        '    L4 = sk.line(Dp, A)\n'
        '    sk.constrain(\n'
        '        sk.coincident(A, sk.origin),\n'
        '        sk.horizontal(L1), sk.horizontal(L3),\n'
        '        sk.vertical(L2), sk.vertical(L4),\n'
        '        sk.length(L1) == W,\n'
        '        sk.length(L2) == D,\n'
        '    )\n'
        '    return sk\n'
        '\n'
        "part.extrude(profile, depth=T, name='Boss')\n"
    )


def _instance_name(i: int) -> str:
    return f'i{i:07d}'


def _part_file_name(index: int) -> str:
    return f'p{index:07d}.kenforma'


def _perturb(i: int, seed: int) -> tuple[float, float, float]:
    phase = i + seed
    return (
        PERTURB_M * math.sin(phase * 0.7),
        PERTURB_M * math.cos(phase * 1.3),
        PERTURB_M * math.sin(phase * 0.31),
    )


def _junction(i: int) -> tuple[int, tuple[float, float]]:
    """Parent index and the bolt point on the parent, metres in XY.

    Same rule as ``build_synthetic_assembly``'s grouped topology.
    Slot 0 of a group bolts to the fixed base, at its own place on
    the base's bolt circle. Every other slot bolts to its predecessor
    at ``(BOLT_RADIUS, 0)``.
    """
    slot = (i - 1) % GROUP_SIZE
    if slot == 0:
        group = (i - 1) // GROUP_SIZE
        theta = 2.0 * math.pi * group / 16.0
        bolt = (BOLT_RADIUS * math.cos(theta), BOLT_RADIUS * math.sin(theta))
        return 0, bolt
    return i - 1, (BOLT_RADIUS, 0.0)


def layout_instanced(n: int) -> list[tuple[float, float, float]]:
    """World translation of each instance origin, metres. No perturb.

    Instance 0 stays at the origin because ``mate_fixed`` resets it
    there. The rest sit on a square grid at ``GRID_PITCH_M``.
    """
    cols = max(1, math.ceil(math.sqrt(n)))
    out = []
    for i in range(n):
        if i == 0:
            out.append((0.0, 0.0, 0.0))
            continue
        col = i % cols
        row = i // cols
        out.append((col * GRID_PITCH_M, row * GRID_PITCH_M, 0.0))
    return out


def layout_distinct(n: int, n_parts: int, seed: int,
                    mates_per: int) -> list[dict]:
    """One record per instance: pose, parent, bolt, face mate kind.

    Poses are the satisfiable stack (coincident or ``GAP``) plus the
    benchmark's deterministic perturb on every free instance. Face
    mates are omitted when ``mates_per`` < 2; concentric is omitted
    when ``mates_per`` < 1. The placement still stacks, so a run with
    fewer mates does not start from an interpenetration.
    """
    unperturbed: list[tuple[float, float, float]] = [(0.0, 0.0, 0.0)]
    rows: list[dict] = []
    for i in range(n):
        part_index = i % n_parts
        if i == 0:
            rows.append({
                'i': 0,
                'part_index': part_index,
                'xyz': (0.0, 0.0, 0.0),
                'parent': None,
                'bolt': None,
                'face': None,
            })
            continue
        parent, bolt = _junction(i)
        px, py, pz = unperturbed[parent]
        parent_part = parent % n_parts
        # Even junctions flush; odd junctions hold GAP. Matches
        # run_benchmark's alternating coincident / distance mates.
        face = None
        extra_z = 0.0
        if mates_per >= 2:
            face = 'coincident' if i % 2 == 0 else 'offset'
            if face == 'offset':
                extra_z = GAP
        else:
            # Still stack flush so the authored placement is a real
            # assembly rather than N copies on one point.
            extra_z = 0.0
        x = px + bolt[0] - BOLT_RADIUS
        y = py + bolt[1] - 0.0
        z = pz + thickness_m(parent_part, seed) + extra_z
        unperturbed.append((x, y, z))
        dx, dy, dz = _perturb(i, seed)
        rows.append({
            'i': i,
            'part_index': part_index,
            'xyz': (x + dx, y + dy, z + dz),
            'parent': parent,
            'bolt': bolt,
            'face': face if mates_per >= 2 else None,
            'concentric': mates_per >= 1,
        })
    return rows


def _mm(metres: float) -> str:
    return f'{(metres * 1000.0):.6f} * mm'


def _header(family: str, form: str, n: int, seed: int,
            mates_per: int, cap_reason: str | None) -> str:
    reason = cap_reason or 'none'
    return (
        '# Classification: UNCONTROLLED\n'
        '# Generated by scripts/gen_scale_assembly.py\n'
        f'# family={family} form={form} n={n} seed={seed} '
        f'mates_per_instance={mates_per}\n'
        f'# mate_cap_reason={reason}\n'
        '# Do not commit this file.\n'
    )


def _assembly_preamble(name: str) -> str:
    return (
        'from kenforma.assembly import Assembly\n'
        'from kenforma.units import UnitSystem, mm, meter\n'
        '\n'
        "units = UnitSystem('mm', 'degree')\n"
        f'assembly = Assembly(name={name!r}, units=units)\n'
        '\n'
    )


def render_instanced_explicit(n: int, seed: int) -> str:
    poses = layout_instanced(n)
    lines = [
        _header('instanced', 'explicit', n, seed, 0, INSTANCED_MATE_REASON),
        _assembly_preamble(f'instanced_{n}'),
    ]
    for i, (x, y, z) in enumerate(poses):
        name = _instance_name(i)
        lines.append(
            f'{name} = assembly.insert('
            f"'plate.kenforma', name={name!r})"
        )
        if i == 0:
            lines.append(f"assembly.mate_fixed({name}, name='anchor')")
        else:
            lines.append(
                f'{name}.translate({_mm(x)}, {_mm(y)}, {_mm(z)})'
            )
    lines.append('')
    return '\n'.join(lines)


def render_instanced_loop(n: int, seed: int) -> str:
    cols = max(1, math.ceil(math.sqrt(n)))
    body = [
        _header('instanced', 'loop', n, seed, 0, INSTANCED_MATE_REASON),
        _assembly_preamble(f'instanced_{n}'),
        f'n = {n}\n'
        f'cols = {cols}\n'
        f'pitch = {GRID_PITCH_M * 1000.0:.6f} * mm\n'
        '\n'
        'for i in range(n):\n'
        '    name = f"i{i:07d}"\n'
        '    inst = assembly.insert(\'plate.kenforma\', name=name)\n'
        '    if i == 0:\n'
        '        assembly.mate_fixed(inst, name=\'anchor\')\n'
        '        continue\n'
        '    col = i % cols\n'
        '    row = i // cols\n'
        '    inst.translate(col * pitch, row * pitch, 0.0 * mm)\n',
    ]
    return ''.join(body)


def _face_mate_lines(child: str, parent: str, face: str, i: int,
                     indent: str = '') -> list[str]:
    if face == 'coincident':
        return [
            f'{indent}assembly.mate_coincident(',
            f"{indent}    {parent}.face('+Z'),",
            f"{indent}    {child}.face('-Z'),",
            f"{indent}    name='flush_{i}',",
            f'{indent})',
        ]
    gap_mm = GAP * 1000.0
    return [
        f'{indent}assembly.mate_distance(',
        f"{indent}    {parent}.face('+Z'),",
        f"{indent}    {child}.face('-Z'),",
        f'{indent}    distance={gap_mm:.6f} * mm,',
        f"{indent}    name='gap_{i}',",
        f'{indent})',
    ]


def render_distinct_explicit(n: int, seed: int, mates_per: int,
                             cap_reason: str | None) -> str:
    n_parts = n_distinct_parts(n)
    rows = layout_distinct(n, n_parts, seed, mates_per)
    lines = [
        _header('distinct', 'explicit', n, seed, mates_per, cap_reason),
        _assembly_preamble(f'distinct_{n}'),
    ]
    for row in rows:
        i = row['i']
        name = _instance_name(i)
        part = _part_file_name(row['part_index'])
        lines.append(
            f"{name} = assembly.insert('parts/{part}', name={name!r})"
        )
        if i == 0:
            lines.append(f"assembly.mate_fixed({name}, name='anchor')")
            continue
        x, y, z = row['xyz']
        lines.append(f'{name}.translate({_mm(x)}, {_mm(y)}, {_mm(z)})')
        parent = _instance_name(row['parent'])
        if mates_per >= 1:
            bx, by = row['bolt']
            lines.append('assembly.mate_concentric(')
            lines.append(
                f"    {parent}.axis('Z', point=({bx:.9f}, {by:.9f}, 0.0)),"
            )
            lines.append(
                f"    {name}.axis('Z', point=({BOLT_RADIUS:.9f}, 0.0, 0.0)),"
            )
            lines.append(f"    name='bolt_{i}',")
            lines.append(')')
        if row['face'] is not None:
            lines.extend(_face_mate_lines(name, parent, row['face'], i))
    lines.append('')
    return '\n'.join(lines)


def render_distinct_loop(n: int, seed: int, mates_per: int,
                         cap_reason: str | None) -> str:
    """A loop an author would write. Poses are computed, not tabulated.

    The arithmetic is the same closed form ``layout_distinct`` uses.
    A test opens both forms at small N and compares instance counts,
    mate counts and the anchor.
    """
    n_parts = n_distinct_parts(n)
    face_block = ''
    if mates_per >= 2:
        face_block = (
            '    if i % 2 == 0:\n'
            '        assembly.mate_coincident(\n'
            "            parent.face('+Z'), inst.face('-Z'),\n"
            "            name=f'flush_{i}',\n"
            '        )\n'
            '    else:\n'
            '        assembly.mate_distance(\n'
            "            parent.face('+Z'), inst.face('-Z'),\n"
            f'            distance={GAP * 1000.0:.6f} * mm,\n'
            "            name=f'gap_{i}',\n"
            '        )\n'
        )
    concentric_block = ''
    if mates_per >= 1:
        concentric_block = (
            '    assembly.mate_concentric(\n'
            "        parent.axis('Z', point=(bolt_x, bolt_y, 0.0)),\n"
            f"        inst.axis('Z', point=({BOLT_RADIUS:.9f}, 0.0, 0.0)),\n"
            "        name=f'bolt_{i}',\n"
            '    )\n'
        )
    return (
        _header('distinct', 'loop', n, seed, mates_per, cap_reason)
        + _assembly_preamble(f'distinct_{n}')
        + 'import math\n'
        '\n'
        f'n = {n}\n'
        f'n_parts = {n_parts}\n'
        f'seed = {seed}\n'
        f'group_size = {GROUP_SIZE}\n'
        f'bolt_radius = {BOLT_RADIUS:.9f}\n'
        f'gap_m = {GAP:.9f}\n'
        f'perturb = {PERTURB_M:.9f}\n'
        f'mates_per = {mates_per}\n'
        '\n'
        'def thickness_m(part_index):\n'
        '    t_mm = 2.0 + ((seed * 11 + part_index * 7) % 5) * 0.5\n'
        '    return t_mm / 1000.0\n'
        '\n'
        'insts = []\n'
        'nominal = [(0.0, 0.0, 0.0)]\n'
        'for i in range(n):\n'
        '    part_index = i % n_parts\n'
        '    name = f"i{i:07d}"\n'
        '    inst = assembly.insert(\n'
        "        f'parts/p{part_index:07d}.kenforma', name=name)\n"
        '    insts.append(inst)\n'
        '    if i == 0:\n'
        "        assembly.mate_fixed(inst, name='anchor')\n"
        '        continue\n'
        '    slot = (i - 1) % group_size\n'
        '    if slot == 0:\n'
        '        parent_i = 0\n'
        '        group = (i - 1) // group_size\n'
        '        theta = 2.0 * math.pi * group / 16.0\n'
        '        bolt_x = bolt_radius * math.cos(theta)\n'
        '        bolt_y = bolt_radius * math.sin(theta)\n'
        '    else:\n'
        '        parent_i = i - 1\n'
        '        bolt_x = bolt_radius\n'
        '        bolt_y = 0.0\n'
        '    px, py, pz = nominal[parent_i]\n'
        '    parent_part = parent_i % n_parts\n'
        '    extra_z = gap_m if (mates_per >= 2 and i % 2 == 1) else 0.0\n'
        '    x = px + bolt_x - bolt_radius\n'
        '    y = py + bolt_y\n'
        '    z = pz + thickness_m(parent_part) + extra_z\n'
        '    nominal.append((x, y, z))\n'
        '    phase = i + seed\n'
        '    inst.translate(\n'
        '        (x + perturb * math.sin(phase * 0.7)) * 1000.0 * mm,\n'
        '        (y + perturb * math.cos(phase * 1.3)) * 1000.0 * mm,\n'
        '        (z + perturb * math.sin(phase * 0.31)) * 1000.0 * mm,\n'
        '    )\n'
        '    parent = insts[parent_i]\n'
        + concentric_block
        + face_block
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _refuse_repo(out: Path) -> None:
    resolved = out.resolve()
    repo = _REPO_ROOT.resolve()
    if resolved == repo or repo in resolved.parents:
        raise SystemExit(
            f'refusing to write generated assemblies inside the repo '
            f'({repo}). Pass a directory outside it.'
        )


def default_output_dir() -> Path:
    return Path(tempfile.gettempdir()) / 'kenforma-open-scale'


def generate(family: str, n: int, out_dir: Path, *,
             seed: int = 0, mates_per_instance: int = 2,
             forms: tuple[str, ...] = FORMS) -> dict:
    """Write one ``(family, n)`` directory. Returns the manifest."""
    if family not in FAMILIES:
        raise ValueError(f'family must be one of {FAMILIES}, got {family!r}')
    if n < 1:
        raise ValueError(f'n must be >= 1, got {n}')
    unknown = [f for f in forms if f not in FORMS]
    if unknown:
        raise ValueError(f'unknown forms {unknown}; choose from {FORMS}')

    _refuse_repo(out_dir)
    applied, cap_reason = mates_applied(family, mates_per_instance)
    dest = out_dir / family / f'n{n}'
    dest.mkdir(parents=True, exist_ok=True)

    if family == 'instanced':
        part_path = dest / 'plate.kenforma'
        part_path.write_text(
            plate_source('scale_plate', 0, seed), encoding='utf-8')
        n_parts = 1
        sources = {
            'explicit': render_instanced_explicit(n, seed),
            'loop': render_instanced_loop(n, seed),
        }
    else:
        n_parts = n_distinct_parts(n)
        parts_dir = dest / 'parts'
        parts_dir.mkdir(exist_ok=True)
        for index in range(n_parts):
            name = f'scale_p{index:07d}'
            (parts_dir / _part_file_name(index)).write_text(
                plate_source(name, index, seed), encoding='utf-8')
        sources = {
            'explicit': render_distinct_explicit(
                n, seed, applied, cap_reason),
            'loop': render_distinct_loop(
                n, seed, applied, cap_reason),
        }

    written = {}
    for form in forms:
        path = dest / f'assembly_{form}.kenforma'
        path.write_text(sources[form], encoding='utf-8')
        written[form] = {
            'path': str(path),
            'bytes': path.stat().st_size,
            'sha256': _sha256(path),
        }

    # Junction mates plus the one FIXED anchor. N=1 is the anchor only.
    if family == 'instanced' or n == 1:
        n_mates = 1
    else:
        n_mates = 1 + applied * (n - 1)

    manifest = {
        'family': family,
        'n_instances': n,
        'n_parts': n_parts,
        'n_mates': n_mates,
        'seed': seed,
        'mates_per_instance_requested': mates_per_instance,
        'mates_per_instance_used': applied,
        'mate_cap_reason': cap_reason,
        'group_size': GROUP_SIZE,
        'forms': written,
        'directory': str(dest),
    }
    manifest_path = dest / 'manifest.json'
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + '\n',
        encoding='utf-8')
    manifest['manifest'] = str(manifest_path)
    return manifest


def generate_many(families, sizes, out_dir: Path, *,
                  seed: int = 0, mates_per_instance: int = 2,
                  forms: tuple[str, ...] = FORMS) -> list[dict]:
    manifests = []
    for family in families:
        for n in sizes:
            manifests.append(generate(
                family, int(n), out_dir, seed=seed,
                mates_per_instance=mates_per_instance, forms=forms,
            ))
    return manifests


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument(
        '--out', type=Path, default=None,
        help='directory to write into (default: '
             '$TMPDIR/kenforma-open-scale). Refuses the repo.')
    parser.add_argument(
        '--family', nargs='+', choices=FAMILIES, default=list(FAMILIES))
    parser.add_argument(
        '--sizes', type=int, nargs='+', default=[1_000, 10_000],
        help='instance counts (default: 1000 10000)')
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument(
        '--mates-per-instance', type=int, default=2,
        help='distinct family only. Above 2 is capped; the manifest '
             'records why.')
    parser.add_argument(
        '--forms', nargs='+', choices=FORMS, default=list(FORMS))
    args = parser.parse_args(argv)
    out = args.out if args.out is not None else default_output_dir()
    manifests = generate_many(
        args.family, args.sizes, out, seed=args.seed,
        mates_per_instance=args.mates_per_instance,
        forms=tuple(args.forms),
    )
    for manifest in manifests:
        print(
            f"{manifest['family']} n={manifest['n_instances']} "
            f"parts={manifest['n_parts']} mates={manifest['n_mates']} "
            f"mates_per={manifest['mates_per_instance_used']} "
            f"-> {manifest['directory']}"
        )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
