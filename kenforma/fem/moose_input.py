"""MOOSE input for one linear-static solid study, and a HIT reader.

The deck matches the lifting-eye physics: small-strain
``Physics/SolidMechanics/QuasiStatic``, isotropic linear elasticity,
and a steady Newton solve. SI numbers. MOOSE itself is unitless.

In-app fringe plots are out of scope. ``[Outputs]`` writes Exodus
for VisIt and a CSV of the load-face displacement averages.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional, Union


#: Room-temperature isotropic constants this seat will quote to MOOSE.
#: Pascals and dimensionless. Not a materials database: the names are
#: the ``Material`` presets a part already carries, plus an explicit
#: ``(E, nu)`` pair on the study.
#:
#: Aluminum 6061-T6 is the API default: E = 68.9 GPa, nu = 0.33.
CATALOG = {
    'Aluminum 6061-T6': (68.9e9, 0.33),
    'Steel 4130': (205.0e9, 0.29),
    'Ti-6Al-4V': (113.8e9, 0.342),
    'Inconel 718': (200.0e9, 0.29),
}

INPUT_FILENAME = 'linear_static.i'
MESH_FILENAME = 'linear_static.msh'

MaterialSpec = Union[str, tuple]


def resolve_material(material: MaterialSpec) -> tuple[float, float]:
    """``(youngs_modulus_Pa, poissons_ratio)`` from a catalog name,
    a ``Material`` (matched on ``.name``), or ``(E, nu)``.
    """
    if isinstance(material, tuple):
        if len(material) != 2:
            raise ValueError(
                'material=(E, nu) needs two numbers: '
                "Young's modulus in pascals, then Poisson's ratio."
            )
        youngs, nu = float(material[0]), float(material[1])
        _check_elastic(youngs, nu)
        return youngs, nu

    name = material
    if not isinstance(name, str):
        looked = getattr(material, 'name', None)
        if isinstance(looked, str):
            name = looked
        else:
            raise ValueError(
                'material must be a catalog name, a Material, '
                'or (E, nu) in pascals and dimensionless.'
            )
    if name not in CATALOG:
        known = ', '.join(sorted(CATALOG))
        raise ValueError(
            f'Unknown material {name!r}. Known isotropic materials: {known}. '
            'Pass material=(E, nu) for any other pair.'
        )
    youngs, nu = CATALOG[name]
    return youngs, nu


def _check_elastic(youngs: float, nu: float) -> None:
    if youngs <= 0.0 or youngs != youngs or youngs == float('inf'):
        raise ValueError(
            "Young's modulus must be a positive finite number of pascals."
        )
    if nu != nu or nu <= -1.0 or nu >= 0.5:
        raise ValueError(
            "Poisson's ratio must be finite and in the open interval (-1, 0.5)."
        )


def render_input(
    *,
    part_name: str,
    youngs_modulus: float,
    poissons_ratio: float,
    fixed_names: list[str],
    loads: list[tuple],
    mesh_size_m: Optional[float],
    element_order: int,
) -> str:
    """One ``linear_static.i``.

    ``loads`` entries are ``('pressure', face, pascals)`` or
    ``('traction', face, (tx, ty, tz))`` with traction in pascals.
    """
    lines = [
        '# Kenforma linear-static study.',
        '# SI units: metres, pascals, newtons. MOOSE is unitless.',
        '# In-app fringe plots are out of scope. Open the Exodus file in VisIt.',
        f'# part = {part_name}',
        f'# element_order = {element_order}',
    ]
    if mesh_size_m is not None:
        lines.append(f'# mesh_size_m = {format_number(mesh_size_m)}')
    lines += [
        '',
        '[GlobalParams]',
        "  displacements = 'disp_x disp_y disp_z'",
        '[]',
        '',
        '[Mesh]',
        '  [file]',
        '    type = FileMeshGenerator',
        f'    file = {MESH_FILENAME}',
        '  []',
        '[]',
        '',
        '[Physics]',
        '  [SolidMechanics]',
        '    [QuasiStatic]',
        '      [all]',
        '        add_variables = true',
        '        strain = SMALL',
        '        incremental = false',
        "        generate_output = 'stress_xx stress_yy stress_zz vonmises_stress'",
        '      []',
        '    []',
        '  []',
        '[]',
        '',
        '[BCs]',
    ]
    boundary = _quote_boundary(fixed_names)
    for axis in ('x', 'y', 'z'):
        lines += [
            f'  [fix_{axis}]',
            '    type = DirichletBC',
            f'    variable = disp_{axis}',
            f'    boundary = {boundary}',
            '    value = 0',
            '  []',
        ]
    post = []
    for index, load in enumerate(loads):
        kind = load[0]
        face = load[1]
        face_boundary = _quote_boundary([face])
        if kind == 'pressure':
            # One Pressure BC per displacement. MOOSE applies only the
            # normal component of that variable; a single disp_x block
            # leaves a +z face unloaded.
            for axis in ('x', 'y', 'z'):
                lines += [
                    f'  [pressure_{index}_{axis}]',
                    '    type = Pressure',
                    f'    variable = disp_{axis}',
                    f'    boundary = {face_boundary}',
                    "    displacements = 'disp_x disp_y disp_z'",
                    f'    factor = {format_number(load[2])}',
                    '  []',
                ]
        elif kind == 'traction':
            tx, ty, tz = load[2]
            for axis, value in (('x', tx), ('y', ty), ('z', tz)):
                lines += [
                    f'  [traction_{index}_{axis}]',
                    '    type = NeumannBC',
                    f'    variable = disp_{axis}',
                    f'    boundary = {face_boundary}',
                    f'    value = {format_number(value)}',
                    '  []',
                ]
        else:
            raise ValueError(f'Unknown load kind {kind!r}.')
        for axis in ('x', 'y', 'z'):
            post.append((f'load_{index}_disp_{axis}', axis, face_boundary))
    extrema = []
    for axis in ('x', 'y', 'z'):
        extrema.append((f'max_disp_{axis}', axis, 'max'))
        extrema.append((f'min_disp_{axis}', axis, 'min'))
    lines += [
        '[]',
        '',
        '[Materials]',
        '  [elasticity]',
        '    type = ComputeIsotropicElasticityTensor',
        f'    youngs_modulus = {format_number(youngs_modulus)}',
        f'    poissons_ratio = {format_number(poissons_ratio)}',
        '  []',
        '  [stress]',
        '    type = ComputeLinearElasticStress',
        '  []',
        '[]',
        '',
        '[Preconditioning]',
        '  [smp]',
        '    type = SMP',
        '    full = true',
        '  []',
        '[]',
        '',
        '[Executioner]',
        '  type = Steady',
        '  solve_type = NEWTON',
        "  petsc_options_iname = '-pc_type'",
        "  petsc_options_value = 'lu'",
        '[]',
        '',
    ]
    if post or extrema:
        lines.append('[Postprocessors]')
        # SideAverageValue on each load face is the tip-face mean the
        # cantilever verification (and the lifting-eye solve) read.
        for name, axis, face_boundary in post:
            lines += [
                f'  [{name}]',
                '    type = SideAverageValue',
                f'    variable = disp_{axis}',
                f'    boundary = {face_boundary}',
                '  []',
            ]
        for name, axis, kind in extrema:
            lines += [
                f'  [{name}]',
                '    type = NodalExtremeValue',
                f'    variable = disp_{axis}',
                f'    value_type = {kind}',
                '  []',
            ]
        lines += ['[]', '']
    lines += [
        '[Outputs]',
        '  exodus = true',
        '  csv = true',
        '  file_base = linear_static',
        '[]',
        '',
    ]
    return '\n'.join(lines)


def format_number(value: float) -> str:
    """A HIT numeric token that round-trips through ``float``."""
    return format(float(value), '.16g')


def read_postprocessor_csv(path, required=()) -> dict[str, float]:
    """Read the last row of a MOOSE CSV postprocessor table.

    Keys are stripped header names (``load_0_disp_z``, …). Values
    are finite floats. A Steady solve writes a ``time = 0`` row
    and then the result row; the last data row is the result.
    ``required`` names must be present or this raises.
    """
    csv_path = Path(path)
    text = csv_path.read_text(encoding='utf-8').strip()
    if not text:
        raise ValueError(f'postprocessor CSV is empty: {csv_path}')
    lines = text.splitlines()
    headers = [cell.strip() for cell in lines[0].split(',')]
    if len(lines) < 2:
        raise ValueError(f'postprocessor CSV has no data row: {csv_path}')
    row = [cell.strip() for cell in lines[-1].split(',')]
    if len(row) != len(headers):
        raise ValueError(
            f'postprocessor CSV row length {len(row)} != header '
            f'{len(headers)} in {csv_path}'
        )
    values = {}
    for index, name in enumerate(headers):
        raw = row[index]
        try:
            number = float(raw)
        except ValueError:
            raise ValueError(
                f'postprocessor CSV column {name!r} is not a finite '
                f'number ({raw!r}).'
            ) from None
        if not math.isfinite(number):
            raise ValueError(
                f'postprocessor CSV column {name!r} is not a finite '
                f'number ({raw!r}).'
            )
        values[name] = number
    for name in required:
        if name not in values:
            raise ValueError(
                f'postprocessor CSV is missing required column {name!r}.'
            )
    return values


def _quote_boundary(names: list[str]) -> str:
    joined = ' '.join(names)
    if "'" not in joined:
        return f"'{joined}'"
    if '"' not in joined:
        return f'"{joined}"'
    raise ValueError(
        f'Boundary name {joined!r} contains both quote characters.'
    )


def parse_hit(text: str) -> dict:
    """Parse MOOSE HIT into nested dicts.

    A structural check: blocks balance, and each body line is
    ``key = value`` or a ``[name]`` / ``[]`` marker. Comments (``#``)
    outside quotes are dropped. Values stay strings; the caller
    converts numbers.

    Raises ``ValueError`` when the brackets do not balance or a line
    is neither a block nor an assignment.
    """
    root: dict = {}
    stack = [root]
    normalized = text.replace('\r\n', '\n').replace('\r', '\n')
    for lineno, raw in enumerate(normalized.split('\n'), 1):
        line = _strip_comment(raw).strip()
        if not line:
            continue
        if line.startswith('[') and line.endswith(']'):
            name = line[1:-1].strip()
            if name in ('', '../', '..'):
                if len(stack) == 1:
                    raise ValueError(
                        f'Unbalanced MOOSE HIT blocks at line {lineno}.'
                    )
                stack.pop()
                continue
            if name.startswith('./'):
                name = name[2:]
            if not name:
                raise ValueError(
                    f'Unbalanced MOOSE HIT blocks at line {lineno}.'
                )
            block: dict = {}
            stack[-1][name] = block
            stack.append(block)
            continue
        if '=' not in line:
            raise ValueError(
                f'MOOSE HIT line {lineno} is not a block or an assignment.'
            )
        key, value = line.split('=', 1)
        key = key.strip()
        if not key:
            raise ValueError(f'MOOSE HIT line {lineno} has an empty key.')
        stack[-1][key] = _unquote(value.strip())
    if len(stack) != 1:
        raise ValueError('Unbalanced MOOSE HIT blocks.')
    return root


def _strip_comment(line: str) -> str:
    out = []
    quote = None
    for ch in line:
        if quote is not None:
            out.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            continue
        if ch == '#':
            break
        out.append(ch)
    return ''.join(out)


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def blocks_of_type(tree: dict, type_name: str) -> list[dict]:
    """Every nested block whose ``type`` parameter equals ``type_name``."""
    found = []

    def walk(node: dict) -> None:
        if node.get('type') == type_name:
            found.append(node)
        for value in node.values():
            if isinstance(value, dict):
                walk(value)

    walk(tree)
    return found
