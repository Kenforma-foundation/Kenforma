"""
tests/test_iges_publish_path_policy.py
=====================================
IGES publication must not swap the process umask, and a destination
symlink must be followed to its referent rather than replaced.

OCC writer and evaluator boundaries are faked so the cases run without
pythonocc-core. Filesystem facts are not faked.
``tests/test_iges_export_atomicity.py`` and
``tests/test_iges_io_occ.py`` stay read-only.
"""

from __future__ import annotations

import errno
import json
import os
import stat
import subprocess
import sys
import types
from contextlib import contextmanager
from pathlib import Path

import pytest

from kenforma.export.iges import export_iges
from kenforma.geometry.iges_import import IgesShapeClass
from kenforma.part import Part
from kenforma.units import UnitSystem


SENTINEL = b'SENTINEL-IGES-BYTES-v1'
PARTIAL = b'PARTIAL'
VALID = b'START'.ljust(80, b' ') + b'\n'
WRITE_FAIL_STATUS = 'not-done'
REPO = Path(__file__).resolve().parent.parent
POSIX = os.name != 'nt'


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


def _assert_no_staging(directory: Path, *keep: Path) -> None:
    keep_names = {path.name for path in keep}
    leftovers = [
        path.name for path in directory.iterdir()
        if path.name not in keep_names
    ]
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


def _write_failed(exc: BaseException) -> str:
    return f'IGES write failed: {exc}'


def _require_symlinks(directory: Path) -> None:
    src = directory / '.kf_symlink_probe_src'
    link = directory / '.kf_symlink_probe_link'
    try:
        src.write_bytes(b'x')
        link.symlink_to(src)
        if not link.is_symlink():
            pytest.skip('platform cannot create symlinks')
    except (OSError, NotImplementedError):
        pytest.skip('platform cannot create symlinks')
    finally:
        for path in (link, src):
            try:
                path.unlink()
            except OSError:
                pass


def _rel_symlink(link: Path, target: Path) -> None:
    link.symlink_to(os.path.relpath(target, start=link.parent))


def _link_text(link: Path) -> str:
    return os.readlink(os.fspath(link))


def _assert_symlink_unchanged(link: Path, expected_text: str) -> None:
    assert link.is_symlink()
    assert _link_text(link) == expected_text


@contextmanager
def _iges_writer_env(writer_cls=None):
    """Fake OCC/evaluator boundaries; leave the exporter transaction real."""
    import kenforma.geometry.iges_import as iges_import
    from unittest.mock import patch

    original_inited = iges_import._IGES_CONTROLLER_INITED
    _StaticStore.reset(
        **{
            'xstep.cascade.unit': 'MM',
            'write.iges.unit': 'MM',
            'write.iges.brep.mode': 0,
        }
    )
    holder = {'cls': writer_cls}

    class _ProxyWriter:
        def __new__(cls, *args, **kwargs):
            factory = holder['cls']
            if factory is None:
                raise AssertionError('IGES writer was not configured')
            return factory(*args, **kwargs)

    patches = [
        patch('kenforma.export.iges._occ_available', lambda: True),
        patch(
            'kenforma.export._step.evaluator.FeatureEvaluator',
            _FakeEval,
        ),
        patch('kenforma.export.iges._count_faces', lambda _shape: 6),
        patch(
            'kenforma.export.iges.classify_iges_shape',
            lambda shape: IgesShapeClass(
                kind='solid', n_solids=1, n_shells=1, n_faces=6,
                shape=shape),
        ),
        patch(
            'kenforma.export.iges._bind_active_faces',
            lambda *_a, **_k: {},
        ),
        patch(
            'kenforma.export.iges._xcaf_document_with_shape',
            lambda *_a, **_k: (object(), {}),
        ),
        patch(
            'kenforma.export.iges.set_xcaf_length_unit_mm',
            lambda _doc: None,
        ),
    ]
    extra_modules = {}
    if _have_real_occ():
        patches.append(
            patch(
                'OCC.Core.IGESCAFControl.IGESCAFControl_Writer',
                _ProxyWriter,
            )
        )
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
        extra_modules = {
            'OCC': occ,
            'OCC.Core': core,
            'OCC.Core.IFSelect': ifselect,
            'OCC.Core.IGESCAFControl': caf,
            'OCC.Core.Interface': interface,
        }
        patches.append(patch.dict(sys.modules, extra_modules))

    try:
        for item in patches:
            item.start()
        yield holder
    finally:
        for item in reversed(patches):
            item.stop()
        iges_import._IGES_CONTROLLER_INITED = original_inited
        _StaticStore.reset()


