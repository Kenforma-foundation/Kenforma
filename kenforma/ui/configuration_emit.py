"""
kenforma.ui.configuration_emit
==============================
Write a configuration switch, Add…, Rename…, Delete, or Design
Table… into the ``.kenforma`` buffer.

No Qt. The dock is an editor for the file, never a second model, so
a row the user activates ends as ``part.set_active_configuration``
(or ``assembly.activate_configuration``), an Add… ends as
``add_configuration(name, copy_from=...)``, Rename… / Delete rewrite
or drop those same public calls, and a design table ends as
``part.design_table([...], active=...)``. The next run — and
Save — reproduce the change. Nothing new is added to the format:
these are the public kernel calls the examples already use.

Where the text goes
-------------------
A new ``add_configuration`` lands *before* the first switch, so
activating that row can never place the switch above its add.
A file with exactly one top-level switch that already sits
before every ``export`` / ``show`` has that call rewritten in
place, so switching keeps working in exporting files. A file
with none gets a switch after the constructor and after the
target's ``add_configuration`` (when that add is in the file),
and before the first ``export`` / ``show`` that follows that
point. One :class:`SourceEdit` is one undoable editor step.

What it refuses
---------------
- Source that does not parse, or no ``Part`` / ``Assembly``.
- Both a Part and an Assembly in one file (no guessing).
- More than one top-level switch (would silently retarget).
- Any switch that is not a top-level statement.
- A lone top-level switch that does not sit before every
  export/show.
- No insert slot after the constructor and the target add
  that still sits before every following export/show.

Every refusal names the line. Nothing is written.
"""

from __future__ import annotations

import ast
import math

import pint

from kenforma.part.configuration import (
    CONFIGURATION_ACTIVE_LOCKED,
    CONFIGURATION_DEFAULT_LOCKED,
    CONFIGURATION_EMPTY_NAME,
    CONFIGURATION_EXISTS,
    CONFIGURATION_UNKNOWN,
    DEFAULT_CONFIGURATION_NAME,
    OVERRIDE_ANGLE_QUANTITY,
    OVERRIDE_LENGTH_QUANTITY,
    OVERRIDE_UNKNOWN_PARAM,
    is_quantity,
    resolve_param_key,
    store_override_value,
)
from kenforma.part.design_table import parse_design_table
from kenforma.ui.hole_emit import _calls_part
from kenforma.ui._source_rewrite import char_offset
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name

SWITCH_PART = 'set_active_configuration'
SWITCH_ASSEMBLY = 'activate_configuration'
SWITCH_ATTRS = frozenset({SWITCH_PART, SWITCH_ASSEMBLY})
ADD_ATTR = 'add_configuration'
SET_OVERRIDE_ATTR = 'set_override'
CLEAR_OVERRIDE_ATTR = 'clear_override'
SUPPRESS_ATTR = 'set_configuration_suppressed'
CONFIGURE_ATTR = 'configure'
RENAME_ATTRS = frozenset({
    ADD_ATTR,
    SWITCH_PART,
    SWITCH_ASSEMBLY,
    SET_OVERRIDE_ATTR,
    CLEAR_OVERRIDE_ATTR,
    SUPPRESS_ATTR,
    CONFIGURE_ATTR,
})
DESIGN_TABLE_ATTR = 'design_table'
COMPONENT_CONFIG_ATTR = 'set_component_configuration'
MATE_SUPPRESS_ATTR = 'set_mate_suppressed'
MATE_OVERRIDE_ATTR = 'set_mate_override'
CLEAR_MATE_OVERRIDE_ATTR = 'clear_mate_override'
INSERT_ATTRS = frozenset({'insert', 'insert_assembly'})
MATE_DEFINITION_ATTRS = frozenset({
    'mate_fixed', 'mate_coincident', 'mate_aligned', 'mate_concentric',
    'mate_parallel', 'mate_perpendicular', 'mate_tangent', 'mate_hinge',
    'mate_midplane', 'mate_distance', 'mate_offset', 'mate_angle',
})
OVERRIDE_CALL_ATTRS = frozenset({
    COMPONENT_CONFIG_ATTR,
    SUPPRESS_ATTR,
    MATE_SUPPRESS_ATTR,
    MATE_OVERRIDE_ATTR,
    CLEAR_MATE_OVERRIDE_ATTR,
})
MATE_OVERRIDE_ATTRS = frozenset({
    MATE_SUPPRESS_ATTR,
    MATE_OVERRIDE_ATTR,
    CLEAR_MATE_OVERRIDE_ATTR,
})
RENAME_DEFAULT = (
    "The 'Default' configuration cannot be renamed. Add… a copy instead."
)
RENAME_NOT_FOUND = (
    'No add_configuration({name!r}) line was found to rename.'
)
RENAME_NOT_LITERAL_FIX = (
    'Write the configuration name as a string literal so the dock '
    'can rename it.'
)
RENAME_TABLE = (
    'This file has a design table. Rename the row in Design Table….'
)
REMOVE_COPIED = (
    'Configuration {other!r} is copied from {name!r}. '
    'Delete {other!r} first.'
)
REMOVE_TABLE = (
    'This file has a design table. Delete the row in Design Table….'
)
RENAME_SUMMARY = 'Renamed configuration {old} to {new}.'
REMOVE_SUMMARY = 'Deleted configuration {name}.'
LINE_REFUSAL = 'Line {line}: {snippet}'
EXPORT_SHOW_ATTRS = frozenset({'export', 'show'})
EXPORT_SHOW_FUNCS = frozenset({
    'export_step', 'export_iges', 'export_stl', 'export', 'show',
})

NO_HOST = 'This file has no Part or Assembly to configure.'
NO_HOST_FIX = (
    'Configurations belong in the part file — the one with '
    'part = Part(...) — or an assembly file.'
)
BOTH_HOSTS = 'This file has both a Part and an Assembly.'
BOTH_HOSTS_FIX = (
    'The dock will not guess. Keep one root, or split the file.'
)
NO_ASSIGN = '{host} = Part(...) / Assembly(...) was not found.'
NO_ASSIGN_FIX = (
    'Give the Part or Assembly its own variable, then switch '
    'or add a configuration.'
)
MULTI_SWITCH = 'Line {line}: {snippet}'
MULTI_SWITCH_FIX = (
    'This file has more than one configuration switch. '
    'Edit the one you want; the dock will not retarget it.'
)
FOLLOWED = 'Line {line}: {snippet}'
FOLLOWED_FIX = (
    'The configuration switch does not sit before every export/show. '
    'The dock will not retarget that line.'
)
NESTED_SWITCH = 'Line {line}: {snippet}'
NESTED_SWITCH_FIX = (
    'A configuration switch is not a top-level statement. '
    'The dock will not rewrite it.'
)
NO_SLOT = 'Line {line}: {snippet}'
NO_SLOT_FIX = (
    'There is no place after the constructor and this '
    'configuration\'s add that still sits before every '
    'export/show. The dock will not write a switch after '
    'that line.'
)
NEED_LITERAL_ADD = (
    'Move add_configuration({name!r}) out of the helper function to the '
    'top level of the script, then press OK again.'
)
LATER_OVERRIDE = (
    'A later configuration override for {name!r} in {config!r} is not a '
    'top-level literal. Move it to top level, or delete it, then press OK '
    'again.'
)
_COMPOUND_STMTS = (
    ast.For, ast.AsyncFor, ast.While, ast.If, ast.With, ast.AsyncWith,
    ast.Try,
)
_UNPLACEABLE_STMTS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
NO_REWRITE = 'Could not rewrite {host}.{attr}.'
NO_REWRITE_FIX = 'Give the switch a string name argument.'
SWITCH_SUMMARY = 'Configuration: {name}.'
SWITCH_EXPORTS_SUMMARY = (
    'Configuration: {name}. Later export/show will write this '
    'configuration.'
)
TABLE_UNSUPPORTED = 'Design tables are available on parts only.'
TABLE_UNSUPPORTED_FIX = (
    'This host has Add… and Activate, but no spreadsheet table API. '
    'Open a part file to author a design table.'
)
STALE_SOURCE = 'The file changed while the design table was open.'
STALE_SOURCE_FIX = (
    'The dock will not write over a buffer it did not read. '
    'Reopen Design Table… and try again.'
)
MULTI_TABLE = 'Line {line}: {snippet}'
MULTI_TABLE_FIX = (
    'This file has more than one design_table call. '
    'Edit the one you want; the dock will not retarget it.'
)
NESTED_TABLE = 'Line {line}: {snippet}'
NESTED_TABLE_FIX = (
    'A design_table call is not a top-level statement. '
    'The dock will not rewrite it.'
)
NO_TABLE_REWRITE = 'Could not rewrite {host}.design_table.'
NO_TABLE_REWRITE_FIX = 'Give the call a table argument the dock can replace.'
TABLE_SUMMARY = 'Design table: {count} variant(s), active {active}.'
UNKNOWN_TABLE_TARGET = 'Unknown design-table target {target!r}.'
TABLE_NO_ROWS = 'Design table has no variant rows.'
PREVIEW_APPLY_MISMATCH = (
    'The written table would not keep the previewed configuration names.'
)
PREVIEW_APPLY_MISMATCH_FIX = (
    'Name columns stay string literals. Reopen Design Table… and Apply again.'
)
_LENGTH_UNITS = frozenset({'mm', 'inch', 'in', 'cm', 'm'})
_ANGLE_UNITS = frozenset({'degree', 'deg', 'radian', 'rad'})
_UNIT_NAMES = _LENGTH_UNITS | _ANGLE_UNITS
_UNIT_SPELLING = {'deg': 'degree', 'in': 'inch'}
_NAME_HEADERS = frozenset({
    '$configuration', 'configuration', 'name', '$name',
})
_ACTIVE_HEADERS = frozenset({'$active', 'active'})
_COMMENT_HEADERS = frozenset({'$comment', 'comment'})
_STATE_SUPPRESSED = frozenset({'s', 'suppressed', '1', 'true', 'yes'})
_STATE_UNSUPPRESSED = frozenset({'u', 'unsuppressed', '0', 'false', 'no'})


