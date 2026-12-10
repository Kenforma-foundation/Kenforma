"""
tests/test_parasolid_converter.py
=================================
OCC-seat Parasolid spike: optional user-installed x_t-to-STEP CLI.

The converter is not bundled. Pins: no-converter message; env
override argv ``[stub, src, dest]`` called once; timeout
(monkeypatched 0.5 s); converted STEP cube imports at 1000 mm³
(OCC); temp files cleaned on failure. No network.
"""

from __future__ import annotations

import ast
import os
import shutil
import tempfile
from pathlib import Path

import pytest

from kenforma.export.parasolid_converter import (
    CODE_BAD_OUTPUT,
    CODE_CONVERTER_FAILED,
    CODE_CONVERTER_MISSING,
    CODE_SRC_MISSING,
    CODE_TIMEOUT,
    CONVERTER_TIMEOUT_S,
    FEATURE_LABEL,
    NO_CONVERTER_MESSAGE,
    PATH_CONVERTER,
    STEP_HEADER,
    ParasolidConverterError,
    convert_parasolid_to_step,
    converter_available,
    converter_argv,
    detect_converter,
    import_parasolid,
    missing_converter_message,
    set_user_converter_path,
)

_MIN_STEP = b'ISO-10303-21;\n'
from kenforma.part import Material, Part
from kenforma.units import UnitSystem


REPO = Path(__file__).resolve().parent.parent
CONVERTER_MODULE = REPO / 'kenforma' / 'export' / 'parasolid_converter.py'

_NETWORK_MODULES = frozenset({
    'urllib', 'urllib.request', 'urllib.parse', 'requests', 'httpx',
    'http.client', 'httplib', 'socket',
})
_NETWORK_CALLS = frozenset({
    'urlopen', 'urlretrieve', 'urlload', 'Request',
})


@pytest.fixture(autouse=True)
def _reset_user_converter_path():
    set_user_converter_path(None)
    yield
    set_user_converter_path(None)


def _hide_converters(monkeypatch):
    monkeypatch.setattr(shutil, 'which', lambda _name: None)
    set_user_converter_path(None)
    monkeypatch.delenv('KENFORMA_PARASOLID_CONVERTER', raising=False)


def _write_stub(path: Path, body: str) -> Path:
    path.write_text('#!/usr/bin/env python3\n' + body, encoding='utf-8')
    path.chmod(0o755)
    return path


def _part(name='xt'):
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )


def _imported_modules(tree: ast.AST) -> set[str]:
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split('.')[0])
                names.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split('.')[0])
            names.add(node.module)
    return names


def _network_call_names(tree: ast.AST) -> set[str]:
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in _NETWORK_CALLS:
                names.add(func.id)
            elif isinstance(func, ast.Attribute) and func.attr in _NETWORK_CALLS:
                names.add(func.attr)
    return names


class TestNoConverter:
    def test_message_names_path_and_env(self, monkeypatch, tmp_path):
        _hide_converters(monkeypatch)
        message = missing_converter_message()
        assert message == NO_CONVERTER_MESSAGE
        assert PATH_CONVERTER in message
        assert 'KENFORMA_PARASOLID_CONVERTER' in message
        assert 'does not bundle' in message
        src = tmp_path / 'in.x_t'
        dest = tmp_path / 'out.step'
        src.write_text('dummy', encoding='ascii')
        with pytest.raises(ParasolidConverterError, match='does not bundle') as conv:
            convert_parasolid_to_step(src, dest)
        assert conv.value.code == CODE_CONVERTER_MISSING
        with pytest.raises(
                ParasolidConverterError,
                match='does not bundle') as raised:
            import_parasolid(_part(), src, name='Housing')
        assert str(raised.value) == NO_CONVERTER_MESSAGE
        assert raised.value.code == CODE_CONVERTER_MISSING
        assert not dest.exists()
        assert converter_available() is False
        assert FEATURE_LABEL == 'Import Parasolid'


class TestBuiltArgv:
    def test_argv_is_cli_src_dest(self):
        argv = converter_argv(
            '/usr/local/bin/xt2step',
            Path('/in/part.x_t'),
            Path('/out/part.step'),
        )
        assert argv == [
            '/usr/local/bin/xt2step', '/in/part.x_t', '/out/part.step',
        ]


