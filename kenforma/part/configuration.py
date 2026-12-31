"""Part configurations: named override tables on one feature tree.

A part always has at least ``Default``. Each configuration stores
parameter and suppression deltas against a factory snapshot taken
when a feature is registered. Resolution is factory, then that
configuration's overrides. Switching the active configuration
writes the resolved values onto the live tree and rebuilds.

Old ``.kenforma`` files never call this API. They load as a single
``Default`` configuration whose live tree is the authored one.

The public switch is ``Part.set_active_configuration`` (also
``activate_configuration``). The file-format field is
``Part.configuration_table`` / ``apply_configuration_table``:
a dict of named rows with ``version``. A missing field is Default.

The spreadsheet driver is ``Part.design_table`` /
``apply_design_table`` (this series' S2). A configuration panel
is a later PR. Assembly configurations live in
:mod:`kenforma.assembly.configuration`. This module is the part
data model and the apply walk.
"""

from __future__ import annotations

def _fast_deepcopy(obj):
    from kenforma.part._part_rollback_copy import fast_deepcopy

    return fast_deepcopy(obj)
import math
import warnings
from dataclasses import dataclass, field
from typing import Optional


DEFAULT_CONFIGURATION_NAME = 'Default'

#: User-facing parameter names map onto the SI keys FeatureNode stores.
PARAM_ALIASES = {
    'depth': 'depth_si',
    'radius': 'radius_si',
    'radius_end': 'radius_end_si',
    'end_radius': 'end_radius_si',
    'distance': 'distance_si',
    'distance2': 'distance2_si',
    'thickness': 'thickness_si',
    'draft': 'draft_si',
    'angle': 'angle_rad',
    'pitch': 'pitch_si',
    'length': 'length_si',
}

_SKIP_FACTORY_KEYS = frozenset({
    'sketch',
    'plane_obj',
    'feature',
    'sketches',
    'spine',
    'guides',
    'openings',
    'neutral',
    'selector',
    'tool',
    'tools',
})

_DIMENSION_KINDS = frozenset({'length', 'distance', 'radius', 'angle'})

CONFIGURATION_EMPTY_NAME = 'Configuration name must be non-empty.'
CONFIGURATION_NOT_STR = 'Configuration name must be str, not {got}.'
CONFIGURATION_EXISTS = 'Configuration {name!r} already exists.'
CONFIGURATION_UNKNOWN = 'No configuration is named {name!r}.'
CONFIGURATION_DEFAULT_LOCKED = (
    "The 'Default' configuration cannot be removed."
)
CONFIGURATION_ACTIVE_LOCKED = (
    'Cannot remove the active configuration {name!r}; '
    'activate another first.'
)
OVERRIDE_UNKNOWN_PARAM = (
    'Feature {feature!r} has no parameter {param!r}.'
)
OVERRIDE_LENGTH_QUANTITY = (
    'Part.set_override({param}=...) requires a length Quantity '
    '(e.g. 4.0 * mm), got {got}.'
)
OVERRIDE_ANGLE_QUANTITY = (
    'Part.set_override({param}=...) requires an angle Quantity '
    '(e.g. 45 * degree), got {got}.'
)
OVERRIDE_NOT_NUMBER = (
    'Parameter {feature}.{param} got {value!r}, which is not a number. '
    'Locale grouping and comma decimals are not read '
    '(write 1.5 or 1500). Text is kept only for string parameters.'
)
OVERRIDE_COUNT_INT = (
    'Parameter {feature}.{param} requires an integer, got {value!r}. '
    'A whole number is accepted (1e3 is 1000); a non-integral '
    'value is not.'
)
CONFIGURATION_STALE_OVERRIDES = (
    'Configuration {name!r} has override(s) for feature(s) no longer '
    'on the tree: {keys}.'
)
CONFIGURATION_TABLE_NOT_DICT = (
    'Part.apply_configuration_table requires a dict, got {got}.'
)
CONFIGURATION_TABLE_ROW_NOT_DICT = (
    'Configuration table row must be a dict, got {got}.'
)
CONFIGURATION_TABLE_EMPTY_ROW = (
    'Configuration table row is missing a name.'
)
CONFIGURATION_TABLE_ROWS_NOT_LIST = (
    'Configuration table rows must be a list, got {got}.'
)
CONFIGURATION_TABLE_PARAMS_NOT_DICT = (
    'Configuration params for {feature!r} must be a dict, '
    'got {got}.'
)
CONFIGURATION_TABLE_SUPPRESS_TYPE = (
    'Configuration suppress must be a dict or a list of names, '
    'got {got}.'
)
CONFIGURATION_TABLE_VERSION = 1
CONFIGURATION_TABLE_BAD_VERSION = (
    'Configuration table version {got!r} is not supported '
    f'(expected {CONFIGURATION_TABLE_VERSION}).'
)
CONFIGURATION_TABLE_STALE_SKIPPED = (
    'Configuration table skipped override(s) for feature(s) '
    'no longer on the tree: {keys}.'
)


