"""Assembly configurations: named per-instance override tables.

An assembly always has at least ``Default``. Each configuration
stores, per component instance, the referenced part configuration
and suppression, plus optional mate suppression and mate-parameter
overrides. Resolution is factory (as-inserted / as-declared), then
that row. Switching the active configuration writes the resolved
values onto the live instances and mates.

Old ``.kenforma`` files never call this API. They load as a single
``Default`` configuration whose live tree is the authored one.

A configuration panel is a later PR. This module is the data model
and the apply walk.
"""

from __future__ import annotations

from kenforma.part._part_rollback_copy import fast_deepcopy
import warnings
from dataclasses import dataclass, field
from typing import Optional

from kenforma.part.configuration import (
    CONFIGURATION_UNKNOWN,
    DEFAULT_CONFIGURATION_NAME,
    require_configuration_name,
)


# Assembly ids live in ``$<digits>``, not the part ``#<digits>``
# namespace, so an instance named ``#2`` cannot collide with id 2.
CONFIG_ID_PREFIX = '$'
RESERVED_CONFIG_ID_NAME = (
    'Name {name!r} is reserved for configuration ids '
    f'(the {CONFIG_ID_PREFIX!r} prefix followed by digits).'
)


CONFIGURATION_STALE_OVERRIDES = (
    'Configuration {name!r} has override(s) for instance(s) or '
    'mate(s) no longer on the assembly: {keys}.'
)
INSTANCE_UNKNOWN = 'No instance is named {name!r}.'
MATE_UNKNOWN = 'No mate is named {name!r}.'
MATE_UNKNOWN_PARAM = 'Mate {mate!r} has no parameter {param!r}.'
COMPONENT_PART_CONFIG_UNKNOWN = (
    "Part of instance {instance!r} has no configuration named {name!r}."
)
OVERRIDE_LENGTH_QUANTITY = (
    'Assembly.set_mate_override({param}=...) requires a length '
    'Quantity (e.g. 2.0 * mm), got {got}.'
)
OVERRIDE_ANGLE_QUANTITY = (
    'Assembly.set_mate_override({param}=...) requires an angle '
    'Quantity (e.g. 45 * degree), got {got}.'
)
SHARED_PART_CONFIG_CONFLICT = (
    'Instances {a!r} and {b!r} share a Part but configuration '
    '{name!r} selects {ca!r} and {cb!r}. Give each instance its '
    'own insert (not a pattern clone) before they can differ.'
)

MATE_PARAM_ALIASES = {
    'offset': 'offset_si',
    'angle': 'angle_rad',
    'radius': 'radius_si',
}
MATE_PARAM_KEYS = frozenset(MATE_PARAM_ALIASES.values())


@dataclass
class AssemblyConfiguration:
    """One named assembly configuration.

    ``component_configs`` is ``instance_key → part configuration name``.
    ``suppress_overrides`` is ``instance_key → bool``.
    ``mate_suppress_overrides`` is ``mate_key → bool``.
    ``mate_overrides`` is ``mate_key → {param_key: stored value}``.
    Missing keys resolve to the factory snapshot, not to another row.
    """

    name: str
    component_configs: dict = field(default_factory=dict)
    suppress_overrides: dict = field(default_factory=dict)
    mate_suppress_overrides: dict = field(default_factory=dict)
    mate_overrides: dict = field(default_factory=dict)

    def copy(self) -> 'AssemblyConfiguration':
        return AssemblyConfiguration(
            name=self.name,
            component_configs=dict(self.component_configs),
            suppress_overrides=dict(self.suppress_overrides),
            mate_suppress_overrides=dict(self.mate_suppress_overrides),
            mate_overrides=fast_deepcopy(self.mate_overrides),
        )


@dataclass(frozen=True)
class StaleAssemblyOverride:
    """An override whose instance or mate is not on the live assembly.

    ``target_key`` is the stable ``$<id>``. The row is kept on the
    configuration; activate warns instead of dropping it.
    """

    configuration: str
    target_key: str
    kind: str
    params: tuple = ()


def default_configuration_table() -> list:
    """The table a new assembly, or an old file, starts with."""
    return [AssemblyConfiguration(DEFAULT_CONFIGURATION_NAME)]