class SourceLiteral:
    """A grid cell that must be written back as this Python fragment."""

    __slots__ = ('origin', 'text')

    def __init__(self, origin: str, text: str = ''):
        self.origin = origin
        self.text = text

    def __str__(self) -> str:
        if isinstance(self.text, str):
            return self.text
        return display_from_origin(self.origin) or ''

    def __repr__(self) -> str:
        return f'SourceLiteral({self.origin!r})'


def apply_switch(source: str, name: str) -> 'SourceEdit | Refusal':
    """Write ``host.set_active_configuration/activate_configuration(name)``."""
    if not isinstance(name, str) or not name.strip():
        return Refusal(
            'Configuration name must be non-empty.',
            'Pick a row, or type a name.')
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    checked = _require_single_host(tree)
    if isinstance(checked, Refusal):
        return checked
    host, kind = checked
    if _host_assign_line(tree, host) <= 0:
        return Refusal(NO_ASSIGN.format(host=host), NO_ASSIGN_FIX)
    nested = _first_non_toplevel_switch(tree, host)
    if nested is not None:
        return _line_refusal(
            source, nested.lineno, NESTED_SWITCH, NESTED_SWITCH_FIX)
    switches = _attr_calls(tree, host, SWITCH_ATTRS)
    if len(switches) > 1:
        _node, call = switches[1]
        return _line_refusal(
            source, call.lineno, MULTI_SWITCH, MULTI_SWITCH_FIX)
    if len(switches) == 1:
        node, call = switches[0]
        prior = _export_show_before(tree, call.lineno)
        if prior is not None:
            _bnode, bcall = prior
            return _line_refusal(
                source, bcall.lineno or _bnode.lineno,
                FOLLOWED, FOLLOWED_FIX)
        add = _add_for_name(tree, host, name)
        add_end = (
            (add.end_lineno or add.lineno) if add is not None else 0)
        switch_end = call.end_lineno or call.lineno
        if add is not None and add_end > switch_end:
            text = _move_switch_after_add(
                source, node, add, host, call.func.attr, name)
            if text is None:
                return Refusal(
                    NO_REWRITE.format(host=host, attr=call.func.attr),
                    NO_REWRITE_FIX)
            return SourceEdit(
                text=text,
                call_line=add_end + 1,
                summary=SWITCH_SUMMARY.format(name=name),
                base=source,
            )
        text = _replace_switch(source, call, host, name)
        if text is None:
            return Refusal(
                NO_REWRITE.format(host=host, attr=call.func.attr),
                NO_REWRITE_FIX)
        return SourceEdit(
            text=text,
            call_line=call.lineno,
            summary=_rewrite_summary(tree, call, name),
            base=source,
        )
    attr = SWITCH_PART if kind == 'part' else SWITCH_ASSEMBLY
    line = f'{host}.{attr}({name!r})'
    slot = _switch_insert_before(tree, host, name)
    if slot is None:
        return Refusal(NO_ASSIGN.format(host=host), NO_ASSIGN_FIX)
    before, blocker = slot
    if blocker is not None:
        return _line_refusal(
            source, blocker.lineno, NO_SLOT, NO_SLOT_FIX)
    text, call_line = _insert_line(source, before, line)
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=SWITCH_SUMMARY.format(name=name),
        base=source,
    )


def apply_add(
    source: str,
    name: str,
    *,
    copy_from: str | None = None,
) -> 'SourceEdit | Refusal':
    """Write ``host.add_configuration(name, copy_from=...)``."""
    if not isinstance(name, str) or not name.strip():
        return Refusal(
            'Configuration name must be non-empty.',
            'Type a name in Add….')
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    checked = _require_single_host(tree)
    if isinstance(checked, Refusal):
        return checked
    host, _kind = checked
    if _host_assign_line(tree, host) <= 0:
        return Refusal(NO_ASSIGN.format(host=host), NO_ASSIGN_FIX)
    nested = _first_non_toplevel_switch(tree, host)
    if nested is not None:
        return _line_refusal(
            source, nested.lineno, NESTED_SWITCH, NESTED_SWITCH_FIX)
    if copy_from:
        line = (
            f'{host}.{ADD_ATTR}({name!r}, copy_from={copy_from!r})'
        )
    else:
        line = f'{host}.{ADD_ATTR}({name!r})'
    before = _add_insert_before_lineno(tree, host)
    if before is None:
        return Refusal(NO_ASSIGN.format(host=host), NO_ASSIGN_FIX)
    text, call_line = _insert_line(source, before, line)
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'Added configuration {name}.',
        base=source,
    )


def apply_rename(source: str, old, new) -> 'SourceEdit | Refusal':
    """Rewrite the configuration name literal ``old`` to ``new``."""
    old_name = old.strip() if isinstance(old, str) else ''
    new_name = new.strip() if isinstance(new, str) else ''
    if old_name == DEFAULT_CONFIGURATION_NAME:
        return Refusal(RENAME_DEFAULT)
    if not new_name:
        return Refusal(CONFIGURATION_EMPTY_NAME)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    checked = _require_single_host(tree)
    if isinstance(checked, Refusal):
        return checked
    host, _kind = checked
    if _host_assign_line(tree, host) <= 0:
        return Refusal(NO_ASSIGN.format(host=host), NO_ASSIGN_FIX)
    if new_name != old_name:
        # Every row but the one being renamed is a clash, compared
        # case-insensitively, case twins included: Thin -> THIN goes
        # through alone, but refuses while a 'thin' row also exists,
        # and so does thin -> THIN while 'Thin' exists.
        others = [name for name in _all_configuration_names(tree, host)
                  if name != old_name]
        taken = colliding_name(new_name, others)
        if taken is not None:
            return Refusal(CONFIGURATION_EXISTS.format(name=taken))
    if _add_for_name(tree, host, old_name) is None:
        return Refusal(RENAME_NOT_FOUND.format(name=old_name))
    nested = _first_non_toplevel_attr(tree, host, RENAME_ATTRS)
    if nested is not None:
        return _line_refusal(
            source, nested.lineno, LINE_REFUSAL, RENAME_NOT_LITERAL_FIX)
    bad = _first_non_literal_config_call(tree, host)
    if bad is not None:
        _node, call = bad
        return _line_refusal(
            source, call.lineno, LINE_REFUSAL, RENAME_NOT_LITERAL_FIX)
    if _has_design_table(tree, host):
        return Refusal(RENAME_TABLE)
    literals = _config_literals_named(tree, host, old_name)
    text = source
    for node in reversed(literals):
        rewritten = _rewrite_str_literal(text, node, new_name)
        if rewritten is None:
            return Refusal(
                NO_REWRITE.format(host=host, attr=ADD_ATTR),
                NO_REWRITE_FIX)
        text = rewritten
    add = _add_for_name(tree, host, old_name)
    call_line = add.lineno if add is not None else 1
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=RENAME_SUMMARY.format(old=old_name, new=new_name),
        base=source,
    )