@dataclass
class PartConfiguration:
    """One named configuration: parameter and suppression overrides.

    ``param_overrides`` is ``feature_key → {param_key: stored value}``.
    A sketch dimension is stored under ``dimension:<kind>:<entity>``.
    ``suppress_overrides`` is ``feature_key → bool``. Missing keys
    resolve to the factory snapshot, not to another configuration.
    """

    name: str
    param_overrides: dict = field(default_factory=dict)
    suppress_overrides: dict = field(default_factory=dict)

    def copy(self) -> 'PartConfiguration':
        return PartConfiguration(
            name=self.name,
            param_overrides=_fast_deepcopy(self.param_overrides),
            suppress_overrides=dict(self.suppress_overrides),
        )


@dataclass(frozen=True)
class StaleConfigurationOverride:
    """An override whose feature is not on the live tree.

    ``feature_key`` is the stable ``#<id>`` (or a leftover occurrence
    stem). The row is kept on the configuration; activate warns
    instead of dropping it.
    """

    configuration: str
    feature_key: str
    kind: str
    params: tuple = ()


def default_configuration_table() -> list:
    """The table a new part, or an old file, starts with."""
    return [PartConfiguration(DEFAULT_CONFIGURATION_NAME)]


def require_configuration_name(name) -> str:
    """Return a stripped name, or raise ``ValueError``."""
    if not isinstance(name, str):
        raise ValueError(
            CONFIGURATION_NOT_STR.format(got=type(name).__name__))
    stripped = name.strip()
    if not stripped:
        raise ValueError(CONFIGURATION_EMPTY_NAME)
    return stripped


def find_configuration(configs, name: str) -> PartConfiguration:
    """The row named ``name``, or raise ``ValueError``."""
    for cfg in configs:
        if cfg.name == name:
            return cfg
    raise ValueError(CONFIGURATION_UNKNOWN.format(name=name))


def configuration_names(configs) -> tuple:
    return tuple(cfg.name for cfg in configs)


def snapshot_configurations(configs) -> list:
    return [cfg.copy() for cfg in configs]


def configurations_picture(configs, active: str, factory: dict,
                           next_id: int = 1) -> tuple:
    """Hashable view for undo-group cheap match."""
    rows = []
    for cfg in configs:
        params = []
        for feat in sorted(cfg.param_overrides, key=str):
            stored = cfg.param_overrides[feat]
            params.append((feat, tuple(sorted(
                (str(k), _picture_value(v)) for k, v in stored.items()
            ))))
        suppress = tuple(sorted(
            (str(k), bool(v)) for k, v in cfg.suppress_overrides.items()
        ))
        rows.append((cfg.name, tuple(params), suppress))
    factory_rows = []
    for feat in sorted(factory, key=str):
        rec = factory[feat]
        params = tuple(sorted(
            (str(k), _picture_value(v))
            for k, v in (rec.get('params') or {}).items()
        ))
        dims = tuple(sorted(
            (str(k), _picture_value(v))
            for k, v in (rec.get('dimensions') or {}).items()
        ))
        factory_rows.append((
            feat,
            params,
            dims,
            bool(rec.get('suppressed', False)),
        ))
    return (tuple(rows), active, tuple(factory_rows), next_id)


