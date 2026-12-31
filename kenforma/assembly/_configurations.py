"""Assembly configuration API — named variants of one instance tree.

``ConfigurationMixin`` is mixed into :class:`~kenforma.assembly.Assembly`.
The table, resolution, and apply walk live in
:mod:`kenforma.assembly.configuration`. This module is the public
methods and the undo / factory hooks.
"""

from __future__ import annotations

from kenforma.part._part_rollback_copy import fast_deepcopy
from contextlib import AbstractContextManager
from typing import Optional

import weakref

from kenforma.assembly.configuration import (
    COMPONENT_PART_CONFIG_UNKNOWN,
    INSTANCE_UNKNOWN,
    MATE_UNKNOWN,
    MATE_UNKNOWN_PARAM,
    RESERVED_CONFIG_ID_NAME,
    AssemblyConfiguration,
    apply_configuration,
    collect_stale_overrides,
    configuration_names,
    configurations_picture,
    default_configuration_table,
    find_configuration,
    instance_config_key,
    instance_factory_record,
    is_reserved_config_name,
    live_instance_config_keys,
    live_mate_config_keys,
    mate_config_key,
    mate_factory_record,
    remap_config_keys,
    require_configuration_name,
    resolve_mate_param_key,
    resolved_component_configuration,
    resolved_instance_suppressed,
    resolved_mate_param,
    resolved_mate_suppressed,
    snapshot_configurations,
    store_mate_override_value,
    warn_stale_overrides,
    _activate_instance_part,
)
from kenforma.part.active import in_source_run
from kenforma.part.configuration import (
    CONFIGURATION_ACTIVE_LOCKED,
    CONFIGURATION_DEFAULT_LOCKED,
    CONFIGURATION_EXISTS,
    DEFAULT_CONFIGURATION_NAME,
)


_UNDO_MAX_DEPTH = 50

# Part → Assembly, so a direct ``part.activate_configuration`` on an
# inserted component records the active-row part-config switch. Weak
# keys keep pickle of the Part clean. Last-wins: one Part inserted
# into two Assemblies records only on the most recent one. Pattern
# clones share a Part, so they share this watch on purpose.
_PART_ASSEMBLY: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def assembly_for_part(part):
    """The Assembly that last inserted or cloned ``part``, or None.

    Last-wins: a Part that lives in two Assemblies notifies only
    the most recent insert. Pattern clones share one Part and
    therefore share this watch.
    """
    if part is None:
        return None
    return _PART_ASSEMBLY.get(part)


class _UndoGroup:
    """One activation of :meth:`Assembly.undo_group`."""

    def __init__(self, assembly, label: str):
        self._assembly = assembly
        self._label = label
        self._token = object()

    def __enter__(self) -> None:
        self._assembly._enter_undo_group(self._label, self._token)

    def __exit__(self, exc_type, exc, tb) -> bool:
        self._assembly._exit_undo_group(self._token, exc_type, exc)
        return False


