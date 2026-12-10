"""
tests/test_dwg_external_converter.py
===================================
U12 checks 23–25: optional user-installed LibreDWG converter.

LibreDWG (``dxf2dwg`` / ``dwg2dxf``) is the only CLI. There is no
ODA fallback. The round-trip skips when the distro LibreDWG package
is absent.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from kenforma.export.dwg_converter import (
    CONVERTER_TIMEOUT_S,
    FEATURE_LABEL,
    LIBREDWG_DOWNLOAD,
    NO_CONVERTER_MESSAGE,
    DwgConverterError,
    converter_available,
    detect_libredwg_export,
    detect_libredwg_import,
    export_dxf_to_dwg,
    import_dwg_to_dxf,
    libredwg_argv,
    missing_converter_message,
    set_user_converter_path,
    unknown_converter_message,
)


REPO = Path(__file__).resolve().parent.parent
_LIBREDWG_ABSENT = (
    'LibreDWG CLI (dxf2dwg/dwg2dxf) is not on PATH'
)


@pytest.fixture(autouse=True)
def _reset_user_converter_path():
    """``set_user_converter_path`` is process-global. Reset it so a
    leftover path cannot leak into a later file's no-converter pin
    (``match='LibreDWG'``).
    """
    set_user_converter_path(None)
    yield
    set_user_converter_path(None)


def _hide_converters(monkeypatch):
    monkeypatch.setattr(shutil, 'which', lambda _name: None)
    set_user_converter_path(None)
    monkeypatch.delenv('KENFORMA_DWG_CONVERTER', raising=False)


class TestNoConverter:
    def test_message_names_libredwg_and_offers_dxf(self, monkeypatch, tmp_path):
        _hide_converters(monkeypatch)
        message = missing_converter_message()
        assert message == NO_CONVERTER_MESSAGE
        assert 'LibreDWG' in message
        assert LIBREDWG_DOWNLOAD in message
        assert 'KENFORMA_DWG_CONVERTER' in message
        assert 'dxf2dwg' in message
        assert 'Export DXF (R2013)' in message
        assert 'ODA' not in message
        dest = tmp_path / 'out.dwg'
        src = tmp_path / 'in.dxf'
        src.write_text('0\nEOF\n', encoding='ascii')
        with pytest.raises(DwgConverterError, match='LibreDWG'):
            export_dxf_to_dwg(src, dest)
        assert not dest.exists()
        assert converter_available(for_export=True) is False
        assert FEATURE_LABEL == 'Export DWG'


class TestBuiltArgvLists:
    def test_libredwg_argv_is_y_o_out_in(self):
        argv = libredwg_argv(
            '/usr/bin/dxf2dwg', Path('/in/part.dxf'), Path('/out/part.dwg'))
        assert argv == [
            '/usr/bin/dxf2dwg', '-y', '-o', '/out/part.dwg', '/in/part.dxf',
        ]


class TestLibreDwgArgvAndStaleOutput:
    def _fake_export_cli(self, monkeypatch):
        monkeypatch.setattr(
            shutil, 'which',
            lambda name: '/usr/bin/dxf2dwg' if name == 'dxf2dwg' else None)
        set_user_converter_path(None)
        monkeypatch.delenv('KENFORMA_DWG_CONVERTER', raising=False)

    def test_argv_uses_o_and_y_and_timeout(self, tmp_path, monkeypatch):
        self._fake_export_cli(monkeypatch)
        seen = {}

        def fake_run(argv, **kwargs):
            seen['argv'] = list(argv)
            seen['kwargs'] = kwargs
            Path(argv[argv.index('-o') + 1]).write_bytes(b'DWG')
            return subprocess.CompletedProcess(argv, 0, '', '')

        monkeypatch.setattr(subprocess, 'run', fake_run)
        src = tmp_path / 'in.dxf'
        dest = tmp_path / 'out.dwg'
        src.write_text('0\nEOF\n', encoding='ascii')
        export_dxf_to_dwg(src, dest)
        assert '-o' in seen['argv']
        assert '-y' in seen['argv']
        assert seen['argv'][seen['argv'].index('-o') + 1] == str(dest)
        assert seen['kwargs'].get('timeout') == CONVERTER_TIMEOUT_S
        assert dest.is_file()

    def test_failed_run_does_not_take_stale_sibling(self, tmp_path, monkeypatch):
        self._fake_export_cli(monkeypatch)
        src = tmp_path / 'in.dxf'
        dest = tmp_path / 'out.dwg'
        sibling = src.with_suffix('.dwg')
        src.write_text('0\nEOF\n', encoding='ascii')
        sibling.write_bytes(b'stale')

        def fake_run(argv, **kwargs):
            return subprocess.CompletedProcess(argv, 1, '', 'fail')

        monkeypatch.setattr(subprocess, 'run', fake_run)
        with pytest.raises(DwgConverterError, match='dxf2dwg'):
            export_dxf_to_dwg(src, dest)
        assert not dest.exists()
        assert sibling.read_bytes() == b'stale'

    def test_newer_sibling_is_accepted_after_nonzero_rc(
            self, tmp_path, monkeypatch):
        self._fake_export_cli(monkeypatch)
        src = tmp_path / 'in.dxf'
        dest = tmp_path / 'out.dwg'
        sibling = src.with_suffix('.dwg')
        src.write_text('0\nEOF\n', encoding='ascii')
        sibling.write_bytes(b'stale')

        def fake_run(argv, **kwargs):
            time.sleep(0.05)
            sibling.write_bytes(b'fresh')
            return subprocess.CompletedProcess(argv, 2, '', 'warn')

        monkeypatch.setattr(subprocess, 'run', fake_run)
        export_dxf_to_dwg(src, dest)
        assert dest.is_file()
        assert dest.read_bytes() == b'fresh'

    def test_nonzero_empty_stderr_names_exit_and_path(
            self, tmp_path, monkeypatch):
        self._fake_export_cli(monkeypatch)
        src = tmp_path / 'in.dxf'
        dest = tmp_path / 'out.dwg'
        src.write_text('0\nEOF\n', encoding='ascii')

        def fake_run(argv, **kwargs):
            return subprocess.CompletedProcess(argv, 7, '', '')

        monkeypatch.setattr(subprocess, 'run', fake_run)
        with pytest.raises(DwgConverterError, match=r'exit 7') as raised:
            export_dxf_to_dwg(src, dest)
        assert '/usr/bin/dxf2dwg' in str(raised.value)
        assert not dest.exists()


class TestConverterPath:
    def test_non_libredwg_user_path_is_refused(self, tmp_path, monkeypatch):
        fake = tmp_path / 'some-converter'
        fake.write_text('#!/bin/sh\n', encoding='ascii')
        fake.chmod(0o755)
        monkeypatch.setattr(shutil, 'which', lambda _name: None)
        set_user_converter_path(str(fake))
        monkeypatch.setenv('KENFORMA_DWG_CONVERTER', str(fake))
        src = tmp_path / 'in.dxf'
        dest = tmp_path / 'out.dwg'
        src.write_text('0\nEOF\n', encoding='ascii')
        with pytest.raises(
                DwgConverterError,
                match='is not LibreDWG dxf2dwg') as raised:
            export_dxf_to_dwg(src, dest)
        assert str(fake) in str(raised.value)
        assert unknown_converter_message(str(fake)) in str(raised.value)
        assert not dest.exists()

    def test_kenforma_dwg_converter_overrides_to_dxf2dwg(
            self, tmp_path, monkeypatch):
        fake = tmp_path / 'dxf2dwg'
        fake.write_text('#!/bin/sh\n', encoding='ascii')
        fake.chmod(0o755)
        monkeypatch.setattr(shutil, 'which', lambda _name: None)
        set_user_converter_path(None)
        monkeypatch.setenv('KENFORMA_DWG_CONVERTER', str(fake))
        seen = {}

        def fake_run(argv, **kwargs):
            seen['argv'] = list(argv)
            Path(argv[argv.index('-o') + 1]).write_bytes(b'DWG')
            return subprocess.CompletedProcess(argv, 0, '', '')

        monkeypatch.setattr(subprocess, 'run', fake_run)
        src = tmp_path / 'in.dxf'
        dest = tmp_path / 'out.dwg'
        src.write_text('0\nEOF\n', encoding='ascii')
        export_dxf_to_dwg(src, dest)
        assert seen['argv'][0] == str(fake)
        assert dest.is_file()


class TestPackagingHasNoConverterBinary:
    _BINARY_NAMES = frozenset({
        'dxf2dwg', 'dwg2dxf',
    })

    def test_tree_contains_no_libredwg_binary(self):
        hits = []
        skip_dirs = {'.git', '.venv', 'venv', '__pycache__', 'node_modules'}
        for root, dirs, files in os.walk(REPO):
            dirs[:] = [name for name in dirs if name not in skip_dirs]
            for name in files:
                if name in self._BINARY_NAMES:
                    path = Path(root) / name
                    if os.access(path, os.X_OK) or path.suffix.lower() in {
                            '.exe', '.dll', '.so', '.dylib'}:
                        hits.append(str(path.relative_to(REPO)))
        assert hits == []


@pytest.mark.skipif(
    detect_libredwg_export() is None or detect_libredwg_import() is None,
    reason=_LIBREDWG_ABSENT,
)
class TestLibreDwgRoundTrip:
    def test_line_endpoints_survive_dxf_dwg_dxf(self, tmp_path):
        pytest.importorskip('ezdxf', reason='ezdxf required for the converter test')
        import ezdxf

        src = tmp_path / 'line.dxf'
        dwg = tmp_path / 'line.dwg'
        back = tmp_path / 'line-back.dxf'
        doc = ezdxf.new('R2013', setup=True)
        doc.header['$INSUNITS'] = 4
        doc.modelspace().add_line((0.0, 0.0), (50.8, 0.0))
        doc.saveas(str(src))
        export_dxf_to_dwg(src, dwg)
        assert dwg.is_file()
        import_dwg_to_dxf(dwg, back)
        restored = ezdxf.readfile(str(back))
        lines = [
            e for e in restored.modelspace() if e.dxftype() == 'LINE'
        ]
        assert lines
        start = lines[0].dxf.start
        end = lines[0].dxf.end
        assert (start.x, start.y) == pytest.approx((0.0, 0.0), abs=1e-4)
        assert (end.x, end.y) == pytest.approx((50.8, 0.0), abs=1e-4)