def _picture_value(value):
    if hasattr(value, 'to') and hasattr(value, 'magnitude'):
        try:
            return (
                'Q',
                float(value.magnitude),
                str(getattr(value, 'units', '')),
            )
        except Exception:
            return ('Q', str(value))
    if isinstance(value, (list, tuple)):
        return tuple(_picture_value(item) for item in value)
    if isinstance(value, dict):
        return tuple(sorted(
            (str(k), _picture_value(v)) for k, v in value.items()
        ))
    if isinstance(value, float):
        return ('f', value)
    return value


def is_overridable_param(key, value) -> bool:
    """True when a params value can be stored in a configuration."""
    if key in _SKIP_FACTORY_KEYS or (
            isinstance(key, str) and key.startswith('_')):
        return False
    if callable(value):
        return False
    if value is None or isinstance(value, (bool, int, float, str)):
        return True
    if hasattr(value, 'to') and hasattr(value, 'dimensionality'):
        return True
    if isinstance(value, (list, tuple)):
        return all(is_overridable_param(key, item) for item in value)
    return False


def factory_params(node) -> dict:
    """Scalar / quantity params captured at registration."""
    params = getattr(node, 'params', None) or {}
    out = {}
    for key, value in params.items():
        if not is_overridable_param(key, value):
            continue
        if hasattr(value, 'magnitude') and hasattr(value, 'units'):
            out[key] = type(value)(value.magnitude, value.units)
        else:
            out[key] = _fast_deepcopy(value)
    return out


def factory_dimensions(node) -> dict:
    """Sketch constraint values keyed ``dimension:<kind>:<entity>``."""
    sketch = _sketch_of(node)
    if sketch is None:
        return {}
    out = {}
    for expr in getattr(sketch, 'constraints', None) or ():
        key = dimension_key(expr)
        if key is None:
            continue
        value = getattr(expr, 'value', None)
        if value is None:
            continue
        if hasattr(value, 'magnitude') and hasattr(value, 'units'):
            out[key] = type(value)(value.magnitude, value.units)
        else:
            out[key] = _fast_deepcopy(value)
    return out


def _sketch_of(node):
    params = getattr(node, 'params', None) or {}
    sketch = params.get('sketch')
    if sketch is None:
        return None
    if getattr(sketch, 'constraints', None) is None:
        return None
    return sketch


def _entity_name(entity) -> Optional[str]:
    name = getattr(entity, 'name', None)
    return name if isinstance(name, str) and name else None


def dimension_key(expr) -> Optional[str]:
    kind = getattr(expr, 'kind', None)
    if kind not in _DIMENSION_KINDS:
        return None
    if getattr(expr, 'value', None) is None:
        return None
    name = _entity_name(getattr(expr, 'lhs', None))
    if name is None:
        name = _entity_name(getattr(expr, 'rhs', None))
    if name is None:
        return None
    return f'dimension:{kind}:{name}'


def parse_dimension_key(param: str) -> Optional[tuple]:
    """``(kind_or_None, entity_name)`` for a dimension override key."""
    if not isinstance(param, str) or not param:
        return None
    if param.startswith('dimension:'):
        rest = param[len('dimension:'):]
        if ':' in rest:
            kind, name = rest.split(':', 1)
            if kind in _DIMENSION_KINDS and name:
                return kind, name
        if rest:
            return None, rest
        return None
    if ':' in param:
        kind, name = param.split(':', 1)
        if kind in _DIMENSION_KINDS and name:
            return kind, name
    return None, param


def find_dimension(sketch, param: str):
    """The constraint ``param`` names, or ``None``."""
    parsed = parse_dimension_key(param)
    if parsed is None or sketch is None:
        return None
    kind, name = parsed
    for expr in getattr(sketch, 'constraints', None) or ():
        if getattr(expr, 'kind', None) not in _DIMENSION_KINDS:
            continue
        if kind is not None and expr.kind != kind:
            continue
        lhs = _entity_name(getattr(expr, 'lhs', None))
        rhs = _entity_name(getattr(expr, 'rhs', None))
        if name in (lhs, rhs):
            return expr
    return None