@pytest.fixture
def iges_export_env():
    with _iges_writer_env() as holder:
        def use(writer_cls):
            holder['cls'] = writer_cls
        yield use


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


class _ValidWriter:
    write_path = None

    def SetNameMode(self, _value):
        return None

    def SetColorMode(self, _value):
        return None

    def Transfer(self, _doc):
        return True

    def Write(self, path):
        type(self).write_path = path
        Path(path).write_bytes(VALID)
        return _ret_done()


class _ModeProbeWriter(_ValidWriter):
    staged_mode = None

    def Write(self, path):
        type(self).staged_mode = stat.S_IMODE(os.stat(path).st_mode)
        return super().Write(path)


def _umask_bomb(*_args, **_kwargs):
    raise AssertionError('os.umask must not be called during IGES export')


def _run_isolated(kind: str, *args: str) -> subprocess.CompletedProcess:
    code = (
        'import sys\n'
        'from tests.test_iges_publish_path_policy import _isolated_main\n'
        'raise SystemExit(_isolated_main(sys.argv[1:]))\n'
    )
    env = os.environ.copy()
    pythonpath = env.get('PYTHONPATH', '')
    env['PYTHONPATH'] = (
        str(REPO) if not pythonpath
        else str(REPO) + os.pathsep + pythonpath
    )
    return subprocess.run(
        [sys.executable, '-c', code, kind, *args],
        capture_output=True,
        text=True,
        cwd=str(REPO),
        env=env,
        check=False,
    )


def _isolated_main(argv: list[str]) -> int:
    kind = argv[0]
    dest = Path(argv[1])
    if kind == 'new-file-umask':
        payload = _isolated_new_file_umask(dest)
    elif kind == 'restricted-staging':
        payload = _isolated_restricted_staging(dest)
    else:
        raise SystemExit(f'unknown isolated kind {kind!r}')
    sys.stdout.write(json.dumps(payload))
    sys.stdout.write('\n')
    return 0


def _isolated_new_file_umask(dest: Path) -> dict:
    os.umask(0o027)
    _ValidWriter.write_path = None
    with _iges_writer_env(_ValidWriter):
        result = export_iges(_part(), dest)
    return {
        'success': result.success,
        'errors': list(result.errors),
        'mode': stat.S_IMODE(dest.stat().st_mode) if dest.exists() else None,
        'size': dest.stat().st_size if dest.exists() else 0,
        'umask_called': False,
    }


def _isolated_restricted_staging(dest: Path) -> dict:
    os.umask(0o000)
    _ModeProbeWriter.staged_mode = None
    _ModeProbeWriter.write_path = None
    with _iges_writer_env(_ModeProbeWriter):
        result = export_iges(_part(), dest)
    return {
        'success': result.success,
        'errors': list(result.errors),
        'staged_mode': _ModeProbeWriter.staged_mode,
        'published_mode': (
            stat.S_IMODE(dest.stat().st_mode) if dest.exists() else None
        ),
        'bytes': list(dest.read_bytes()) if dest.exists() else None,
    }