def find_configuration(configs, name: str) -> AssemblyConfiguration:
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
        components = tuple(sorted(
            (str(k), str(v)) for k, v in cfg.component_configs.items()
        ))
        suppress = tuple(sorted(
            (str(k), bool(v)) for k, v in cfg.suppress_overrides.items()
        ))
        mate_suppress = tuple(sorted(
            (str(k), bool(v))
            for k, v in cfg.mate_suppress_overrides.items()
        ))
        mates = []
        for key in sorted(cfg.mate_overrides, key=str):
            stored = cfg.mate_overrides[key]
            mates.append((key, tuple(sorted(
                (str(k), _picture_value(v)) for k, v in stored.items()
            ))))
        rows.append((cfg.name, components, suppress, mate_suppress,
                     tuple(mates)))
    factory_rows = []
    for key in sorted(factory, key=str):
        rec = factory[key]
        factory_rows.append((
            key,
            str(rec.get('part_configuration') or ''),
            bool(rec.get('suppressed', False)),
            _picture_value(rec.get('offset_si')),
            _picture_value(rec.get('angle_rad')),
            _picture_value(rec.get('radius_si')),
            str(rec.get('kind') or ''),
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
    if isinstance(value, float):
        return ('f', value)
    return value


def config_id_key(config_id: int) -> str:
    """Stable override key for a registration-time ``_config_id``."""
    return f'{CONFIG_ID_PREFIX}{int(config_id)}'


def is_config_id_key(key) -> bool:
    """True only for ``$<ASCII digits>``. A user name like ``#2`` is not."""
    return (
        isinstance(key, str)
        and len(key) > 1
        and key.startswith(CONFIG_ID_PREFIX)
        and key[1:].isascii()
        and key[1:].isdigit()
    )


def is_legacy_hash_config_id_key(key) -> bool:
    """True for the unmerged a10257f0 ``#<ASCII digits>`` id keys."""
    return (
        isinstance(key, str)
        and len(key) > 1
        and key.startswith('#')
        and key[1:].isascii()
        and key[1:].isdigit()
    )


def is_reserved_config_name(name) -> bool:
    """True when ``name`` would collide with an internal ``$<id>`` key."""
    return is_config_id_key(name)


def instance_config_key(assembly, instance) -> str:
    """The lookup key overrides and the factory use for ``instance``.

    A registration-time ``_config_id`` is stable across delete and
    a later insert of the same name. The instance name is the
    fallback for a slot that predates the id.
    """
    config_id = getattr(instance, '_config_id', None)
    if config_id is not None:
        return config_id_key(config_id)
    name = getattr(instance, 'name', None)
    return name if isinstance(name, str) else ''


def mate_config_key(assembly, mate) -> str:
    """The lookup key overrides and the factory use for ``mate``."""
    config_id = getattr(mate, '_config_id', None)
    if config_id is not None:
        return config_id_key(config_id)
    name = getattr(mate, 'name', None)
    return name if isinstance(name, str) and name else ''


def live_instance_config_keys(assembly) -> set:
    keys = set()
    for inst in getattr(assembly, '_instances', ()) or ():
        key = instance_config_key(assembly, inst)
        if key:
            keys.add(key)
    return keys


def live_mate_config_keys(assembly) -> set:
    keys = set()
    for mate in getattr(assembly, '_mates', ()) or ():
        key = mate_config_key(assembly, mate)
        if key:
            keys.add(key)
    return keys


def instance_factory_record(instance) -> dict:
    part = getattr(instance, 'part', None)
    part_cfg = DEFAULT_CONFIGURATION_NAME
    if part is not None:
        part_cfg = getattr(
            part, 'active_configuration', DEFAULT_CONFIGURATION_NAME
        ) or DEFAULT_CONFIGURATION_NAME
    return {
        'kind': 'instance',
        'part_configuration': str(part_cfg),
        'suppressed': bool(getattr(instance, 'suppressed', False)),
    }


def mate_factory_record(mate) -> dict:
    return {
        'kind': 'mate',
        'suppressed': bool(getattr(mate, 'suppressed', False)),
        'offset_si': float(getattr(mate, 'offset_si', 0.0) or 0.0),
        'angle_rad': float(getattr(mate, 'angle_rad', 0.0) or 0.0),
        'radius_si': float(getattr(mate, 'radius_si', 0.0) or 0.0),
    }


def resolved_component_configuration(
    factory_rec: dict, cfg: AssemblyConfiguration, instance_key: str,
) -> str:
    if instance_key in cfg.component_configs:
        return str(cfg.component_configs[instance_key])
    return str(
        factory_rec.get('part_configuration') or DEFAULT_CONFIGURATION_NAME
    )


def resolved_instance_suppressed(
    factory_rec: dict, cfg: AssemblyConfiguration, instance_key: str,
) -> bool:
    if instance_key in cfg.suppress_overrides:
        return bool(cfg.suppress_overrides[instance_key])
    return bool(factory_rec.get('suppressed', False))


def resolved_mate_suppressed(
    factory_rec: dict, cfg: AssemblyConfiguration, mate_key: str,
) -> bool:
    if mate_key in cfg.mate_suppress_overrides:
        return bool(cfg.mate_suppress_overrides[mate_key])
    return bool(factory_rec.get('suppressed', False))


def resolved_mate_param(
    factory_rec: dict, cfg: AssemblyConfiguration,
    mate_key: str, param_key: str,
):
    stored = cfg.mate_overrides.get(mate_key) or {}
    if param_key in stored:
        return fast_deepcopy(stored[param_key])
    if param_key in factory_rec:
        return fast_deepcopy(factory_rec[param_key])
    return None


def resolve_mate_param_key(param: str) -> Optional[str]:
    if not isinstance(param, str) or not param.strip():
        return None
    param = param.strip()
    if param in MATE_PARAM_KEYS:
        return param
    return MATE_PARAM_ALIASES.get(param)


def store_mate_override_value(assembly, key: str, value, *, given: str | None = None):
    """Convert ``value`` to the SI form the mate stores for ``key``."""
    public = given if given is not None else key
    if key.endswith('_si'):
        if public in MATE_PARAM_ALIASES and not hasattr(value, 'to'):
            raise TypeError(
                OVERRIDE_LENGTH_QUANTITY.format(
                    param=public, got=type(value).__name__)
            )
        return _as_si_length(assembly, key, value)
    if key.endswith('_rad'):
        if public in MATE_PARAM_ALIASES and not hasattr(value, 'to'):
            raise TypeError(
                OVERRIDE_ANGLE_QUANTITY.format(
                    param=public, got=type(value).__name__)
            )
        return _as_si_angle(assembly, key, value)
    return fast_deepcopy(value)


def _as_si_length(assembly, key, value):
    if hasattr(value, 'to') and hasattr(value, 'dimensionality'):
        to_si = getattr(assembly, '_to_si_length', None)
        if callable(to_si):
            return float(to_si(
                value, _method='Assembly.set_mate_override', _arg_name=key))
        from kenforma.units import meter
        return float(value.to(meter).magnitude)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    raise TypeError(
        OVERRIDE_LENGTH_QUANTITY.format(param=key, got=type(value).__name__)
    )


def _as_si_angle(assembly, key, value):
    if hasattr(value, 'to') and hasattr(value, 'dimensionality'):
        to_si = getattr(assembly, '_to_si_angle', None)
        if callable(to_si):
            return float(to_si(
                value, _method='Assembly.set_mate_override', _arg_name=key))
        from kenforma.units import radian
        return float(value.to(radian).magnitude)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    raise TypeError(
        OVERRIDE_ANGLE_QUANTITY.format(param=key, got=type(value).__name__)
    )


def instance_is_product(instance) -> bool:
    """True when the instance participates in the product."""
    return instance is not None and not bool(
        getattr(instance, 'suppressed', False))


def mate_is_product(mate) -> bool:
    """True when the mate is not suppressed and both ends are present."""
    if mate is None or bool(getattr(mate, 'suppressed', False)):
        return False
    for ent in (getattr(mate, 'entity_a', None), getattr(mate, 'entity_b', None)):
        inst = getattr(ent, 'instance', None) if ent is not None else None
        if inst is not None and not instance_is_product(inst):
            return False
    return True


def collect_stale_overrides(cfg: AssemblyConfiguration,
                            live_instances, live_mates) -> list:
    """Overrides on ``cfg`` whose instance or mate key is gone."""
    live_i = set(live_instances)
    live_m = set(live_mates)
    stale = []
    for key in cfg.component_configs or {}:
        if key in live_i:
            continue
        stale.append(StaleAssemblyOverride(
            configuration=cfg.name,
            target_key=str(key),
            kind='component',
        ))
    for key in cfg.suppress_overrides or {}:
        if key in live_i:
            continue
        stale.append(StaleAssemblyOverride(
            configuration=cfg.name,
            target_key=str(key),
            kind='suppress',
        ))
    for key, stored in (cfg.mate_overrides or {}).items():
        if key in live_m:
            continue
        stale.append(StaleAssemblyOverride(
            configuration=cfg.name,
            target_key=str(key),
            kind='mate_param',
            params=tuple(sorted(str(p) for p in (stored or {}))),
        ))
    for key in cfg.mate_suppress_overrides or {}:
        if key in live_m:
            continue
        stale.append(StaleAssemblyOverride(
            configuration=cfg.name,
            target_key=str(key),
            kind='mate_suppress',
        ))
    stale.sort(key=lambda row: (row.target_key, row.kind))
    return stale


def warn_stale_overrides(cfg: AssemblyConfiguration, stale) -> None:
    """Warn when activate found overrides that no longer resolve."""
    if not stale:
        return
    keys = ', '.join(sorted({row.target_key for row in stale}))
    warnings.warn(
        CONFIGURATION_STALE_OVERRIDES.format(name=cfg.name, keys=keys),
        UserWarning,
        stacklevel=3,
    )


def apply_configuration(assembly, cfg: AssemblyConfiguration,
                        factory: dict) -> None:
    """Write factory + ``cfg`` overrides onto the live assembly.

    Every instance and mate is restored from its factory record, then
    the configuration's overrides are applied. The walk is
    deterministic: the same factory, the same overrides, and the same
    tree produce the same part-config, suppression, and mate params.

    Overrides whose instance or mate is gone stay on ``cfg``. They
    are not applied and not dropped; :func:`collect_stale_overrides`
    lists them and activate warns.
    """
    was = getattr(assembly, '_applying_configuration', False)
    assembly._applying_configuration = True
    try:
        _apply_instances(assembly, cfg, factory)
        _apply_mates(assembly, cfg, factory)
    finally:
        assembly._applying_configuration = was


def _apply_instances(assembly, cfg, factory) -> None:
    planned = []
    for inst in list(getattr(assembly, '_instances', ()) or ()):
        key = instance_config_key(assembly, inst)
        rec = factory.get(key) or {}
        part_cfg = resolved_component_configuration(rec, cfg, key)
        suppressed = resolved_instance_suppressed(rec, cfg, key)
        planned.append((inst, key, part_cfg, suppressed))

    _refuse_shared_part_conflicts(cfg.name, planned)

    for inst, _key, part_cfg, suppressed in planned:
        _activate_instance_part(inst, part_cfg)
        inst.suppressed = bool(suppressed)


def _refuse_shared_part_conflicts(cfg_name, planned) -> None:
    """Two clones that share a Part cannot pick different part configs."""
    by_part = {}
    for inst, _key, part_cfg, _suppressed in planned:
        part = getattr(inst, 'part', None)
        if part is None:
            continue
        marker = by_part.setdefault(id(part), (inst, part_cfg))
        if marker[1] != part_cfg:
            raise ValueError(SHARED_PART_CONFIG_CONFLICT.format(
                a=marker[0].name,
                b=inst.name,
                name=cfg_name,
                ca=marker[1],
                cb=part_cfg,
            ))


def _activate_instance_part(inst, part_cfg: str) -> None:
    part = getattr(inst, 'part', None)
    if part is None:
        return
    activate = getattr(part, 'activate_configuration', None)
    if not callable(activate):
        return
    try:
        activate(part_cfg)
    except ValueError as exc:
        raise ValueError(COMPONENT_PART_CONFIG_UNKNOWN.format(
            instance=inst.name, name=part_cfg,
        )) from exc


def _apply_mates(assembly, cfg, factory) -> None:
    for mate in list(getattr(assembly, '_mates', ()) or ()):
        key = mate_config_key(assembly, mate)
        rec = factory.get(key) or {}
        mate.offset_si = float(
            resolved_mate_param(rec, cfg, key, 'offset_si') or 0.0)
        mate.angle_rad = float(
            resolved_mate_param(rec, cfg, key, 'angle_rad') or 0.0)
        mate.radius_si = float(
            resolved_mate_param(rec, cfg, key, 'radius_si') or 0.0)
        mate.suppressed = resolved_mate_suppressed(rec, cfg, key)


def remap_config_keys(bag, stem_to_id, *, rewrite_hash_ids=False):
    """Rewrite name keys onto ``$<id>`` after migrate. Unknown stay.

    A key that matches a live instance or mate name is remapped even
    when it looks like an id (a true old file keyed ``#2`` for an
    instance of that name). Remaining ``$<digits>`` keys stay.

    When ``rewrite_hash_ids`` is true the pickle already carried
    ``_config_id`` (the unmerged a10257f0 ``#<id>`` format). Those
    keys become ``$<id>`` before any name match, so an instance
    named ``#2`` cannot steal id 2's row.
    """
    if not bag:
        return bag
    out = {}
    for old, value in bag.items():
        if rewrite_hash_ids and is_legacy_hash_config_id_key(old):
            out[CONFIG_ID_PREFIX + old[1:]] = value
        elif old in stem_to_id:
            out[stem_to_id[old]] = value
        elif is_config_id_key(old):
            out[old] = value
        else:
            out[stem_to_id.get(old, old)] = value
    return out