class ConfigurationMixin:
    """Named configurations on an Assembly.

    See :mod:`kenforma.assembly.configuration`.
    """

    def _init_configurations(self) -> None:
        self._configurations = default_configuration_table()
        self._active_configuration = DEFAULT_CONFIGURATION_NAME
        self._config_factory: dict = {}
        self._next_config_id = 1
        self._applying_configuration = False
        self._undo_stack: list = []
        self._redo_stack: list = []
        self._undo_labels: list = []
        self._redo_labels: list = []
        self._undo_group_depth = 0
        self._undo_group_label = None
        self._undo_group_dirty = False
        self._undo_group_tokens: list = []
        self._undo_group_savepoints: list = []

    def _migrate_configurations(self) -> None:
        """Fill config fields missing from a pickle taken before this API."""
        data = self.__dict__
        if '_configurations' not in data or not data['_configurations']:
            data['_configurations'] = default_configuration_table()
        if '_active_configuration' not in data:
            data['_active_configuration'] = DEFAULT_CONFIGURATION_NAME
        if '_applying_configuration' not in data:
            data['_applying_configuration'] = False
        if '_undo_stack' not in data:
            data['_undo_stack'] = []
            data['_redo_stack'] = []
            data['_undo_labels'] = []
            data['_redo_labels'] = []
        if '_undo_group_depth' not in data:
            data['_undo_group_depth'] = 0
            data['_undo_group_label'] = None
            data['_undo_group_dirty'] = False
            data['_undo_group_tokens'] = []
            data['_undo_group_savepoints'] = []
        missing_factory = '_config_factory' not in data
        if missing_factory:
            data['_config_factory'] = {}
        objects = list(data.get('_instances') or ()) + list(
            data.get('_mates') or ())
        had_ids = any(
            getattr(obj, '_config_id', None) is not None for obj in objects)
        self._assign_missing_config_ids()
        if missing_factory:
            for inst in data.get('_instances') or ():
                key = instance_config_key(self, inst)
                if key:
                    data['_config_factory'][key] = instance_factory_record(inst)
            for mate in data.get('_mates') or ():
                key = mate_config_key(self, mate)
                if key:
                    data['_config_factory'][key] = mate_factory_record(mate)
        else:
            self._remap_config_keys_to_ids(rewrite_hash_ids=had_ids)
        ids = [
            int(getattr(obj, '_config_id', 0) or 0)
            for obj in list(data.get('_instances') or ())
            + list(data.get('_mates') or ())
        ]
        nxt = int(getattr(self, '_next_config_id', 1) or 1)
        highest = max(ids) if ids else 0
        self._next_config_id = max(nxt, highest + 1)
        self._rebind_configuration_watches()

    def _assign_config_id(self, obj) -> None:
        """Give ``obj`` a stable configuration id if it has none."""
        if getattr(obj, '_config_id', None) is not None:
            return
        nxt = int(getattr(self, '_next_config_id', 1) or 1)
        obj._config_id = nxt
        self._next_config_id = nxt + 1

    def _assign_missing_config_ids(self) -> None:
        for inst in getattr(self, '_instances', ()) or ():
            self._assign_config_id(inst)
        for mate in getattr(self, '_mates', ()) or ():
            self._assign_config_id(mate)

    def _remap_config_keys_to_ids(self, *, rewrite_hash_ids=False) -> None:
        """Rewrite name keys onto ``$<id>`` after migrate."""
        stem_to_id = {}
        for inst in getattr(self, '_instances', ()) or ():
            name = getattr(inst, 'name', None)
            key = instance_config_key(self, inst)
            if name and key:
                stem_to_id[name] = key
        for mate in getattr(self, '_mates', ()) or ():
            name = getattr(mate, 'name', None)
            key = mate_config_key(self, mate)
            if name and key:
                stem_to_id[name] = key

        factory = getattr(self, '_config_factory', None)
        if factory:
            self._config_factory = remap_config_keys(
                factory, stem_to_id, rewrite_hash_ids=rewrite_hash_ids)
        for cfg in getattr(self, '_configurations', ()) or ():
            cfg.component_configs = remap_config_keys(
                cfg.component_configs, stem_to_id,
                rewrite_hash_ids=rewrite_hash_ids)
            cfg.suppress_overrides = remap_config_keys(
                cfg.suppress_overrides, stem_to_id,
                rewrite_hash_ids=rewrite_hash_ids)
            cfg.mate_suppress_overrides = remap_config_keys(
                cfg.mate_suppress_overrides, stem_to_id,
                rewrite_hash_ids=rewrite_hash_ids)
            cfg.mate_overrides = remap_config_keys(
                cfg.mate_overrides, stem_to_id,
                rewrite_hash_ids=rewrite_hash_ids)

    def _record_instance_factory(self, instance) -> None:
        self._assign_config_id(instance)
        factory = getattr(self, '_config_factory', None)
        if factory is None:
            self._config_factory = {}
            factory = self._config_factory
        key = instance_config_key(self, instance)
        if key:
            factory[key] = instance_factory_record(instance)
        part = getattr(instance, 'part', None)
        if part is not None:
            self._bind_part_config_watch(part)

    def _record_mate_factory(self, mate) -> None:
        self._assign_config_id(mate)
        factory = getattr(self, '_config_factory', None)
        if factory is None:
            self._config_factory = {}
            factory = self._config_factory
        key = mate_config_key(self, mate)
        if key:
            factory[key] = mate_factory_record(mate)
        object.__setattr__(mate, '_mate_watch', True)

    def _bind_part_config_watch(self, part) -> None:
        if part is None:
            return
        _PART_ASSEMBLY[part] = self

    def _rebind_configuration_watches(self) -> None:
        """Re-attach live-edit hooks after pickle / deepcopy / migrate."""
        for inst in getattr(self, '_instances', ()) or ():
            inst._assembly = self
            part = getattr(inst, 'part', None)
            if part is not None:
                self._bind_part_config_watch(part)
        for mate in getattr(self, '_mates', ()) or ():
            object.__setattr__(mate, '_mate_watch', True)

    def _refuse_reserved_config_name(self, name: str) -> None:
        if is_reserved_config_name(name):
            raise ValueError(RESERVED_CONFIG_ID_NAME.format(name=name))

    def _record_active_instance_suppress(self, instance, suppressed: bool) -> None:
        """Write an instance suppress edit onto the active configuration.

        The caller snapshots undo before changing the live flag.
        Apply and ``set_configuration_suppressed`` skip this path.
        """
        if getattr(self, '_applying_configuration', False):
            return
        key = instance_config_key(self, instance)
        if not key:
            return
        cfg = self._require_configuration(self._active_configuration)
        cfg.suppress_overrides[key] = bool(suppressed)

    def _record_active_mate_edit(self, mate, field: str, value) -> None:
        """Write a live mate edit onto the active configuration.

        The caller snapshots undo before changing the live field.
        """
        if getattr(self, '_applying_configuration', False):
            return
        key = mate_config_key(self, mate)
        if not key:
            return
        cfg = self._require_configuration(self._active_configuration)
        if field == 'suppressed':
            cfg.mate_suppress_overrides[key] = bool(value)
            return
        bag = cfg.mate_overrides.setdefault(key, {})
        bag[field] = fast_deepcopy(value)

    def _record_active_part_configuration(self, part, name: str) -> None:
        """Record a direct ``Part.activate_configuration`` on a component."""
        if getattr(self, '_applying_configuration', False):
            return
        keys = []
        for inst in getattr(self, '_instances', ()) or ():
            if getattr(inst, 'part', None) is part:
                key = instance_config_key(self, inst)
                if key:
                    keys.append(key)
        if not keys:
            return
        cfg = self._require_configuration(self._active_configuration)
        if all(cfg.component_configs.get(key) == name for key in keys):
            return
        self._maybe_push_config_undo()
        for key in keys:
            cfg.component_configs[key] = name

    def _snapshot_part_config_bookkeeping(self) -> dict:
        """Owner component-choice table and history before a Part switch.

        Direct ``Part.activate_configuration`` records into the active
        row and may push assembly undo. A refused switch restores this
        image without re-applying live instance part configs.
        """
        return {
            'configurations': snapshot_configurations(
                getattr(self, '_configurations', None)
                or default_configuration_table()),
            'history': self._history_picture(),
            'undo_group_dirty': bool(
                getattr(self, '_undo_group_dirty', False)),
            'applying_configuration': bool(
                getattr(self, '_applying_configuration', False)),
        }

    def _restore_part_config_bookkeeping(self, snapshot: dict) -> None:
        """Restore component-choice records and history only."""
        self._configurations = snapshot_configurations(
            snapshot.get('configurations')
            or default_configuration_table())
        history = snapshot.get('history')
        if history is not None:
            self._restore_history(history)
        self._undo_group_dirty = bool(
            snapshot.get('undo_group_dirty', False))
        self._applying_configuration = bool(
            snapshot.get('applying_configuration', False))

    def _snapshot_configurations(self) -> dict:
        return {
            'configurations': snapshot_configurations(
                getattr(self, '_configurations', None)
                or default_configuration_table()),
            'active_configuration': getattr(
                self, '_active_configuration', DEFAULT_CONFIGURATION_NAME),
            'config_factory': fast_deepcopy(
                getattr(self, '_config_factory', None) or {}),
            'next_config_id': int(
                getattr(self, '_next_config_id', 1) or 1),
            'instance_live': self._live_instance_picture(),
            'mate_live': self._live_mate_picture(),
        }

    def _live_instance_picture(self) -> dict:
        out = {}
        for inst in getattr(self, '_instances', ()) or ():
            key = instance_config_key(self, inst)
            if not key:
                continue
            part = getattr(inst, 'part', None)
            part_cfg = DEFAULT_CONFIGURATION_NAME
            if part is not None:
                part_cfg = getattr(
                    part, 'active_configuration', DEFAULT_CONFIGURATION_NAME
                ) or DEFAULT_CONFIGURATION_NAME
            transform = getattr(inst, 'transform', None)
            out[key] = {
                'suppressed': bool(getattr(inst, 'suppressed', False)),
                'part_configuration': str(part_cfg),
                'transform': (
                    None if transform is None
                    else fast_deepcopy(transform)
                ),
            }
        return out

    def _live_mate_picture(self) -> dict:
        out = {}
        for mate in getattr(self, '_mates', ()) or ():
            key = mate_config_key(self, mate)
            if not key:
                continue
            out[key] = {
                'suppressed': bool(getattr(mate, 'suppressed', False)),
                'offset_si': float(getattr(mate, 'offset_si', 0.0) or 0.0),
                'angle_rad': float(getattr(mate, 'angle_rad', 0.0) or 0.0),
                'radius_si': float(getattr(mate, 'radius_si', 0.0) or 0.0),
            }
        return out

    def _configurations_picture(self) -> tuple:
        return configurations_picture(
            getattr(self, '_configurations', None)
            or default_configuration_table(),
            getattr(self, '_active_configuration', DEFAULT_CONFIGURATION_NAME),
            getattr(self, '_config_factory', None) or {},
            int(getattr(self, '_next_config_id', 1) or 1),
        )

    def _snapshot_configurations_picture(self, snapshot: dict) -> tuple:
        configs = snapshot.get('configurations')
        if configs is None:
            configs = default_configuration_table()
        return configurations_picture(
            configs,
            snapshot.get(
                'active_configuration', DEFAULT_CONFIGURATION_NAME),
            snapshot.get('config_factory') or {},
            int(snapshot.get('next_config_id') or 1),
        )

    def _restore_configurations(self, snapshot: dict) -> None:
        self._configurations = snapshot_configurations(
            snapshot.get('configurations')
            or default_configuration_table())
        self._active_configuration = snapshot.get(
            'active_configuration', DEFAULT_CONFIGURATION_NAME)
        self._config_factory = fast_deepcopy(
            snapshot.get('config_factory') or {})
        self._next_config_id = int(snapshot.get('next_config_id') or 1)
        was = getattr(self, '_applying_configuration', False)
        self._applying_configuration = True
        try:
            instance_live = snapshot.get('instance_live') or {}
            for inst in list(getattr(self, '_instances', ()) or ()):
                key = instance_config_key(self, inst)
                rec = instance_live.get(key)
                if rec is None:
                    continue
                part_cfg = rec.get('part_configuration')
                if part_cfg:
                    _activate_instance_part(inst, part_cfg)
                inst.suppressed = bool(rec.get('suppressed', False))
                transform = rec.get('transform')
                if transform is not None:
                    inst.transform = fast_deepcopy(transform)
            mate_live = snapshot.get('mate_live') or {}
            for mate in list(getattr(self, '_mates', ()) or ()):
                key = mate_config_key(self, mate)
                rec = mate_live.get(key)
                if rec is None:
                    continue
                mate.suppressed = bool(rec.get('suppressed', False))
                mate.offset_si = float(rec.get('offset_si') or 0.0)
                mate.angle_rad = float(rec.get('angle_rad') or 0.0)
                mate.radius_si = float(rec.get('radius_si') or 0.0)
        finally:
            self._applying_configuration = was

    def _maybe_push_config_undo(self) -> None:
        """Program-API undo. A ``.kenforma`` run records nothing extra."""
        if in_source_run():
            return
        self._push_undo()

    def _push_undo(self) -> None:
        self._push_undo_snapshot(self._snapshot_configurations())

    def _push_undo_snapshot(self, snapshot: dict) -> None:
        """Push a pre-captured snapshot. Used when apply must run first."""
        if in_source_run():
            return
        if getattr(self, '_undo_group_depth', 0):
            self._undo_group_dirty = True
            return
        if not hasattr(self, '_undo_stack'):
            self._undo_stack = []
            self._redo_stack = []
            self._undo_labels = []
            self._redo_labels = []
        self._undo_stack.append(snapshot)
        self._undo_labels.append(None)
        self._trim_history(self._undo_stack, self._undo_labels)
        self._redo_stack.clear()
        self._redo_labels.clear()

    def _trim_history(self, stack: list, labels: list) -> None:
        if len(stack) > _UNDO_MAX_DEPTH:
            stack.pop(0)
            labels.pop(0)

    def _refuse_history_edit_inside_group(self) -> None:
        if getattr(self, '_undo_group_depth', 0):
            raise RuntimeError('undo/redo inside an open undo_group')

    def undo(self) -> bool:
        """Roll back the most recent configuration mutation."""
        self._refuse_history_edit_inside_group()
        if not getattr(self, '_undo_stack', None):
            return False
        label = self._undo_labels[-1]
        snapshot = self._undo_stack[-1]
        current = self._snapshot_configurations()
        self._redo_stack.append(current)
        self._redo_labels.append(label)
        self._trim_history(self._redo_stack, self._redo_labels)
        self._undo_labels.pop()
        self._undo_stack.pop()
        self._restore_configurations(snapshot)
        return True

    def _history_picture(self) -> dict:
        return {
            'undo_stack': list(getattr(self, '_undo_stack', None) or ()),
            'redo_stack': list(getattr(self, '_redo_stack', None) or ()),
            'undo_labels': list(getattr(self, '_undo_labels', None) or ()),
            'redo_labels': list(getattr(self, '_redo_labels', None) or ()),
        }

    def _restore_history(self, picture: dict) -> None:
        self._undo_stack = list(picture['undo_stack'])
        self._redo_stack = list(picture['redo_stack'])
        self._undo_labels = list(picture['undo_labels'])
        self._redo_labels = list(picture['redo_labels'])

    def redo(self) -> bool:
        """Re-apply the most recently undone configuration mutation.

        Model state and both history stacks are snapshotted first.
        Any exception from restore rolls them all back and re-raises,
        so a failed redo leaves ``can_redo`` and the model as they
        were.
        """
        self._refuse_history_edit_inside_group()
        if not getattr(self, '_redo_stack', None):
            return False
        history = self._history_picture()
        current = self._snapshot_configurations()
        try:
            label = self._redo_labels[-1]
            snapshot = self._redo_stack[-1]
            self._undo_stack.append(current)
            self._undo_labels.append(label)
            self._trim_history(self._undo_stack, self._undo_labels)
            self._redo_labels.pop()
            self._redo_stack.pop()
            self._restore_configurations(snapshot)
            return True
        except Exception:
            self._restore_history(history)
            self._restore_configurations(current)
            raise

    @property
    def can_undo(self) -> bool:
        if getattr(self, '_undo_group_depth', 0):
            return False
        return bool(getattr(self, '_undo_stack', None))

    @property
    def can_redo(self) -> bool:
        if getattr(self, '_undo_group_depth', 0):
            return False
        return bool(getattr(self, '_redo_stack', None))

    @property
    def in_undo_group(self) -> bool:
        return bool(getattr(self, '_undo_group_depth', 0))

    @property
    def undo_history(self) -> tuple:
        return tuple(getattr(self, '_undo_labels', ()) or ())

    @property
    def redo_history(self) -> tuple:
        return tuple(getattr(self, '_redo_labels', ()) or ())

    def undo_group(self, label: str) -> AbstractContextManager[None]:
        """Group every mutation in the block into one undo entry."""
        if not isinstance(label, str):
            raise TypeError(
                f'undo_group label must be str, not {type(label).__name__}')
        if not label.strip():
            raise ValueError('undo_group label must be non-empty')
        return _UndoGroup(self, label)

    def _enter_undo_group(self, label: str, token: object) -> None:
        outermost = getattr(self, '_undo_group_depth', 0) == 0
        savepoint = {
            'snapshot': self._snapshot_configurations() if outermost else None,
            'saved_dirty': getattr(self, '_undo_group_dirty', False),
        }
        self._undo_group_tokens.append(token)
        self._undo_group_savepoints.append(savepoint)
        self._undo_group_depth = getattr(self, '_undo_group_depth', 0) + 1
        if outermost:
            self._undo_group_label = label
            self._undo_group_dirty = False

    def _exit_undo_group(self, token: object, exc_type, exc) -> None:
        if (not self._undo_group_tokens
                or self._undo_group_tokens[-1] is not token):
            raise RuntimeError('undo_group exited out of order')
        self._undo_group_depth -= 1
        self._undo_group_tokens.pop()
        savepoint = self._undo_group_savepoints.pop()
        if exc_type is not None:
            if savepoint['snapshot'] is not None:
                self._restore_configurations(savepoint['snapshot'])
            if self._undo_group_depth == 0:
                self._undo_group_label = None
                self._undo_group_dirty = False
            else:
                self._undo_group_dirty = savepoint['saved_dirty']
            return
        if self._undo_group_depth == 0:
            label = self._undo_group_label
            dirty = self._undo_group_dirty
            self._undo_group_label = None
            self._undo_group_dirty = False
            snapshot = savepoint['snapshot']
            if dirty and snapshot is not None:
                if self._configurations_picture() != (
                        self._snapshot_configurations_picture(snapshot)):
                    self._undo_stack.append(snapshot)
                    self._undo_labels.append(label)
                    self._trim_history(self._undo_stack, self._undo_labels)
                    self._redo_stack.clear()
                    self._redo_labels.clear()

    def __copy__(self):
        """Shallow copy with independent configuration tables and empty undo.

        Instances and mates stay shared (shallow). Edits to one
        assembly's configuration table must not leak into the other.
        """
        clone = self.__class__.__new__(self.__class__)
        clone.__dict__.update(self.__dict__)
        clone._configurations = snapshot_configurations(
            getattr(self, '_configurations', None)
            or default_configuration_table())
        clone._config_factory = fast_deepcopy(
            getattr(self, '_config_factory', None) or {})
        clone._undo_stack = []
        clone._redo_stack = []
        clone._undo_labels = []
        clone._redo_labels = []
        clone._undo_group_depth = 0
        clone._undo_group_label = None
        clone._undo_group_dirty = False
        clone._undo_group_tokens = []
        clone._undo_group_savepoints = []
        return clone

    @property
    def configurations(self) -> tuple:
        """Configuration names, in creation order. Always includes Default."""
        configs = getattr(self, '_configurations', None)
        if not configs:
            return (DEFAULT_CONFIGURATION_NAME,)
        return configuration_names(configs)

    @property
    def active_configuration(self) -> str:
        """The configuration the live assembly currently shows."""
        return getattr(
            self, '_active_configuration', DEFAULT_CONFIGURATION_NAME)

    def configuration(self, name: str) -> AssemblyConfiguration:
        """A copy of the named configuration."""
        return self._require_configuration(name).copy()

    def configuration_overrides(self, name: str) -> dict:
        """``{'components', 'suppress', 'mates', 'mate_suppress'}`` for ``name``."""
        cfg = self._require_configuration(name)
        return {
            'components': dict(cfg.component_configs),
            'suppress': dict(cfg.suppress_overrides),
            'mates': fast_deepcopy(cfg.mate_overrides),
            'mate_suppress': dict(cfg.mate_suppress_overrides),
        }

    def add_configuration(
        self,
        name: str,
        *,
        copy_from: Optional[str] = None,
    ) -> AssemblyConfiguration:
        """Add a named configuration.

        With ``copy_from``, the new row starts as a copy of that
        configuration's overrides. Without it, the row is empty and
        resolves to the factory snapshot (as-inserted part configs,
        unsuppressed instances and mates).
        """
        name = require_configuration_name(name)
        self._refuse_existing_configuration(name)
        source = None
        if copy_from is not None:
            source = self._require_configuration(
                require_configuration_name(copy_from))
        self._maybe_push_config_undo()
        if source is not None:
            cfg = source.copy()
            cfg.name = name
        else:
            cfg = AssemblyConfiguration(name)
        self._configurations.append(cfg)
        return cfg.copy()

    def remove_configuration(self, name: str) -> None:
        """Drop a configuration. Default and the active row are refused."""
        name = require_configuration_name(name)
        if name == DEFAULT_CONFIGURATION_NAME:
            raise ValueError(CONFIGURATION_DEFAULT_LOCKED)
        if name == self.active_configuration:
            raise ValueError(CONFIGURATION_ACTIVE_LOCKED.format(name=name))
        self._require_configuration(name)
        self._maybe_push_config_undo()
        self._configurations = [
            cfg for cfg in self._configurations if cfg.name != name
        ]

    def rename_configuration(self, old: str, new: str) -> None:
        """Rename a configuration. The new name must be free."""
        old = require_configuration_name(old)
        new = require_configuration_name(new)
        cfg = self._require_configuration(old)
        if new != old:
            self._refuse_existing_configuration(new)
        self._maybe_push_config_undo()
        cfg.name = new
        if self._active_configuration == old:
            self._active_configuration = new

    def activate_configuration(self, name: str) -> None:
        """Make ``name`` active and rebuild the live assembly from it.

        Factory values are restored, then this configuration's
        overrides are applied. Activating the already-active
        configuration is a no-op (no undo entry). Apply runs before
        the row is marked active and before undo is recorded; a
        refused apply leaves the live tree, the active name, and the
        undo stack unchanged.
        """
        name = require_configuration_name(name)
        cfg = self._require_configuration(name)
        if name == self._active_configuration:
            return
        before = self._snapshot_configurations()
        try:
            apply_configuration(
                self, cfg, getattr(self, '_config_factory', None) or {})
        except Exception:
            self._restore_configurations(before)
            raise
        self._push_undo_snapshot(before)
        self._active_configuration = name
        warn_stale_overrides(
            cfg, self.stale_configuration_overrides(name))

    def stale_configuration_overrides(self, name=None) -> list:
        """Overrides on ``name`` (or every row) whose instance/mate is gone.

        Activate warns when this list is non-empty. The rows stay on
        the configuration; they are not dropped.
        """
        live_i = live_instance_config_keys(self)
        live_m = live_mate_config_keys(self)
        if name is not None:
            cfg = self._require_configuration(
                require_configuration_name(name))
            return collect_stale_overrides(cfg, live_i, live_m)
        stale = []
        for cfg in getattr(self, '_configurations', ()) or ():
            stale.extend(collect_stale_overrides(cfg, live_i, live_m))
        return stale

    def set_component_configuration(
        self, name: str, instance, part_configuration: str,
    ) -> None:
        """Pick the referenced part configuration for ``instance`` on ``name``."""
        name = require_configuration_name(name)
        cfg = self._require_configuration(name)
        inst = self._resolve_config_instance(instance)
        key = instance_config_key(self, inst)
        part_configuration = require_configuration_name(part_configuration)
        self._refuse_unknown_part_configuration(inst, part_configuration)
        self._maybe_push_config_undo()
        cfg.component_configs[key] = part_configuration
        if name == self.active_configuration:
            apply_configuration(
                self, cfg, getattr(self, '_config_factory', None) or {})

    def set_configuration_suppressed(
        self,
        name: str,
        instance,
        suppressed: bool = True,
    ) -> None:
        """Set the suppression override for ``instance`` on ``name``."""
        name = require_configuration_name(name)
        cfg = self._require_configuration(name)
        inst = self._resolve_config_instance(instance)
        key = instance_config_key(self, inst)
        self._maybe_push_config_undo()
        cfg.suppress_overrides[key] = bool(suppressed)
        if name == self.active_configuration:
            was_applying = self._applying_configuration
            self._applying_configuration = True
            try:
                inst.suppressed = bool(suppressed)
            finally:
                self._applying_configuration = was_applying

    def set_mate_suppressed(
        self,
        name: str,
        mate,
        suppressed: bool = True,
    ) -> None:
        """Set the suppression override for ``mate`` on ``name``."""
        name = require_configuration_name(name)
        cfg = self._require_configuration(name)
        mc = self._resolve_config_mate(mate)
        key = mate_config_key(self, mc)
        self._maybe_push_config_undo()
        cfg.mate_suppress_overrides[key] = bool(suppressed)
        if name == self.active_configuration:
            was_applying = self._applying_configuration
            self._applying_configuration = True
            try:
                mc.suppressed = bool(suppressed)
            finally:
                self._applying_configuration = was_applying

    def set_mate_override(self, name: str, mate, param: str, value) -> None:
        """Override one mate parameter (offset / angle / radius) on ``name``."""
        name = require_configuration_name(name)
        cfg = self._require_configuration(name)
        mc = self._resolve_config_mate(mate)
        key = mate_config_key(self, mc)
        if not isinstance(param, str) or not param.strip():
            raise ValueError('Override parameter name must be non-empty.')
        param = param.strip()
        stored_key = resolve_mate_param_key(param)
        if stored_key is None:
            raise ValueError(MATE_UNKNOWN_PARAM.format(
                mate=key or getattr(mc, 'name', mate), param=param))
        stored = store_mate_override_value(
            self, stored_key, value, given=param)
        self._maybe_push_config_undo()
        bag = cfg.mate_overrides.setdefault(key, {})
        bag[stored_key] = stored
        if name == self.active_configuration:
            was_applying = self._applying_configuration
            self._applying_configuration = True
            try:
                setattr(mc, stored_key, stored)
            finally:
                self._applying_configuration = was_applying

    def clear_mate_override(
        self,
        name: str,
        mate,
        param: Optional[str] = None,
    ) -> None:
        """Drop one mate override, or every override on ``mate``."""
        name = require_configuration_name(name)
        cfg = self._require_configuration(name)
        mc = self._resolve_config_mate(mate)
        key = mate_config_key(self, mc)
        if param is not None:
            if not isinstance(param, str) or not param.strip():
                raise ValueError('Override parameter name must be non-empty.')
            stored_key = resolve_mate_param_key(param.strip()) or param.strip()
        else:
            stored_key = None
        self._maybe_push_config_undo()
        if stored_key is None:
            cfg.mate_overrides.pop(key, None)
        else:
            bag = cfg.mate_overrides.get(key)
            if bag is not None:
                bag.pop(stored_key, None)
                if not bag:
                    cfg.mate_overrides.pop(key, None)
        if name == self.active_configuration:
            apply_configuration(
                self, cfg, getattr(self, '_config_factory', None) or {})

    def configure(
        self,
        name: str,
        *,
        components=None,
        suppress=None,
        unsuppress=None,
        suppress_mates=None,
        unsuppress_mates=None,
        mate_overrides=None,
    ) -> None:
        """Set several overrides on one configuration.

        ``components`` is ``{instance: 'Thin'}`` or
        ``{instance: {'configuration': 'Thin', 'suppressed': True}}``.
        ``suppress`` / ``unsuppress`` are instance names.
        ``suppress_mates`` / ``unsuppress_mates`` are mate names.
        ``mate_overrides`` is ``{mate: {param: value}}``.
        One undo entry when called from the program API.
        """
        name = require_configuration_name(name)
        self._require_configuration(name)
        component_items = list(_flatten_components(components))
        suppress_names = list(suppress or ())
        unsuppress_names = list(unsuppress or ())
        mate_suppress_names = list(suppress_mates or ())
        mate_unsuppress_names = list(unsuppress_mates or ())
        mate_items = list(_flatten_mate_overrides(mate_overrides))
        # Resolve before any history write.
        for instance, _part_cfg, _flag in component_items:
            inst = self._resolve_config_instance(instance)
            if _part_cfg is not None:
                self._refuse_unknown_part_configuration(inst, _part_cfg)
        for feat in (*suppress_names, *unsuppress_names):
            self._resolve_config_instance(feat)
        for mate_name in (*mate_suppress_names, *mate_unsuppress_names):
            self._resolve_config_mate(mate_name)
        for mate_name, param, value in mate_items:
            mc = self._resolve_config_mate(mate_name)
            stored_key = resolve_mate_param_key(param)
            if stored_key is None:
                raise ValueError(MATE_UNKNOWN_PARAM.format(
                    mate=mate_config_key(self, mc) or mate_name,
                    param=param,
                ))
            store_mate_override_value(self, stored_key, value, given=param)

        def _apply():
            for instance, part_cfg, flag in component_items:
                if part_cfg is not None:
                    self.set_component_configuration(name, instance, part_cfg)
                if flag is not None:
                    self.set_configuration_suppressed(name, instance, flag)
            for feat in suppress_names:
                self.set_configuration_suppressed(name, feat, True)
            for feat in unsuppress_names:
                self.set_configuration_suppressed(name, feat, False)
            for mate_name in mate_suppress_names:
                self.set_mate_suppressed(name, mate_name, True)
            for mate_name in mate_unsuppress_names:
                self.set_mate_suppressed(name, mate_name, False)
            for mate_name, param, value in mate_items:
                self.set_mate_override(name, mate_name, param, value)

        if in_source_run() or self.in_undo_group:
            _apply()
            return
        with self.undo_group(f'configure {name}'):
            _apply()

    def resolved_component_configuration(
        self, instance, config: Optional[str] = None,
    ) -> str:
        """The part configuration ``config`` (or the active one) would apply."""
        cfg = self._require_configuration(
            require_configuration_name(config)
            if config is not None else self.active_configuration)
        inst = self._resolve_config_instance(instance)
        key = instance_config_key(self, inst)
        rec = (getattr(self, '_config_factory', None) or {}).get(key) or {}
        return resolved_component_configuration(rec, cfg, key)

    def resolved_suppressed(
        self, instance, config: Optional[str] = None,
    ) -> bool:
        """Whether ``config`` (or the active one) suppresses ``instance``."""
        cfg = self._require_configuration(
            require_configuration_name(config)
            if config is not None else self.active_configuration)
        inst = self._resolve_config_instance(instance)
        key = instance_config_key(self, inst)
        rec = (getattr(self, '_config_factory', None) or {}).get(key) or {}
        return resolved_instance_suppressed(rec, cfg, key)

    def resolved_mate_suppressed(
        self, mate, config: Optional[str] = None,
    ) -> bool:
        """Whether ``config`` (or the active one) suppresses ``mate``."""
        cfg = self._require_configuration(
            require_configuration_name(config)
            if config is not None else self.active_configuration)
        mc = self._resolve_config_mate(mate)
        key = mate_config_key(self, mc)
        rec = (getattr(self, '_config_factory', None) or {}).get(key) or {}
        return resolved_mate_suppressed(rec, cfg, key)

    def resolved_mate_param(
        self, mate, param: str, config: Optional[str] = None,
    ):
        """The mate parameter ``config`` (or the active one) would apply."""
        cfg = self._require_configuration(
            require_configuration_name(config)
            if config is not None else self.active_configuration)
        mc = self._resolve_config_mate(mate)
        key = mate_config_key(self, mc)
        stored_key = resolve_mate_param_key(param)
        if stored_key is None:
            raise ValueError(MATE_UNKNOWN_PARAM.format(
                mate=key or getattr(mc, 'name', mate), param=param))
        rec = (getattr(self, '_config_factory', None) or {}).get(key) or {}
        return resolved_mate_param(rec, cfg, key, stored_key)

    def delete_instance(self, instance) -> None:
        """Remove ``instance`` from the live tree.

        Overrides that named it stay on the table. Activate warns.
        The instance is not retargeted onto a later same-name insert.
        """
        inst = self._resolve_config_instance(instance)
        self._instances = [row for row in self._instances if row is not inst]
        for index, row in enumerate(self._instances):
            row._slot_index = index

    def delete_mate(self, mate) -> None:
        """Remove ``mate`` from the live tree.

        Overrides that named it stay on the table. Activate warns.
        """
        mc = self._resolve_config_mate(mate)
        self._mates = [row for row in self._mates if row is not mc]

    def get_instance(self, name: str):
        """The live instance named ``name``, or raise ``ValueError``."""
        return self._resolve_config_instance(name)

    def get_mate(self, name: str):
        """The live mate named ``name``, or raise ``ValueError``."""
        return self._resolve_config_mate(name)

    def _require_configuration(self, name: str) -> AssemblyConfiguration:
        configs = getattr(self, '_configurations', None)
        if not configs:
            self._init_configurations()
            configs = self._configurations
        return find_configuration(configs, name)

    def _refuse_existing_configuration(self, name: str) -> None:
        for cfg in getattr(self, '_configurations', ()) or ():
            if cfg.name == name:
                raise ValueError(CONFIGURATION_EXISTS.format(name=name))

    def _resolve_config_instance(self, instance):
        if not isinstance(instance, str):
            if instance is None:
                raise ValueError(INSTANCE_UNKNOWN.format(name=None))
            for row in getattr(self, '_instances', ()) or ():
                if row is instance:
                    return row
            raise ValueError(INSTANCE_UNKNOWN.format(
                name=getattr(instance, 'name', instance)))
        for row in getattr(self, '_instances', ()) or ():
            if row.name == instance:
                return row
        raise ValueError(INSTANCE_UNKNOWN.format(name=instance))

    def _resolve_config_mate(self, mate):
        if not isinstance(mate, str):
            if mate is None:
                raise ValueError(MATE_UNKNOWN.format(name=None))
            for row in getattr(self, '_mates', ()) or ():
                if row is mate:
                    return row
            raise ValueError(MATE_UNKNOWN.format(
                name=getattr(mate, 'name', mate)))
        matches = [
            row for row in getattr(self, '_mates', ()) or ()
            if row.name == mate
        ]
        if not matches:
            raise ValueError(MATE_UNKNOWN.format(name=mate))
        return matches[0]

    def _refuse_unknown_part_configuration(self, instance, name: str) -> None:
        part = getattr(instance, 'part', None)
        if part is None:
            raise ValueError(COMPONENT_PART_CONFIG_UNKNOWN.format(
                instance=instance.name, name=name))
        names = getattr(part, 'configurations', None) or ()
        if name not in names:
            raise ValueError(COMPONENT_PART_CONFIG_UNKNOWN.format(
                instance=instance.name, name=name))