def apply_dimension(sketch, param: str, value) -> bool:
    """Write ``value`` onto the matching constraint. True if found."""
    expr = find_dimension(sketch, param)
    if expr is None:
        return False
    expr.value = value
    if expr.kind in ('length', 'radius'):
        other = getattr(expr, 'rhs', None)
        if other is None or _entity_name(other) is None:
            expr.rhs = value
    return True


def resolve_param_key(node, param: str) -> Optional[str]:
    """The ``params`` key ``param`` refers to, or a dimension key."""
    params = getattr(node, 'params', None) or {}
    if param in params and is_overridable_param(param, params.get(param)):
        return param
    aliased = PARAM_ALIASES.get(param)
    if aliased is not None and aliased in params:
        return aliased
    if param.endswith('_si') or param.endswith('_rad'):
        if param in params:
            return param
    sketch = _sketch_of(node)
    if sketch is not None and find_dimension(sketch, param) is not None:
        expr = find_dimension(sketch, param)
        return dimension_key(expr) or f'dimension:{param}'
    return None


def store_override_value(part, node, key: str, value, *, given: str | None = None):
    """Convert ``value`` to the form the live tree stores for ``key``.

    A public alias (``depth``, ``radius``, ``angle``) requires a
    Quantity, the same rule as ``Part.extrude``. The stored SI key
    (``depth_si``) still accepts a bare float so a program can write
    the evaluator's units directly. A string is kept only when the
    live parameter is already a string; length / numeric parameters
    refuse locale text (``1,5``, ``1 500``). A count (int) parameter
    accepts only an exactly integral value (``1e3`` → ``1000``).
    """
    if key.startswith('dimension:'):
        return value
    public = given if given is not None else key
    live = (getattr(node, 'params', None) or {}).get(key)
    feature = getattr(node, 'name', None) or '?'
    value = _coerce_typed_override(
        value, live, feature=feature, param=public)
    if key.endswith('_si'):
        if public in PARAM_ALIASES and not hasattr(value, 'to'):
            raise TypeError(
                OVERRIDE_LENGTH_QUANTITY.format(
                    param=public, got=type(value).__name__)
            )
        return _as_si_length(part, key, value)
    if key.endswith('_rad'):
        if public in PARAM_ALIASES and not hasattr(value, 'to'):
            raise TypeError(
                OVERRIDE_ANGLE_QUANTITY.format(
                    param=public, got=type(value).__name__)
            )
        return _as_si_angle(part, key, value)
    return _fast_deepcopy(value)


def _is_int_param(live) -> bool:
    return isinstance(live, int) and not isinstance(live, bool)


def _is_numeric_param(live) -> bool:
    return isinstance(live, (int, float)) and not isinstance(live, bool)


def _coerce_typed_override(value, live, *, feature, param):
    """Refuse locale text on numeric params; coerce integral count floats."""
    if _is_numeric_param(live) and isinstance(value, str):
        raise ValueError(OVERRIDE_NOT_NUMBER.format(
            feature=feature, param=param, value=value))
    if not _is_int_param(live):
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(OVERRIDE_COUNT_INT.format(
            feature=feature, param=param, value=value))
    number = float(value)
    if not math.isfinite(number) or not float(number).is_integer():
        raise ValueError(OVERRIDE_COUNT_INT.format(
            feature=feature, param=param, value=value))
    return int(number)


def _as_si_length(part, key, value):
    if hasattr(value, 'to') and hasattr(value, 'dimensionality'):
        to_si = getattr(part, '_to_si_length', None)
        if callable(to_si):
            return float(to_si(
                value, _method='Part.set_override', _arg_name=key))
        from kenforma.units import meter
        return float(value.to(meter).magnitude)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    raise TypeError(
        OVERRIDE_LENGTH_QUANTITY.format(param=key, got=type(value).__name__)
    )


