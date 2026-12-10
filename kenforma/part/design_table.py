"""Design tables: spreadsheet / CSV driver for part configurations.

A design table is the Excel-like form of the named rows S1 stores
as ``configuration_table``. Columns name a configuration, a
feature parameter (``Pad.depth``), or a suppression state
(``$STATE@Hole``). Applying the table creates missing rows and
fills the listed ones. Configurations that the table does not
name stay on the part.

There is no UI grid in this slice. ``$PARTNUMBER``,
``$DESCRIPTION``, and ``$PARENT`` are later (config-specific
properties / derived configurations).

Quantity cells need a single leading number and an optional
linear unit (``4 mm``, ``4.0 * mm``, ``-3 mm``). These refuse
with ``ValueError``:

* a unit alone (``m``, ``mm``, ``deg``) or a unit before the
  number (``mm 3``) — pint would invent a magnitude of 1, or
  commute ``mm 3`` to 3 mm
* a unit power (``mm**2``, ``m^2``, ``3 mm**2``) — pint would
  read an area, or after ``*`` → space rewrite ``mm**2`` as
  ``mm  2``
* a repeated sign (``--3 mm``) — pint would read +3 mm
* a split unit (``3 m m``) — pint would multiply the unit
  tokens (3 m²)
* a comma in the number or more than one numeric token
  (``4,5 mm``, ``1 500 mm``)

Unitless ``1,5`` / ``1 500`` stay text so a string parameter
can keep them; a length or numeric parameter errors at apply.
A count (int) parameter accepts only an exactly integral
value (``1e3`` → ``1000``; ``1.5`` errors).
"""

from __future__ import annotations

import csv
import inspect
import io
import math
import re
from pathlib import Path
from typing import Optional

from kenforma.part.configuration import (
    CONFIGURATION_TABLE_VERSION,
    DEFAULT_CONFIGURATION_NAME,
    PARAM_ALIASES,
    decode_override_value,
    encode_override_value,
    feature_config_key,
    is_quantity,
    require_configuration_name,
)


DESIGN_TABLE_VERSION = CONFIGURATION_TABLE_VERSION

DESIGN_TABLE_BAD_VERSION = (
    'Design table version {got!r} is not supported '
    f'(expected {DESIGN_TABLE_VERSION}).'
)
DESIGN_TABLE_EMPTY = 'Design table has no header row.'
DESIGN_TABLE_NO_NAME = (
    'Design table needs a $CONFIGURATION (or name) column.'
)
DESIGN_TABLE_ROW_LENGTH = (
    'Design table row {index} has {got} cells; expected {expected}.'
)
DESIGN_TABLE_DUP_ACTIVE = (
    'Design table marks more than one row $ACTIVE.'
)
DESIGN_TABLE_PROPERTY_COLUMN = (
    'Design-table column {column!r} is a configuration property '
    '(part number, description, parent). That is a later slice.'
)
DESIGN_TABLE_UNKNOWN_DOLLAR = (
    'Design-table column {column!r} is not a supported $ header.'
)
DESIGN_TABLE_BAD_STATE = (
    'Design-table $STATE value {value!r} is not S or U.'
)
DESIGN_TABLE_NOT_TABLE = (
    'Part.apply_design_table requires a table (list, dict, '
    'CSV text, or path), got {got}.'
)
DESIGN_TABLE_COMMA_DECIMAL = (
    'Design-table cell {value!r} uses a comma in the number. '
    'Kenforma does not read locale decimals or thousands commas '
    '(pint would treat "4,5 mm" as 45 mm). Write a period '
    '(e.g. 4.5 mm).'
)
DESIGN_TABLE_MULTI_NUMBER = (
    'Design-table cell {value!r} has more than one number. '
    'Pint multiplies juxtaposed numbers (e.g. "1 500 mm" → 500 mm, '
    '"2 mm 3" → 6 mm). Write a single number and an optional unit '
    '(e.g. 1500 mm or 4.5 mm).'
)
DESIGN_TABLE_UNIT_POWER = (
    'Design-table cell {value!r} uses a unit power (** or ^). '
    'Kenforma does not read squared or inverse units in a table '
    'cell (pint would treat "mm**2" as an area, or after '
    'replacing * with a space, as "mm  2"). Write a single '
    'number and a linear unit (e.g. 4 mm).'
)
DESIGN_TABLE_UNIT_ONLY = (
    'Design-table cell {value!r} has no single leading number. '
    'Write a number then an optional unit (e.g. 4 mm), not a '
    'unit alone (e.g. m) or a unit before the number (e.g. mm 3).'
)
DESIGN_TABLE_REPEATED_SIGN = (
    'Design-table cell {value!r} has a repeated sign. '
    'Pint would treat "--3 mm" as +3 mm. Write a single '
    'leading sign (e.g. -3 mm).'
)
DESIGN_TABLE_SPLIT_UNIT = (
    'Design-table cell {value!r} has a split unit. '
    'Pint would multiply the unit tokens (e.g. "3 m m" → 3 m²). '
    'Write a single unit token (e.g. 3 mm or 3 m).'
)
DESIGN_TABLE_NONFINITE = (
    'Design-table cell {value!r} is not a finite number.'
)
DESIGN_TABLE_DUP_COLUMN = (
    'Design table has duplicate column {column!r}.'
)
DESIGN_TABLE_SEMICOLON = (
    'Design table looks semicolon-delimited. Kenforma reads '
    'comma-separated CSV; re-export with comma separators '
    '(and a period decimal, e.g. 4.5 mm).'
)
DESIGN_TABLE_PATH = (
    'Design table not found: {path}. Relative paths resolve '
    'against the .kenforma file (part._source_path), then the '
    'calling script, then the process cwd.'
)

