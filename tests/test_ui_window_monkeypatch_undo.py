"""
tests/test_ui_window_monkeypatch_undo.py
=======================================
#3528 QA2 A2: pin the NOTSET MonkeyPatch.undo path that hit hardware.

``test_reset_then_monkeypatch_undo_does_not_raise`` patches existing
instance methods. pytest records the bound class method, not NOTSET,
so reverting the wrapper does not fail that test. This module uses a
plain object and ``setattr(..., raising=False)`` so undo sees a
NOTSET entry after the name is dropped.

Importing ``tests._ui_window`` replaces ``MonkeyPatch.undo``
process-wide (N1). These tests read pytest internals ``_setattr`` and
``NOTSET`` (N2).
"""

from __future__ import annotations

import pytest
from _pytest.compat import NOTSET
from _pytest.monkeypatch import MonkeyPatch

import tests._ui_window  # noqa: F401  — installs sip-safe MonkeyPatch.undo


def _dropped_notset(name='kf_absent'):
    """Patch an absent name, then drop it so undo's old value is NOTSET."""
    obj = type('Plain', (), {})()
    mp = pytest.MonkeyPatch()
    mp.setattr(obj, name, 1, raising=False)
    _target, recorded_name, old = mp._setattr[-1]
    assert _target is obj
    assert recorded_name == name
    assert old is NOTSET
    delattr(obj, name)
    assert name not in vars(obj)
    return obj, mp


def test_dropped_notset_undo_does_not_raise():
    """(a) Wrapped undo skips a dropped NOTSET entry."""
    _obj, mp = _dropped_notset()
    mp.undo()
    assert mp._setattr == []


def test_unwrapped_undo_raises_on_dropped_notset():
    """(b) Unwrapped undo still AttributeError — the hw path."""
    _obj, mp = _dropped_notset()
    unwrapped = MonkeyPatch.undo._kf_original
    with pytest.raises(AttributeError):
        unwrapped(mp)


def test_existing_attr_is_restored_after_undo():
    """(c) A name that existed is put back."""
    obj = type('Plain', (), {})()
    obj.keep = 'orig'
    mp = pytest.MonkeyPatch()
    mp.setattr(obj, 'keep', 'patched')
    assert obj.keep == 'patched'
    mp.undo()
    assert obj.keep == 'orig'


def test_filtered_setattr_excludes_dropped_notset_name():
    """(d) Dropped NOTSET names are not left on the undo stack."""
    obj = type('Plain', (), {})()
    obj.keep = 'orig'
    mp = pytest.MonkeyPatch()
    mp.setattr(obj, 'keep', 'patched')
    mp.setattr(obj, 'kf_absent', 1, raising=False)
    assert mp._setattr[-1][2] is NOTSET
    del obj.kf_absent
    dropped = [
        name
        for _o, name, value in mp._setattr
        if value is NOTSET and name not in vars(obj)
    ]
    assert dropped == ['kf_absent']
    kept = [
        name
        for _o, name, value in mp._setattr
        if not (value is NOTSET and name not in vars(obj))
    ]
    assert kept == ['keep']
    mp.undo()
    assert obj.keep == 'orig'
    assert 'kf_absent' not in vars(obj)
    assert mp._setattr == []
