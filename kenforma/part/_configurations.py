"""Part configuration API — named variants of one feature tree.

``ConfigurationMixin`` is mixed into :class:`~kenforma.part.Part`.
The table, resolution, and apply walk live in
:mod:`kenforma.part.configuration`. This module is the public
methods and the undo / factory hooks.
"""

from __future__ import annotations

import copy
import inspect
import warnings
from pathlib import Path
from typing import Optional

from kenforma.part.active import in_source_run
from kenforma.part.configuration import (
    CONFIGURATION_ACTIVE_LOCKED,
    CONFIGURATION_DEFAULT_LOCKED,
    CONFIGURATION_EXISTS,
    CONFIGURATION_TABLE_STALE_SKIPPED,
    CONFIGURATION_TABLE_VERSION,
    CONFIGURATION_UNKNOWN,
    DEFAULT_CONFIGURATION_NAME,
    OVERRIDE_UNKNOWN_PARAM,
    PartConfiguration,
    apply_configuration,
    collect_stale_overrides,
    configuration_names,
    configurations_picture,
    default_configuration_table,
    empty_configuration_table,
    encode_override_tree,
    factory_record,
    feature_config_key,
    feature_occurrence_key,
    find_configuration,
    is_config_id_key,
    is_overridable_param,
    live_feature_config_keys,
    parse_configuration_table,
    require_configuration_name,
    resolve_param_key,
    resolved_param,
    resolved_suppressed,
    snapshot_configurations,
    store_override_value,
    warn_stale_overrides,
)
from kenforma.part.design_table import (
    emit_design_table,
    parse_design_table,
)
from kenforma.part.feature_names import (
    AmbiguousFeatureName,
    FeatureNameError,
    ambiguous_name_message,
)


def _direct_activation_release_warning_stacklevel() -> int:
    """``warnings.warn`` stacklevel that names the first caller
    outside this module.

    Counted from ``warnings.warn``. This helper's own frame is
    skipped so the count starts at the function that called both.
    ``activate_configuration`` and ``set_active_configuration``
    both live here, so either call site attributes the warning
    to user code.
    """
    here = Path(__file__).resolve()
    frame = inspect.currentframe()
    if frame is not None:
        frame = frame.f_back
    level = 1
    while frame is not None:
        try:
            filename = Path(frame.f_code.co_filename).resolve()
        except (OSError, TypeError, ValueError):
            return max(level, 2)
        if filename != here:
            return max(level, 2)
        frame = frame.f_back
        level += 1
    return 2


