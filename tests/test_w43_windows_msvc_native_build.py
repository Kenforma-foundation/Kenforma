"""Wave 43 tests: Windows MSVC native build flags, transitive OCCT libs, stdout+stderr, vswhere."""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

import kenforma._native.occ_bridge as occ_bridge
import scripts.build_native as build_native

REPO_ROOT = Path(__file__).resolve().parent.parent
OCC_CPP_SRC = REPO_ROOT / 'kenforma' / '_native' / 'src' / 'occ_tessellate_bridge.cpp'

EXPECTED_WIN32_OCCT_LIBS = (
    'TKBRep.lib',
    'TKMesh.lib',
    'TKTopAlgo.lib',
    'TKGeomAlgo.lib',
    'TKGeomBase.lib',
    'TKG3d.lib',
    'TKG2d.lib',
    'TKMath.lib',
    'TKernel.lib',
    'TKXSBase.lib',
)


def _make_fake_occt_prefix(root: Path, libs: tuple[str, ...], *, with_step_hdr: bool = True) -> Path:
    inc = root / 'Library' / 'include' / 'opencascade'
    lib = root / 'Library' / 'lib'
    inc.mkdir(parents=True, exist_ok=True)
    lib.mkdir(parents=True, exist_ok=True)
    (inc / 'BRepMesh_IncrementalMesh.hxx').write_text('// stub\n', encoding='utf-8')
    if with_step_hdr:
        (inc / 'STEPControl_Reader.hxx').write_text('// stub\n', encoding='utf-8')
    for name in libs:
        (lib / name).write_bytes(b'LIB')
    return root


