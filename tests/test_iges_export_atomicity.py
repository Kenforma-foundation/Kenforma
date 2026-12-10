"""
tests/test_iges_export_atomicity.py
===================================
A failed IGES export must not clobber or leave a partial destination.

OCC writer and evaluator boundaries are faked so the cases run without
pythonocc-core. The exporter's own staging and publish path is not
faked. ``tests/test_iges_io_occ.py`` stays read-only.
"""

from __future__ import annotations

import os
import stat
import sys
import types
from dataclasses import fields
from pathlib import Path

import pytest

from kenforma.export.iges import (
    IgesExportConfig,
    IgesExportResult,
    export_iges,
)
from kenforma.geometry.iges_import import IgesShapeClass, InterfaceStaticGuard
from kenforma.part import Part
from kenforma.units import UnitSystem


SENTINEL = b'SENTINEL-IGES-BYTES-v1'
PARTIAL = b'PARTIAL'
VALID = b'START'.ljust(80, b' ') + b'\n'
WRITE_FAIL_STATUS = 'not-done'
TRANSFER_REFUSED = (
    'IGESCAFControl_Writer.Transfer() refused the document'
)
WRITE_STATUS_ERROR = (
    f'IGESCAFControl_Writer.Write() returned status {WRITE_FAIL_STATUS}'
)
WRITE_RAISE_ERROR = 'IGES write failed: write boom'
EMPTY_ARTIFACT_ERROR = 'IGES write failed: empty artifact'
REPLACE_FAIL_ERROR = 'IGES write failed: replace refused'
RESULT_FIELDS = (
    'success',
    'path',
    'n_shapes',
    'n_faces',
    'n_solids',
    'n_shells',
    'body_kind',
    'file_size_bytes',
    'warnings',
    'errors',
    'error_kind',
)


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
    leftovers = [path.name for path in directory.iterdir() if path.name != dest.name]
    assert leftovers == [], leftovers


def _failed_shape(result):
    assert result.success is False
    assert result.path is None
    assert result.file_size_bytes == 0
    assert result.error_kind is None
    assert result.n_shapes == 1
    assert result.n_faces == 6
    assert result.n_solids == 1
    assert result.n_shells == 1
    assert result.body_kind == 'solid'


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
    monkeypatch.setattr('kenforma.export.iges._bind_active_faces', lambda *_a, **_k: {})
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


class _PartialNonDoneWriter:
    def SetNameMode(self, _value):
        return None

    def SetColorMode(self, _value):
        return None

    def Transfer(self, _doc):
        return True

    def Write(self, path):
        Path(path).write_bytes(PARTIAL)
        return WRITE_FAIL_STATUS


class _PartialRaisingWriter:
    def SetNameMode(self, _value):
        return None

    def SetColorMode(self, _value):
        return None

    def Transfer(self, _doc):
        return True

    def Write(self, path):
        Path(path).write_bytes(PARTIAL)
        raise RuntimeError('write boom')


class _TransferRefuseWriter:
    def SetNameMode(self, _value):
        return None

    def SetColorMode(self, _value):
        return None

    def Transfer(self, _doc):
        return False

    def Write(self, path):
        Path(path).write_bytes(PARTIAL)
        raise AssertionError('Write must not run after Transfer refusal')


class _EmptyArtifactWriter:
    def SetNameMode(self, _value):
        return None

    def SetColorMode(self, _value):
        return None

    def Transfer(self, _doc):
        return True

    def Write(self, path):
        Path(path).write_bytes(b'')
        return _ret_done()


class _MissingArtifactWriter:
    def SetNameMode(self, _value):
        return None

    def SetColorMode(self, _value):
        return None

    def Transfer(self, _doc):
        return True

    def Write(self, path):
        staged = Path(path)
        if staged.exists():
            staged.unlink()
        return _ret_done()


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