def apply_remove(source: str, name) -> 'SourceEdit | Refusal':
    """Delete ``add_configuration(name)`` and matching config statements."""
    cfg_name = name.strip() if isinstance(name, str) else ''
    if cfg_name == DEFAULT_CONFIGURATION_NAME:
        return Refusal(CONFIGURATION_DEFAULT_LOCKED)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    checked = _require_single_host(tree)
    if isinstance(checked, Refusal):
        return checked
    host, _kind = checked
    if _host_assign_line(tree, host) <= 0:
        return Refusal(NO_ASSIGN.format(host=host), NO_ASSIGN_FIX)
    active = _active_configuration_in_source(tree, host)
    if _refuse_remove_active(cfg_name, active):
        return Refusal(CONFIGURATION_ACTIVE_LOCKED.format(name=cfg_name))
    others = _copied_configurations_using(tree, host, cfg_name)
    if others:
        return Refusal(_remove_copied_message(cfg_name, others))
    if _has_design_table(tree, host):
        return Refusal(REMOVE_TABLE)
    nested = _first_non_toplevel_attr(tree, host, RENAME_ATTRS)
    if nested is not None:
        return _line_refusal(
            source, nested.lineno, LINE_REFUSAL, RENAME_NOT_LITERAL_FIX)
    bad = _first_non_literal_config_call(tree, host)
    if bad is not None:
        _node, call = bad
        return _line_refusal(
            source, call.lineno, LINE_REFUSAL, RENAME_NOT_LITERAL_FIX)
    statements = _config_statements_named(tree, host, cfg_name)
    text = _delete_statement_lines(source, statements)
    call_line = statements[0].lineno if statements else 1
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=REMOVE_SUMMARY.format(name=cfg_name),
        base=source,
    )


def host_supports_design_table(target) -> bool:
    """True when ``target`` has Part's spreadsheet table APIs."""
    if target is None:
        return False
    getter = getattr(target, 'design_table', None)
    apply = getattr(target, 'apply_design_table', None)
    return callable(getter) and callable(apply)


def apply_design_table_source(
    source: str,
    table,
    *,
    active: str | None = None,
    base: str | None = None,
) -> 'SourceEdit | Refusal':
    """Write ``host.design_table([...], active=...)``. One SourceEdit."""
    if base is not None and base != source:
        return Refusal(STALE_SOURCE, STALE_SOURCE_FIX)
    try:
        headers, rows = _normalize_grid(table)
    except (TypeError, ValueError) as exc:
        return Refusal(str(exc), 'Fix the grid and Apply again.')
    if not rows:
        return Refusal(TABLE_NO_ROWS, 'Add a variant row before Apply.')
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    checked = _require_single_host(tree)
    if isinstance(checked, Refusal):
        return checked
    host, kind = checked
    if kind != 'part':
        return Refusal(TABLE_UNSUPPORTED, TABLE_UNSUPPORTED_FIX)
    if _host_assign_line(tree, host) <= 0:
        return Refusal(NO_ASSIGN.format(host=host), NO_ASSIGN_FIX)
    nested = _first_non_toplevel_attr(tree, host, {DESIGN_TABLE_ATTR})
    if nested is not None:
        return _line_refusal(
            source, nested.lineno, NESTED_TABLE, NESTED_TABLE_FIX)
    tables = _attr_calls(tree, host, {DESIGN_TABLE_ATTR})
    if len(tables) > 1:
        _node, call = tables[1]
        return _line_refusal(
            source, call.lineno, MULTI_TABLE, MULTI_TABLE_FIX)
    try:
        _refuse_preview_apply_mismatch(headers, rows, active=active)
    except ValueError as exc:
        return Refusal(str(exc), PREVIEW_APPLY_MISMATCH_FIX)
    block = format_design_table_call(
        host, headers, rows, active=active)
    chosen = active or ''
    if len(tables) == 1:
        _node, call = tables[0]
        text = _replace_call(source, call, block)
        if text is None:
            return Refusal(
                NO_TABLE_REWRITE.format(host=host), NO_TABLE_REWRITE_FIX)
        call_line = call.lineno
    else:
        slot = _switch_insert_before(tree, host, None)
        if slot is None:
            return Refusal(NO_ASSIGN.format(host=host), NO_ASSIGN_FIX)
        before, blocker = slot
        if blocker is not None:
            return _line_refusal(
                source, blocker.lineno, NO_SLOT, NO_SLOT_FIX)
        text, call_line = _insert_block(source, before, block)
    if chosen:
        text = _rewrite_later_switches(text, host, chosen, call_line)
    count = len(rows)
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=TABLE_SUMMARY.format(
            count=count, active=chosen or 'unchanged'),
        base=source,
    )


def validate_design_table(part, table, *, active=None):
    """Parse and resolve the grid against ``part`` without applying it.

    Duplicate names, unknown features/params, bad units, unitless
    public lengths, and NaN raise ``ValueError`` / ``TypeError``
    (the kernel strings). The live tree is not mutated.
    """
    headers, rows = _normalize_grid(table)
    if not rows:
        raise ValueError(TABLE_NO_ROWS)
    payload = parse_design_table(
        _plain_grid(headers, rows), active=active, part=part)
    seen = set()
    for row in payload.get('rows') or ():
        name = row['name']
        if name in seen:
            raise ValueError(CONFIGURATION_EXISTS.format(name=name))
        seen.add(name)
        for feature, params in (row.get('params') or {}).items():
            node = _feature_or_none(part, feature)
            if node is None:
                raise ValueError(UNKNOWN_TABLE_TARGET.format(target=feature))
            for param, value in (params or {}).items():
                _check_override_value(part, node, feature, param, value)
        for feature in (row.get('suppress') or {}):
            node = _feature_or_none(part, feature)
            if node is None:
                raise ValueError(UNKNOWN_TABLE_TARGET.format(target=feature))
    chosen = payload.get('active')
    if chosen is not None and part is not None:
        known = set(part.configurations or ()) | seen
        if chosen not in known:
            raise ValueError(CONFIGURATION_UNKNOWN.format(name=chosen))
    return payload


def classify_table_header(header) -> str:
    """``name`` / ``active`` / ``comment`` / ``state`` / ``param``."""
    raw = str(header or '').strip()
    key = raw.lower()
    if key in _NAME_HEADERS:
        return 'name'
    if key in _ACTIVE_HEADERS:
        return 'active'
    if key in _COMMENT_HEADERS:
        return 'comment'
    if key.startswith('$state@') or key.startswith('state@'):
        return 'state'
    return 'param'


def format_design_table_call(host, headers, rows, *, active=None) -> str:
    """Python source for ``host.design_table([...], active=...)``.

    Name / identifier columns are ``repr`` of the original string, so
    ``'01'``, ``'s'``, and ``'true'`` stay those names. Quantity cells
    are unit-labelled strings (``'4 mm'``) that ``parse_design_table``
    already accepts — the file does not need that unit imported.
    """
    kinds = [classify_table_header(h) for h in headers]
    lines = [f'{host}.design_table([']
    header_cells = ', '.join(repr(str(h)) for h in headers)
    lines.append(f'    [{header_cells}],')
    for row in rows:
        cells = []
        for index, cell in enumerate(row):
            kind = kinds[index] if index < len(kinds) else 'param'
            cells.append(format_source_cell(cell, kind=kind))
        lines.append(f'    [{", ".join(cells)}],')
    if active:
        lines.append(f'], active={active!r})')
    else:
        lines.append('])')
    return '\n'.join(lines)


