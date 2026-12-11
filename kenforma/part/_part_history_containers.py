"""History-aware and frozen parameter containers for FeatureNode (extracted from kenforma.part)."""

from __future__ import annotations

import copy
import os
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from kenforma.part._part_models import FeatureNode

_FEATURE_NODE_COW_SKIP = frozenset({
    'status', 'compute_time', 'rebuild_count',
})


# Cached at import. tests/conftest.py sets the env before any
# kenforma import. The app leaves it unset (no freeze walk).
_FREEZE_PARAMS = os.environ.get('KENFORMA_FREEZE_PARAMS') == '1'


def _freeze_params_enabled() -> bool:
    """True only when tests set ``KENFORMA_FREEZE_PARAMS=1``."""
    part_mod = sys.modules.get('kenforma.part')
    if part_mod is not None and hasattr(part_mod, '_FREEZE_PARAMS'):
        return bool(part_mod._FREEZE_PARAMS)
    return _FREEZE_PARAMS


class FrozenParamDict(dict):
    """Read-only ``dict`` stored in ``params`` when freeze is on.

    ``isinstance(value, dict)`` stays true so ``json``,
    ``geometry.hashing`` and equality keep working. Mutators raise.
    ``copy`` / ``deepcopy`` / pickle (``__reduce__``) return a
    plain ``dict``.
    """

    _REFUSAL = 'FrozenParamDict is read-only; replace the params key'

    def __setitem__(self, key, value):
        raise TypeError(self._REFUSAL)

    def __delitem__(self, key):
        raise TypeError(self._REFUSAL)

    def clear(self):
        raise TypeError(self._REFUSAL)

    def pop(self, *args, **kwargs):
        raise TypeError(self._REFUSAL)

    def popitem(self):
        raise TypeError(self._REFUSAL)

    def setdefault(self, key, default=None):
        raise TypeError(self._REFUSAL)

    def update(self, *args, **kwargs):
        if args or kwargs:
            raise TypeError(self._REFUSAL)

    def __ior__(self, other):
        self.update(other)
        return self

    def copy(self):
        return dict(self)

    def __copy__(self):
        return dict(self)

    def __deepcopy__(self, memo):
        return copy.deepcopy(dict(self), memo)

    def __reduce__(self):
        return dict, (dict(self),)


class FrozenParamList(list):
    """Read-only ``list`` stored in ``params`` when freeze is on.

    ``isinstance(value, list)`` stays true so ``json``,
    ``geometry.hashing`` and equality keep working. Mutators raise.
    ``copy`` / ``deepcopy`` / pickle (``__reduce__``) return a
    plain ``list``.
    """

    _REFUSAL = 'FrozenParamList is read-only; replace the params key'

    def __setitem__(self, key, value):
        raise TypeError(self._REFUSAL)

    def __delitem__(self, key):
        raise TypeError(self._REFUSAL)

    def append(self, value):
        raise TypeError(self._REFUSAL)

    def extend(self, values):
        raise TypeError(self._REFUSAL)

    def insert(self, index, value):
        raise TypeError(self._REFUSAL)

    def remove(self, value):
        raise TypeError(self._REFUSAL)

    def pop(self, *args, **kwargs):
        raise TypeError(self._REFUSAL)

    def clear(self):
        raise TypeError(self._REFUSAL)

    def reverse(self):
        raise TypeError(self._REFUSAL)

    def sort(self, *args, **kwargs):
        raise TypeError(self._REFUSAL)

    def __iadd__(self, other):
        raise TypeError(self._REFUSAL)

    def __imul__(self, n):
        raise TypeError(self._REFUSAL)

    def copy(self):
        return list(self)

    def __copy__(self):
        return list(self)

    def __deepcopy__(self, memo):
        return copy.deepcopy(list(self), memo)

    def __reduce__(self):
        return list, (list(self),)


def _freeze_param_value(value):
    """Recursively freeze plain list / dict params values when opted in.

    Only ``type(value) is list`` and ``type(value) is dict`` are
    wrapped. Tuples, sets, dict/list subclasses, and ndarrays
    are returned as-is; a list nested in a tuple stays mutable.
    """
    if type(value) is dict:
        return FrozenParamDict(
            (k, _freeze_param_value(v)) for k, v in value.items()
        )
    if type(value) is list:
        return FrozenParamList(_freeze_param_value(v) for v in value)
    return value