def _as_si_angle(part, key, value):
    if hasattr(value, 'to') and hasattr(value, 'dimensionality'):
        to_si = getattr(part, '_to_si_angle', None)
        if callable(to_si):
            return float(to_si(
                value, _method='Part.set_override', _arg_name=key))
        from kenforma.units import radian
        return float(value.to(radian).magnitude)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    raise TypeError(
        OVERRIDE_ANGLE_QUANTITY.format(param=key, got=type(value).__name__)
    )


def resolved_param(factory_rec: dict, cfg: PartConfiguration,
                   feature_key: str, param_key: str):
    """Override if present, otherwise the factory value, otherwise None."""
    stored = cfg.param_overrides.get(feature_key) or {}
    if param_key in stored:
        return _fast_deepcopy(stored[param_key])
    if param_key.startswith('dimension:'):
        dims = factory_rec.get('dimensions') or {}
        if param_key in dims:
            return _fast_deepcopy(dims[param_key])
    params = factory_rec.get('params') or {}
    if param_key in params:
        return _fast_deepcopy(params[param_key])
    return None


def resolved_suppressed(factory_rec: dict, cfg: PartConfiguration,
                        feature_key: str) -> bool:
    if feature_key in cfg.suppress_overrides:
        return bool(cfg.suppress_overrides[feature_key])
    return bool(factory_rec.get('suppressed', False))


def apply_configuration(part, cfg: PartConfiguration, factory: dict) -> None:
    """Write factory + ``cfg`` overrides onto the live feature tree.

    Every feature is restored from its factory record, then the
    configuration's overrides are applied. The walk is deterministic:
    the same factory, the same overrides, and the same tree produce
    the same params and suppression flags.

    Overrides whose feature is gone stay on ``cfg``. They are not
    applied and not dropped; :func:`collect_stale_overrides` lists
    them and activate warns.
    """
    was = getattr(part, '_applying_configuration', False)
    part._applying_configuration = True
    try:
        for node in list(getattr(part, '_features', ()) or ()):
            key = feature_config_key(part, node)
            rec = factory.get(key) or {}
            _restore_factory_node(node, rec)
            overrides = cfg.param_overrides.get(key) or {}
            for param_key, value in overrides.items():
                _apply_one_param(node, param_key, value)
            node.suppressed = resolved_suppressed(rec, cfg, key)
            mark = getattr(node, 'mark_dirty', None)
            if callable(mark):
                mark()
        rebuild = getattr(part, '_rebuild_face_registry', None)
        if callable(rebuild):
            rebuild()
    finally:
        part._applying_configuration = was


def _restore_factory_node(node, rec: dict) -> None:
    params = rec.get('params') or {}
    live = getattr(node, 'params', None)
    if live is not None:
        for key, value in params.items():
            if key in live:
                live[key] = _fast_deepcopy(value)
    dims = rec.get('dimensions') or {}
    sketch = _sketch_of(node)
    if sketch is not None:
        for key, value in dims.items():
            apply_dimension(sketch, key, value)
    node.suppressed = bool(rec.get('suppressed', False))


def _apply_one_param(node, param_key: str, value) -> None:
    if param_key.startswith('dimension:'):
        sketch = _sketch_of(node)
        if sketch is not None:
            apply_dimension(sketch, param_key, value)
        return
    live = getattr(node, 'params', None)
    if live is not None and param_key in live:
        live[param_key] = _fast_deepcopy(value)


def config_id_key(config_id: int) -> str:
    """Stable override key for a registration-time ``_config_id``."""
    return f'#{int(config_id)}'


def is_config_id_key(key) -> bool:
    """True only for ``#<ASCII digits>``. A user name starting with ``#`` is not."""
    return (
        isinstance(key, str)
        and len(key) > 1
        and key.startswith('#')
        and key[1:].isascii()
        and key[1:].isdigit()
    )