def format_source_cell(cell, *, kind: str = 'param') -> str:
    """One table cell as a Python literal, column-aware.

    ``kind='name'`` / ``comment`` / ``active`` emit the original
    string (``'01'`` stays ``'01'``). ``state`` emits ``'S'`` /
    ``'U'``. ``param`` emits a unit-labelled string the kernel
    parser already reads, never ``4 * mm``. An unedited cell that
    still carries its file fragment is copied byte-for-byte.
    """
    origin = _origin_fragment(cell)
    if origin is not None:
        return origin
    if kind in ('name', 'comment', 'active'):
        return repr(_verbatim_text(cell))
    if kind == 'state':
        return _format_state_cell(cell)
    return _format_param_cell(cell)


def extract_design_table_cell_sources(source: str):
    """``(headers, rows_of_fragments, active)`` from the file's table.

    Each fragment is the exact Python source of that cell. ``None``
    when the file has no single top-level ``design_table``.
    """
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return None
    checked = _require_single_host(tree)
    if isinstance(checked, Refusal):
        return None
    host, kind = checked
    if kind != 'part':
        return None
    tables = _attr_calls(tree, host, {DESIGN_TABLE_ATTR})
    if len(tables) != 1:
        return None
    _node, call = tables[0]
    if not call.args:
        return None
    table_arg = call.args[0]
    if not isinstance(table_arg, ast.List) or not table_arg.elts:
        return None
    header_node = table_arg.elts[0]
    if not isinstance(header_node, ast.List):
        return None
    headers = []
    for cell in header_node.elts:
        shown = display_from_origin(ast.get_source_segment(source, cell) or '')
        headers.append(shown if shown is not None else '')
    rows = []
    for row_node in table_arg.elts[1:]:
        if not isinstance(row_node, ast.List):
            continue
        rows.append([
            ast.get_source_segment(source, cell) or ''
            for cell in row_node.elts
        ])
    active = None
    for kw in call.keywords:
        if kw.arg == 'active':
            fragment = ast.get_source_segment(source, kw.value) or ''
            shown = display_from_origin(fragment)
            if isinstance(shown, str) and shown:
                active = shown
            elif isinstance(kw.value, ast.Constant) and isinstance(
                    kw.value.value, str):
                active = kw.value.value
    return headers, rows, active


def display_from_origin(origin: str) -> str | None:
    """Grid text for a Python cell fragment, without rounding it."""
    fragment = (origin or '').strip()
    if not fragment:
        return None
    try:
        node = ast.parse(fragment, mode='eval').body
    except SyntaxError:
        return fragment.strip('\'"')
    if isinstance(node, ast.Constant):
        if node.value is None:
            return ''
        if isinstance(node.value, str):
            return node.value
        if isinstance(node.value, bool):
            return 'true' if node.value else 'false'
        return fragment
    if isinstance(node, ast.UnaryOp):
        return fragment
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        left = ast.get_source_segment(fragment, node.left)
        unit = _unit_name_from_ast(node.right)
        if left and unit:
            return f'{left.strip()} {unit}'
    return None


def _origin_fragment(cell) -> str | None:
    if isinstance(cell, SourceLiteral):
        origin = getattr(cell, 'origin', None)
        if isinstance(origin, str) and origin:
            return origin
    return None


def _unit_name_from_ast(node) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def serialized_design_table(headers, rows):
    """Grid of Python values the formatted call would pass to the kernel."""
    kinds = [classify_table_header(h) for h in headers]
    out = []
    for row in rows:
        cells = []
        for index, cell in enumerate(row):
            kind = kinds[index] if index < len(kinds) else 'param'
            src = format_source_cell(cell, kind=kind)
            try:
                cells.append(ast.literal_eval(src))
            except (ValueError, SyntaxError):
                cells.append(src)
        out.append(cells)
    return [list(headers), *out]


def _verbatim_text(cell) -> str:
    """Configuration identity: never coerce ``'01'`` / ``'s'`` / ``'true'``."""
    if isinstance(cell, SourceLiteral):
        return _plain_cell(cell) or ''
    if cell is None:
        return ''
    if isinstance(cell, bool):
        return 'true' if cell else 'false'
    return str(cell)


def _format_state_cell(cell) -> str:
    if cell is None:
        return "''"
    if isinstance(cell, bool):
        return repr('S' if cell else 'U')
    text = str(cell).strip()
    if not text or text == '-':
        return "''"
    lower = text.lower()
    if lower in _STATE_SUPPRESSED:
        return repr('S')
    if lower in _STATE_UNSUPPRESSED:
        return repr('U')
    return repr(text)


def _format_param_cell(cell) -> str:
    """Unit-labelled string the kernel parser already accepts."""
    if cell is None:
        return "''"
    if is_quantity(cell):
        return repr(format_display_cell(cell))
    if isinstance(cell, bool):
        return repr('true' if cell else 'false')
    if isinstance(cell, (int, float)) and not isinstance(cell, bool):
        if isinstance(cell, float) and not math.isfinite(cell):
            return repr(str(cell))
        return repr(format_display_cell(cell))
    text = str(cell).strip()
    if not text or text == '-':
        return "''"
    return repr(text)


def _plain_cell(cell):
    """Display value for parse/validate. Fragments stay emit-only."""
    if isinstance(cell, SourceLiteral):
        if isinstance(cell.text, str):
            return cell.text
        shown = display_from_origin(cell.origin)
        return shown if shown is not None else ''
    return cell


def _plain_grid(headers, rows):
    return [list(headers), *[[_plain_cell(cell) for cell in row] for row in rows]]


def _refuse_preview_apply_mismatch(headers, rows, *, active=None) -> None:
    """Preview names/active must match the serialized Python table."""
    preview = parse_design_table(_plain_grid(headers, rows), active=active)
    generated = parse_design_table(
        serialized_design_table(headers, rows), active=active)
    preview_names = [row['name'] for row in preview.get('rows') or ()]
    generated_names = [row['name'] for row in generated.get('rows') or ()]
    if preview_names != generated_names:
        raise ValueError(PREVIEW_APPLY_MISMATCH)
    preview_active = preview.get('active') or active
    generated_active = generated.get('active') or active
    if preview_active != generated_active:
        raise ValueError(PREVIEW_APPLY_MISMATCH)


def format_display_cell(cell) -> str:
    """Grid text for a kernel cell (unit-labelled quantities).

    Magnitudes use ``repr`` precision so opening the table does not
    round ``1.23456789 mm`` to four decimals or ``0.00001234 m`` to
    ``0.0 m``. Unedited file cells are overlaid from source fragments.
    """
    if isinstance(cell, SourceLiteral):
        return _plain_cell(cell) or ''
    if cell is None:
        return ''
    if isinstance(cell, bool):
        return 'true' if cell else 'false'
    if is_quantity(cell):
        mag = float(cell.magnitude)
        unit = _quantity_unit_name(cell)
        return f'{_repr_magnitude(mag)} {unit}'
    if isinstance(cell, float):
        return _repr_magnitude(cell)
    return str(cell)


def _repr_magnitude(mag) -> str:
    """Round-trip-safe magnitude text (``repr`` precision, not 4 dp)."""
    try:
        number = float(mag)
    except (TypeError, ValueError):
        return str(mag)
    if not math.isfinite(number):
        return str(number)
    return repr(number)


def header_tooltip(header: str) -> str:
    """Parameter vs suppression target for a column header."""
    raw = str(header or '').strip()
    key = raw.lower()
    if key in ('$configuration', 'configuration', 'name', '$name'):
        return 'Configuration name for this variant row.'
    if key in ('$active', 'active'):
        return 'Marks the live configuration when the table is applied.'
    if key.startswith('$state@') or key.startswith('state@'):
        feat = raw.split('@', 1)[1].strip() if '@' in raw else raw
        return (
            f'Suppression of {feat}: S suppressed, U unsuppressed.'
        )
    if '.' in raw:
        feat, param = raw.rsplit('.', 1)
        return f'Parameter {param} on feature {feat}.'
    return f'Design-table column {raw}.'


