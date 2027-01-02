#!/usr/bin/env python3
"""
scripts/build_native.py
=======================
Unified one-command, zero-CMake cross-platform builder for Kenforma's C++20/OpenMP
native libraries:

- ``core``:   ``libkenforma_native`` (``kenforma/_native/src/bvh_broadphase.cpp``)
- ``solver``: ``libkenforma_solver_native`` (``kenforma/_native/src/sketch_lm_kernel.cpp``,
              auto-detecting Eigen3 headers when present)
- ``occ``:    ``libkenforma_occ_native`` via :func:`kenforma._native.occ_bridge.build_occ_native`
              (skipped cleanly with an informational message when OCCT headers are absent,
              unless ``--require-occ`` is passed)
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
NATIVE_DIR = REPO_ROOT / 'kenforma' / '_native'
BVH_SOURCE = NATIVE_DIR / 'src' / 'bvh_broadphase.cpp'
MATE_SOLVER_SOURCE = NATIVE_DIR / 'src' / 'assembly_mate_kernel.cpp'
RAYCAST_SOURCE = NATIVE_DIR / 'src' / 'mesh_raycast.cpp'
SOLVER_SOURCE = NATIVE_DIR / 'src' / 'sketch_lm_kernel.cpp'
VALID_TARGETS: tuple[str, ...] = ('core', 'solver', 'occ')


def _platform_lib_name(stem: str) -> str:
    sys_name = platform.system()
    if sys_name == 'Windows':
        return f'{stem}.dll'
    if sys_name == 'Darwin':
        return f'lib{stem}.dylib'
    return f'lib{stem}.so'


def native_library_filename() -> str:
    """Platform-specific shared library filename for ``kenforma_native``."""
    return _platform_lib_name('kenforma_native')


def solver_library_filename() -> str:
    """Platform-specific shared library filename for ``kenforma_solver_native``."""
    return _platform_lib_name('kenforma_solver_native')


def parse_targets(raw: str | Sequence[str]) -> tuple[str, ...]:
    """Parse ``--targets`` (``'all'`` or comma-separated subset of ``core,solver,occ``)."""
    tokens: list[str] = []
    if isinstance(raw, str):
        parts = [p.strip().lower() for p in raw.split(',') if p.strip()]
    else:
        parts = [str(p).strip().lower() for p in raw if str(p).strip()]
    if not parts or 'all' in parts:
        return VALID_TARGETS
    for part in parts:
        if part not in VALID_TARGETS:
            raise ValueError(
                f"Unknown native build target {part!r}; expected 'all' or subset of {VALID_TARGETS}."
            )
        if part not in tokens:
            tokens.append(part)
    return tuple(tokens)


def _combine_process_output(proc: subprocess.CompletedProcess[str]) -> str:
    """Join non-empty stdout and stderr (MSVC prints compiler errors to stdout)."""
    return '\n'.join(part.strip() for part in (proc.stdout, proc.stderr) if part and part.strip())


def find_vcvars64() -> Path | None:
    """Locate Visual Studio's ``vcvars64.bat`` via ``vswhere.exe`` on Windows."""
    pf86 = os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')
    vswhere_candidates = [
        Path(pf86) / 'Microsoft Visual Studio' / 'Installer' / 'vswhere.exe',
    ]
    which_vswhere = shutil.which('vswhere.exe') or shutil.which('vswhere')
    if which_vswhere:
        vswhere_candidates.append(Path(which_vswhere))

    vswhere = next((p for p in vswhere_candidates if p.is_file()), None)
    if vswhere is None:
        return None

    proc = subprocess.run(
        [
            str(vswhere),
            '-latest',
            '-products', '*',
            '-requires', 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64',
            '-property', 'installationPath',
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    for line in proc.stdout.splitlines():
        install_root = line.strip()
        if not install_root:
            continue
        vcvars = Path(install_root) / 'VC' / 'Auxiliary' / 'Build' / 'vcvars64.bat'
        if vcvars.is_file():
            return vcvars
    return None


def activate_msvc_env(vcvars_path: Path | None = None) -> dict[str, str] | None:
    """Populate ``PATH``/``INCLUDE``/``LIB`` from ``vcvars64.bat`` when ``cl.exe`` is absent."""
    if shutil.which('cl.exe') or shutil.which('cl'):
        return None
    vcvars = vcvars_path if vcvars_path is not None else find_vcvars64()
    if vcvars is None:
        return None
    proc = subprocess.run(
        ['cmd.exe', '/d', '/s', '/c', f'call "{vcvars}" >nul && set'],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None

    updated: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if '=' not in line:
            continue
        key, val = line.split('=', 1)
        key = key.strip()
        if not key:
            continue
        upper = key.upper()
        target_key = upper if upper in ('PATH', 'INCLUDE', 'LIB', 'LIBPATH') else key
        os.environ[target_key] = val
        updated[target_key] = val
    return updated or None


def detect_cxx_compiler(explicit: str | None = None) -> tuple[str, str] | None:
    """Return ``(compiler_path, family)`` where family is ``'gnu'`` or ``'msvc'``."""
    if explicit:
        found = shutil.which(explicit) or (explicit if Path(explicit).is_file() else None)
        if not found:
            return None
        name = Path(found).name.lower()
        return found, ('msvc' if name in ('cl', 'cl.exe') else 'gnu')

    env_cxx = os.environ.get('CXX', '').strip()
    candidates: list[str] = []
    if env_cxx:
        candidates.append(env_cxx)
    if platform.system() == 'Windows' or sys.platform == 'win32':
        if not (shutil.which('cl.exe') or shutil.which('cl')):
            activate_msvc_env()
        candidates.extend(['cl.exe', 'cl', 'g++', 'clang++'])
    else:
        candidates.extend(['g++', 'clang++'])

    for cand in candidates:
        found = shutil.which(cand)
        if found:
            name = Path(found).name.lower()
            return found, ('msvc' if name in ('cl', 'cl.exe') else 'gnu')
    return None


def detect_eigen_include() -> Path | None:
    """Auto-detect an Eigen3 include directory containing ``Eigen/Core``."""
    candidates: list[Path] = []
    for env_var in ('EIGEN3_INCLUDE_DIR', 'CONDA_PREFIX', 'KF_OCC_PREFIX'):
        val = os.environ.get(env_var, '').strip()
        if val:
            base = Path(val)
            candidates.extend([base, base / 'include' / 'eigen3', base / 'Library' / 'include' / 'eigen3'])
    candidates.extend([
        Path(sys.prefix) / 'include' / 'eigen3',
        Path(sys.prefix) / 'Library' / 'include' / 'eigen3',
        Path('/usr/include/eigen3'),
        Path('/usr/local/include/eigen3'),
    ])
    for cand in candidates:
        if (cand / 'Eigen' / 'Core').is_file():
            return cand
    return None


def _compile_cpp_shared(
    source: Path | Sequence[Path],
    out_path: Path,
    *,
    compiler: str | None = None,
    openmp: bool = True,
    include_dirs: Sequence[Path] = (),
    defines: Sequence[str] = (),
) -> Path:
    detected = detect_cxx_compiler(compiler)
    if detected is None:
        raise RuntimeError('No C++20 compiler found on PATH (tried CXX, g++, clang++, cl.exe).')
    sources = [source] if isinstance(source, Path) else [Path(s) for s in source]
    for src_item in sources:
        if not src_item.is_file():
            raise FileNotFoundError(f'Missing native source: {src_item}')
    label = '+'.join(s.name for s in sources)

    cc, family = detected
    out_path.parent.mkdir(parents=True, exist_ok=True)

    def _build_cmd(use_omp: bool, obj_dir: str | None = None) -> list[str]:
        if family == 'msvc':
            cmd = [cc, '/std:c++20', '/O2', '/EHsc', '/LD', '/DNOMINMAX']
            if use_omp:
                cmd.append('/openmp')
            for inc in include_dirs:
                cmd.append(f'/I{inc}')
            for macro in defines:
                cmd.append(f'/D{macro}')
            if obj_dir is not None:
                cmd.append(f'/Fo:{obj_dir}{os.sep}')
            cmd.extend([str(s) for s in sources])
            cmd.append(f'/Fe:{out_path}')
            return cmd
        cmd = [cc, '-std=c++20', '-O3', '-shared', '-fPIC']
        if use_omp:
            cmd.append('-fopenmp')
        for inc in include_dirs:
            cmd.append(f'-I{inc}')
        for macro in defines:
            cmd.append(f'-D{macro}')
        cmd.extend([str(s) for s in sources])
        cmd.extend(['-o', str(out_path)])
        return cmd

    with tempfile.TemporaryDirectory(prefix='kf_msvc_') as obj_dir:
        msvc_obj = obj_dir if family == 'msvc' else None
        proc = subprocess.run(_build_cmd(openmp, msvc_obj), capture_output=True, text=True, check=False)
        if proc.returncode != 0 and openmp:
            proc2 = subprocess.run(_build_cmd(False, msvc_obj), capture_output=True, text=True, check=False)
            if proc2.returncode == 0 and out_path.is_file():
                return out_path
            raise RuntimeError(
                f'Native build of {label} failed with OpenMP:\n{_combine_process_output(proc)}\n'
                f'Fallback without OpenMP also failed:\n{_combine_process_output(proc2)}'
            )
        if proc.returncode != 0 or not out_path.is_file():
            raise RuntimeError(
                f'Native build of {label} failed ({proc.returncode}):\n{_combine_process_output(proc)}'
            )
    return out_path


def build_native_library(
    out_dir: str | Path | None = None,
    *,
    compiler: str | None = None,
    openmp: bool = True,
    eigen_include: Path | None = None,
) -> Path:
    """Compile core C++20/OpenMP sources into ``kenforma_native`` in ``out_dir``."""
    target_dir = Path(out_dir) if out_dir is not None else NATIVE_DIR
    sources: list[Path] = [BVH_SOURCE]
    if MATE_SOLVER_SOURCE.is_file():
        sources.append(MATE_SOLVER_SOURCE)
    if RAYCAST_SOURCE.is_file():
        sources.append(RAYCAST_SOURCE)
    eig = eigen_include if eigen_include is not None else detect_eigen_include()
    inc_dirs = (eig,) if eig is not None else ()
    defines = ('KENFORMA_USE_EIGEN=1',) if eig is not None else ()
    return _compile_cpp_shared(
        sources,
        target_dir / native_library_filename(),
        compiler=compiler,
        openmp=openmp,
        include_dirs=inc_dirs,
        defines=defines,
    )


def build_solver_library(
    out_dir: str | Path | None = None,
    *,
    compiler: str | None = None,
    openmp: bool = True,
    eigen_include: Path | None = None,
) -> Path:
    """Compile ``sketch_lm_kernel.cpp`` (with auto-detected Eigen3 if present)."""
    target_dir = Path(out_dir) if out_dir is not None else NATIVE_DIR
    eig = eigen_include if eigen_include is not None else detect_eigen_include()
    inc_dirs = (eig,) if eig is not None else ()
    defines = ('KENFORMA_USE_EIGEN=1',) if eig is not None else ()
    return _compile_cpp_shared(
        SOLVER_SOURCE,
        target_dir / solver_library_filename(),
        compiler=compiler,
        openmp=openmp,
        include_dirs=inc_dirs,
        defines=defines,
    )


def build_occ_library(
    out_dir: str | Path | None = None,
    *,
    compiler: str | None = None,
    require_occ: bool = False,
) -> Path | None:
    """Compile ``occ_tessellate_bridge.cpp`` via :mod:`kenforma._native.occ_bridge`."""
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    if (platform.system() == 'Windows' or sys.platform == 'win32') and compiler is None:
        if not (shutil.which('cl.exe') or shutil.which('cl')):
            activate_msvc_env()
    from kenforma._native.occ_bridge import build_occ_native

    try:
        return build_occ_native(out_dir=out_dir, compiler=compiler)
    except FileNotFoundError as exc:
        if require_occ:
            raise
        print(f'[skip] occ native bridge skipped (OCCT headers not found): {exc}')
        return None


def build_all(
    targets: Sequence[str] = VALID_TARGETS,
    *,
    out_dir: str | Path | None = None,
    compiler: str | None = None,
    openmp: bool = True,
    require_occ: bool = False,
) -> dict[str, Path | None]:
    """Build all requested native targets and return ``{target: built_path_or_None}``."""
    results: dict[str, Path | None] = {}
    for target in targets:
        if target == 'core':
            results['core'] = build_native_library(out_dir=out_dir, compiler=compiler, openmp=openmp)
        elif target == 'solver':
            results['solver'] = build_solver_library(out_dir=out_dir, compiler=compiler, openmp=openmp)
        elif target == 'occ':
            results['occ'] = build_occ_library(out_dir=out_dir, compiler=compiler, require_occ=require_occ)
        else:
            raise ValueError(f'Unknown target: {target!r}')
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Build Kenforma C++20/OpenMP native libraries.')
    parser.add_argument(
        '--targets',
        type=str,
        default='all',
        help="Comma-separated targets from 'core,solver,occ' or 'all' (default: all).",
    )
    parser.add_argument('--out-dir', type=Path, default=None, help='Output directory for shared libraries.')
    parser.add_argument('--compiler', type=str, default=None, help='Explicit C++ compiler path/name.')
    parser.add_argument('--no-openmp', action='store_true', help='Disable OpenMP flags.')
    parser.add_argument(
        '--require-occ',
        action='store_true',
        help='Fail instead of skipping if OCCT headers are unavailable for target=occ.',
    )
    parser.add_argument(
        '--core-only',
        action='store_true',
        help="Alias for '--targets core'.",
    )
    parser.add_argument(
        '--solver-only',
        action='store_true',
        help="Alias for '--targets solver'.",
    )
    parser.add_argument(
        '--occ-only',
        action='store_true',
        help="Alias for '--targets occ'.",
    )
    args = parser.parse_args(argv)

    if args.core_only:
        selected: tuple[str, ...] = ('core',)
    elif args.solver_only:
        selected = ('solver',)
    elif args.occ_only:
        selected = ('occ',)
    else:
        selected = parse_targets(args.targets)
    results = build_all(
        selected,
        out_dir=args.out_dir,
        compiler=args.compiler,
        openmp=not args.no_openmp,
        require_occ=args.require_occ,
    )
    for name, path in results.items():
        if path is not None:
            print(f'Built [{name}] {path}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