class _HistoryAwareParams(dict):
    """FeatureNode.params that copy-on-writes the node into history.

    Register snapshots share ``FeatureNode`` objects. A later in-place
    ``params[key] = …`` (edit, hole stamp, undo_group depth tweak)
    or a ``params`` reassignment must freeze the pre-edit node in
    every snapshot that still aliases it. Values stored in this map
    are immutable; replace the key instead of mutating a value.
    When ``KENFORMA_FREEZE_PARAMS=1``, plain list and dict
    values are frozen recursively. ``params |= mapping`` goes
    through ``update`` so it copy-on-writes and freezes.
    """

    def __init__(self, node: FeatureNode, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._node = node
        if _freeze_params_enabled():
            for key, value in list(self.items()):
                frozen = _freeze_param_value(value)
                if frozen is not value:
                    dict.__setitem__(self, key, frozen)

    def _notify(self) -> None:
        owner = _feature_node_owner(self._node)
        if owner is not None:
            owner._detach_live_node_from_history(self._node)

    def _refuse_frozen(self) -> None:
        owner = _feature_node_owner(self._node)
        if owner is None:
            return
        refuse = getattr(owner, '_refuse_frozen_feature_edit', None)
        if callable(refuse):
            refuse(self._node)

    def _record_config_param(self, key, value) -> None:
        owner = _feature_node_owner(self._node)
        if owner is None:
            return
        record = getattr(owner, '_record_active_param_edit', None)
        if callable(record):
            record(self._node, key, value)

    def __setitem__(self, key, value):
        self._refuse_frozen()
        self._notify()
        if _freeze_params_enabled():
            value = _freeze_param_value(value)
        super().__setitem__(key, value)
        self._record_config_param(key, value)

    def __delitem__(self, key):
        self._refuse_frozen()
        self._notify()
        super().__delitem__(key)

    def update(self, *args, **kwargs):
        if not args and not kwargs:
            return super().update(*args, **kwargs)
        self._refuse_frozen()
        self._notify()
        incoming = dict(*args, **kwargs)
        if _freeze_params_enabled():
            incoming = {
                k: _freeze_param_value(v) for k, v in incoming.items()
            }
        result = super().update(incoming)
        for key, value in incoming.items():
            self._record_config_param(key, value)
        return result

    def pop(self, *args, **kwargs):
        self._refuse_frozen()
        self._notify()
        return super().pop(*args, **kwargs)

    def popitem(self):
        self._refuse_frozen()
        self._notify()
        return super().popitem()

    def clear(self):
        if self:
            self._refuse_frozen()
            self._notify()
        super().clear()

    def setdefault(self, key, default=None):
        if key not in self:
            self._refuse_frozen()
            self._notify()
            if _freeze_params_enabled():
                default = _freeze_param_value(default)
        return super().setdefault(key, default)

    def __ior__(self, other):
        self.update(other)
        return self

    def __deepcopy__(self, memo):
        return copy.deepcopy(dict(self), memo)


class _HistoryAwareChildren(list):
    """FeatureNode.children that copy-on-writes the node into history.

    A plain list bypasses ``FeatureNode.__setattr__``. In-place
    ``append`` / ``extend`` / item writes must freeze the pre-edit
    node in every snapshot that still aliases it. Installing the
    wrapper is O(children); each mutation notify is the existing
    detach scan.
    """

    def __init__(self, node: FeatureNode, iterable=()):
        super().__init__(iterable)
        self._node = node

    def _notify(self) -> None:
        owner = _feature_node_owner(self._node)
        if owner is not None:
            owner._detach_live_node_from_history(self._node)

    def append(self, value):
        self._notify()
        super().append(value)

    def extend(self, values):
        values = list(values)
        if values:
            self._notify()
        super().extend(values)

    def insert(self, index, value):
        self._notify()
        super().insert(index, value)

    def remove(self, value):
        self._notify()
        super().remove(value)

    def pop(self, *args):
        self._notify()
        return super().pop(*args)

    def clear(self):
        if self:
            self._notify()
        super().clear()

    def __setitem__(self, key, value):
        self._notify()
        super().__setitem__(key, value)

    def __delitem__(self, key):
        self._notify()
        super().__delitem__(key)

    def reverse(self):
        if len(self) > 1:
            self._notify()
        super().reverse()

    def sort(self, *args, **kwargs):
        if len(self) > 1:
            self._notify()
        super().sort(*args, **kwargs)

    def __iadd__(self, other):
        # ``node.children += x`` setattr's this same wrapper back.
        # Notify via extend; FeatureNode.__setattr__ skips only
        # when the identical wrapper is reassigned.
        other = list(other)
        if other:
            self.extend(other)
        return self

    def __imul__(self, n):
        self._notify()
        return super().__imul__(n)

    def __deepcopy__(self, memo):
        return copy.deepcopy(list(self), memo)


def _feature_node_owner(node):
    ref = getattr(node, '_owning_part_ref', None)
    if ref is None:
        return None
    return ref()