class TestNoProductionUmaskSwap:
    def test_new_file_export_does_not_call_os_umask(
            self, tmp_path, iges_export_env, monkeypatch):
        iges_export_env(_ValidWriter)
        monkeypatch.setattr(os, 'umask', _umask_bomb)
        monkeypatch.setattr(
            'kenforma.export.iges.os.umask', _umask_bomb)
        dest = tmp_path / 'fresh.igs'
        result = export_iges(_part(), dest)
        assert result.success is True
        assert result.errors == []
        assert result.path == dest
        assert dest.read_bytes() == VALID
        _assert_no_staging(tmp_path, dest)

    def test_existing_destination_export_does_not_call_os_umask(
            self, tmp_path, iges_export_env, monkeypatch):
        iges_export_env(_ValidWriter)
        monkeypatch.setattr(os, 'umask', _umask_bomb)
        monkeypatch.setattr(
            'kenforma.export.iges.os.umask', _umask_bomb)
        dest = tmp_path / 'existing.igs'
        dest.write_bytes(SENTINEL)
        result = export_iges(_part(), dest)
        assert result.success is True
        assert dest.read_bytes() == VALID
        _assert_no_staging(tmp_path, dest)

    @pytest.mark.skipif(not POSIX, reason='POSIX file modes')
    def test_new_file_mode_follows_umask_in_subprocess(self, tmp_path):
        dest = tmp_path / 'fresh.igs'
        proc = _run_isolated('new-file-umask', os.fspath(dest))
        assert proc.returncode == 0, proc.stderr
        payload = json.loads(proc.stdout)
        assert payload['success'] is True
        assert payload['errors'] == []
        assert payload['mode'] == 0o640
        assert payload['size'] == len(VALID)
        assert dest.read_bytes() == VALID
        _assert_no_staging(tmp_path, dest)

    @pytest.mark.skipif(not POSIX, reason='POSIX file modes')
    def test_existing_0640_and_0644_modes_are_preserved(
            self, tmp_path, iges_export_env, monkeypatch):
        iges_export_env(_ValidWriter)
        monkeypatch.setattr(os, 'umask', _umask_bomb)
        monkeypatch.setattr(
            'kenforma.export.iges.os.umask', _umask_bomb)
        for mode in (0o640, 0o644):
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

    @pytest.mark.skipif(not POSIX, reason='POSIX file modes')
    def test_existing_0600_staging_is_restricted_before_writer(
            self, tmp_path):
        dest = tmp_path / 'secret.igs'
        dest.write_bytes(SENTINEL)
        os.chmod(dest, 0o600)
        proc = _run_isolated('restricted-staging', os.fspath(dest))
        assert proc.returncode == 0, proc.stderr
        payload = json.loads(proc.stdout)
        assert payload['success'] is True
        assert payload['errors'] == []
        staged_mode = payload['staged_mode']
        assert staged_mode is not None
        assert staged_mode & ~0o600 == 0
        assert payload['published_mode'] == 0o600
        assert dest.read_bytes() == VALID
        assert stat.S_IMODE(dest.stat().st_mode) == 0o600
        _assert_no_staging(tmp_path, dest)