def _flatten_components(components):
    """Yield ``(instance, part_configuration_or_None, suppressed_or_None)``."""
    if not components:
        return
    if not isinstance(components, dict):
        raise TypeError(
            'configure(components=...) requires a dict, '
            f'got {type(components).__name__}.'
        )
    for key, value in components.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError('Component instance name must be non-empty.')
        key = key.strip()
        if isinstance(value, str):
            yield key, require_configuration_name(value), None
            continue
        if not isinstance(value, dict):
            raise TypeError(
                f'configure component {key!r} needs a part-configuration '
                f'name or a dict, got {type(value).__name__}.'
            )
        part_cfg = value.get('configuration')
        if part_cfg is not None:
            part_cfg = require_configuration_name(part_cfg)
        flag = value.get('suppressed')
        if flag is not None:
            flag = bool(flag)
        if part_cfg is None and flag is None:
            raise ValueError(
                f'configure component {key!r} needs configuration= '
                f'or suppressed=.'
            )
        yield key, part_cfg, flag


def _flatten_mate_overrides(overrides):
    """Yield ``(mate, param, value)`` from the ``configure`` mapping."""
    if not overrides:
        return
    if not isinstance(overrides, dict):
        raise TypeError(
            'configure(mate_overrides=...) requires a dict, '
            f'got {type(overrides).__name__}.'
        )
    for key, value in overrides.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError('Mate name must be non-empty.')
        key = key.strip()
        if not isinstance(value, dict):
            raise TypeError(
                f'configure mate override {key!r} needs a dict of '
                f'parameters, got {type(value).__name__}.'
            )
        for param, item in value.items():
            if not isinstance(param, str) or not param.strip():
                raise ValueError('Override parameter name must be non-empty.')
            yield key, param.strip(), item