def design_table_diff(before_payload, after_payload) -> str:
    """Human preview of which variants the table would change."""
    before_rows = {
        row['name']: row for row in (before_payload or {}).get('rows') or ()
        if isinstance(row, dict) and row.get('name')
    }
    after_rows = {
        row['name']: row for row in (after_payload or {}).get('rows') or ()
        if isinstance(row, dict) and row.get('name')
    }
    added = [name for name in after_rows if name not in before_rows]
    removed = [name for name in before_rows if name not in after_rows]
    changed = []
    for name, row in after_rows.items():
        old = before_rows.get(name)
        if old is None:
            continue
        bits = _row_changes(old, row)
        if bits:
            changed.append((name, bits))
    active_before = (before_payload or {}).get('active')
    active_after = (after_payload or {}).get('active')
    if not added and not removed and not changed and active_before == active_after:
        return 'No changes.'
    lines = ['Affected variants']
    for name in added:
        lines.append(f'  {name} (new)')
        for bit in _row_describe(after_rows[name]):
            lines.append(f'    {bit}')
    for name, bits in changed:
        lines.append(f'  {name}')
        for bit in bits:
            lines.append(f'    {bit}')
    for name in removed:
        lines.append(
            f'  {name} (omitted from table; kept on the part)')
    if active_after and active_after != active_before:
        lines.append(f'Active: {active_before} → {active_after}')
    elif active_after:
        lines.append(f'Active: {active_after}')
    return '\n'.join(lines)


def suggested_copy_name(active: str, names) -> str:
    """``Copy of <active>``, then ``Copy of <active> 2`` if taken."""
    taken = {str(n).casefold() for n in names}
    base = f'Copy of {active}'
    if base.casefold() not in taken:
        return base
    n = 2
    while f'{base} {n}'.casefold() in taken:
        n += 1
    return f'{base} {n}'


def colliding_name(name: str, names) -> str | None:
    """Existing row that matches ``name`` case-insensitively."""
    key = name.casefold()
    for existing in names:
        if str(existing).casefold() == key:
            return existing
    return None


def _require_single_host(tree) -> 'tuple[str, str] | Refusal':
    part = _part_name(tree)
    assembly = _assembly_name(tree)
    if part and assembly:
        return Refusal(BOTH_HOSTS, BOTH_HOSTS_FIX)
    if part:
        return part, 'part'
    if assembly:
        return assembly, 'assembly'
    return Refusal(NO_HOST, NO_HOST_FIX)


def _assembly_name(tree) -> str | None:
    for node in getattr(tree, 'body', ()):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target, value = node.targets[0], node.value
        if not (isinstance(target, ast.Name) and isinstance(value, ast.Call)):
            continue
        func = value.func
        if isinstance(func, ast.Name) and func.id == 'Assembly':
            return target.id
        if isinstance(func, ast.Attribute) and func.attr == 'Assembly':
            return target.id
    return None


def _host_assign_line(tree, host: str) -> int:
    for node in getattr(tree, 'body', ()):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target, value = node.targets[0], node.value
        if (isinstance(target, ast.Name) and target.id == host
                and isinstance(value, ast.Call)):
            return node.end_lineno or node.lineno
    return 0


def _expr_call(node):
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return node.value
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return node.value
    return None


def _attr_calls(tree, host: str, attrs) -> list:
    found = []
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        if call is None:
            continue
        func = call.func
        if (isinstance(func, ast.Attribute)
                and func.attr in attrs
                and isinstance(func.value, ast.Name)
                and func.value.id == host):
            found.append((node, call))
    return found


def _add_for_name(tree, host: str, name: str):
    for _node, call in _attr_calls(tree, host, {ADD_ATTR}):
        if (call.args
                and isinstance(call.args[0], ast.Constant)
                and call.args[0].value == name):
            return call
    return None


def _is_str_literal(node) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _configuration_arg_nodes(call) -> list:
    """AST nodes that hold this call's configuration name argument(s)."""
    func = getattr(call, 'func', None)
    attr = getattr(func, 'attr', None)
    nodes = []
    if attr == ADD_ATTR:
        if call.args:
            nodes.append(call.args[0])
        for kw in call.keywords:
            if kw.arg == 'copy_from' and kw.value is not None:
                nodes.append(kw.value)
        return nodes
    if attr == CONFIGURE_ATTR:
        if call.args:
            return [call.args[0]]
        for kw in call.keywords:
            if kw.arg == 'name' and kw.value is not None:
                return [kw.value]
        return []
    if call.args:
        return [call.args[0]]
    for kw in call.keywords:
        if kw.arg == 'name' and kw.value is not None:
            return [kw.value]
    return nodes


def _primary_config_name(call):
    """The configuration this statement is about (not copy_from)."""
    func = getattr(call, 'func', None)
    attr = getattr(func, 'attr', None)
    if attr == ADD_ATTR:
        if call.args and _is_str_literal(call.args[0]):
            return call.args[0].value
        return None
    nodes = _configuration_arg_nodes(call)
    if len(nodes) == 1 and _is_str_literal(nodes[0]):
        return nodes[0].value
    if nodes and _is_str_literal(nodes[0]):
        return nodes[0].value
    return None


def _configuration_names_in_source(tree, host: str) -> list[str]:
    names = [DEFAULT_CONFIGURATION_NAME]
    seen = {DEFAULT_CONFIGURATION_NAME.casefold()}
    for _node, call in _attr_calls(tree, host, {ADD_ATTR}):
        if (call.args and _is_str_literal(call.args[0])
                and call.args[0].value.casefold() not in seen):
            names.append(call.args[0].value)
            seen.add(call.args[0].value.casefold())
    return names


def _all_configuration_names(tree, host: str) -> list[str]:
    """Default plus every literal ``add_configuration`` name, twins kept.

    Unlike :func:`_configuration_names_in_source`, case twins ('Thin'
    and 'thin') are not merged, so a rename sees both rows.
    """
    names = [DEFAULT_CONFIGURATION_NAME]
    for _node, call in _attr_calls(tree, host, {ADD_ATTR}):
        if call.args and _is_str_literal(call.args[0]):
            names.append(call.args[0].value)
    return names


def _active_configuration_in_source(tree, host: str) -> str:
    switches = _attr_calls(tree, host, SWITCH_ATTRS)
    if not switches:
        return DEFAULT_CONFIGURATION_NAME
    _node, call = switches[-1]
    if call.args and _is_str_literal(call.args[0]):
        return call.args[0].value
    for kw in call.keywords:
        if kw.arg == 'name' and _is_str_literal(kw.value):
            return kw.value.value
    return DEFAULT_CONFIGURATION_NAME


def _refuse_remove_active(name: str, active: str) -> bool:
    """True when Delete must refuse because ``name`` is the active row."""
    return name == active


def _copied_configurations_using(tree, host: str, name: str) -> tuple[str, ...]:
    """Every other add_configuration(..., copy_from=name)."""
    found = []
    for _node, call in _attr_calls(tree, host, {ADD_ATTR}):
        other = None
        if call.args and _is_str_literal(call.args[0]):
            other = call.args[0].value
        copied = None
        for kw in call.keywords:
            if kw.arg == 'copy_from' and _is_str_literal(kw.value):
                copied = kw.value.value
        if copied == name and other is not None and other != name:
            found.append(other)
    return tuple(found)


def _copied_configuration_using(tree, host: str, name: str) -> str | None:
    """First other add_configuration(..., copy_from=name), if any."""
    others = _copied_configurations_using(tree, host, name)
    return others[0] if others else None


def _and_join(parts) -> str:
    items = [str(part) for part in parts]
    if not items:
        return ''
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f'{items[0]} and {items[1]}'
    return f'{", ".join(items[:-1])}, and {items[-1]}'


def _remove_copied_message(name: str, others) -> str:
    others = tuple(others)
    if len(others) == 1:
        return REMOVE_COPIED.format(other=others[0], name=name)
    quoted = _and_join([repr(other) for other in others])
    return (
        f'Configurations {quoted} are copied from {name!r}. '
        f'Delete {quoted} first.'
    )


def _has_design_table(tree, host: str) -> bool:
    if _attr_calls(tree, host, {DESIGN_TABLE_ATTR}):
        return True
    return _first_non_toplevel_attr(tree, host, {DESIGN_TABLE_ATTR}) is not None