class TestEnvOverride:
    def test_kenforma_parasolid_converter_argv_called_once(
            self, tmp_path, monkeypatch):
        stub = _write_stub(tmp_path / 'xt2step-stub', '''\
import pathlib
import sys

log = pathlib.Path(sys.argv[0] + '.calls')
log.write_text('\\t'.join(sys.argv) + '\\n', encoding='utf-8')
pathlib.Path(sys.argv[2]).write_bytes(b'ISO-10303-21;\\n')
''')
        monkeypatch.setattr(shutil, 'which', lambda _name: None)
        set_user_converter_path(None)
        monkeypatch.setenv('KENFORMA_PARASOLID_CONVERTER', str(stub))
        src = tmp_path / 'part.x_t'
        dest = tmp_path / 'part.step'
        src.write_text('dummy', encoding='ascii')
        convert_parasolid_to_step(src, dest)
        log = Path(str(stub) + '.calls')
        assert log.is_file()
        lines = log.read_text(encoding='utf-8').splitlines()
        assert lines == [f'{stub}\t{src}\t{dest}']
        assert dest.is_file()
        assert dest.read_bytes() == _MIN_STEP
        assert dest.read_bytes().lstrip().startswith(STEP_HEADER.encode('ascii'))
        assert detect_converter() == str(stub)


class TestTimeout:
    def test_monkeypatched_timeout_raises(self, tmp_path, monkeypatch):
        stub = _write_stub(tmp_path / 'sleep-stub', '''\
import time
import sys
time.sleep(2.0)
''')
        monkeypatch.setattr(shutil, 'which', lambda _name: None)
        set_user_converter_path(None)
        monkeypatch.setenv('KENFORMA_PARASOLID_CONVERTER', str(stub))
        monkeypatch.setattr(
            'kenforma.export.parasolid_converter.CONVERTER_TIMEOUT_S', 0.5)
        src = tmp_path / 'part.x_t'
        dest = tmp_path / 'part.step'
        src.write_text('dummy', encoding='ascii')
        with pytest.raises(ParasolidConverterError, match='timed out') as raised:
            convert_parasolid_to_step(src, dest)
        assert raised.value.code == CODE_TIMEOUT
        assert raised.value.code == 'timeout'
        assert not dest.exists()


class TestTempCleanupOnFailure:
    def test_temp_dir_is_removed_when_converter_fails(
            self, tmp_path, monkeypatch):
        stub = _write_stub(tmp_path / 'fail-stub', '''\
import sys
sys.exit(1)
''')
        monkeypatch.setattr(shutil, 'which', lambda _name: None)
        set_user_converter_path(None)
        monkeypatch.setenv('KENFORMA_PARASOLID_CONVERTER', str(stub))
        created: list[str] = []
        real_mkdtemp = tempfile.mkdtemp

        def wrapped(*args, **kwargs):
            path = real_mkdtemp(*args, **kwargs)
            created.append(path)
            return path

        monkeypatch.setattr(tempfile, 'mkdtemp', wrapped)
        src = tmp_path / 'part.x_t'
        src.write_text('dummy', encoding='ascii')
        with pytest.raises(ParasolidConverterError) as raised:
            import_parasolid(_part(), src, name='Housing')
        assert raised.value.code == CODE_CONVERTER_FAILED
        assert created
        for path in created:
            assert not Path(path).exists()

    def test_temp_dir_is_removed_when_import_step_fails(
            self, tmp_path, monkeypatch):
        stub = _write_stub(tmp_path / 'ok-stub', '''\
import pathlib
import sys
pathlib.Path(sys.argv[2]).write_bytes(b'ISO-10303-21;\\n')
''')
        monkeypatch.setattr(shutil, 'which', lambda _name: None)
        set_user_converter_path(None)
        monkeypatch.setenv('KENFORMA_PARASOLID_CONVERTER', str(stub))
        created: list[str] = []
        real_mkdtemp = tempfile.mkdtemp

        def wrapped(*args, **kwargs):
            path = real_mkdtemp(*args, **kwargs)
            created.append(path)
            return path

        monkeypatch.setattr(tempfile, 'mkdtemp', wrapped)

        def boom(self, path, name=None, **kwargs):
            raise RuntimeError('import failed')

        monkeypatch.setattr(Part, 'import_step', boom)
        src = tmp_path / 'part.x_t'
        src.write_text('dummy', encoding='ascii')
        with pytest.raises(RuntimeError, match='import failed'):
            import_parasolid(_part(), src, name='Housing')
        assert created
        for path in created:
            assert not Path(path).exists()