def test_occ_bridge_win32_msvc_flags_and_transitive_libs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prefix = _make_fake_occt_prefix(tmp_path / 'occt', (*EXPECTED_WIN32_OCCT_LIBS, 'TKDESTEP.lib'))
    out_dir = tmp_path / 'out'
    captured: dict[str, list[str]] = {}

    def _fake_run(cmd, **_kwargs):
        captured['cmd'] = list(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')

    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.setattr(occ_bridge.shutil, 'which', lambda name: r'C:\VC\cl.exe' if name == 'cl' else None)
    monkeypatch.setattr(occ_bridge.subprocess, 'run', _fake_run)

    built = occ_bridge.build_occ_native(out_dir=out_dir, prefix=prefix)
    assert built == out_dir / 'kenforma_occ_native.dll'
    cmd = captured['cmd']
    assert '/DNOMINMAX' in cmd
    assert '/bigobj' in cmd
    assert '/openmp' in cmd
    assert any(arg.startswith('/Fo:') and arg.endswith(os.sep) for arg in cmd), f'Missing /Fo: temp dir flag: {cmd}'
    assert '/DKENFORMA_OCC_HAS_STEP=1' in cmd
    assert '/link' in cmd
    link_tail = cmd[cmd.index('/link') + 1 :]
    for lib_name in (*EXPECTED_WIN32_OCCT_LIBS, 'TKDESTEP.lib'):
        assert lib_name in link_tail, f'Missing {lib_name} in MSVC /link args: {link_tail}'


def test_occ_bridge_win32_tkstep_fallback_and_present_subset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    subset = ('TKBRep.lib', 'TKMesh.lib', 'TKTopAlgo.lib', 'TKMath.lib', 'TKernel.lib', 'TKSTEP.lib')
    prefix = _make_fake_occt_prefix(tmp_path / 'occt7', subset)
    captured: dict[str, list[str]] = {}

    def _fake_run(cmd, **_kwargs):
        captured['cmd'] = list(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')

    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.setattr(occ_bridge.shutil, 'which', lambda name: r'C:\VC\cl.exe' if name == 'cl' else None)
    monkeypatch.setattr(occ_bridge.subprocess, 'run', _fake_run)

    occ_bridge.build_occ_native(out_dir=tmp_path / 'out', prefix=prefix)
    link_tail = captured['cmd'][captured['cmd'].index('/link') + 1 :]
    for lib_name in subset:
        assert lib_name in link_tail
    assert 'TKDESTEP.lib' not in link_tail
    assert 'TKXSBase.lib' not in link_tail


def test_occ_bridge_error_includes_stdout_and_stderr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prefix = _make_fake_occt_prefix(tmp_path / 'occt', ('TKBRep.lib',))

    def _fake_fail(cmd, **_kwargs):
        return subprocess.CompletedProcess(
            cmd,
            2,
            stdout='occ_tessellate_bridge.cpp(143): error C3016: index variable must be int',
            stderr='LINK : fatal error LNK1104',
        )

    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.setattr(occ_bridge.shutil, 'which', lambda name: r'C:\VC\cl.exe' if name == 'cl' else None)
    monkeypatch.setattr(occ_bridge.subprocess, 'run', _fake_fail)

    with pytest.raises(RuntimeError) as exc_info:
        occ_bridge.build_occ_native(out_dir=tmp_path / 'out', prefix=prefix)
    msg = str(exc_info.value)
    assert 'error C3016' in msg
    assert 'LNK1104' in msg


def test_build_native_compile_error_includes_stdout_and_stderr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    src = tmp_path / 'dummy.cpp'
    src.write_text('int main() { return 0; }\n', encoding='utf-8')
    out_dll = tmp_path / 'dummy.dll'

    def _fake_fail(cmd, **_kwargs):
        return subprocess.CompletedProcess(
            cmd,
            2,
            stdout='dummy.cpp(1): error C2065: undeclared identifier',
            stderr='msvc stderr detail',
        )

    monkeypatch.setattr(build_native, 'detect_cxx_compiler', lambda _explicit=None: (r'C:\VC\cl.exe', 'msvc'))
    monkeypatch.setattr(build_native.subprocess, 'run', _fake_fail)

    with pytest.raises(RuntimeError) as exc_info:
        build_native._compile_cpp_shared(src, out_dll, openmp=True)
    msg = str(exc_info.value)
    assert 'error C2065' in msg
    assert 'msvc stderr detail' in msg


def test_vswhere_and_vcvars64_env_activation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pf86 = tmp_path / 'Program Files (x86)'
    vswhere = pf86 / 'Microsoft Visual Studio' / 'Installer' / 'vswhere.exe'
    vswhere.parent.mkdir(parents=True, exist_ok=True)
    vswhere.write_bytes(b'MZ')

    vs_root = tmp_path / 'VS2022' / 'BuildTools'
    vcvars = vs_root / 'VC' / 'Auxiliary' / 'Build' / 'vcvars64.bat'
    vcvars.parent.mkdir(parents=True, exist_ok=True)
    vcvars.write_text('@echo off\n', encoding='utf-8')

    calls: list[list[str]] = []

    def _fake_run(cmd, **_kwargs):
        calls.append(list(cmd))
        if cmd[0] == str(vswhere):
            return subprocess.CompletedProcess(cmd, 0, stdout=f'{vs_root}\n', stderr='')
        if cmd[0] == 'cmd.exe':
            env_dump = (
                r'Path=C:\VS2022\VC\Tools\MSVC\bin\Hostx64\x64;C:\Windows\System32' + '\n'
                r'INCLUDE=C:\VS2022\VC\Tools\MSVC\include' + '\n'
                r'LIB=C:\VS2022\VC\Tools\MSVC\lib\x64' + '\n'
            )
            return subprocess.CompletedProcess(cmd, 0, stdout=env_dump, stderr='')
        raise AssertionError(f'Unexpected command: {cmd}')

    monkeypatch.setenv('PATH', os.environ.get('PATH', ''))
    monkeypatch.setenv('ProgramFiles(x86)', str(pf86))
    monkeypatch.delenv('INCLUDE', raising=False)
    monkeypatch.delenv('LIB', raising=False)
    monkeypatch.setattr(build_native.shutil, 'which', lambda _name: None)
    monkeypatch.setattr(build_native.subprocess, 'run', _fake_run)

    found = build_native.find_vcvars64()
    assert found == vcvars

    activated = build_native.activate_msvc_env()
    assert activated is not None
    assert r'C:\VS2022\VC\Tools\MSVC\bin\Hostx64\x64' in os.environ['PATH']
    assert os.environ['INCLUDE'] == r'C:\VS2022\VC\Tools\MSVC\include'
    assert os.environ['LIB'] == r'C:\VS2022\VC\Tools\MSVC\lib\x64'
    assert any(c[0] == 'cmd.exe' and f'call "{vcvars}"' in c[-1] for c in calls)


def test_build_native_msvc_uses_temp_fo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    src = tmp_path / 'dummy.cpp'
    src.write_text('int main() { return 0; }\n', encoding='utf-8')
    out_dll = tmp_path / 'dummy.dll'
    captured: list[list[str]] = []

    def _fake_ok(cmd, **_kwargs):
        captured.append(list(cmd))
        out_dll.write_bytes(b'MZ')
        return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')

    monkeypatch.setattr(build_native, 'detect_cxx_compiler', lambda _explicit=None: (r'C:\VC\cl.exe', 'msvc'))
    monkeypatch.setattr(build_native.subprocess, 'run', _fake_ok)

    built = build_native._compile_cpp_shared(src, out_dll, openmp=True)
    assert built == out_dll
    assert captured and any(arg.startswith('/Fo:') and arg.endswith(os.sep) for arg in captured[0])


def test_gitignore_covers_msvc_intermediates() -> None:
    if not (REPO_ROOT / '.git').exists():
        pytest.skip('Not a git checkout')
    sample_intermediates = [
        'bvh_broadphase.obj',
        'assembly_mate_kernel.obj',
        'occ_tessellate_bridge.dll',
        'sample.exp',
        'sample.lib',
        'sample.pdb',
        'sample.ilk',
        'sample.idb',
        'kenforma/_native/sample.ilk',
        'kenforma/_native/sample.idb',
    ]
    proc = subprocess.run(
        ['git', 'check-ignore', '--no-index', *sample_intermediates],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    ignored = {line.strip() for line in proc.stdout.splitlines() if line.strip()}
    for item in sample_intermediates:
        assert item in ignored, f'{item!r} is not ignored by .gitignore'


def test_occ_cpp_openmp_loops_use_msvc_openmp2_signed_int() -> None:
    text = OCC_CPP_SRC.read_text(encoding='utf-8')
    omp_loops = re.findall(r'#pragma\s+omp\s+parallel\s+for[^\n]*\n\s*for\s*\(([^;]+);', text)
    assert len(omp_loops) >= 2
    for init_clause in omp_loops:
        assert init_clause.strip().startswith('int '), (
            f'MSVC OpenMP 2.0 requires signed int loop variable, got: {init_clause!r}'
        )