class ConfigurationMixin:
    """Named configurations on a Part.

    ``add_configuration`` / ``set_active_configuration`` are the
    S1 public mutators. ``configuration_table`` /
    ``apply_configuration_table`` are the ``.kenforma`` format
    fields. ``design_table`` / ``apply_design_table`` are the S2
    spreadsheet driver. See :mod:`kenforma.part.configuration`.
    """

    def _init_configurations(self) -> None:
        self._configurations = default_configuration_table()
        self._active_configuration = DEFAULT_CONFIGURATION_NAME
        self._config_factory: dict = {}
        self._next_config_id = 1
        self._applying_configuration = False

    def _migrate_configurations(self) -> None:
        """Fill config fields missing from a pickle taken before this API."""
        data = self.__dict__
        if '_configurations' not in data or not data['_configurations']:
            data['_configurations'] = default_configuration_table()
        if '_active_configuration' not in data:
            data['_active_configuration'] = DEFAULT_CONFIGURATION_NAME
        if '_applying_configuration' not in data:
            data['_applying_configuration'] = False
        missing_factory = '_config_factory' not in data
        if missing_factory:
            data['_config_factory'] = {}
        self._assign_missing_config_ids()
        if missing_factory:
            for node in data.get('_features') or ():
                key = feature_config_key(self, node)
                if key:
                    data['_config_factory'][key] = factory_record(self, node)
        else:
            self._remap_config_keys_to_ids()
        ids = [
            int(getattr(node, '_config_id', 0) or 0)
            for node in data.get('_features') or ()
        ]
        nxt = int(getattr(self, '_next_config_id', 1) or 1)
        highest = max(ids) if ids else 0
        self._next_config_id = max(nxt, highest + 1)

    def _assign_config_id(self, node) -> None:
        """Give ``node`` a stable configuration id if it has none."""
        if getattr(node, '_config_id', None) is not None:
            return
        nxt = int(getattr(self, '_next_config_id', 1) or 1)
        node._config_id = nxt
        self._next_config_id = nxt + 1

    def _assign_missing_config_ids(self) -> None:
        for node in getattr(self, '_features', ()) or ():
            self._assign_config_id(node)

    def _remap_config_keys_to_ids(self) -> None:
        """Rewrite occurrence-stem keys onto ``#<id>`` after migrate."""
        stem_to_id = {}
        for node in getattr(self, '_features', ()) or ():
            stem = feature_occurrence_key(self, node)
            key = feature_config_key(self, node)
            if stem and key:
                stem_to_id[stem] = key

        def _remap(bag):
            if not bag:
                return bag
            out = {}
            for old, value in bag.items():
                if is_config_id_key(old):
                    out[old] = value
                else:
                    out[stem_to_id.get(old, old)] = value
            return out

        factory = getattr(self, '_config_factory', None)
        if factory:
            self._config_factory = _remap(factory)
        for cfg in getattr(self, '_configurations', ()) or ():
            cfg.param_overrides = _remap(cfg.param_overrides)
            cfg.suppress_overrides = _remap(cfg.suppress_overrides)

    def _record_config_factory(self, node) -> None:
        """Capture factory params / dimensions after a feature is stored."""
        self._assign_config_id(node)
        factory = getattr(self, '_config_factory', None)
        if factory is None:
            self._config_factory = {}
            factory = self._config_factory
        key = feature_config_key(self, node)
        if key:
            factory[key] = factory_record(self, node)

    def _record_active_suppress(self, node, suppressed: bool) -> None:
        """Write a suppress edit onto the active configuration.

        ``Default`` stores the flag on its override table, so a later
        sibling configuration does not inherit it unless ``copy_from``
        asked for that. The live ``node.suppressed`` flag is the
        caller's responsibility.
        """
        key = feature_config_key(self, node)
        if not key:
            return
        cfg = self._require_configuration(self._active_configuration)
        cfg.suppress_overrides[key] = bool(suppressed)

    def _record_active_param_edit(self, node, key, value) -> None:
        """Record an in-place params write onto the active configuration.

        Undo-group tweaks and UI edits write ``params[key]`` on the
        live node. Without this, activate restores factory then the
        stored overrides and the edit is lost. ``Default`` stores the
        value on its row (the base table). Apply / file runs skip.
        """
        if getattr(self, '_applying_configuration', False):
            return
        if in_source_run():
            return
        if not is_overridable_param(key, value):
            return
        feat_key = feature_config_key(self, node)
        if not feat_key:
            return
        rec = (getattr(self, '_config_factory', None) or {}).get(feat_key) or {}
        factory_params = rec.get('params') or {}
        if key not in factory_params:
            return
        cfg = self._require_configuration(self._active_configuration)
        bag = cfg.param_overrides.setdefault(feat_key, {})
        bag[key] = copy.deepcopy(value)

    def _snapshot_configurations(self) -> dict:
        return {
            'configurations': snapshot_configurations(
                getattr(self, '_configurations', None)
                or default_configuration_table()),
            'active_configuration': getattr(
                self, '_active_configuration', DEFAULT_CONFIGURATION_NAME),
            'config_factory': copy.deepcopy(
                getattr(self, '_config_factory', None) or {}),
            'next_config_id': int(
                getattr(self, '_next_config_id', 1) or 1),
        }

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

    def _maybe_push_config_undo(self) -> None:
        """Program-API undo. A ``.kenforma`` run records nothing extra."""
        self._ensure_owned()
        if in_source_run():
            return
        self._push_undo()

    @property
    def configurations(self) -> tuple:
        """Configuration names, in creation order. Always includes Default."""
        configs = getattr(self, '_configurations', None)
        if not configs:
            return (DEFAULT_CONFIGURATION_NAME,)
        return configuration_names(configs)

    @property
    def active_configuration(self) -> str:
        """The configuration the live tree currently shows."""
        return getattr(
            self, '_active_configuration', DEFAULT_CONFIGURATION_NAME)

    def configuration(self, name: str) -> PartConfiguration:
        """A copy of the named configuration."""
        return self._require_configuration(name).copy()

    def configuration_overrides(self, name: str) -> dict:
        """``{'params': {...}, 'suppress': {...}}`` for ``name``."""
        cfg = self._require_configuration(name)
        return {
            'params': copy.deepcopy(cfg.param_overrides),
            'suppress': dict(cfg.suppress_overrides),
        }

    def add_configuration(
        self,
        name: str,
        *,
        copy_from: Optional[str] = None,
    ) -> PartConfiguration:
        """Add a named configuration.

        With ``copy_from``, the new row starts as a copy of that
        configuration's overrides. Without it, the row is empty and
        resolves to the factory snapshot (registration-time params,
        unsuppressed unless the feature was suppressed at register).
        """
        self._ensure_owned()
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
            cfg = PartConfiguration(name)
        self._configurations.append(cfg)
        return cfg.copy()

    def remove_configuration(self, name: str) -> None:
        """Drop a configuration. Default and the active row are refused."""
        self._ensure_owned()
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
        self._ensure_owned()
        old = require_configuration_name(old)
        new = require_configuration_name(new)
        cfg = self._require_configuration(old)
        if new != old:
            self._refuse_existing_configuration(new)
        self._maybe_push_config_undo()
        cfg.name = new
        if self._active_configuration == old:
            self._active_configuration = new

    def set_active_configuration(self, name: str) -> None:
        """Make ``name`` active and rebuild the live tree from it.

        Factory values are restored, then this configuration's
        overrides are applied. Setting the already-active
        configuration is a no-op (no undo entry).
        """
        self.activate_configuration(name)

    def _snapshot_direct_activation_state(self) -> dict:
        """Pre-switch Part image. Feature nodes are shared until COW.

        A successful switch discards this picture. Failure restores
        it after :meth:`_seal_direct_activation_checkpoint` has
        copy-on-written live nodes into the parked snapshot. Forcing
        ``_snapshot_state_deep`` here copied the whole tree on every
        success path with no benefit.
        """
        return self._snapshot_state()

    def _register_direct_activation_checkpoint(self, snapshot) -> object:
        """Park ``snapshot`` where FeatureNode COW will detach into it.

        ``_detach_live_node_from_history`` scans undo / redo and
        ``_undo_group_savepoints``. The checkpoint is not a history
        entry; activate always removes it before returning.
        """
        token = object()
        saves = getattr(self, '_undo_group_savepoints', None)
        if saves is None:
            self._undo_group_savepoints = []
            saves = self._undo_group_savepoints
        saves.append({
            'snapshot': snapshot,
            '_direct_activation_token': token,
        })
        return token

    def _release_direct_activation_checkpoint(self, token) -> None:
        if token is None:
            raise RuntimeError(
                'direct-activation checkpoint token is missing')
        saves = getattr(self, '_undo_group_savepoints', None)
        if saves:
            for index in range(len(saves) - 1, -1, -1):
                item = saves[index]
                if (
                    isinstance(item, dict)
                    and item.get('_direct_activation_token') is token
                ):
                    del saves[index]
                    return
        raise RuntimeError(
            'direct-activation checkpoint token was not found')

    def _seal_direct_activation_checkpoint(self) -> None:
        """Copy-on-write every live node into parked snapshots.

        ``apply_configuration`` writes sketch dimensions in place
        before ``FeatureNode`` field COW runs. Detaching first freezes
        the pre-apply image in the activation checkpoint and the undo
        entry without a second whole-tree deepcopy.
        """
        detach = getattr(self, '_detach_live_node_from_history', None)
        if not callable(detach):
            return
        for node in list(getattr(self, '_features', ()) or ()):
            detach(node)

    def _direct_activation_history_picture(self) -> dict:
        """Undo/redo stacks and flags a refused switch must put back."""
        return {
            'undo_stack': list(getattr(self, '_undo_stack', None) or ()),
            'redo_stack': list(getattr(self, '_redo_stack', None) or ()),
            'undo_labels': list(getattr(self, '_undo_labels', None) or ()),
            'redo_labels': list(getattr(self, '_redo_labels', None) or ()),
            'undo_group_dirty': bool(
                getattr(self, '_undo_group_dirty', False)),
            'applying_configuration': bool(
                getattr(self, '_applying_configuration', False)),
        }

    def _restore_direct_activation_history(self, picture: dict) -> None:
        self._undo_stack = list(picture['undo_stack'])
        self._redo_stack = list(picture['redo_stack'])
        self._undo_labels = list(picture['undo_labels'])
        self._redo_labels = list(picture['redo_labels'])
        self._undo_group_dirty = bool(picture.get('undo_group_dirty', False))
        self._applying_configuration = bool(
            picture.get('applying_configuration', False))
        notify = getattr(self, '_notify_history_changed', None)
        if callable(notify):
            notify()

    def _rollback_failed_direct_activation(
        self, part_before, history, owner, owner_before,
    ) -> None:
        """Put Part and owner bookkeeping back to the pre-call image."""
        if part_before is not None:
            self._restore_state(part_before)
        if history is not None:
            self._restore_direct_activation_history(history)
        if owner is None or owner_before is None:
            return
        restore = getattr(owner, '_restore_part_config_bookkeeping', None)
        if callable(restore):
            restore(owner_before)

    def activate_configuration(self, name: str) -> None:
        """Make ``name`` active and rebuild the live tree from it.

        Factory values are restored, then this configuration's
        overrides are applied. Activating the already-active
        configuration is a no-op (no undo entry).

        ``set_active_configuration`` is the S1 public name and
        calls this method.

        A failure after any live change or owner-component record
        restores the pre-call Part image, history, flags, and the
        owning assembly's component-choice bookkeeping, then
        re-raises. A missing parked checkpoint on that path is
        warned and noted on the exception that actually propagates
        (the original, or the rollback error if restore itself
        failed); it does not replace it. KeyboardInterrupt and
        SystemExit skip rollback; a failed release still notes
        them and cannot replace the interrupt.
        """
        self._ensure_owned()
        name = require_configuration_name(name)
        cfg = self._require_configuration(name)
        if name == self._active_configuration:
            return
        # Notify before apply so the assembly can snapshot the old
        # live part-config. Apply then writes the new one.
        from kenforma.assembly._configurations import assembly_for_part
        owner = assembly_for_part(self)
        owner_before = None
        if owner is not None:
            snap = getattr(owner, '_snapshot_part_config_bookkeeping', None)
            if callable(snap):
                owner_before = snap()
        part_before = self._snapshot_direct_activation_state()
        history = self._direct_activation_history_picture()
        checkpoint = self._register_direct_activation_checkpoint(part_before)
        in_flight = None
        try:
            try:
                if owner is not None:
                    record = getattr(
                        owner, '_record_active_part_configuration', None)
                    if callable(record):
                        record(self, name)
                self._maybe_push_config_undo()
                self._seal_direct_activation_checkpoint()
                self._active_configuration = name
                apply_configuration(
                    self, cfg, getattr(self, '_config_factory', None) or {})
                invalidate = getattr(self, '_invalidate_frozen_cache', None)
                if callable(invalidate):
                    invalidate()
                warn_stale_overrides(
                    cfg, self.stale_configuration_overrides(name))
            except Exception as exc:
                in_flight = exc
                try:
                    self._rollback_failed_direct_activation(
                        part_before, history, owner, owner_before)
                except BaseException as rollback_err:
                    in_flight = rollback_err
                    raise
                raise
            except BaseException as exc:
                # KeyboardInterrupt / SystemExit: record for cleanup
                # diagnostics, but do not roll back.
                in_flight = exc
                raise
        finally:
            release_err = None
            try:
                self._release_direct_activation_checkpoint(checkpoint)
            except RuntimeError as err:
                if in_flight is None:
                    raise
                release_err = err
            if release_err is not None:
                in_flight.add_note(
                    'direct-activation checkpoint release failed: '
                    f'{release_err}'
                )
                try:
                    warnings.warn(
                        'direct-activation checkpoint release failed while '
                        f'an exception was in flight: {release_err}',
                        RuntimeWarning,
                        stacklevel=(
                            _direct_activation_release_warning_stacklevel()),
                    )
                except Warning:
                    # An error filter raises the warning instance.
                    # Swallow only that so it cannot replace the
                    # in-flight exception. Hook or formatting
                    # failures are not Warning and still propagate.
                    pass

    def configuration_table(self) -> dict:
        """Format field: ``{'version', 'active', 'rows'}`` for this part.

        Each row is ``{'name', 'params', 'suppress'}``. ``params``
        is ``{feature: {param: stored value}}`` using the feature
        name when it is unique, otherwise the occurrence stem.
        Quantity leaves are encoded so ``to_dict`` is JSON-safe.
        Old files that never set a table serialize as Default.
        """
        configs = getattr(self, '_configurations', None)
        if not configs:
            return empty_configuration_table()
        key_to_name = {}
        for node in getattr(self, '_features', ()) or ():
            key = feature_config_key(self, node)
            if key:
                key_to_name[key] = self._format_config_feature_name(node)
        rows = []
        for cfg in configs:
            params = {}
            for feat_key, stored in (cfg.param_overrides or {}).items():
                name = key_to_name.get(feat_key, feat_key)
                params[name] = encode_override_tree({'_': stored})['_']
            suppress = {}
            for feat_key, flag in (cfg.suppress_overrides or {}).items():
                name = key_to_name.get(feat_key, feat_key)
                suppress[name] = bool(flag)
            rows.append({
                'name': cfg.name,
                'params': params,
                'suppress': suppress,
            })
        return {
            'version': CONFIGURATION_TABLE_VERSION,
            'active': getattr(
                self, '_active_configuration', DEFAULT_CONFIGURATION_NAME),
            'rows': rows,
        }

    def apply_configuration_table(self, payload) -> None:
        """Load named configurations from a format-field table.

        ``payload`` is ``{'version', 'active', 'rows'}``. A
        missing or empty payload is a no-op (old files have no
        fields) and pushes no undo entry. Each row is
        ``{'name', 'params', 'suppress'}``. ``params`` is
        ``{feature: {param: value}}`` or ``{feature.param: value}``.
        ``suppress`` is a feature→bool map or a list of names.
        An unknown parameter name raises ``ValueError``. A removed
        ``#<id>`` key is skipped with a warning. An unknown or
        ambiguous feature name raises. Existing rows are replaced
        wholesale.
        """
        active, rows = parse_configuration_table(payload)
        if not rows and active is None:
            return
        self._install_configuration_rows(
            rows,
            active,
            label='apply configuration table',
            keep_unlisted=False,
        )

    def design_table(self, table=None, *, active=None):
        """Spreadsheet driver for named configurations.

        With no arguments, return
        ``{'version', 'active', 'headers', 'rows'}``. With a
        table (2-D list, record dicts, CSV text, or path), create
        and fill the named rows. ``active=`` selects the live row.
        Unlisted configurations stay on the part. A relative CSV
        path resolves against this part's ``_source_path`` (the
        ``.kenforma`` file), then the calling script, then the
        process cwd (REPL / notebook).
        """
        if table is None:
            if active is not None:
                raise TypeError(
                    'Part.design_table(active=...) needs a table; '
                    'use set_active_configuration to switch.'
                )
            return emit_design_table(self)
        self.apply_design_table(table, active=active)
        return None

    def apply_design_table(self, table, *, active=None) -> None:
        """Create and fill configuration rows from a spreadsheet table.

        See :meth:`design_table`. One undo group. Rows named in the
        table replace that configuration's overrides; names the
        table does not list are kept.
        """
        payload = parse_design_table(table, active=active, part=self)
        self._install_configuration_rows(
            payload['rows'],
            payload.get('active'),
            label='apply design table',
            keep_unlisted=True,
        )

    def _install_configuration_rows(
        self,
        rows,
        active,
        *,
        label: str,
        keep_unlisted: bool,
    ) -> None:
        prepared = []
        seen = set()
        skipped = []
        for row in rows:
            name = row['name']
            if name in seen:
                raise ValueError(CONFIGURATION_EXISTS.format(name=name))
            seen.add(name)
            params = {}
            for feature, param, value in _flatten_overrides(
                    row['params'] or None):
                node = self._try_resolve_config_feature(feature)
                if node is None:
                    skipped.append(feature)
                    continue
                feat_key = feature_config_key(self, node)
                stored_key = resolve_param_key(node, param)
                if stored_key is None:
                    raise ValueError(OVERRIDE_UNKNOWN_PARAM.format(
                        feature=feat_key or getattr(node, 'name', feature),
                        param=param,
                    ))
                bag = params.setdefault(feat_key, {})
                bag[stored_key] = store_override_value(
                    self, node, stored_key, value, given=param)
            suppress_map = {}
            for feature, flag in (row['suppress'] or {}).items():
                node = self._try_resolve_config_feature(feature)
                if node is None:
                    skipped.append(feature)
                    continue
                suppress_map[feature_config_key(self, node)] = bool(flag)
            prepared.append((name, params, suppress_map))

        by_name = {
            name: (params, suppress) for name, params, suppress in prepared
        }
        if keep_unlisted:
            names = []
            for cfg in getattr(self, '_configurations', ()) or ():
                names.append(cfg.name)
                if cfg.name not in by_name:
                    by_name[cfg.name] = (
                        copy.deepcopy(cfg.param_overrides),
                        dict(cfg.suppress_overrides),
                    )
            for name, _, _ in prepared:
                if name not in names:
                    names.append(name)
        else:
            names = [name for name, _, _ in prepared]
        if DEFAULT_CONFIGURATION_NAME not in by_name:
            names.insert(0, DEFAULT_CONFIGURATION_NAME)
            by_name[DEFAULT_CONFIGURATION_NAME] = ({}, {})
        if active is None:
            current = getattr(
                self, '_active_configuration', DEFAULT_CONFIGURATION_NAME)
            active = (
                current if current in by_name
                else DEFAULT_CONFIGURATION_NAME
            )
        elif active not in by_name:
            raise ValueError(CONFIGURATION_UNKNOWN.format(name=active))

        def _apply():
            new_rows = []
            for name in names:
                params, suppress = by_name[name]
                new_rows.append(PartConfiguration(
                    name=name,
                    param_overrides=copy.deepcopy(params),
                    suppress_overrides=dict(suppress),
                ))
            from kenforma.assembly._configurations import assembly_for_part
            owner = assembly_for_part(self)
            if owner is not None and active != self._active_configuration:
                record = getattr(
                    owner, '_record_active_part_configuration', None)
                if callable(record):
                    record(self, active)
            self._maybe_push_config_undo()
            self._configurations = new_rows
            self._active_configuration = active
            cfg = self._require_configuration(active)
            apply_configuration(
                self, cfg, getattr(self, '_config_factory', None) or {})
            warn_stale_overrides(
                cfg, self.stale_configuration_overrides(active))
            if skipped:
                keys = ', '.join(sorted(set(str(k) for k in skipped)))
                warnings.warn(
                    CONFIGURATION_TABLE_STALE_SKIPPED.format(keys=keys),
                    UserWarning,
                    stacklevel=3,
                )

        if in_source_run() or self.in_undo_group:
            _apply()
            return
        with self.undo_group(label):
            _apply()

    def _try_resolve_config_feature(self, feature):
        """Live node, or ``None`` only for a removed ``#<id>`` key.

        An unknown or ambiguous public name raises. Stale
        ``#<id>`` keys from ``configuration_table()`` after a
        delete are skipped with a warning on apply.
        """
        try:
            return self._resolve_config_feature(feature)
        except FeatureNameError:
            if isinstance(feature, str) and is_config_id_key(feature):
                return None
            raise

    def _format_config_feature_name(self, node) -> str:
        """Public feature key for a format-field row."""
        name = getattr(node, 'name', None)
        if isinstance(name, str) and name:
            try:
                found = self.get_feature(name)
            except AmbiguousFeatureName:
                return (
                    feature_occurrence_key(self, node)
                    or feature_config_key(self, node)
                )
            if found is node:
                return name
        return (
            feature_occurrence_key(self, node)
            or feature_config_key(self, node)
        )

    def stale_configuration_overrides(self, name=None) -> list:
        """Overrides on ``name`` (or every row) whose feature is gone.

        Activate warns when this list is non-empty. The rows stay on
        the configuration; they are not dropped.
        """
        live = live_feature_config_keys(self)
        if name is not None:
            cfg = self._require_configuration(
                require_configuration_name(name))
            return collect_stale_overrides(cfg, live)
        stale = []
        for cfg in getattr(self, '_configurations', ()) or ():
            stale.extend(collect_stale_overrides(cfg, live))
        return stale

    def set_override(self, name: str, feature, param: str, value) -> None:
        """Override one parameter or sketch dimension on ``name``.

        ``feature`` is a name, an occurrence stem, or a live node.
        ``param`` is a FeatureNode key (``depth_si``), a public alias
        (``depth``), or a sketch dimension (``L1``, ``length:L1``).
        A length/angle Quantity is converted to the SI form the
        evaluator reads. The live tree updates only when ``name`` is
        the active configuration.
        """
        self._ensure_owned()
        name = require_configuration_name(name)
        cfg = self._require_configuration(name)
        node = self._resolve_config_feature(feature)
        key = feature_config_key(self, node)
        if not isinstance(param, str) or not param.strip():
            raise ValueError('Override parameter name must be non-empty.')
        param = param.strip()
        stored_key = resolve_param_key(node, param)
        if stored_key is None:
            raise ValueError(OVERRIDE_UNKNOWN_PARAM.format(
                feature=key or node.name, param=param))
        stored = store_override_value(
            self, node, stored_key, value, given=param)
        self._maybe_push_config_undo()
        bag = cfg.param_overrides.setdefault(key, {})
        had_override = stored_key in bag
        previous_override = bag.get(stored_key)
        bag[stored_key] = stored
        if name == self.active_configuration:
            try:
                self._apply_live_override(node, stored_key, stored)
            except Exception:
                if had_override:
                    bag[stored_key] = previous_override
                else:
                    bag.pop(stored_key, None)
                    if not bag:
                        cfg.param_overrides.pop(key, None)
                raise

    def clear_override(
        self,
        name: str,
        feature,
        param: Optional[str] = None,
    ) -> None:
        """Drop one override, or every override on ``feature``."""
        self._ensure_owned()
        name = require_configuration_name(name)
        cfg = self._require_configuration(name)
        node = self._resolve_config_feature(feature)
        key = feature_config_key(self, node)
        if param is not None:
            if not isinstance(param, str) or not param.strip():
                raise ValueError('Override parameter name must be non-empty.')
            stored_key = resolve_param_key(node, param.strip()) or param.strip()
        else:
            stored_key = None
        self._maybe_push_config_undo()
        if stored_key is None:
            cfg.param_overrides.pop(key, None)
        else:
            bag = cfg.param_overrides.get(key)
            if bag is not None:
                bag.pop(stored_key, None)
                if not bag:
                    cfg.param_overrides.pop(key, None)
        if name == self.active_configuration:
            apply_configuration(
                self, cfg, getattr(self, '_config_factory', None) or {})

    def set_configuration_suppressed(
        self,
        name: str,
        feature,
        suppressed: bool = True,
    ) -> None:
        """Set the suppression override for ``feature`` on ``name``."""
        self._ensure_owned()
        name = require_configuration_name(name)
        cfg = self._require_configuration(name)
        node = self._resolve_config_feature(feature)
        key = feature_config_key(self, node)
        self._maybe_push_config_undo()
        cfg.suppress_overrides[key] = bool(suppressed)
        if name == self.active_configuration:
            node.suppressed = bool(suppressed)
            hook = getattr(self, '_invalidate_frozen_if_feature', None)
            if callable(hook):
                hook(node)
            self._rebuild_face_registry()

    def configure(
        self,
        name: str,
        *,
        overrides=None,
        suppress=None,
        unsuppress=None,
    ) -> None:
        """Set several overrides on one configuration.

        ``overrides`` is ``{feature: {param: value}}`` or
        ``{feature.param: value}``. ``suppress`` / ``unsuppress`` are
        iterables of feature names. One undo entry when called from
        the program API.
        """
        self._ensure_owned()
        name = require_configuration_name(name)
        self._require_configuration(name)
        items = list(_flatten_overrides(overrides))
        suppress_names = list(suppress or ())
        unsuppress_names = list(unsuppress or ())
        # Resolve before any history write.
        for feature, param, value in items:
            node = self._resolve_config_feature(feature)
            stored_key = resolve_param_key(node, param)
            if stored_key is None:
                raise ValueError(OVERRIDE_UNKNOWN_PARAM.format(
                    feature=feature_config_key(self, node) or getattr(
                        node, 'name', feature),
                    param=param,
                ))
            store_override_value(
                self, node, stored_key, value, given=param)
        for feat in (*suppress_names, *unsuppress_names):
            self._resolve_config_feature(feat)

        def _apply():
            for feature, param, value in items:
                self.set_override(name, feature, param, value)
            for feat in suppress_names:
                self.set_configuration_suppressed(name, feat, True)
            for feat in unsuppress_names:
                self.set_configuration_suppressed(name, feat, False)

        if in_source_run() or self.in_undo_group:
            _apply()
            return
        with self.undo_group(f'configure {name}'):
            _apply()

    def resolved_param(self, feature, param: str, config: Optional[str] = None):
        """The parameter value ``config`` (or the active one) would apply."""
        cfg = self._require_configuration(
            require_configuration_name(config)
            if config is not None else self.active_configuration)
        node = self._resolve_config_feature(feature)
        key = feature_config_key(self, node)
        stored_key = resolve_param_key(node, param)
        if stored_key is None:
            raise ValueError(OVERRIDE_UNKNOWN_PARAM.format(
                feature=key or node.name, param=param))
        rec = (getattr(self, '_config_factory', None) or {}).get(key) or {}
        return resolved_param(rec, cfg, key, stored_key)

    def resolved_suppressed(
        self, feature, config: Optional[str] = None,
    ) -> bool:
        """Whether ``config`` (or the active one) suppresses ``feature``."""
        cfg = self._require_configuration(
            require_configuration_name(config)
            if config is not None else self.active_configuration)
        node = self._resolve_config_feature(feature)
        key = feature_config_key(self, node)
        rec = (getattr(self, '_config_factory', None) or {}).get(key) or {}
        return resolved_suppressed(rec, cfg, key)

    def _require_configuration(self, name: str) -> PartConfiguration:
        configs = getattr(self, '_configurations', None)
        if not configs:
            self._init_configurations()
            configs = self._configurations
        return find_configuration(configs, name)

    def _refuse_existing_configuration(self, name: str) -> None:
        for cfg in getattr(self, '_configurations', ()) or ():
            if cfg.name == name:
                raise ValueError(CONFIGURATION_EXISTS.format(name=name))

    def _resolve_config_feature(self, feature):
        if not isinstance(feature, str):
            self._require_live_feature(feature)
            return feature
        try:
            node = self.get_feature(feature)
        except AmbiguousFeatureName as exc:
            raise FeatureNameError(ambiguous_name_message(exc)) from exc
        if node is None:
            raise FeatureNameError(f'No feature is named {feature!r}.')
        return node

    def _apply_live_override(self, node, stored_key: str, value) -> None:
        from kenforma.part.configuration import _apply_one_param

        live = getattr(node, 'params', None) or {}
        previous = copy.deepcopy(live.get(stored_key))
        _apply_one_param(node, stored_key, value)
        mark = getattr(node, 'mark_dirty', None)
        if callable(mark):
            mark()
        if stored_key.startswith('dimension:'):
            return
        try:
            self._rebuild_face_registry()
        except Exception:
            _apply_one_param(node, stored_key, previous)
            if callable(mark):
                mark()
            try:
                self._rebuild_face_registry()
            except Exception:
                pass
            raise


def _flatten_overrides(overrides):
    """Yield ``(feature, param, value)`` from the ``configure`` mapping."""
    if not overrides:
        return
    if not isinstance(overrides, dict):
        raise TypeError(
            'configure(overrides=...) requires a dict, '
            f'got {type(overrides).__name__}.'
        )
    for key, value in overrides.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError('Override feature name must be non-empty.')
        key = key.strip()
        if isinstance(value, dict):
            for param, item in value.items():
                if not isinstance(param, str) or not param.strip():
                    raise ValueError(
                        'Override parameter name must be non-empty.')
                yield key, param.strip(), item
            continue
        if '.' not in key:
            raise ValueError(
                f'configure override {key!r} needs a parameter '
                f'(use {{feature: {{param: value}}}} or '
                f"'Feature.param')."
            )
        feature, param = key.split('.', 1)
        if not feature or not param:
            raise ValueError(
                f'configure override {key!r} is not Feature.param.')
        yield feature, param, value