class TestSymlinkDestinationFollowed:
    def test_absolute_symlink_writes_target_and_keeps_link(
            self, tmp_path, iges_export_env):
        _require_symlinks(tmp_path)
        iges_export_env(_ValidWriter)
        target = tmp_path / 'target.igs'
        target.write_bytes(SENTINEL)
        dest = tmp_path / 'out.igs'
        dest.symlink_to(target)
        link_text = _link_text(dest)
        result = export_iges(_part(), dest)
        assert result.success is True
        assert result.errors == []
        assert result.path == dest
        assert result.path != target
        assert result.file_size_bytes == len(VALID)
        _assert_symlink_unchanged(dest, link_text)
        assert target.read_bytes() == VALID
        assert target.stat().st_size == result.file_size_bytes
        assert dest.read_bytes() == VALID
        _assert_no_staging(tmp_path, dest, target)

    def test_relative_symlink_in_other_directory(
            self, tmp_path, iges_export_env, monkeypatch):
        _require_symlinks(tmp_path)
        writes = []

        class _RecordingWriter(_ValidWriter):
            def Write(self, path):
                writes.append(Path(path))
                return super().Write(path)

        iges_export_env(_RecordingWriter)
        target_dir = tmp_path / 'targets'
        link_dir = tmp_path / 'links'
        target_dir.mkdir()
        link_dir.mkdir()
        target = target_dir / 'body.igs'
        target.write_bytes(SENTINEL)
        dest = link_dir / 'out.igs'
        _rel_symlink(dest, target)
        link_text = _link_text(dest)
        assert not Path(link_text).is_absolute()

        replaced = []
        real_replace = os.replace

        def _spy_replace(src, dst, *args, **kwargs):
            replaced.append((Path(src), Path(dst)))
            return real_replace(src, dst, *args, **kwargs)

        monkeypatch.setattr(os, 'replace', _spy_replace)
        monkeypatch.setattr(
            'kenforma.export.iges.os.replace', _spy_replace)

        result = export_iges(_part(), dest)
        assert result.success is True
        assert result.path == dest
        assert result.file_size_bytes == len(VALID)
        _assert_symlink_unchanged(dest, link_text)
        assert target.read_bytes() == VALID
        assert writes, 'writer.Write was not called'
        assert writes[0].parent == target_dir
        assert replaced, 'os.replace was not called'
        assert replaced[0][0].parent == target_dir
        assert replaced[0][1] == target
        assert os.stat(target_dir).st_dev == os.stat(writes[0].parent).st_dev
        _assert_no_staging(link_dir, dest)
        _assert_no_staging(target_dir, target)

    def test_symlink_chain_and_cross_directory_target(
            self, tmp_path, iges_export_env):
        _require_symlinks(tmp_path)
        iges_export_env(_ValidWriter)
        target_dir = tmp_path / 'leaf'
        mid_dir = tmp_path / 'mid'
        target_dir.mkdir()
        mid_dir.mkdir()
        target = target_dir / 'final.igs'
        target.write_bytes(SENTINEL)
        mid = mid_dir / 'hop.igs'
        _rel_symlink(mid, target)
        dest = tmp_path / 'start.igs'
        _rel_symlink(dest, mid)
        start_text = _link_text(dest)
        mid_text = _link_text(mid)
        result = export_iges(_part(), dest)
        assert result.success is True
        assert result.path == dest
        assert result.file_size_bytes == len(VALID)
        _assert_symlink_unchanged(dest, start_text)
        _assert_symlink_unchanged(mid, mid_text)
        assert target.read_bytes() == VALID
        _assert_no_staging(tmp_path, dest, target_dir, mid_dir)
        _assert_no_staging(target_dir, target)
        _assert_no_staging(mid_dir, mid)

    def test_dangling_absolute_link_success_creates_target(
            self, tmp_path, iges_export_env):
        _require_symlinks(tmp_path)
        iges_export_env(_ValidWriter)
        target = tmp_path / 'absent.igs'
        dest = tmp_path / 'out.igs'
        dest.symlink_to(target)
        link_text = _link_text(dest)
        assert not target.exists()
        result = export_iges(_part(), dest)
        assert result.success is True
        assert result.path == dest
        assert result.file_size_bytes == len(VALID)
        _assert_symlink_unchanged(dest, link_text)
        assert target.is_file()
        assert not target.is_symlink()
        assert target.read_bytes() == VALID
        assert target.stat().st_size == result.file_size_bytes
        _assert_no_staging(tmp_path, dest, target)

    def test_parent_directory_symlink_dotdot_follows_os(
            self, tmp_path, iges_export_env):
        _require_symlinks(tmp_path)
        iges_export_env(_ValidWriter)
        nested = tmp_path / 'real' / 'nested'
        nested.mkdir(parents=True)
        os_target = tmp_path / 'real' / 'out.igs'
        os_target.write_bytes(SENTINEL)
        lexical_decoy = tmp_path / 'out.igs'
        lexical_decoy.write_bytes(SENTINEL)
        linked_dir = tmp_path / 'linked_dir'
        linked_dir.symlink_to(nested)
        dest = tmp_path / 'export.igs'
        dest.symlink_to('linked_dir/../out.igs')
        link_text = _link_text(dest)
        joined = dest.parent / link_text
        assert Path(os.path.normpath(os.fspath(joined))) == lexical_decoy
        assert Path(os.path.realpath(os.fspath(dest))) == os_target.resolve()
        assert lexical_decoy.resolve() != os_target.resolve()
        result = export_iges(_part(), dest)
        assert result.success is True
        assert result.errors == []
        assert result.path == dest
        assert result.file_size_bytes == len(VALID)
        _assert_symlink_unchanged(dest, link_text)
        assert os_target.read_bytes() == VALID
        assert lexical_decoy.read_bytes() == SENTINEL
        assert dest.read_bytes() == VALID
        _assert_no_staging(
            tmp_path, dest, lexical_decoy, linked_dir, os_target.parent)
        _assert_no_staging(os_target.parent, os_target, nested)