def _first_non_literal_config_call(tree, host: str):
    """First top-level rename-set call whose config argument is not a literal."""
    for node, call in _attr_calls(tree, host, RENAME_ATTRS):
        args = _configuration_arg_nodes(call)
        if not args or any(not _is_str_literal(arg) for arg in args):
            return node, call
    return None


def _config_literals_named(tree, host: str, name: str) -> list:
    found = []
    for _node, call in _attr_calls(tree, host, RENAME_ATTRS):
        for arg in _configuration_arg_nodes(call):
            if _is_str_literal(arg) and arg.value == name:
                found.append(arg)
    return found


def _config_statements_named(tree, host: str, name: str) -> list:
    found = []
    for node, call in _attr_calls(tree, host, RENAME_ATTRS):
        if _primary_config_name(call) == name:
            found.append(node)
    return found


def _rewrite_str_literal(source: str, node, new: str) -> str | None:
    end_col = node.end_col_offset
    if end_col is None:
        return None
    start = _abs_offset(source, node.lineno, node.col_offset)
    end = _abs_offset(source, node.end_lineno or node.lineno, end_col)
    raw = source[start:end]
    if (len(raw) >= 2 and raw[0] in '\'"' and raw[-1] == raw[0]
            and raw[0] not in new):
        replacement = raw[0] + new + raw[-1]
    else:
        replacement = repr(new)
    return source[:start] + replacement + source[end:]


def _delete_statement_lines(source: str, statements) -> str:
    if not statements:
        return source
    lines = source.split('\n')
    keep = [True] * len(lines)
    for node in statements:
        start = (node.lineno or 1) - 1
        end = node.end_lineno or node.lineno or 1
        for index in range(start, end):
            if 0 <= index < len(keep):
                keep[index] = False
    out = [line for index, line in enumerate(lines) if keep[index]]
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    return text


def _is_export_show_call(call) -> bool:
    func = call.func
    if isinstance(func, ast.Name) and func.id in EXPORT_SHOW_FUNCS:
        return True
    if isinstance(func, ast.Attribute):
        if func.attr in EXPORT_SHOW_ATTRS or func.attr in EXPORT_SHOW_FUNCS:
            return True
    return False


def _is_switch_call(call, host: str) -> bool:
    func = getattr(call, 'func', None)
    return (
        isinstance(func, ast.Attribute)
        and func.attr in SWITCH_ATTRS
        and isinstance(func.value, ast.Name)
        and func.value.id == host
    )