_NAME_HEADERS = frozenset({
    '$configuration',
    'configuration',
    'name',
    '$name',
})
_ACTIVE_HEADERS = frozenset({
    '$active',
    'active',
})
_COMMENT_HEADERS = frozenset({
    '$comment',
    'comment',
})
_PROPERTY_HEADERS = frozenset({
    '$partnumber',
    'partnumber',
    '$description',
    'description',
    '$parent',
    'parent',
})
_REVERSE_ALIASES = {stored: public for public, stored in PARAM_ALIASES.items()}
_ANGLE_STORED = frozenset(
    stored for stored in PARAM_ALIASES.values() if stored.endswith('_rad')
)
_ANGLE_UNITS = frozenset({
    'deg', 'degree', 'degrees', '°', 'arcdeg',
    'rad', 'radian', 'radians',
})

_TRUE = frozenset({'1', 'true', 'yes', 'y', 'on'})
_BOOL_WORDS = frozenset({'true', 'false'})
_SUPPRESSED = frozenset({'s', 'suppressed', '1', 'true', 'yes'})
_UNSUPPRESSED = frozenset({'u', 'unsuppressed', '0', 'false', 'no'})
_INT_CELL = re.compile(r'[+-]?\d+$')
_FLOAT_CELL = re.compile(
    r'[+-]?(?:'
    r'(?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?'
    r'|'
    r'\d+[eE][+-]?\d+'
    r')$'
)
_COMMA_NUMBER = re.compile(r'\d,\d')
_NUMERIC_TOKEN = re.compile(
    r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?'
)
_REPEATED_SIGN = re.compile(r'[-+]{2,}')
# NBSP, narrow NBSP, thin/figure spaces — locale thousands grouping.
_UNICODE_SPACES = frozenset('\u00a0\u202f\u2007\u2008\u2009\u200a')