class TestSymlinkFailurePreservesLinkAndTarget:
    def test_non_done_preserves_link_and_sentinel(
            self, tmp_path, iges_export_env):
        _require_symlinks(tmp_path)
        iges_export_env(_PartialNonDoneWriter)
        target = tmp_path / 'target.igs'
        target.write_bytes(SENTINEL)
        dest = tmp_path / 'out.igs'
        dest.symlink_to(target)
        link_text = _link_text(dest)
        result = export_iges(_part(), dest)
        _failed_shape(result)
        assert result.errors == [
            'IGESCAFControl_Writer.Write() returned status not-done'
        ]
        _assert_symlink_unchanged(dest, link_text)
        assert target.read_bytes() == SENTINEL
        _assert_no_staging(tmp_path, dest, target)

    def test_writer_exception_preserves_link_and_sentinel(
            self, tmp_path, iges_export_env):
        _require_symlinks(tmp_path)
        iges_export_env(_PartialRaisingWriter)
        target = tmp_path / 'target.igs'
        target.write_bytes(SENTINEL)
        dest = tmp_path / 'out.igs'
        dest.symlink_to(target)
        link_text = _link_text(dest)
        result = export_iges(_part(), dest)
        _failed_shape(result)
        assert result.errors == ['IGES write failed: write boom']
        _assert_symlink_unchanged(dest, link_text)
        assert target.read_bytes() == SENTINEL
        _assert_no_staging(tmp_path, dest, target)

    def test_publication_failure_preserves_link_and_sentinel(
            self, tmp_path, iges_export_env, monkeypatch):
        _require_symlinks(tmp_path)
        iges_export_env(_ValidWriter)
        target = tmp_path / 'target.igs'
        target.write_bytes(SENTINEL)
        dest = tmp_path / 'out.igs'
        dest.symlink_to(target)
        link_text = _link_text(dest)
        real_replace = os.replace

        def _boom(src, dst, *args, **kwargs):
            if Path(dst) == target:
                raise OSError('replace refused')
            return real_replace(src, dst, *args, **kwargs)

        monkeypatch.setattr(os, 'replace', _boom)
        monkeypatch.setattr('kenforma.export.iges.os.replace', _boom)
        result = export_iges(_part(), dest)
        _failed_shape(result)
        assert result.errors == ['IGES write failed: replace refused']
        _assert_symlink_unchanged(dest, link_text)
        assert target.read_bytes() == SENTINEL
        _assert_no_staging(tmp_path, dest, target)

    def test_dangling_failure_leaves_no_target(
            self, tmp_path, iges_export_env):
        _require_symlinks(tmp_path)
        iges_export_env(_PartialNonDoneWriter)
        target = tmp_path / 'absent.igs'
        dest = tmp_path / 'out.igs'
        dest.symlink_to(target)
        link_text = _link_text(dest)
        result = export_iges(_part(), dest)
        _failed_shape(result)
        assert result.errors == [
            'IGESCAFControl_Writer.Write() returned status not-done'
        ]
        _assert_symlink_unchanged(dest, link_text)
        assert not target.exists()
        _assert_no_staging(tmp_path, dest)

    def test_dangling_writer_exception_leaves_no_target(
            self, tmp_path, iges_export_env):
        _require_symlinks(tmp_path)
        iges_export_env(_PartialRaisingWriter)
        target_dir = tmp_path / 'elsewhere'
        target_dir.mkdir()
        target = target_dir / 'absent.igs'
        dest = tmp_path / 'out.igs'
        _rel_symlink(dest, target)
        link_text = _link_text(dest)
        result = export_iges(_part(), dest)
        _failed_shape(result)
        assert result.errors == ['IGES write failed: write boom']
        _assert_symlink_unchanged(dest, link_text)
        assert not target.exists()
        _assert_no_staging(tmp_path, dest, target_dir)
        _assert_no_staging(target_dir)

    def test_cyclic_links_fail_without_rewriting_the_link(
            self, tmp_path, iges_export_env):
        _require_symlinks(tmp_path)
        iges_export_env(_ValidWriter)
        a = tmp_path / 'a.igs'
        b = tmp_path / 'b.igs'
        a.symlink_to(b.name)
        b.symlink_to(a.name)
        a_text = _link_text(a)
        b_text = _link_text(b)
        result = export_iges(_part(), a)
        _failed_shape(result)
        expected = _write_failed(
            OSError(errno.ELOOP, os.strerror(errno.ELOOP), os.fspath(a))
        )
        assert result.errors == [expected]
        _assert_symlink_unchanged(a, a_text)
        _assert_symlink_unchanged(b, b_text)
        _assert_no_staging(tmp_path, a, b)

    def test_missing_target_parent_fails_without_creating_parent(
            self, tmp_path, iges_export_env):
        _require_symlinks(tmp_path)
        iges_export_env(_ValidWriter)
        missing_parent = tmp_path / 'nowhere'
        target = missing_parent / 'file.igs'
        dest = tmp_path / 'out.igs'
        _rel_symlink(dest, target)
        link_text = _link_text(dest)
        result = export_iges(_part(), dest)
        _failed_shape(result)
        expected = _write_failed(
            FileNotFoundError(
                errno.ENOENT,
                os.strerror(errno.ENOENT),
                os.fspath(missing_parent),
            )
        )
        assert result.errors == [expected]
        _assert_symlink_unchanged(dest, link_text)
        assert not missing_parent.exists()
        _assert_no_staging(tmp_path, dest)
