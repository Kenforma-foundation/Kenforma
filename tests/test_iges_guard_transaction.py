"""
tests/test_iges_guard_transaction.py
====================================
``InterfaceStaticGuard.__enter__`` must roll back every setting it
already changed if a later assignment fails. Python does not call
``__exit__`` when ``__enter__`` raises.

Fake ``Interface_Static`` adapters keep this file collecting without
pythonocc-core. Real-OCC first-import and fresh-process tests stay
in ``tests/test_iges_io_occ.py``.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

from kenforma.geometry.iges_import import InterfaceStaticGuard, _static_set


REPO = Path(__file__).resolve().parent.parent
CASCADE = 'xstep.cascade.unit'
WRITE_UNIT = 'write.iges.unit'
BREP_MODE = 'write.iges.brep.mode'
SETIVAL_FALSE = (
    "Interface_Static.SetIVal('write.iges.brep.mode', 1) returned False"
)
SETCVAL_ZERO = (
    "Interface_Static.SetCVal('write.iges.unit', 'INCH') returned 0"
)


class FakeStatic:
    """In-process stand-in for OCC ``Interface_Static`` C/I accessors."""

    def __init__(self, *, values, present=None, unreadable=()):
        self.values = dict(values)
        self.present = set(values) if present is None else set(present)
        self.unreadable = set(unreadable)
        self.calls = []
        self.fail_return = {}
        self.mutate_then_raise = {}
        self.raise_on_set = {}

    def IsPresent(self, name):
        self.calls.append(('IsPresent', name))
        return name in self.present

    def CVal(self, name):
        self.calls.append(('CVal', name))
        if name in self.unreadable:
            raise RuntimeError(f'unreadable {name}')
        return self.values[name]

    def IVal(self, name):
        self.calls.append(('IVal', name))
        if name in self.unreadable:
            raise RuntimeError(f'unreadable {name}')
        return self.values[name]

    def SetCVal(self, name, value):
        return self._set(name, value, 'SetCVal')

    def SetIVal(self, name, value):
        return self._set(name, int(value), 'SetIVal')

    def _set(self, name, value, setter):
        self.calls.append((setter, name, value))
        key = (name, value)
        if key in self.raise_on_set:
            raise self.raise_on_set[key]
        if name in self.mutate_then_raise:
            self.values[name] = value
            self.present.add(name)
            raise self.mutate_then_raise[name]
        if name in self.fail_return:
            return self.fail_return[name]
        self.values[name] = value
        self.present.add(name)
        return True


def _install_adapter(monkeypatch, adapter, *, track_init=True):
    occ = types.ModuleType('OCC')
    core = types.ModuleType('OCC.Core')
    interface = types.ModuleType('OCC.Core.Interface')
    interface.Interface_Static = adapter
    occ.Core = core
    core.Interface = interface
    monkeypatch.setitem(sys.modules, 'OCC', occ)
    monkeypatch.setitem(sys.modules, 'OCC.Core', core)
    monkeypatch.setitem(sys.modules, 'OCC.Core.Interface', interface)
    if track_init:
        def _init():
            adapter.calls.append(('Init',))
        monkeypatch.setattr(
            'kenforma.geometry.iges_import._ensure_iges_controller_init',
            _init,
        )
    return adapter


def _setter_calls(adapter):
    return [
        call for call in adapter.calls
        if call[0] in {'SetCVal', 'SetIVal'}
    ]


class TestEnterFailureRollsBack:
    def test_second_false_restores_the_first_and_skips_the_body(
            self, monkeypatch):
        adapter = FakeStatic(values={CASCADE: 'MM', BREP_MODE: 0})
        _install_adapter(monkeypatch, adapter)
        adapter.fail_return[BREP_MODE] = False
        body_ran = False
        with pytest.raises(RuntimeError) as caught:
            with InterfaceStaticGuard(
                (CASCADE, 'C', 'INCH'),
                (BREP_MODE, 'I', 1),
            ):
                body_ran = True
        assert str(caught.value) == SETIVAL_FALSE
        assert body_ran is False
        assert adapter.values[CASCADE] == 'MM'
        assert adapter.values[BREP_MODE] == 0
        assert adapter.calls[0] == ('Init',)

    def test_later_zero_return_is_the_same_refusal_string(self, monkeypatch):
        adapter = FakeStatic(values={CASCADE: 'MM', WRITE_UNIT: 'MM'})
        _install_adapter(monkeypatch, adapter)
        adapter.fail_return[WRITE_UNIT] = 0
        with pytest.raises(RuntimeError) as caught:
            with InterfaceStaticGuard(
                (CASCADE, 'C', 'INCH'),
                (WRITE_UNIT, 'C', 'INCH'),
            ):
                raise AssertionError('body must not run')
        assert str(caught.value) == SETCVAL_ZERO
        assert adapter.values[CASCADE] == 'MM'
        assert adapter.values[WRITE_UNIT] == 'MM'


class TestMutatingSetterAndRestoreErrors:
    def test_a_setter_that_mutates_then_throws_is_restored(self, monkeypatch):
        adapter = FakeStatic(values={CASCADE: 'MM', WRITE_UNIT: 'MM'})
        _install_adapter(monkeypatch, adapter)
        boom = RuntimeError('mutated then threw')
        adapter.mutate_then_raise[WRITE_UNIT] = boom
        with pytest.raises(RuntimeError) as caught:
            with InterfaceStaticGuard(
                (CASCADE, 'C', 'INCH'),
                (WRITE_UNIT, 'C', 'INCH'),
            ):
                raise AssertionError('body must not run')
        assert caught.value is boom
        assert adapter.values[CASCADE] == 'MM'
        assert adapter.values[WRITE_UNIT] == 'MM'
        assert _setter_calls(adapter) == [
            ('SetCVal', CASCADE, 'INCH'),
            ('SetCVal', WRITE_UNIT, 'INCH'),
            ('SetCVal', WRITE_UNIT, 'MM'),
            ('SetCVal', CASCADE, 'MM'),
        ]

    def test_restore_throw_still_restores_earlier_settings(self, monkeypatch):
        adapter = FakeStatic(values={
            CASCADE: 'MM',
            BREP_MODE: 0,
            WRITE_UNIT: 'MM',
        })
        _install_adapter(monkeypatch, adapter)
        original = RuntimeError('entry failed after three reads')
        adapter.mutate_then_raise[WRITE_UNIT] = original
        adapter.raise_on_set[(WRITE_UNIT, 'MM')] = RuntimeError(
            'restore write.iges.unit')
        with pytest.raises(RuntimeError) as caught:
            with InterfaceStaticGuard(
                (CASCADE, 'C', 'INCH'),
                (BREP_MODE, 'I', 1),
                (WRITE_UNIT, 'C', 'INCH'),
            ):
                raise AssertionError('body must not run')
        assert caught.value is original
        assert str(caught.value) == 'entry failed after three reads'
        assert adapter.values[CASCADE] == 'MM'
        assert adapter.values[BREP_MODE] == 0
        assert adapter.values[WRITE_UNIT] == 'INCH'
        assert _setter_calls(adapter) == [
            ('SetCVal', CASCADE, 'INCH'),
            ('SetIVal', BREP_MODE, 1),
            ('SetCVal', WRITE_UNIT, 'INCH'),
            ('SetCVal', WRITE_UNIT, 'MM'),
            ('SetIVal', BREP_MODE, 0),
            ('SetCVal', CASCADE, 'MM'),
        ]


class TestSuccessfulAndNestedGuards:
    def test_successful_entry_restores_after_the_body(self, monkeypatch):
        adapter = FakeStatic(values={CASCADE: 'MM', BREP_MODE: 0})
        _install_adapter(monkeypatch, adapter)
        with InterfaceStaticGuard(
            (CASCADE, 'C', 'INCH'),
            (BREP_MODE, 'I', 1),
        ):
            assert adapter.values[CASCADE] == 'INCH'
            assert adapter.values[BREP_MODE] == 1
        assert adapter.values[CASCADE] == 'MM'
        assert adapter.values[BREP_MODE] == 0

    def test_body_exception_still_restores(self, monkeypatch):
        adapter = FakeStatic(values={CASCADE: 'MM', WRITE_UNIT: 'MM'})
        _install_adapter(monkeypatch, adapter)
        with pytest.raises(ValueError) as caught:
            with InterfaceStaticGuard(
                (CASCADE, 'C', 'INCH'),
                (WRITE_UNIT, 'C', 'INCH'),
            ):
                assert adapter.values[CASCADE] == 'INCH'
                raise ValueError('body failed')
        assert str(caught.value) == 'body failed'
        assert adapter.values[CASCADE] == 'MM'
        assert adapter.values[WRITE_UNIT] == 'MM'

    def test_nested_guards_restore_in_layers(self, monkeypatch):
        adapter = FakeStatic(values={CASCADE: 'MM', BREP_MODE: 0})
        _install_adapter(monkeypatch, adapter)
        with InterfaceStaticGuard((CASCADE, 'C', 'INCH'), (BREP_MODE, 'I', 1)):
            assert adapter.values[CASCADE] == 'INCH'
            assert adapter.values[BREP_MODE] == 1
            with InterfaceStaticGuard((CASCADE, 'C', 'M')):
                assert adapter.values[CASCADE] == 'M'
                assert adapter.values[BREP_MODE] == 1
            assert adapter.values[CASCADE] == 'INCH'
            assert adapter.values[BREP_MODE] == 1
        assert adapter.values[CASCADE] == 'MM'
        assert adapter.values[BREP_MODE] == 0

    def test_absent_name_is_set_and_not_restored(self, monkeypatch):
        adapter = FakeStatic(values={CASCADE: 'MM'}, present={CASCADE})
        _install_adapter(monkeypatch, adapter)
        with InterfaceStaticGuard(
            (CASCADE, 'C', 'INCH'),
            (WRITE_UNIT, 'C', 'INCH'),
        ):
            assert adapter.values[CASCADE] == 'INCH'
            assert adapter.values[WRITE_UNIT] == 'INCH'
        assert adapter.values[CASCADE] == 'MM'
        assert adapter.values[WRITE_UNIT] == 'INCH'

    def test_unreadable_name_is_set_and_not_restored(self, monkeypatch):
        adapter = FakeStatic(
            values={CASCADE: 'MM', WRITE_UNIT: 'MM'},
            unreadable={WRITE_UNIT},
        )
        _install_adapter(monkeypatch, adapter)
        with InterfaceStaticGuard(
            (CASCADE, 'C', 'INCH'),
            (WRITE_UNIT, 'C', 'INCH'),
        ):
            assert adapter.values[CASCADE] == 'INCH'
            assert adapter.values[WRITE_UNIT] == 'INCH'
        assert adapter.values[CASCADE] == 'MM'
        assert adapter.values[WRITE_UNIT] == 'INCH'

    def test_controller_init_runs_before_static_access(self, monkeypatch):
        adapter = FakeStatic(values={CASCADE: 'MM'})
        _install_adapter(monkeypatch, adapter)
        with InterfaceStaticGuard((CASCADE, 'C', 'INCH')):
            pass
        assert adapter.calls[0] == ('Init',)
        assert adapter.calls[1][0] in {'IsPresent', 'CVal', 'IVal'}
        source = (
            REPO / 'kenforma' / 'geometry' / 'iges_import.py'
        ).read_text(encoding='utf-8')
        enter = source[
            source.index('def __enter__'):source.index('def __exit__')
        ]
        assert enter.index('_ensure_iges_controller_init') < enter.index(
            '_static_get')
        assert enter.index('_ensure_iges_controller_init') < enter.index(
            '_static_set')


class TestProductionSetterBoundary:
    def test_false_and_zero_keep_the_existing_refusal_text(self):
        class _Static:
            @staticmethod
            def SetIVal(name, value):
                return False

            @staticmethod
            def SetCVal(name, value):
                return 0

        with pytest.raises(RuntimeError) as ival:
            _static_set(_Static, BREP_MODE, 'I', 1)
        assert str(ival.value) == SETIVAL_FALSE
        with pytest.raises(RuntimeError) as cval:
            _static_set(_Static, WRITE_UNIT, 'C', 'INCH')
        assert str(cval.value) == SETCVAL_ZERO
