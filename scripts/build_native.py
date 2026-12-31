#!/usr/bin/env python3
"""
scripts/build_native.py
=======================
One-command, zero-CMake cross-platform builder for ``libkenforma_native``.

Compiles ``kenforma/_native/src/bvh_broadphase.cpp`` directly with ``g++``,
``clang++``, or Windows MSVC ``cl.exe`` into ``kenforma/_native/`` (or a
custom ``--out-dir``).
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
NATIVE_DIR = REPO_ROOT / 'kenforma' / '_native'
BVH_SOURCE = NATIVE_DIR / 'src' / 'bvh_broadphase.cpp'


def native_library_filename() -> str:
    """Platform-specific shared library filename for ``kenforma_native``."""
    sys_name = platform.system()
    if sys_name == 'Windows':
        return 'kenforma_native.dll'
    if sys_name == 'Darwin':
        return 'libkenforma_native.dylib'
    return 'libkenforma_native.so'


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
    if platform.system() == 'Windows':
        candidates.extend(['cl.exe', 'cl', 'g++', 'clang++'])
    else:
        candidates.extend(['g++', 'clang++'])

    for cand in candidates:
        found = shutil.which(cand)
        if found:
            name = Path(found).name.lower()
            return found, ('msvc' if name in ('cl', 'cl.exe') else 'gnu')
    return None


def build_native_library(
    out_dir: str | Path | None = None,
    *,
    compiler: str | None = None,
    openmp: bool = True,
) -> Path:
    """Compile ``bvh_broadphase.cpp`` into ``out_dir`` and return the library path."""
    detected = detect_cxx_compiler(compiler)
    if detected is None:
        raise RuntimeError(
            'No C++20 compiler found on PATH (tried CXX, g++, clang++, cl.exe).'
        )
    cc, family = detected

    target_dir = Path(out_dir) if out_dir is not None else NATIVE_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / native_library_filename()

    if not BVH_SOURCE.is_file():
        raise FileNotFoundError(f'Missing native source: {BVH_SOURCE}')

    def _build_cmd(use_omp: bool) -> list[str]:
        if family == 'msvc':
            cmd = [cc, '/std:c++20', '/O2', '/EHsc', '/LD']
            if use_omp:
                cmd.append('/openmp')
            cmd.extend([str(BVH_SOURCE), f'/Fe:{out_path}'])
            return cmd
        cmd = [cc, '-std=c++20', '-O3', '-shared', '-fPIC']
        if use_omp:
            cmd.append('-fopenmp')
        cmd.extend([str(BVH_SOURCE), '-o', str(out_path)])
        return cmd

    cmd = _build_cmd(openmp)
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 and openmp:
        # Fallback cleanly if compiler lacks OpenMP runtime (e.g., Apple clang).
        cmd_no_omp = _build_cmd(False)
        proc2 = subprocess.run(cmd_no_omp, capture_output=True, text=True, check=False)
        if proc2.returncode == 0 and out_path.is_file():
            return out_path
        raise RuntimeError(
            f'Native build failed with OpenMP:\n{proc.stderr}\n'
            f'Fallback without OpenMP also failed:\n{proc2.stderr}'
        )
    if proc.returncode != 0 or not out_path.is_file():
        raise RuntimeError(f'Native build failed ({proc.returncode}):\n{proc.stderr}')
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Build Kenforma C++20/OpenMP native library.')
    parser.add_argument('--out-dir', type=Path, default=None, help='Output directory for shared library.')
    parser.add_argument('--compiler', type=str, default=None, help='Explicit C++ compiler path/name.')
    parser.add_argument('--no-openmp', action='store_true', help='Disable OpenMP flags.')
    args = parser.parse_args(argv)

    built = build_native_library(
        out_dir=args.out_dir,
        compiler=args.compiler,
        openmp=not args.no_openmp,
    )
    print(f'Built {built}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