class TestErrorCodes:
    def test_converter_missing_code(self, monkeypatch, tmp_path):
        _hide_converters(monkeypatch)
        src = tmp_path / 'in.x_t'
        src.write_text('dummy', encoding='ascii')
        with pytest.raises(ParasolidConverterError) as raised:
            convert_parasolid_to_step(src, tmp_path / 'out.step')
        assert raised.value.code == CODE_CONVERTER_MISSING
        assert raised.value.code == 'converter_missing'

    def test_converter_failed_code(self, tmp_path, monkeypatch):
        stub = _write_stub(tmp_path / 'fail-stub', 'import sys\nsys.exit(7)\n')
        monkeypatch.setattr(shutil, 'which', lambda _name: None)
        set_user_converter_path(None)
        monkeypatch.setenv('KENFORMA_PARASOLID_CONVERTER', str(stub))
        src = tmp_path / 'in.x_t'
        dest = tmp_path / 'out.step'
        src.write_text('dummy', encoding='ascii')
        with pytest.raises(ParasolidConverterError) as raised:
            convert_parasolid_to_step(src, dest)
        assert raised.value.code == CODE_CONVERTER_FAILED
        assert raised.value.code == 'converter_failed'
        assert 'exit 7' in str(raised.value)

    def test_bad_output_empty_or_not_step(self, tmp_path, monkeypatch):
        stub = _write_stub(tmp_path / 'junk-stub', '''\
import pathlib
import sys
pathlib.Path(sys.argv[2]).write_bytes(b'STEP')
''')
        monkeypatch.setattr(shutil, 'which', lambda _name: None)
        set_user_converter_path(None)
        monkeypatch.setenv('KENFORMA_PARASOLID_CONVERTER', str(stub))
        src = tmp_path / 'in.x_t'
        dest = tmp_path / 'out.step'
        src.write_text('dummy', encoding='ascii')
        with pytest.raises(ParasolidConverterError, match='no STEP') as raised:
            convert_parasolid_to_step(src, dest)
        assert raised.value.code == CODE_BAD_OUTPUT
        assert raised.value.code == 'bad_output'
        assert not dest.exists()

        empty_stub = _write_stub(tmp_path / 'empty-stub', '''\
import pathlib
import sys
pathlib.Path(sys.argv[2]).write_bytes(b'')
''')
        monkeypatch.setenv('KENFORMA_PARASOLID_CONVERTER', str(empty_stub))
        dest2 = tmp_path / 'empty.step'
        with pytest.raises(ParasolidConverterError) as empty:
            convert_parasolid_to_step(src, dest2)
        assert empty.value.code == CODE_BAD_OUTPUT
        assert not dest2.exists()

        missing_stub = _write_stub(tmp_path / 'missing-stub', 'import sys\nsys.exit(0)\n')
        monkeypatch.setenv('KENFORMA_PARASOLID_CONVERTER', str(missing_stub))
        dest3 = tmp_path / 'missing.step'
        with pytest.raises(ParasolidConverterError) as missing:
            convert_parasolid_to_step(src, dest3)
        assert missing.value.code == CODE_BAD_OUTPUT
        assert not dest3.exists()

    def test_import_parasolid_refuses_bad_output_before_import_step(
            self, tmp_path, monkeypatch):
        stub = _write_stub(tmp_path / 'junk-stub', '''\
import pathlib
import sys
pathlib.Path(sys.argv[2]).write_bytes(b'STEP')
''')
        monkeypatch.setattr(shutil, 'which', lambda _name: None)
        set_user_converter_path(None)
        monkeypatch.setenv('KENFORMA_PARASOLID_CONVERTER', str(stub))
        called = []

        def boom(self, path, name=None, **kwargs):
            called.append(path)
            raise AssertionError('import_step must not run on bad output')

        monkeypatch.setattr(Part, 'import_step', boom)
        src = tmp_path / 'in.x_t'
        src.write_text('dummy', encoding='ascii')
        created: list[str] = []
        real_mkdtemp = tempfile.mkdtemp

        def wrapped(*args, **kwargs):
            path = real_mkdtemp(*args, **kwargs)
            created.append(path)
            return path

        monkeypatch.setattr(tempfile, 'mkdtemp', wrapped)
        with pytest.raises(ParasolidConverterError) as raised:
            import_parasolid(_part(), src, name='Housing')
        assert raised.value.code == CODE_BAD_OUTPUT
        assert called == []
        assert created
        for path in created:
            assert not Path(path).exists()

    def test_src_missing_before_converter(self, monkeypatch, tmp_path):
        _hide_converters(monkeypatch)
        src = tmp_path / 'absent.x_t'
        dest = tmp_path / 'out.step'
        with pytest.raises(ParasolidConverterError, match='not found') as raised:
            convert_parasolid_to_step(src, dest)
        assert raised.value.code == CODE_SRC_MISSING
        assert not dest.exists()
        created: list[str] = []
        real_mkdtemp = tempfile.mkdtemp

        def wrapped(*args, **kwargs):
            path = real_mkdtemp(*args, **kwargs)
            created.append(path)
            return path

        monkeypatch.setattr(tempfile, 'mkdtemp', wrapped)
        with pytest.raises(ParasolidConverterError) as imported:
            import_parasolid(_part(), src, name='Housing')
        assert imported.value.code == CODE_SRC_MISSING
        assert created == []