def _first_non_toplevel_switch(tree, host: str):
    """First switch whose statement is not a ``tree.body`` member."""
    top = {id(call) for _node, call in _attr_calls(tree, host, SWITCH_ATTRS)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _is_switch_call(node, host):
            if id(node) not in top:
                return node
    return None


def top_level_insert_after(
    source, config_name, mate_names=(), *,
    definition_attrs=None, override_attrs=None,
) -> str | None:
    """Refusal when ``config_name`` is not visible at top level.

    Loop-built and non-literal ``add_configuration`` at module scope
    are visible. ``Default`` always has a slot. A helper that takes the
    host and adds the row inside the function is not visible. None means
    the file can take a new top-level call after :func:`insert_after_line`.
    ``definition_attrs`` / ``override_attrs`` are the host methods that
    count as inserts and later overrides; component defaults stay
    :data:`INSERT_ATTRS` / :data:`OVERRIDE_CALL_ATTRS`.
    """
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return str(tree)
    host = _host_name(tree)
    if not host:
        return str(Refusal(NO_HOST, NO_HOST_FIX))
    name = str(config_name or '')
    if not _config_visible_at_toplevel(tree, host, name):
        return NEED_LITERAL_ADD.format(name=name)
    return None


def later_override_conflict(
    source, config_name, mate_names=(), *,
    definition_attrs=None, override_attrs=None,
) -> str | None:
    """Refusal when a later nested call cannot be placed after.

    Module-level loops and top-level non-literal calls are not a
    conflict: :func:`insert_after_line` sits after them so the new
    statement wins. A matching call inside a function or class is
    refused; the editor will not guess a call site.
    """
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return None
    host = _host_name(tree)
    if not host:
        return None
    defs = _attr_set(definition_attrs, INSERT_ATTRS)
    overrides = _attr_set(override_attrs, OVERRIDE_CALL_ATTRS)
    name = str(config_name or '')
    names = tuple(str(item) for item in (mate_names or ()) if item)
    floor = _add_and_insert_end(tree, host, defs)
    for call in _host_attr_calls_anywhere(tree, host, overrides):
        if not _call_could_override(call, name, names):
            continue
        if _is_replaceable_override(tree, host, call, overrides):
            continue
        if (call.lineno or 0) <= floor:
            continue
        containing = _containing_toplevel(tree, call)
        if containing is None or isinstance(containing, _UNPLACEABLE_STMTS):
            shown = names[0] if len(names) == 1 else (
                _and_join(names) if names else name)
            return LATER_OVERRIDE.format(name=shown, config=name)
    return None


def relocate_early_overrides(source, statements, after_line: int):
    """Delete ``statements`` when any sit before ``after_line``.

    Returns ``(text, relocated)``. ``relocated`` is True when the
    statements were removed so the caller can reinsert them after
    that line (the new call then wins). Empty ``statements`` is a
    no-op. Shared with mate-override emit (#3949).
    """
    nodes = [node for node in (statements or ()) if node is not None]
    if not nodes:
        return source, False
    earliest = min((getattr(node, 'lineno', 0) or 0) for node in nodes)
    if int(after_line or 0) > earliest:
        return _delete_statement_lines(source, nodes), True
    return source, False


def insert_after_line(
    source, config_name, mate_names=(), *,
    definition_attrs=None, override_attrs=None,
) -> int:
    """1-based line to insert after, or 0 when the file has no host.

    After the last top-level statement that contains any
    ``add_configuration`` or a host insert (loops, ``if``, list
    comprehensions, ``build(asm)``, and a zero-arg ``build()``
    helper included), and after a later matching override in a
    module-level compound statement.
    """
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return 0
    host = _host_name(tree)
    if not host:
        return 0
    defs = _attr_set(definition_attrs, INSERT_ATTRS)
    overrides = _attr_set(override_attrs, OVERRIDE_CALL_ATTRS)
    name = str(config_name or '')
    names = tuple(str(item) for item in (mate_names or ()) if item)
    floor = _add_and_insert_end(tree, host, defs)
    later = _last_later_override_end(
        tree, host, name, names, floor, overrides)
    last = max(floor, later)
    if last:
        return last
    return _host_assign_line(tree, host) or 0


def _host_name(tree) -> str | None:
    checked = _require_single_host(tree)
    if isinstance(checked, Refusal):
        return _assembly_name(tree) or _part_name(tree)
    return checked[0]


def _is_host_attr_call(call, host: str, attrs) -> bool:
    func = getattr(call, 'func', None)
    return (
        isinstance(func, ast.Attribute)
        and func.attr in attrs
        and isinstance(func.value, ast.Name)
        and func.value.id == host
    )


def _host_attr_calls_anywhere(tree, host: str, attrs) -> list:
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _is_host_attr_call(node, host, attrs):
            found.append(node)
    return found


def _containing_toplevel(tree, node):
    for stmt in getattr(tree, 'body', ()):
        for child in ast.walk(stmt):
            if child is node:
                return stmt
    return None


def _statement_contains_host_attr(stmt, host: str, attrs) -> bool:
    for child in ast.walk(stmt):
        if isinstance(child, ast.Call) and _is_host_attr_call(
                child, host, attrs):
            return True
    return False


def _last_attr_statement_end(
    tree, host: str, attrs, *, host_as_arg: bool = False,
) -> int:
    last = 0
    helpers = (
        _zero_arg_helpers_with_host_attr(tree, host, attrs)
        if host_as_arg else frozenset()
    )
    for stmt in getattr(tree, 'body', ()):
        if isinstance(stmt, _UNPLACEABLE_STMTS):
            continue
        if _statement_contains_host_attr(stmt, host, attrs):
            last = max(last, stmt.end_lineno or stmt.lineno or 0)
        elif host_as_arg and _call_passes_host(stmt, host):
            last = max(last, stmt.end_lineno or stmt.lineno or 0)
        elif host_as_arg and _call_invokes_named(stmt, helpers):
            last = max(last, stmt.end_lineno or stmt.lineno or 0)
    return last


def _call_passes_host(stmt, host: str) -> bool:
    """True when a call in ``stmt`` passes ``host`` as an argument."""
    for child in ast.walk(stmt):
        if not isinstance(child, ast.Call):
            continue
        for arg in child.args:
            if isinstance(arg, ast.Name) and arg.id == host:
                return True
        for kw in child.keywords:
            if isinstance(kw.value, ast.Name) and kw.value.id == host:
                return True
    return False


def _is_zero_arg_function(stmt) -> bool:
    args = getattr(stmt, 'args', None)
    if args is None:
        return False
    return not (
        args.args or args.posonlyargs or args.kwonlyargs
        or args.vararg or args.kwarg
    )


def _zero_arg_helpers_with_host_attr(tree, host: str, attrs) -> frozenset:
    """Module-level ``def build(): host.insert(...)`` names."""
    names = set()
    for stmt in getattr(tree, 'body', ()):
        if not isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not _is_zero_arg_function(stmt):
            continue
        if _statement_contains_host_attr(stmt, host, attrs):
            names.add(stmt.name)
    return frozenset(names)


def _call_invokes_named(stmt, names) -> bool:
    """True when ``stmt`` calls a zero-arg name in ``names``."""
    if not names:
        return False
    for child in ast.walk(stmt):
        if not isinstance(child, ast.Call):
            continue
        func = child.func
        if not isinstance(func, ast.Name) or func.id not in names:
            continue
        if child.args or child.keywords:
            continue
        return True
    return False


def _attr_set(given, default) -> frozenset:
    if given is None:
        return frozenset(default)
    return frozenset(given)


def _config_visible_at_toplevel(tree, host: str, config_name: str) -> bool:
    """True when a module-level statement can produce ``config_name``."""
    if config_name == DEFAULT_CONFIGURATION_NAME:
        return True
    for stmt in getattr(tree, 'body', ()):
        if isinstance(stmt, _UNPLACEABLE_STMTS):
            continue
        for child in ast.walk(stmt):
            if not isinstance(child, ast.Call):
                continue
            if not _is_host_attr_call(child, host, {ADD_ATTR}):
                continue
            arg = child.args[0] if child.args else None
            if arg is None:
                for kw in child.keywords:
                    if kw.arg == 'name':
                        arg = kw.value
                        break
            if arg is None:
                continue
            if _is_str_literal(arg):
                if arg.value == config_name:
                    return True
            else:
                return True
    return False


def _add_and_insert_end(tree, host: str, definition_attrs) -> int:
    add_end = _last_attr_statement_end(tree, host, {ADD_ATTR})
    insert_end = _last_attr_statement_end(
        tree, host, definition_attrs, host_as_arg=True)
    return max(add_end, insert_end)


def _override_config_and_name(call):
    config = None
    name = None
    if call.args:
        if len(call.args) >= 1:
            config = call.args[0]
        if len(call.args) >= 2:
            name = call.args[1]
    for kw in call.keywords:
        if kw.arg in ('name',) and config is None:
            config = kw.value
        elif kw.arg in ('instance', 'mate') and name is None:
            name = kw.value
    return config, name


def _literal_str(node) -> str | None:
    if _is_str_literal(node):
        return node.value
    return None


def _call_could_override(call, config_name: str, names: tuple[str, ...]) -> bool:
    config_node, name_node = _override_config_and_name(call)
    config = _literal_str(config_node)
    if config is not None and config != config_name:
        return False
    if config_node is None:
        return False
    inst = _literal_str(name_node)
    if inst is not None and names and inst not in names:
        return False
    if name_node is None:
        return False
    return True


def _is_replaceable_override(tree, host: str, call, attrs) -> bool:
    top = {id(item) for _node, item in _attr_calls(tree, host, attrs)}
    if id(call) not in top:
        return False
    config_node, name_node = _override_config_and_name(call)
    return (
        _literal_str(config_node) is not None
        and _literal_str(name_node) is not None
    )


def _last_later_override_end(
    tree, host: str, config_name: str, names: tuple[str, ...], floor: int,
    attrs,
) -> int:
    last = 0
    for call in _host_attr_calls_anywhere(tree, host, attrs):
        if not _call_could_override(call, config_name, names):
            continue
        if _is_replaceable_override(tree, host, call, attrs):
            continue
        if (call.lineno or 0) <= floor:
            continue
        containing = _containing_toplevel(tree, call)
        if containing is None or isinstance(containing, _UNPLACEABLE_STMTS):
            continue
        last = max(last, containing.end_lineno or containing.lineno or 0)
    return last


def _export_show_in(tree, lo: int, hi: int | None):
    """First top-level export/show with ``lo <= lineno < hi``."""
    for node in getattr(tree, 'body', ()):
        if node.lineno < lo:
            continue
        if hi is not None and node.lineno >= hi:
            break
        call = _expr_call(node)
        if call is not None and _is_export_show_call(call):
            return node, call
    return None


def _export_show_before(tree, lineno: int):
    """First top-level export/show that precedes ``lineno``."""
    return _export_show_in(tree, 1, lineno)


def _last_host_end(tree, host: str, lo: int, hi: int | None) -> int:
    """Last host / ``@host.sketch`` end line in ``[lo, hi)``."""
    last = lo - 1
    for node in getattr(tree, 'body', ()):
        if node.lineno < lo:
            continue
        if hi is not None and node.lineno >= hi:
            break
        if isinstance(node, ast.FunctionDef):
            for dec in node.decorator_list:
                if _calls_part(dec, host) if isinstance(dec, ast.Call) else (
                        isinstance(dec, ast.Attribute)
                        and isinstance(dec.value, ast.Name)
                        and dec.value.id == host):
                    last = max(last, node.end_lineno or node.lineno)
            continue
        call = _expr_call(node)
        if call is None or _is_export_show_call(call):
            continue
        if _calls_part(call, host):
            last = max(last, node.end_lineno or node.lineno)
    return last


def _switch_insert_before(tree, host: str, name: str | None):
    """1-based insert line, or ``(0, blocking_call)`` when no slot.

    After the constructor and the target's add (when present),
    before the first export/show that follows that point.
    Exports above the constructor do not occupy the slot.
    """
    ctor = _host_assign_line(tree, host)
    if ctor <= 0:
        return None
    floor = ctor + 1
    if name:
        add = _add_for_name(tree, host, name)
        if add is not None:
            floor = max(floor, (add.end_lineno or add.lineno) + 1)
    blocking = _export_show_in(tree, ctor + 1, floor)
    if blocking is not None:
        return 0, blocking[1]
    following = _export_show_in(tree, floor, None)
    hi = following[0].lineno if following is not None else None
    last = _last_host_end(tree, host, floor, hi)
    if following is not None:
        return max(following[0].lineno, floor), None
    return max(last + 1, floor), None


def _add_insert_before_lineno(tree, host: str) -> int | None:
    """New add_configuration sits before the first switch."""
    ctor = _host_assign_line(tree, host)
    if ctor <= 0:
        return None
    floor = ctor + 1
    switches = _attr_calls(tree, host, SWITCH_ATTRS)
    if switches:
        return max(switches[0][0].lineno, floor)
    slot = _switch_insert_before(tree, host, None)
    if slot is None:
        return None
    before, _blocker = slot
    return max(before, floor)


def _rewrite_summary(tree, call, name: str) -> str:
    """Status line; mention later export/show when the rewrite retargets it."""
    old = None
    if (call.args
            and isinstance(call.args[0], ast.Constant)
            and isinstance(call.args[0].value, str)):
        old = call.args[0].value
    after = (call.end_lineno or call.lineno) + 1
    if old != name and _export_show_in(tree, after, None) is not None:
        return SWITCH_EXPORTS_SUMMARY.format(name=name)
    return SWITCH_SUMMARY.format(name=name)


def _line_refusal(source: str, lineno: int, template: str, fix: str) -> Refusal:
    snippet = _line_snippet(source, lineno)
    return Refusal(
        template.format(line=lineno, snippet=snippet),
        fix,
    )


def _line_snippet(source: str, lineno: int) -> str:
    lines = source.splitlines()
    if 1 <= lineno <= len(lines):
        return lines[lineno - 1].strip()
    return ''


def _replace_switch(source: str, call, host: str, name: str) -> str | None:
    attr = call.func.attr
    if (call.args
            and isinstance(call.args[0], ast.Constant)
            and isinstance(call.args[0].value, str)):
        arg = call.args[0]
        start = _abs_offset(source, arg.lineno, arg.col_offset)
        end_line = arg.end_lineno or arg.lineno
        end_col = arg.end_col_offset
        if end_col is None:
            return None
        end = _abs_offset(source, end_line, end_col)
        return source[:start] + repr(name) + source[end:]
    if ast.get_source_segment(source, call) is None:
        return None
    start = _abs_offset(source, call.lineno, call.col_offset)
    end_line = call.end_lineno or call.lineno
    end_col = call.end_col_offset
    if end_col is None:
        return None
    end = _abs_offset(source, end_line, end_col)
    return source[:start] + f'{host}.{attr}({name!r})' + source[end:]


def _move_switch_after_add(
    source: str, switch_node, add_call, host: str, attr: str, name: str,
) -> str | None:
    """Drop the old switch and write it after the target add."""
    lines = source.split('\n')
    s0 = switch_node.lineno - 1
    s1 = switch_node.end_lineno or switch_node.lineno
    add_end = add_call.end_lineno or add_call.lineno
    if not (0 <= s0 < s1 <= len(lines)) or add_end < 1:
        return None
    kept = lines[:s0] + lines[s1:]
    if add_end > s1:
        add_end -= (s1 - s0)
    insert_at = add_end
    if insert_at < 0:
        insert_at = 0
    if insert_at > len(kept):
        insert_at = len(kept)
    block = [f'{host}.{attr}({name!r})']
    if insert_at > 0 and insert_at <= len(kept) and kept[insert_at - 1].strip():
        block = [''] + block
    out = kept[:insert_at] + block + kept[insert_at:]
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    return text


def _insert_line(source: str, before: int, line: str) -> tuple[str, int]:
    """Insert ``line`` so it occupies 1-based ``before`` (or the end)."""
    lines = source.split('\n')
    idx = before - 1
    if idx < 0:
        idx = 0
    if idx > len(lines):
        idx = len(lines)
    new = [line]
    if idx > 0 and idx <= len(lines) and lines[idx - 1].strip():
        new = [''] + new
    if idx < len(lines) and lines[idx].strip():
        new = new + ['']
    out = lines[:idx] + new + lines[idx:]
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    call_line = idx + 1 + (1 if new and new[0] == '' else 0)
    return text, call_line


def _abs_offset(source: str, lineno: int, col: int) -> int:
    # ast columns are UTF-8 byte offsets; a non-ASCII name earlier on
    # the line must not shift the splice (char_offset decodes them).
    offset = char_offset(source, lineno, col)
    return len(source) if offset is None else offset


def _first_non_toplevel_attr(tree, host: str, attrs):
    """First matching attr call whose statement is not a ``tree.body`` member."""
    top = {id(call) for _node, call in _attr_calls(tree, host, attrs)}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = getattr(node, 'func', None)
        if not (
            isinstance(func, ast.Attribute)
            and func.attr in attrs
            and isinstance(func.value, ast.Name)
            and func.value.id == host
        ):
            continue
        if id(node) not in top:
            return node
    return None


def _feature_or_none(part, feature):
    if part is None:
        return None
    getter = getattr(part, 'get_feature', None)
    if not callable(getter):
        return None
    try:
        return getter(feature)
    except Exception:
        return None


def _check_override_value(part, node, feature, param, value) -> None:
    """Refuse unknown params and values the live override would reject."""
    stored_key = resolve_param_key(node, param)
    if stored_key is None:
        raise ValueError(OVERRIDE_UNKNOWN_PARAM.format(
            feature=feature, param=param))
    try:
        store_override_value(part, node, stored_key, value, given=param)
    except pint.DimensionalityError as exc:
        got = (
            _quantity_unit_name(value) if is_quantity(value)
            else type(value).__name__)
        template = (
            OVERRIDE_ANGLE_QUANTITY if stored_key.endswith('_rad')
            else OVERRIDE_LENGTH_QUANTITY)
        raise TypeError(template.format(param=param, got=got)) from exc


def _normalize_grid(table) -> tuple[list, list]:
    """``(headers, data_rows)`` from a 2-D list or emitted dict."""
    if isinstance(table, dict):
        headers = list(table.get('headers') or table.get('columns') or [])
        rows = [list(row) for row in (table.get('rows') or ())]
        if not headers:
            raise ValueError(TABLE_NO_ROWS)
        return headers, rows
    if isinstance(table, (list, tuple)):
        if not table:
            raise ValueError(TABLE_NO_ROWS)
        headers = list(table[0])
        rows = [list(row) for row in table[1:]]
        return headers, rows
    raise TypeError(
        f'Design table must be a list or dict, got {type(table).__name__}.')


def _quantity_unit_name(qty) -> str:
    units = getattr(qty, 'units', None)
    if units is None:
        return 'mm'
    try:
        pretty = f'{units:~P}'
    except Exception:
        pretty = str(units)
    return _UNIT_SPELLING.get(pretty, pretty)


def _replace_call(source: str, call, replacement: str) -> str | None:
    start = _abs_offset(source, call.lineno, call.col_offset)
    end_line = call.end_lineno or call.lineno
    end_col = call.end_col_offset
    if end_col is None:
        return None
    end = _abs_offset(source, end_line, end_col)
    return source[:start] + replacement + source[end:]


def _insert_block(source: str, before: int, block: str) -> tuple[str, int]:
    """Insert ``block`` so its first code line occupies 1-based ``before``."""
    lines = source.split('\n')
    new = block.split('\n')
    if new and new[-1] == '':
        new = new[:-1]
    idx = before - 1
    if idx < 0:
        idx = 0
    if idx > len(lines):
        idx = len(lines)
    if idx > 0 and idx <= len(lines) and lines[idx - 1].strip():
        new = [''] + new
    if idx < len(lines) and lines[idx].strip() and (
            not new or new[-1].strip()):
        new = new + ['']
    out = lines[:idx] + new + lines[idx:]
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    call_line = idx + 1 + (1 if new and new[0] == '' else 0)
    return text, call_line


def _rewrite_later_switches(source: str, host: str, name: str, after_line: int):
    """Point any switch below the table at ``name`` so active= sticks."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return source
    switches = _attr_calls(tree, host, SWITCH_ATTRS)
    text = source
    for _node, call in reversed(switches):
        if (call.lineno or 0) <= after_line:
            continue
        replaced = _replace_switch(text, call, host, name)
        if replaced is not None:
            text = replaced
    return text


def _cell_map(row: dict) -> dict:
    cells = {}
    for feature, params in (row.get('params') or {}).items():
        for param, value in (params or {}).items():
            cells[f'{feature}.{param}'] = value
    for feature, flag in (row.get('suppress') or {}).items():
        cells[f'$STATE@{feature}'] = bool(flag)
    return cells


def _fmt_diff_value(value) -> str:
    if isinstance(value, bool):
        return 'suppressed' if value else 'unsuppressed'
    return format_display_cell(value) or '(empty)'


def _row_changes(old: dict, new: dict) -> list[str]:
    bits = []
    old_cells = _cell_map(old)
    new_cells = _cell_map(new)
    keys = list(new_cells) + [key for key in old_cells if key not in new_cells]
    seen = set()
    for key in keys:
        if key in seen:
            continue
        seen.add(key)
        if old_cells.get(key) != new_cells.get(key):
            before = (
                _fmt_diff_value(old_cells[key]) if key in old_cells else '(empty)')
            after = (
                _fmt_diff_value(new_cells[key]) if key in new_cells else '(empty)')
            bits.append(f'{key}: {before} → {after}')
    return bits


def _row_describe(row: dict) -> list[str]:
    bits = []
    for key, value in _cell_map(row).items():
        bits.append(f'{key}: {_fmt_diff_value(value)}')
    return bits
