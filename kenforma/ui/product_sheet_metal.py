"""
kenforma.ui.product_sheet_metal
===============================
Ctrl+K Sheet Metal Flat Pattern\u2026 \u2014 spec, validation, flat pattern, emit.

No Qt. A thin product layer over the ``kenforma.sheet_metal`` unfold API
(``SheetMetalPart`` with ``base_flange`` / ``edge_flange`` / ``unfold``);
it adds no sheet-metal maths of its own. The dialog collects a
:class:`SheetMetalSpec`: thickness, bend radius and K-factor, a
rectangular base flange (Width x Length, seeded from the picked planar
face in the real ``window.selection``) and one flange size (Length,
Angle, Up/Down) applied to each ticked edge. Plain checks run per
keystroke; the API check (build the ``SheetMetalPart`` and ``unfold()``
it, pure Python) runs per keystroke too, and the 3D solid build
(OpenCASCADE, ~0.2 s) runs once on OK. OK writes one block (an import
added once, one ``SheetMetalPart(...)`` line and one ``edge_flange``
line per ticked edge) through the editor undo path; a later rebuild
error rolls the write back.

``SheetMetalPart`` is a standalone kernel class (no feature tree, save
or undo of its own, see its docstring), so the 3D view does not draw it
yet; the dialog shows the flat pattern instead.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass

from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)
from kenforma.ui.product_pipe_run import _q, parse_number, si_per_unit, unit_label
from kenforma.ui.product_surface_extend import _show_window_error, window_unit

KEY_SHEET_METAL = 'sheet_metal'
TITLE_SHEET_METAL = 'Sheet Metal Flat Pattern\u2026'
SHEET_METAL_KEYWORDS = ('sheet metal', 'base flange', 'edge flange',
                        'flatten', 'unfold', 'k-factor', 'k factor',
                        'bend allowance')
EDGES = ('left', 'right', 'front', 'back')
IMPORT_LINE = 'from kenforma.sheet_metal import SheetMetalPart'

ASSEMBLY_REFUSAL = 'Open a part document first.'
UNAVAILABLE = 'Sheet metal is not available in this build of Kenforma.'
NUMBER = '{field} must be a number in {unit}.'
POSITIVE = '{field} must be more than 0 {unit}.'
NOT_NEGATIVE = '{field} must be 0 {unit} or more.'
K_RANGE = 'K-factor must be a number from 0 to 1.'
ANGLE = 'Angle must be a number more than 0 and less than 180 degrees.'
NAME_EMPTY = 'Type a name.'
NAME_BAD = ('Name must start with a letter and use only letters, digits '
            'and _.')
NAME_TAKEN = 'This file already has a sheet-metal part named {name}.'
FLANGE_SHORT = ('Flange length must be more than {need} {unit} at this '
                'angle (the bend radius plus the thickness, set back).')
SOLID_FAILED = ('The bent 3D shape could not be built from these sizes. '
                'Try a smaller bend radius or shorter flanges.')
UNCHANGED = 'The sheet-metal part was not added. The file is unchanged.'
NO_PART = 'This file has no Part to add a sheet-metal part next to.'

_FLANGE_SHORT = re.compile(
    r'Flange length \(([-0-9.e+]+) mm\) must exceed outside setback '
    r'\(([-0-9.e+]+) mm\)')
_NAME = re.compile(r'^[A-Za-z][A-Za-z0-9_]*$')
_NAMED = re.compile(r"SheetMetalPart\([^\n]*name=['\"]([^'\"]+)['\"]")


@dataclass(frozen=True)
class SheetMetalSpec:
    """What OK writes. Lengths are in ``unit``; the angle is degrees."""

    thickness: float
    radius: float
    k_factor: float
    width: float
    length: float
    flange_length: float
    angle: float
    direction: str
    edges: tuple
    name: str
    unit: str = 'mm'


@dataclass(frozen=True)
class SheetMetalTexts:
    """The dialog's fields as typed."""

    thickness: str
    radius: str
    k_factor: str
    width: str
    length: str
    flange_length: str
    angle: str
    direction: str = 'up'
    edges: tuple = ()
    name: str = 'SheetMetal1'