class TestNoNetworkAndNoBundledBinary:
    def test_converter_module_does_not_use_the_network(self):
        tree = ast.parse(CONVERTER_MODULE.read_text(encoding='utf-8'))
        imported = _imported_modules(tree)
        assert imported.isdisjoint(_NETWORK_MODULES)
        assert _network_call_names(tree) == set()

    def test_tree_contains_no_xt2step_binary(self):
        hits = []
        skip_dirs = {'.git', '.venv', 'venv', '__pycache__', 'node_modules'}
        for root, dirs, files in os.walk(REPO):
            dirs[:] = [name for name in dirs if name not in skip_dirs]
            for name in files:
                if name in {PATH_CONVERTER, f'{PATH_CONVERTER}.exe'}:
                    path = Path(root) / name
                    if os.access(path, os.X_OK) or path.suffix.lower() in {
                            '.exe', '.dll', '.so', '.dylib'}:
                        hits.append(str(path.relative_to(REPO)))
        assert hits == []

    def test_timeout_default_is_sixty_seconds(self):
        assert CONVERTER_TIMEOUT_S == 60.0


@pytest.mark.occ
class TestConvertedStepCube:
    def test_imported_volume_is_1000_mm3(self, tmp_path, monkeypatch):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the B-rep')
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
        from kenforma.export.step import FeatureEvaluator

        cube = tmp_path / 'cube.step'
        writer = STEPControl_Writer()
        writer.Transfer(
            BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape(),
            STEPControl_AsIs,
        )
        assert writer.Write(str(cube)) == 1

        stub = _write_stub(tmp_path / 'cube-stub', f'''\
import pathlib
import shutil
import sys
shutil.copyfile({str(cube)!r}, sys.argv[2])
''')
        monkeypatch.setattr(shutil, 'which', lambda _name: None)
        set_user_converter_path(None)
        monkeypatch.setenv('KENFORMA_PARASOLID_CONVERTER', str(stub))
        src = tmp_path / 'cube.x_t'
        src.write_text('dummy parasolid', encoding='ascii')
        part = _part('cube')
        node = import_parasolid(part, src, name='Cube')
        assert node.kind == 'import_step'
        assert node.name == 'Cube'
        _compound, shapes = FeatureEvaluator(part).evaluate()
        assert shapes
        volume = FeatureEvaluator._solid_volume(shapes[0])
        assert volume == pytest.approx(1000.0, rel=1e-6)