def parse_design_table(table, *, active=None, part=None) -> dict:
    """Return ``{'version', 'active', 'rows'}`` in configuration-table form.

    ``table`` is a 2-D list (header + rows), a dict with
    ``headers``/``columns`` and ``rows``, a list of record dicts,
    CSV text, or a filesystem path. A relative path resolves
    against ``part._source_path``, then the calling script, then
    the process cwd (REPL / notebook).
    """
    headers, raw_rows, table_active, version = _load_table(table, part=part)
    if version is not None and int(version) != DESIGN_TABLE_VERSION:
        raise ValueError(DESIGN_TABLE_BAD_VERSION.format(got=version))
    if not headers:
        raise ValueError(DESIGN_TABLE_EMPTY)
    _refuse_duplicate_headers(headers)
    columns = [_classify_header(h) for h in headers]
    if not any(kind == 'name' for kind, _ in columns):
        raise ValueError(DESIGN_TABLE_NO_NAME)

    rows = []
    marked_active = None
    for index, raw in enumerate(raw_rows, start=1):
        row, row_active = _parse_data_row(columns, raw, index)
        if row is None:
            continue
        rows.append(row)
        if row_active:
            if marked_active is not None:
                raise ValueError(DESIGN_TABLE_DUP_ACTIVE)
            marked_active = row['name']

    if active is not None:
        chosen = require_configuration_name(active)
    elif table_active is not None:
        chosen = require_configuration_name(table_active)
    elif marked_active is not None:
        chosen = marked_active
    else:
        chosen = None
    return {
        'version': DESIGN_TABLE_VERSION,
        'active': chosen,
        'rows': rows,
    }


def emit_design_table(part) -> dict:
    """Spreadsheet form of the live configuration table."""
    key_to_name = {}
    for node in getattr(part, '_features', ()) or ():
        key = feature_config_key(part, node)
        if key:
            key_to_name[key] = part._format_config_feature_name(node)

    param_cols = []
    state_cols = []
    seen_params = set()
    seen_state = set()
    for cfg in getattr(part, '_configurations', ()) or ():
        for feat_key, stored in (cfg.param_overrides or {}).items():
            feat = key_to_name.get(feat_key, feat_key)
            for param in stored or {}:
                header = f'{feat}.{_public_param(param)}'
                if header not in seen_params:
                    seen_params.add(header)
                    param_cols.append(header)
        for feat_key in cfg.suppress_overrides or {}:
            feat = key_to_name.get(feat_key, feat_key)
            header = f'$STATE@{feat}'
            if header not in seen_state:
                seen_state.add(header)
                state_cols.append(header)
    param_cols.sort()
    state_cols.sort()
    headers = ['$CONFIGURATION', *param_cols, *state_cols]

    rows = []
    for cfg in getattr(part, '_configurations', ()) or ():
        cells = [cfg.name]
        params_by_header = {}
        for feat_key, stored in (cfg.param_overrides or {}).items():
            feat = key_to_name.get(feat_key, feat_key)
            for param, value in (stored or {}).items():
                header = f'{feat}.{_public_param(param)}'
                params_by_header[header] = _emit_cell_value(part, param, value)
        suppress_by_header = {}
        for feat_key, flag in (cfg.suppress_overrides or {}).items():
            feat = key_to_name.get(feat_key, feat_key)
            suppress_by_header[f'$STATE@{feat}'] = 'S' if flag else 'U'
        for header in param_cols:
            cells.append(params_by_header.get(header))
        for header in state_cols:
            cells.append(suppress_by_header.get(header))
        rows.append(cells)

    return {
        'version': DESIGN_TABLE_VERSION,
        'active': getattr(
            part, '_active_configuration', DEFAULT_CONFIGURATION_NAME),
        'headers': headers,
        'rows': rows,
    }


def design_table_to_csv(table: dict) -> str:
    """CSV text for an emitted design table."""
    headers = list(table.get('headers') or [])
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(headers)
    for raw in table.get('rows') or ():
        writer.writerow([_csv_cell(cell) for cell in raw])
    return buf.getvalue()


def _public_param(param: str) -> str:
    return _REVERSE_ALIASES.get(param, param)