def sheet_metal_available() -> bool:
    try:
        import kenforma.sheet_metal  # noqa: F401
    except ImportError:
        return False
    return True


def sheet_metal_disabled_reason(window) -> str:
    if window is not None and window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    if not sheet_metal_available():
        return UNAVAILABLE
    return ''


def sheet_metal_command_enabled(window) -> bool:
    return sheet_metal_disabled_reason(window) == ''


def _shown(value: float) -> str:
    return f'{float(value):.6g}'


def _in_unit(mm_value: float, unit: str) -> float:
    return float(mm_value) * 0.001 / si_per_unit(unit or 'mm')


def _to_mm(value: float, unit: str) -> float:
    return float(value) * si_per_unit(unit or 'mm') / 0.001


def default_texts(unit: str, name: str = 'SheetMetal1') -> SheetMetalTexts:
    """1 / 1 mm sheet, K 0.44, 100 x 50 base, 20 mm flange at 90 up."""
    u = unit or 'mm'
    return SheetMetalTexts(
        thickness=_shown(_in_unit(1, u)), radius=_shown(_in_unit(1, u)),
        k_factor='0.44', width=_shown(_in_unit(100, u)),
        length=_shown(_in_unit(50, u)), flange_length=_shown(_in_unit(20, u)),
        angle='90', direction='up', edges=(), name=name)


def seed_face(window) -> tuple:
    """``(face, (width, length) in SI m)`` from the latest planar pick.

    Reads the real ``window.selection`` (latest pick last), maps an edge
    pick to its face, and takes the first two non-flat extents of the
    face's box (x, then y, then z). ``('', None)`` when nothing fits.
    """
    from kenforma.ui.box_select import face_aabb_si
    from kenforma.ui.product_vent import (
        owning_face_identifier, selected_face_identifiers,
    )
    part = getattr(window, '_last_part', None)
    if part is None:
        return '', None
    for ident in reversed(selected_face_identifiers(window)):
        face = owning_face_identifier(ident)
        box = face_aabb_si(part, face) if face else None
        if box is None:
            continue
        spans = [abs(float(hi) - float(lo)) for lo, hi in zip(box[0], box[1])]
        sizes = [s for s in spans if s > 1e-9]
        if len(sizes) == 2:
            return face, (sizes[0], sizes[1])
    return '', None


def next_name(source: str) -> str:
    taken = set(_NAMED.findall(source or ''))
    n = 1
    while f'SheetMetal{n}' in taken:
        n += 1
    return f'SheetMetal{n}'


def variable_for(name: str) -> str:
    """``SheetMetal1`` -> ``sheet_metal1`` (the Python variable)."""
    snake = re.sub(r'(?<=[a-z0-9])([A-Z])', r'_\1', name).lower()
    return snake if snake.isidentifier() else 'sheet_metal'


def _length(text, field: str, unit: str, *, zero_ok: bool = False):
    value = parse_number(text)
    label = unit_label(unit)
    if value is None:
        return None, NUMBER.format(field=field, unit=label)
    if zero_ok and value < 0:
        return None, NOT_NEGATIVE.format(field=field, unit=label)
    if not zero_ok and not value > 0:
        return None, POSITIVE.format(field=field, unit=label)
    return value, ''