def feature_occurrence_key(part, node) -> str:
    """Same-name ordinal stem (``Pad``, ``Pad.occ_2``). Display / migrate."""
    from kenforma.part.feature_names import (
        counts_toward_face_stem, stem_for_rank,
    )

    name = getattr(node, 'name', None)
    if not isinstance(name, str) or not name:
        return ''
    if not counts_toward_face_stem(node):
        return name
    rank = 0
    for feat in getattr(part, '_features', ()) or ():
        if not counts_toward_face_stem(feat):
            continue
        if getattr(feat, 'name', None) != name:
            continue
        rank += 1
        if feat is node:
            return stem_for_rank(name, rank)
    return name


def feature_config_key(part, node) -> str:
    """The lookup key overrides and the factory use for ``node``.

    A registration-time ``_config_id`` is stable across delete,
    insert-before, and rollback. Occurrence stems are the fallback
    for a node that predates the id.
    """
    config_id = getattr(node, '_config_id', None)
    if config_id is not None:
        return config_id_key(config_id)
    return feature_occurrence_key(part, node)


def live_feature_config_keys(part) -> set:
    keys = set()
    for node in getattr(part, '_features', ()) or ():
        key = feature_config_key(part, node)
        if key:
            keys.add(key)
    return keys


def collect_stale_overrides(cfg: PartConfiguration, live_keys) -> list:
    """Overrides on ``cfg`` whose feature key is not on the live tree."""
    live = set(live_keys)
    stale = []
    for key, stored in (cfg.param_overrides or {}).items():
        if key in live:
            continue
        stale.append(StaleConfigurationOverride(
            configuration=cfg.name,
            feature_key=str(key),
            kind='param',
            params=tuple(sorted(str(p) for p in (stored or {}))),
        ))
    for key in cfg.suppress_overrides or {}:
        if key in live:
            continue
        stale.append(StaleConfigurationOverride(
            configuration=cfg.name,
            feature_key=str(key),
            kind='suppress',
        ))
    stale.sort(key=lambda row: (row.feature_key, row.kind))
    return stale


def warn_stale_overrides(cfg: PartConfiguration, stale) -> None:
    """Warn when activate found overrides that no longer resolve."""
    if not stale:
        return
    keys = ', '.join(sorted({row.feature_key for row in stale}))
    warnings.warn(
        CONFIGURATION_STALE_OVERRIDES.format(name=cfg.name, keys=keys),
        UserWarning,
        stacklevel=3,
    )


def factory_record(part, node) -> dict:
    return {
        'params': factory_params(node),
        'dimensions': factory_dimensions(node),
        'suppressed': bool(getattr(node, 'suppressed', False)),
    }


def parse_configuration_table(payload) -> tuple:
    """Return ``(active_or_None, rows)`` from a format-field payload.

    An empty or missing payload is ``(None, [])`` — the load of an
    old file with no configuration fields. ``rows`` items are
    ``{'name', 'params', 'suppress'}``. A bare names-only list
    (``['Default', 'Thin']``) raises ``TypeError``. The dict form
    ``{'configurations': [...], 'active_configuration': ...}``
    adds empty-override rows. A missing ``version`` is accepted
    (files from S1); an unknown version raises.
    """
    if payload is None:
        return None, []
    if not isinstance(payload, dict):
        raise TypeError(
            CONFIGURATION_TABLE_NOT_DICT.format(got=type(payload).__name__))
    nested = payload.get('configuration_table')
    if isinstance(nested, dict) and (
            'rows' in nested or 'configurations' in nested):
        payload = nested
    _check_table_version(payload.get('version'))
    active = payload.get('active')
    if active is None:
        active = payload.get('active_configuration')
    if active is not None:
        active = require_configuration_name(active)
    raw_rows = payload.get('rows')
    if raw_rows is None:
        raw_rows = payload.get('configurations')
    if raw_rows is None:
        return active, []
    if not isinstance(raw_rows, (list, tuple)):
        raise TypeError(
            CONFIGURATION_TABLE_ROWS_NOT_LIST.format(
                got=type(raw_rows).__name__))
    rows = []
    for item in raw_rows:
        rows.append(_parse_configuration_row(item))
    return active, rows