class TestPartialWritePreservesExistingDestination:
    def test_non_done_status_leaves_sentinel_bytes(
            self, tmp_path, iges_export_env):
        iges_export_env(_PartialNonDoneWriter)
        dest = tmp_path / 'existing.igs'
        dest.write_bytes(SENTINEL)
        result = export_iges(_part(), dest)
        _failed_shape(result)
        assert result.errors == [WRITE_STATUS_ERROR]
        assert dest.read_bytes() == SENTINEL
        _assert_no_staging(tmp_path, dest)

    def test_writer_exception_leaves_sentinel_bytes(
            self, tmp_path, iges_export_env):
        iges_export_env(_PartialRaisingWriter)
        dest = tmp_path / 'existing.igs'
        dest.write_bytes(SENTINEL)
        result = export_iges(_part(), dest)
        _failed_shape(result)
        assert result.errors == [WRITE_RAISE_ERROR]
        assert dest.read_bytes() == SENTINEL
        _assert_no_staging(tmp_path, dest)


class TestFailedFirstExportLeavesNoFinalArtifact:
    def test_non_done_status_does_not_create_destination(
            self, tmp_path, iges_export_env):
        iges_export_env(_PartialNonDoneWriter)
        dest = tmp_path / 'fresh.igs'
        result = export_iges(_part(), dest)
        _failed_shape(result)
        assert result.errors == [WRITE_STATUS_ERROR]
        assert not dest.exists()
        _assert_no_staging(tmp_path, dest)

    def test_writer_exception_does_not_create_destination(
            self, tmp_path, iges_export_env):
        iges_export_env(_PartialRaisingWriter)
        dest = tmp_path / 'fresh.igs'
        result = export_iges(_part(), dest)
        _failed_shape(result)
        assert result.errors == [WRITE_RAISE_ERROR]
        assert not dest.exists()
        _assert_no_staging(tmp_path, dest)


class TestTransferRefusalBeforeWrite:
    def test_refused_transfer_does_not_write(self, tmp_path, iges_export_env):
        iges_export_env(_TransferRefuseWriter)
        dest = tmp_path / 'fresh.igs'
        result = export_iges(_part(), dest)
        _failed_shape(result)
        assert result.errors == [TRANSFER_REFUSED]
        assert not dest.exists()
        _assert_no_staging(tmp_path, dest)

    def test_refused_transfer_leaves_existing_destination(
            self, tmp_path, iges_export_env):
        iges_export_env(_TransferRefuseWriter)
        dest = tmp_path / 'existing.igs'
        dest.write_bytes(SENTINEL)
        result = export_iges(_part(), dest)
        _failed_shape(result)
        assert result.errors == [TRANSFER_REFUSED]
        assert dest.read_bytes() == SENTINEL
        _assert_no_staging(tmp_path, dest)


class TestPublicationReplaceFailure:
    def test_replace_failure_preserves_destination_and_returns_failed_result(
            self, tmp_path, iges_export_env, monkeypatch):
        iges_export_env(_ValidWriter)
        dest = tmp_path / 'existing.igs'
        dest.write_bytes(SENTINEL)
        real_replace = os.replace

        def _boom(src, dst, *args, **kwargs):
            if Path(dst) == dest:
                raise OSError('replace refused')
            return real_replace(src, dst, *args, **kwargs)

        monkeypatch.setattr(os, 'replace', _boom)
        result = export_iges(_part(), dest)
        _failed_shape(result)
        assert result.errors == [REPLACE_FAIL_ERROR]
        assert dest.read_bytes() == SENTINEL
        _assert_no_staging(tmp_path, dest)


class TestUnusableSuccessStatus:
    def test_empty_artifact_does_not_replace_or_succeed(
            self, tmp_path, iges_export_env):
        iges_export_env(_EmptyArtifactWriter)
        dest = tmp_path / 'existing.igs'
        dest.write_bytes(SENTINEL)
        result = export_iges(_part(), dest)
        _failed_shape(result)
        assert result.errors == [EMPTY_ARTIFACT_ERROR]
        assert dest.read_bytes() == SENTINEL
        _assert_no_staging(tmp_path, dest)

    def test_missing_artifact_does_not_replace_or_succeed(
            self, tmp_path, iges_export_env):
        iges_export_env(_MissingArtifactWriter)
        dest = tmp_path / 'existing.igs'
        dest.write_bytes(SENTINEL)
        result = export_iges(_part(), dest)
        _failed_shape(result)
        assert result.errors == [EMPTY_ARTIFACT_ERROR]
        assert dest.read_bytes() == SENTINEL
        _assert_no_staging(tmp_path, dest)