def validate_sheet_metal(texts: SheetMetalTexts, unit: str = 'mm',
                         source: str = '') -> tuple:
    """``(spec, error)`` with no kernel call."""
    unit = unit or 'mm'
    t, err = _length(texts.thickness, 'Thickness', unit)
    if err:
        return None, err
    r, err = _length(texts.radius, 'Bend radius', unit, zero_ok=True)
    if err:
        return None, err
    k = parse_number(texts.k_factor)
    if k is None or not 0.0 <= k <= 1.0:
        return None, K_RANGE
    w, err = _length(texts.width, 'Width', unit)
    if err:
        return None, err
    ln, err = _length(texts.length, 'Length', unit)
    if err:
        return None, err
    edges = tuple(e for e in EDGES if e in tuple(texts.edges))
    fl, angle = 0.0, 90.0
    if edges:
        fl, err = _length(texts.flange_length, 'Flange length', unit)
        if err:
            return None, err
        angle = parse_number(texts.angle)
        if angle is None or not 0.0 < angle < 180.0:
            return None, ANGLE
    name = str(texts.name or '').strip()
    if not name:
        return None, NAME_EMPTY
    if not _NAME.match(name):
        return None, NAME_BAD
    if name in set(_NAMED.findall(source or '')):
        return None, NAME_TAKEN.format(name=name)
    direction = 'down' if str(texts.direction).lower() == 'down' else 'up'
    return SheetMetalSpec(t, r, k, w, ln, fl, angle, direction, edges, name,
                          unit), ''


def build_sheet_metal(spec: SheetMetalSpec):
    """The real ``SheetMetalPart`` for ``spec`` (floats in mm)."""
    from kenforma.sheet_metal import SheetMetalPart
    u = spec.unit
    smp = SheetMetalPart(_to_mm(spec.thickness, u), _to_mm(spec.radius, u),
                         k_factor=spec.k_factor, name=spec.name)
    smp.base_flange(_to_mm(spec.width, u), _to_mm(spec.length, u))
    for edge in spec.edges:
        smp.edge_flange(edge, _to_mm(spec.flange_length, u),
                        angle_deg=spec.angle, direction=spec.direction)
    return smp


def plain_copy(exc, unit: str = 'mm') -> str:
    """API text in plain words (no class or method names)."""
    text = '' if exc is None else str(exc).strip()
    match = _FLANGE_SHORT.search(text)
    if match:
        need = _in_unit(float(match.group(2)), unit)
        return FLANGE_SHORT.format(need=f'{need:.3f}'.rstrip('0').rstrip('.'),
                                   unit=unit_label(unit))
    text = re.sub(r'\b(base_flange|edge_flange|unfold|build_solid)\(\)\s*',
                  '', text)
    return (text[:1].upper() + text[1:]) if text else UNCHANGED


def flat_pattern(spec: SheetMetalSpec) -> tuple:
    """``(FlatPattern, '')`` from the API, or ``(None, plain refusal)``."""
    try:
        return build_sheet_metal(spec).unfold(), ''
    except (ValueError, RuntimeError) as exc:
        return None, plain_copy(exc, spec.unit)


def preflight_solid(spec: SheetMetalSpec) -> str:
    """'' when the 3D solid builds (or OpenCASCADE is absent)."""
    try:
        import OCC.Core.BRepPrimAPI  # noqa: F401
    except ImportError:
        return ''
    try:
        shape = build_sheet_metal(spec).build_solid()
    except ValueError as exc:
        return plain_copy(exc, spec.unit)
    except Exception:
        # OpenCASCADE failures carry class names; say it plainly.
        return SOLID_FAILED
    try:
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        if shape is None or shape.IsNull() or not BRepCheck_Analyzer(
                shape).IsValid():
            return SOLID_FAILED
    except Exception:
        return SOLID_FAILED
    return ''


def flat_summary(spec: SheetMetalSpec, fp) -> dict:
    """Flat size and per-bend numbers in the document unit."""
    u = spec.unit
    return {
        'width': _in_unit(fp.width, u), 'height': _in_unit(fp.height, u),
        'bends': tuple((bl.edge, _in_unit(bl.bend_allowance, u),
                        _in_unit(bl.bend_deduction, u))
                       for bl in fp.bend_lines),
    }