def _check_table_version(version) -> None:
    if version is None:
        return
    try:
        number = int(version)
    except (TypeError, ValueError):
        raise ValueError(
            CONFIGURATION_TABLE_BAD_VERSION.format(got=version)) from None
    if number != CONFIGURATION_TABLE_VERSION:
        raise ValueError(
            CONFIGURATION_TABLE_BAD_VERSION.format(got=version))


def _parse_configuration_row(item) -> dict:
    if isinstance(item, str):
        return {
            'name': require_configuration_name(item),
            'params': {},
            'suppress': {},
        }
    if not isinstance(item, dict):
        raise TypeError(
            CONFIGURATION_TABLE_ROW_NOT_DICT.format(
                got=type(item).__name__))
    name = item.get('name')
    if name is None:
        raise ValueError(CONFIGURATION_TABLE_EMPTY_ROW)
    params = item.get('params')
    if params is None:
        params = item.get('param_overrides')
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise TypeError(
            CONFIGURATION_TABLE_PARAMS_NOT_DICT.format(
                feature=name, got=type(params).__name__))
    suppress = item.get('suppress')
    if suppress is None:
        suppress = item.get('suppress_overrides')
    return {
        'name': require_configuration_name(name),
        'params': decode_override_tree(params),
        'suppress': normalize_suppress_field(suppress),
    }


def normalize_suppress_field(suppress) -> dict:
    """``{feature: bool}`` from a dict or a list of names."""
    if suppress is None:
        return {}
    if isinstance(suppress, dict):
        return {key: bool(flag) for key, flag in suppress.items()}
    if isinstance(suppress, (list, tuple)):
        out = {}
        for name in suppress:
            if not isinstance(name, str) or not name.strip():
                raise ValueError('Override feature name must be non-empty.')
            out[name.strip()] = True
        return out
    raise TypeError(
        CONFIGURATION_TABLE_SUPPRESS_TYPE.format(
            got=type(suppress).__name__))


def empty_configuration_table() -> dict:
    """The format field a new part, or an old file, serializes as."""
    return {
        'version': CONFIGURATION_TABLE_VERSION,
        'active': DEFAULT_CONFIGURATION_NAME,
        'rows': [{
            'name': DEFAULT_CONFIGURATION_NAME,
            'params': {},
            'suppress': {},
        }],
    }


def is_quantity(value) -> bool:
    """True for a pint Quantity (has ``to`` and ``magnitude``)."""
    return hasattr(value, 'to') and hasattr(value, 'magnitude')


def encode_override_value(value):
    """JSON-safe form of one stored override value.

    A Quantity becomes ``{'__qty__': True, 'magnitude', 'units'}``
    so ``to_dict()['configuration_table']`` can ``json.dumps``.
    Other values are deep-copied.
    """
    if is_quantity(value):
        units = getattr(value, 'units', '')
        try:
            unit_s = f'{units:~P}'
        except Exception:
            unit_s = str(units)
        return {
            '__qty__': True,
            'magnitude': float(value.magnitude),
            'units': unit_s,
        }
    return _fast_deepcopy(value)


def decode_override_value(value):
    """Inverse of :func:`encode_override_value`."""
    if isinstance(value, dict) and value.get('__qty__'):
        from kenforma.units import Q_
        return Q_(value['magnitude'], value.get('units') or '')
    return value


def encode_override_tree(params) -> dict:
    """Encode every leaf in a feature→param mapping."""
    out = {}
    for feature, stored in (params or {}).items():
        if isinstance(stored, dict):
            out[feature] = {
                key: encode_override_value(item)
                for key, item in stored.items()
            }
        else:
            out[feature] = encode_override_value(stored)
    return out


def decode_override_tree(params) -> dict:
    """Decode every leaf in a feature→param mapping."""
    out = {}
    for feature, stored in (params or {}).items():
        if isinstance(stored, dict):
            out[feature] = {
                key: decode_override_value(item)
                for key, item in stored.items()
            }
        else:
            out[feature] = decode_override_value(stored)
    return out
