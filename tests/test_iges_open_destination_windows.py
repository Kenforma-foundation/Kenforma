"""
tests/test_iges_open_destination_windows.py
===========================================
Native Windows destination sharing: an existing IGES file held open
without ``FILE_SHARE_DELETE`` must refuse ``os.replace``, leave the
sentinel intact, and succeed on retry after the handle is closed.

The Windows kernel lock and replacement error are real. A fake writer
is used only to emit a known nonempty staged payload. Skip on
non-Windows; on Windows this case must execute.
"""

from __future__ import annotations

import os
import sys
import types
from pathlib import Path

import pytest

from kenforma.export.iges import export_iges
from kenforma.geometry.iges_import import IgesShapeClass
from kenforma.part import Part
from kenforma.units import UnitSystem


SENTINEL = b'SENTINEL-IGES-BYTES-v1'
VALID = b'START'.ljust(80, b' ') + b'\n'


def _have_real_occ() -> bool:
    try:
        import OCC.Core.IFSelect  # noqa: F401
        import OCC.Core.IGESCAFControl  # noqa: F401
        import OCC.Core.Interface  # noqa: F401
    except ImportError:
        return False
    return True


def _ret_done():
    from OCC.Core.IFSelect import IFSelect_RetDone
    return IFSelect_RetDone


def _part():
    return Part(name='box', units=UnitSystem('mm', 'degree'))


class _FakeEval:
    def __init__(self, part):
        self.warnings = []

    def evaluate(self):
        return object(), [object()]


class _StaticStore:
    """In-process stand-in for OCC ``Interface_Static`` C/I values."""

    values: dict[str, object] = {}

    @classmethod
    def reset(cls, **initial):
        cls.values = dict(initial)

    @classmethod
    def IsPresent(cls, name):
        return True

    @classmethod
    def CVal(cls, name):
        return cls.values.get(name)

    @classmethod
    def IVal(cls, name):
        value = cls.values.get(name, 0)
        return int(value)

    @classmethod
    def SetCVal(cls, name, value):
        cls.values[name] = str(value)
        return True

    @classmethod
    def SetIVal(cls, name, value):
        cls.values[name] = int(value)
        return True


def _assert_no_staging(directory: Path, dest: Path) -> None:
    leftovers = [
        path.name for path in directory.iterdir() if path.name != dest.name
    ]
    assert leftovers == [], leftovers


class _ValidWriter:
    def SetNameMode(self, _value):
        return None

    def SetColorMode(self, _value):
        return None

    def Transfer(self, _doc):
        return True

    def Write(self, path):
        Path(path).write_bytes(VALID)
        return _ret_done()