def format_sheet_metal_lines(spec: SheetMetalSpec, source: str = '') -> list:
    u = spec.unit or 'mm'
    var = variable_for(spec.name)
    lines = [
        f'{var} = SheetMetalPart({_q(spec.thickness, u, source)}, '
        f'{_q(spec.radius, u, source)}, k_factor={float(spec.k_factor)!r}, '
        f'name={spec.name!r})',
        f'{var}.base_flange({_q(spec.width, u, source)}, '
        f'{_q(spec.length, u, source)})',
    ]
    for edge in spec.edges:
        lines.append(
            f'{var}.edge_flange({edge!r}, {_q(spec.flange_length, u, source)}, '
            f'angle_deg={float(spec.angle)!r}, direction={spec.direction!r})')
    return lines


def _ensure_sheet_metal_import(text: str, tree):
    from kenforma.ui.sketch_emit import _imported_names, _join, _last_import_line
    if 'SheetMetalPart' in _imported_names(tree):
        return text, 0
    after = _last_import_line(tree)
    lines = text.splitlines()
    insert = [IMPORT_LINE]
    if after <= 0:
        new = insert + [''] + lines
    else:
        new = lines[:after] + insert + lines[after:]
    return _join(text, new), (len(new) - len(lines))


def apply_sheet_metal(source: str, spec, *, check: bool = True):
    """The block after the last part statement, or a refusal."""
    from kenforma.ui.hole_emit import _last_part_line
    from kenforma.ui.sketch_emit import (
        SourceEdit, _ensure_length_unit, _join, _parse, _part_name,
    )
    if spec is None:
        return Refusal(UNCHANGED)
    if check:
        _fp, refusal = flat_pattern(spec)
        refusal = refusal or preflight_solid(spec)
        if refusal:
            return Refusal(refusal, UNCHANGED)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    if _part_name(tree) is None:
        return Refusal(NO_PART)
    unit, text, tree = _ensure_length_unit(source, tree)
    if isinstance(unit, Refusal):
        return unit
    if tree is None or isinstance(tree, Refusal):
        tree = _parse(text)
        if isinstance(tree, Refusal):
            return tree
    if spec.name in set(_NAMED.findall(text)):
        return Refusal(NAME_TAKEN.format(name=spec.name), UNCHANGED)
    owner = _part_name(tree) or 'part'
    after = _last_part_line(tree, owner)
    if after <= 0:
        return Refusal(NO_PART)
    lines = text.splitlines()
    block = format_sheet_metal_lines(spec, text)
    lines[after:after] = block
    text = _join(text, lines)
    text, shift = _ensure_sheet_metal_import(text, ast.parse(text))
    return SourceEdit(text=text, call_line=after + 1 + shift,
                      summary=f'Sheet metal {spec.name}', base=source)


def apply_sheet_metal_to_window(window, spec, *, check: bool = True):
    """One ``_replace_feature_source`` write, then rerun; roll back on error."""
    from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    edit = apply_sheet_metal(source, spec, check=check)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    replace_fn = getattr(window, '_replace_feature_source', None)
    if not callable(replace_fn) or not replace_fn(edit.text, label=edit.summary):
        refused = Refusal(UNCHANGED)
        _show_window_error(window, refused)
        return refused
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        try:
            roll_back_edit(window, source, edit.text,
                           prior_dirty=prior_dirty, rebuild=True)
        except Exception:
            pass
        refused = Refusal(plain_copy(outcome.message, spec.unit), UNCHANGED)
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def bind_sheet_metal(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_sheet_metal_dialog import (
            open_sheet_metal_dialog,
        )
        open_sheet_metal_dialog(window)
    return _run


__all__ = (
    'ASSEMBLY_REFUSAL', 'EDGES', 'KEY_SHEET_METAL', 'SHEET_METAL_KEYWORDS',
    'SheetMetalSpec', 'SheetMetalTexts', 'TITLE_SHEET_METAL',
    'apply_sheet_metal', 'apply_sheet_metal_to_window', 'bind_sheet_metal',
    'build_sheet_metal', 'default_texts', 'flat_pattern', 'flat_summary',
    'format_sheet_metal_lines', 'next_name', 'plain_copy', 'preflight_solid',
    'seed_face', 'sheet_metal_command_enabled', 'sheet_metal_disabled_reason',
    'validate_sheet_metal', 'variable_for', 'window_unit',
)