class TestSuccessfulPublish:
    def test_valid_output_replaces_atomically_at_requested_path(
            self, tmp_path, iges_export_env):
        iges_export_env(_ValidWriter)
        dest = tmp_path / 'existing.igs'
        dest.write_bytes(SENTINEL)
        result = export_iges(_part(), dest)
        assert result.success is True
        assert result.errors == []
        assert result.path == dest
        assert result.path.name == 'existing.igs'
        assert result.file_size_bytes == len(VALID)
        assert dest.read_bytes() == VALID
        assert dest.stat().st_size == result.file_size_bytes
        assert result.n_shapes == 1
        assert result.n_faces == 6
        assert result.n_solids == 1
        assert result.body_kind == 'solid'
        _assert_no_staging(tmp_path, dest)

    def test_result_fields_are_unchanged(self):
        assert tuple(item.name for item in fields(IgesExportResult)) == RESULT_FIELDS

    @pytest.mark.skipif(os.name == 'nt', reason='POSIX file modes')
    def test_published_mode_matches_destination_or_umask(
            self, tmp_path, iges_export_env):
        iges_export_env(_ValidWriter)
        mask = os.umask(0)
        os.umask(mask)
        expected_new = 0o666 & ~mask

        fresh_dir = tmp_path / 'fresh'
        fresh_dir.mkdir()
        fresh = fresh_dir / 'fresh.igs'
        result = export_iges(_part(), fresh)
        assert result.success is True
        assert stat.S_IMODE(fresh.stat().st_mode) == expected_new
        _assert_no_staging(fresh_dir, fresh)

        for mode in (0o644, 0o640):
            sub = tmp_path / f'mode_{mode:o}'
            sub.mkdir()
            dest = sub / 'existing.igs'
            dest.write_bytes(SENTINEL)
            os.chmod(dest, mode)
            assert stat.S_IMODE(dest.stat().st_mode) == mode
            result = export_iges(_part(), dest)
            assert result.success is True
            assert dest.read_bytes() == VALID
            assert stat.S_IMODE(dest.stat().st_mode) == mode
            _assert_no_staging(sub, dest)


class TestGuardRestoresAfterFailedExport:
    def test_interface_statics_restore_after_non_done_write(
            self, tmp_path, iges_export_env):
        iges_export_env(_PartialNonDoneWriter)
        dest = tmp_path / 'existing.igs'
        dest.write_bytes(SENTINEL)
        if _have_real_occ():
            from OCC.Core.Interface import Interface_Static

            with InterfaceStaticGuard():
                assert Interface_Static.SetCVal('write.iges.unit', 'MM')
                before = Interface_Static.CVal('write.iges.unit')
                result = export_iges(
                    _part(), dest, config=IgesExportConfig(unit='INCH'))
                after = Interface_Static.CVal('write.iges.unit')
            assert after == before
        else:
            before = dict(_StaticStore.values)
            result = export_iges(
                _part(), dest, config=IgesExportConfig(unit='INCH'))
            assert _StaticStore.values == before
        _failed_shape(result)
        assert result.errors == [WRITE_STATUS_ERROR]
        assert dest.read_bytes() == SENTINEL
        _assert_no_staging(tmp_path, dest)

    def test_interface_statics_restore_after_writer_exception(
            self, tmp_path, iges_export_env):
        iges_export_env(_PartialRaisingWriter)
        dest = tmp_path / 'fresh.igs'
        if _have_real_occ():
            from OCC.Core.Interface import Interface_Static

            with InterfaceStaticGuard():
                assert Interface_Static.SetCVal('write.iges.unit', 'MM')
                before = Interface_Static.CVal('write.iges.unit')
                result = export_iges(
                    _part(), dest, config=IgesExportConfig(unit='INCH'))
                after = Interface_Static.CVal('write.iges.unit')
            assert after == before
        else:
            before = dict(_StaticStore.values)
            result = export_iges(
                _part(), dest, config=IgesExportConfig(unit='INCH'))
            assert _StaticStore.values == before
        _failed_shape(result)
        assert result.errors == [WRITE_RAISE_ERROR]
        assert not dest.exists()
        _assert_no_staging(tmp_path, dest)