def _emit_cell_value(part, param: str, value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return encode_override_value(value)
    display = getattr(part, 'units', None)
    if param.endswith('_rad') or param in _ANGLE_STORED:
        from kenforma.units import radian
        qty = float(value) * radian
        angle_unit = getattr(display, 'angle', None)
        if angle_unit is not None:
            try:
                qty = qty.to(angle_unit)
            except Exception:
                pass
        return qty
    if param.endswith('_si') or _public_param(param) in PARAM_ALIASES:
        from kenforma.units import meter
        qty = float(value) * meter
        if display is not None and hasattr(display, 'display'):
            try:
                qty = display.display(qty)
            except Exception:
                pass
        return qty
    return encode_override_value(value)


def _csv_cell(value) -> str:
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'true' if value else 'false'
    encoded = encode_override_value(value)
    if isinstance(encoded, dict) and encoded.get('__qty__'):
        mag = encoded['magnitude']
        units = encoded['units']
        _refuse_nonfinite(mag, value)
        if float(mag).is_integer():
            mag = int(mag)
        return f'{mag} {units}'
    if isinstance(encoded, bool):
        return 'true' if encoded else 'false'
    return str(encoded)


def _load_table(table, *, part=None) -> tuple:
    if table is None:
        raise TypeError(DESIGN_TABLE_NOT_TABLE.format(got='NoneType'))
    path = _as_existing_path(table, part=part)
    if path is not None:
        text = path.read_text(encoding='utf-8-sig')
        return _load_csv_text(text)
    if isinstance(table, str):
        return _load_csv_text(table)
    if isinstance(table, dict):
        version = table.get('version')
        active = table.get('active')
        if active is None:
            active = table.get('active_configuration')
        headers = table.get('headers')
        if headers is None:
            headers = table.get('columns')
        rows = table.get('rows')
        if headers is None and isinstance(rows, (list, tuple)) and rows:
            if all(isinstance(row, dict) for row in rows):
                return _load_records(rows, version, active)
        if headers is None:
            raise ValueError(DESIGN_TABLE_EMPTY)
        return list(headers), list(rows or ()), active, version
    if isinstance(table, (list, tuple)):
        if not table:
            raise ValueError(DESIGN_TABLE_EMPTY)
        if all(isinstance(row, dict) for row in table):
            return _load_records(table, None, None)
        headers = list(table[0])
        rows = [list(row) for row in table[1:]]
        return headers, rows, None, None
    raise TypeError(
        DESIGN_TABLE_NOT_TABLE.format(got=type(table).__name__))


def _as_existing_path(table, *, part=None) -> Optional[Path]:
    if isinstance(table, Path):
        return _resolve_table_path(table, part=part)
    if isinstance(table, str):
        stripped = table.strip()
        if not stripped:
            return None
        if '\n' in table or '\r' in table:
            return None
        if ',' in stripped and not stripped.endswith(('.csv', '.tsv', '.txt')):
            return None
        if stripped.endswith(('.csv', '.tsv', '.txt')) or '/' in stripped:
            return _resolve_table_path(Path(stripped), part=part)
    return None


def _resolve_table_path(raw: Path, *, part=None) -> Path:
    """Resolve ``raw``: part source, then caller, then cwd."""
    if raw.is_absolute():
        if not raw.is_file():
            raise FileNotFoundError(DESIGN_TABLE_PATH.format(path=raw))
        return raw.resolve()
    candidates = []
    source = getattr(part, '_source_path', None) if part is not None else None
    if source is not None:
        candidates.append(Path(source).parent / raw)
    base = _caller_base()
    if base is not None:
        candidates.append(base / raw)
    candidates.append(Path.cwd() / raw)
    seen = set()
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved in seen:
            continue
        seen.add(resolved)
        if candidate.is_file():
            return resolved
    raise FileNotFoundError(DESIGN_TABLE_PATH.format(path=raw))


def _caller_base() -> Optional[Path]:
    """Directory of the calling ``.kenforma`` / script, if visible."""
    here = Path(__file__).resolve().parent
    for frame_info in inspect.stack(0):
        globals_ = frame_info.frame.f_globals
        base = globals_.get('__kenforma_base__') or globals_.get('__file__')
        if not base or base in ('<unsaved>',):
            continue
        path = Path(base)
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if here in resolved.parents or resolved.parent == here:
            continue
        return resolved.parent if resolved.suffix else resolved
    return None


def _load_csv_text(text: str) -> tuple:
    if text.startswith('\ufeff'):
        text = text[1:]
    first = next((line for line in text.splitlines() if line.strip()), '')
    if first.count(';') > first.count(','):
        raise ValueError(DESIGN_TABLE_SEMICOLON)
    reader = csv.reader(io.StringIO(text))
    rows = [list(row) for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        raise ValueError(DESIGN_TABLE_EMPTY)
    return rows[0], rows[1:], None, None


def _load_records(records, version, active) -> tuple:
    headers = []
    seen = set()
    for record in records:
        for key in record:
            header = str(key)
            if header not in seen:
                seen.add(header)
                headers.append(header)
    rows = []
    for record in records:
        rows.append([record.get(header) for header in headers])
    return headers, rows, active, version


def _classify_header(header) -> tuple:
    if header is None:
        raise ValueError(DESIGN_TABLE_EMPTY)
    raw = str(header).strip()
    key = raw.lower()
    if key in _NAME_HEADERS:
        return 'name', raw
    if key in _ACTIVE_HEADERS:
        return 'active', raw
    if key in _COMMENT_HEADERS:
        return 'comment', raw
    if key in _PROPERTY_HEADERS:
        raise ValueError(DESIGN_TABLE_PROPERTY_COLUMN.format(column=raw))
    if key.startswith('$state@') or key.startswith('state@'):
        feature = raw.split('@', 1)[1].strip()
        if not feature:
            raise ValueError(DESIGN_TABLE_UNKNOWN_DOLLAR.format(column=raw))
        return 'state', feature
    if raw.startswith('$') or key.startswith('$'):
        raise ValueError(DESIGN_TABLE_UNKNOWN_DOLLAR.format(column=raw))
    if '.' not in raw:
        raise ValueError(
            f'Design-table column {raw!r} needs Feature.param '
            f'or $STATE@Feature.'
        )
    feature, param = raw.rsplit('.', 1)
    if not feature.strip() or not param.strip():
        raise ValueError(
            f'Design-table column {raw!r} is not Feature.param.')
    return 'param', (feature.strip(), param.strip())


def _refuse_duplicate_headers(headers) -> None:
    seen = set()
    for header in headers:
        raw = str(header).strip() if header is not None else ''
        key = raw.lower()
        if key in seen:
            raise ValueError(DESIGN_TABLE_DUP_COLUMN.format(column=raw))
        seen.add(key)


def _parse_data_row(columns, raw, index: int):
    if isinstance(raw, dict):
        raise TypeError(
            DESIGN_TABLE_NOT_TABLE.format(got='dict row without headers'))
    cells = list(raw)
    if len(cells) < len(columns):
        cells.extend([None] * (len(columns) - len(cells)))
    elif len(cells) > len(columns):
        raise ValueError(DESIGN_TABLE_ROW_LENGTH.format(
            index=index, got=len(cells), expected=len(columns)))
    name = None
    params = {}
    suppress = {}
    row_active = False
    empty = True
    for (kind, spec), cell in zip(columns, cells):
        if kind == 'comment':
            continue
        if kind == 'name':
            text = _cell_text(cell)
            if text:
                name = require_configuration_name(text)
                empty = False
            continue
        if kind == 'active':
            if _is_true(cell):
                row_active = True
                empty = False
            continue
        if _is_blank(cell):
            continue
        empty = False
        if kind == 'state':
            suppress[spec] = _parse_state(cell)
            continue
        feature, param = spec
        bag = params.setdefault(feature, {})
        bag[param] = decode_override_value(_parse_value_cell(cell))
    if empty:
        return None, False
    if name is None:
        raise ValueError(DESIGN_TABLE_NO_NAME)
    return {
        'name': name,
        'params': params,
        'suppress': suppress,
    }, row_active


def _cell_text(cell) -> str:
    if cell is None:
        return ''
    return str(cell).strip()


def _is_blank(cell) -> bool:
    if cell is None:
        return True
    if isinstance(cell, str) and not cell.strip():
        return True
    if cell == '-':
        return True
    return False


def _is_true(cell) -> bool:
    if isinstance(cell, bool):
        return cell
    if isinstance(cell, (int, float)) and not isinstance(cell, bool):
        return cell != 0
    return _cell_text(cell).lower() in _TRUE


def _parse_state(cell) -> bool:
    if isinstance(cell, bool):
        return cell
    text = _cell_text(cell).lower()
    if text in _SUPPRESSED:
        return True
    if text in _UNSUPPRESSED:
        return False
    raise ValueError(DESIGN_TABLE_BAD_STATE.format(value=cell))


def _parse_value_cell(cell):
    if is_quantity(cell):
        _refuse_nonfinite(cell.magnitude, cell)
        return cell
    if isinstance(cell, dict) and cell.get('__qty__'):
        _refuse_nonfinite(cell.get('magnitude'), cell)
        return cell
    if isinstance(cell, bool):
        return cell
    if isinstance(cell, (int, float)):
        _refuse_nonfinite(cell, cell)
        return cell
    text = _cell_text(cell)
    if not text:
        return None
    normalized = _normalize_cell_spaces(text)
    qty = _try_quantity(normalized)
    typed = None if qty is not None else _try_typed_cell(normalized)
    if qty is not None or typed is not None:
        # Comma / multi-number refusal applies only to cells that
        # parse as a quantity or a bare number, not free-text params.
        if _COMMA_NUMBER.search(normalized):
            raise ValueError(DESIGN_TABLE_COMMA_DECIMAL.format(value=text))
        if _numeric_token_count(normalized) > 1:
            raise ValueError(DESIGN_TABLE_MULTI_NUMBER.format(value=text))
        return qty if qty is not None else typed
    return text


def _normalize_cell_spaces(text: str) -> str:
    """Treat NBSP / U+202F / thin spaces as ordinary whitespace."""
    return ''.join(
        ' ' if (ch.isspace() or ch in _UNICODE_SPACES) else ch
        for ch in text
    )


def _numeric_token_count(text: str) -> int:
    return len(_NUMERIC_TOKEN.findall(text))


def _refuse_nonfinite(magnitude, raw) -> None:
    try:
        number = float(magnitude)
    except (TypeError, ValueError):
        return
    if not math.isfinite(number):
        raise ValueError(DESIGN_TABLE_NONFINITE.format(value=raw))


def _try_typed_cell(text: str):
    lower = text.lower()
    if lower in _BOOL_WORDS:
        return lower == 'true'
    if _INT_CELL.fullmatch(text):
        value = int(text)
        _refuse_nonfinite(value, text)
        return value
    if _FLOAT_CELL.fullmatch(text):
        value = float(text)
        _refuse_nonfinite(value, text)
        return value
    return None


def _try_quantity(text: str):
    from kenforma.units import Q_

    # Unit powers first, and on the raw cell: replacing * with a
    # space would turn "mm**2" into "mm  2" (2 mm) before we see **.
    if '**' in text or '^' in text:
        for probe_text in (text, text.replace('*', ' ').strip()):
            probe = _quantity_or_none(Q_, probe_text)
            if probe is not None and _is_dimensional_or_angle(probe):
                raise ValueError(DESIGN_TABLE_UNIT_POWER.format(value=text))
        return None

    if _REPEATED_SIGN.search(text):
        probe = _quantity_or_none(Q_, text.replace('*', ' ').strip())
        if probe is not None and _is_dimensional_or_angle(probe):
            raise ValueError(DESIGN_TABLE_REPEATED_SIGN.format(value=text))

    candidate = text.replace('*', ' ').strip()
    qty = _quantity_or_none(Q_, candidate)
    if qty is None:
        return None
    _refuse_nonfinite(getattr(qty, 'magnitude', None), text)
    if not _is_dimensional_or_angle(qty):
        return None
    lead = _NUMERIC_TOKEN.match(candidate)
    if lead is None:
        raise ValueError(DESIGN_TABLE_UNIT_ONLY.format(value=text))
    rest = candidate[lead.end():].strip()
    if rest:
        tokens = rest.split()
        if len(tokens) > 1 and _numeric_token_count(rest) == 0:
            raise ValueError(DESIGN_TABLE_SPLIT_UNIT.format(value=text))
    return qty


def _quantity_or_none(Q_, text: str):
    try:
        return Q_(text)
    except Exception:
        return None


def _is_dimensional_or_angle(qty) -> bool:
    if _quantity_is_angle(qty):
        return True
    if getattr(qty, 'dimensionless', False):
        return False
    dimensionality = getattr(qty, 'dimensionality', None)
    if dimensionality is None or str(dimensionality) == 'dimensionless':
        return False
    return True


def _quantity_is_angle(qty) -> bool:
    units = getattr(qty, 'units', None)
    if units is None:
        return False
    try:
        pretty = f'{units:~P}'
    except Exception:
        pretty = str(units)
    return pretty in _ANGLE_UNITS or str(units) in _ANGLE_UNITS