@pytest.fixture
def iges_export_env(monkeypatch):
    """Fake OCC/evaluator boundaries; leave the exporter transaction real."""
    import kenforma.geometry.iges_import as iges_import

    original_inited = iges_import._IGES_CONTROLLER_INITED
    _StaticStore.reset(
        **{
            'xstep.cascade.unit': 'MM',
            'write.iges.unit': 'MM',
            'write.iges.brep.mode': 0,
        }
    )
    monkeypatch.setattr('kenforma.export.iges._occ_available', lambda: True)
    monkeypatch.setattr(
        'kenforma.export._step.evaluator.FeatureEvaluator', _FakeEval)
    monkeypatch.setattr('kenforma.export.iges._count_faces', lambda _shape: 6)
    monkeypatch.setattr(
        'kenforma.export.iges.classify_iges_shape',
        lambda shape: IgesShapeClass(
            kind='solid', n_solids=1, n_shells=1, n_faces=6, shape=shape),
    )
    monkeypatch.setattr(
        'kenforma.export.iges._bind_active_faces', lambda *_a, **_k: {})
    monkeypatch.setattr(
        'kenforma.export.iges._xcaf_document_with_shape',
        lambda *_a, **_k: (object(), {}),
    )
    monkeypatch.setattr(
        'kenforma.export.iges.set_xcaf_length_unit_mm', lambda _doc: None)

    writer_holder = {'cls': None}

    class _ProxyWriter:
        def __new__(cls, *args, **kwargs):
            factory = writer_holder['cls']
            if factory is None:
                raise AssertionError('IGES writer was not configured')
            return factory(*args, **kwargs)

    if _have_real_occ():
        monkeypatch.setattr(
            'OCC.Core.IGESCAFControl.IGESCAFControl_Writer', _ProxyWriter)
    else:
        occ = types.ModuleType('OCC')
        core = types.ModuleType('OCC.Core')
        ifselect = types.ModuleType('OCC.Core.IFSelect')
        caf = types.ModuleType('OCC.Core.IGESCAFControl')
        interface = types.ModuleType('OCC.Core.Interface')
        ifselect.IFSelect_RetDone = 0
        caf.IGESCAFControl_Writer = _ProxyWriter
        interface.Interface_Static = _StaticStore
        occ.Core = core
        monkeypatch.setitem(sys.modules, 'OCC', occ)
        monkeypatch.setitem(sys.modules, 'OCC.Core', core)
        monkeypatch.setitem(sys.modules, 'OCC.Core.IFSelect', ifselect)
        monkeypatch.setitem(sys.modules, 'OCC.Core.IGESCAFControl', caf)
        monkeypatch.setitem(sys.modules, 'OCC.Core.Interface', interface)

    def use(writer_cls):
        writer_holder['cls'] = writer_cls

    try:
        yield use
    finally:
        iges_import._IGES_CONTROLLER_INITED = original_inited
        _StaticStore.reset()


@pytest.mark.skipif(
    os.name != 'nt',
    reason='native Windows CreateFileW sharing lock',
)
def test_open_destination_without_share_delete_fails_atomically_and_retries(
        tmp_path, monkeypatch, iges_export_env):
    import ctypes
    from ctypes import wintypes

    GENERIC_READ = 0x80000000
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    FILE_SHARE_DELETE = 0x00000004
    OPEN_EXISTING = 3
    FILE_ATTRIBUTE_NORMAL = 0x80
    share_mode = FILE_SHARE_READ | FILE_SHARE_WRITE
    assert (share_mode & FILE_SHARE_DELETE) == 0

    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.CreateFileW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.CloseHandle.restype = wintypes.BOOL
    invalid_handle = wintypes.HANDLE(-1).value

    iges_export_env(_ValidWriter)
    dest = tmp_path / 'existing.igs'
    dest.write_bytes(SENTINEL)

    native_errors: list[OSError] = []
    real_replace = os.replace

    def _record_replace(src, dst, *args, **kwargs):
        try:
            return real_replace(src, dst, *args, **kwargs)
        except OSError as exc:
            native_errors.append(exc)
            raise

    monkeypatch.setattr(os, 'replace', _record_replace)
    monkeypatch.setattr('kenforma.export.iges.os.replace', _record_replace)

    handle = kernel32.CreateFileW(
        os.fspath(dest),
        GENERIC_READ,
        share_mode,
        None,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL,
        None,
    )
    assert handle not in (None, invalid_handle), (
        f'CreateFileW failed: GetLastError={ctypes.get_last_error()}'
    )
    try:
        locked = export_iges(_part(), dest)
        assert native_errors, 'os.replace did not raise a native OSError'
        native_error = native_errors[0]
        assert getattr(native_error, 'winerror', None) in (5, 32)
        assert locked.success is False
        assert locked.errors == [
            'IGES write failed: ' + str(native_error)
        ]
        assert dest.read_bytes() == SENTINEL
        _assert_no_staging(tmp_path, dest)
    finally:
        kernel32.CloseHandle(handle)

    retried = export_iges(_part(), dest)
    assert retried.success is True
    assert retried.errors == []
    assert dest.read_bytes() == VALID
    _assert_no_staging(tmp_path, dest)
