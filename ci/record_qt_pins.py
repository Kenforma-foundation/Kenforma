"""Fail unless the pinned Qt wheels and libQt6 load from the job venv.

Both hardware jobs run this with the venv interpreter:

    "$RUNNER_TEMP/kf-venv/bin/python" ci/record_qt_pins.py ci/constraints-qt.txt

A non-venv interpreter, a mapped libQt6 from outside the venv, or a
set ``LD_LIBRARY_PATH``, ``QT_PLUGIN_PATH`` or
``QT_QPA_PLATFORM_PLUGIN_PATH`` exits 1. ``PyQt6.QtGui`` is imported
before ``/proc/self/maps`` is read so libQt6DBus is mapped and a conda
copy of that library is visible to the maps check.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from importlib.metadata import distribution, version
from pathlib import Path


_REQUIRED = ('PyQt6', 'PyQt6-Qt6', 'PyQt6-sip', 'PyOpenGL')
LOADER_ENV_VARS = (
    'LD_LIBRARY_PATH',
    'QT_PLUGIN_PATH',
    'QT_QPA_PLATFORM_PLUGIN_PATH',
)
# Every mapped libQt6 must sit under PyQt6/Qt6/lib inside the venv.
_QT_LIB = os.sep.join(('', 'PyQt6', 'Qt6', 'lib', ''))


def _pins(path: Path) -> dict[str, str]:
    pins: dict[str, str] = {}
    for raw in path.read_text(encoding='utf-8').splitlines():
        line = raw.split('#', 1)[0].strip()
        if not line or '==' not in line:
            continue
        name, pinned = line.split('==', 1)
        pins[name.strip()] = pinned.strip()
    return pins


def mapped_libqt6(text: str) -> list[str]:
    """Paths of libQt6 mappings in a ``/proc/self/maps`` body."""
    found: list[str] = []
    seen: set[str] = set()
    for raw in text.splitlines():
        parts = raw.split(None, 5)
        if len(parts) < 6:
            continue
        path = parts[5]
        base = os.path.basename(path)
        if base.startswith('libQt6') or f'{os.sep}libQt6' in path:
            if path not in seen:
                seen.add(path)
                found.append(path)
    return found


def read_mapped_libqt6() -> list[str]:
    """Mapped libQt6 paths. Tests replace this to inject one path."""
    maps_path = '/proc/self/maps'
    if not os.path.isfile(maps_path):
        raise FileNotFoundError(maps_path)
    text = Path(maps_path).read_text(encoding='utf-8', errors='replace')
    return mapped_libqt6(text)


def loader_env_errors(environ: Mapping[str, str]) -> list[str]:
    """Non-empty Qt loader variables are foreign by definition."""
    errors: list[str] = []
    for name in LOADER_ENV_VARS:
        value = environ.get(name)
        if value:
            errors.append(
                f'::error::{name} is set ({value}); Qt may load '
                'libraries from outside the job venv'
            )
    return errors


def qlibrary_error(qlib: str, qt_pin: str | None) -> str | None:
    if qlib != qt_pin:
        return (
            f'::error::QLibraryInfo.version() {qlib!r} != '
            f'PyQt6-Qt6 pin {qt_pin!r}'
        )
    return None


def dist_location_error(name: str, loc: str, venv_root: str) -> str | None:
    under_venv = loc.startswith(venv_root + os.sep)
    in_site = f'{os.sep}site-packages' in loc
    if not under_venv or not in_site:
        return (
            f'::error::{name} is outside the job venv '
            f'site-packages: {loc}'
        )
    return None


def maps_errors(mapped: list[str], venv_root: str) -> list[str]:
    """Fail when no libQt6 is mapped, or any mapping sits outside the venv."""
    if not mapped:
        return ['::error::no libQt6 mapping in /proc/self/maps']
    errors: list[str] = []
    for path in mapped:
        resolved = os.path.realpath(path)
        under = (
            resolved.startswith(venv_root + os.sep)
            and _QT_LIB in resolved
        )
        if not under:
            errors.append(
                '::error::libQt6 mapped outside the venv '
                f'PyQt6/Qt6/lib: {resolved}'
            )
    return errors


def qt_library_version() -> str:
    from PyQt6.QtCore import QLibraryInfo
    return str(QLibraryInfo.version().toString())


def exit_code(failed: bool) -> int:
    if failed:
        sys.exit(1)
    return 0


def main() -> int:
    failed = False
    for message in loader_env_errors(os.environ):
        print(message, file=sys.stderr)
        failed = True

    runner_temp = os.environ.get('RUNNER_TEMP')
    if not runner_temp:
        print('::error::RUNNER_TEMP is unset', file=sys.stderr)
        return 1
    venv_root = os.path.realpath(os.path.join(runner_temp, 'kf-venv'))

    constraints = Path(
        sys.argv[1] if len(sys.argv) > 1 else 'ci/constraints-qt.txt')
    pins = _pins(constraints)

    # QtGui pulls in libQt6DBus. Import it before the maps read so a
    # conda copy reached via LD_LIBRARY_PATH shows up in the check.
    from PyQt6.QtCore import QT_VERSION_STR
    import PyQt6.QtGui
    import PyQt6.sip as sip

    for name in _REQUIRED:
        installed = version(name)
        pinned = pins.get(name)
        print(f'{name} wheel {installed} pin {pinned}')
        if pinned is None or installed != pinned:
            print(
                f'::error::{name} installed {installed!r} != pin {pinned!r}',
                file=sys.stderr,
            )
            failed = True
        loc = os.path.realpath(str(distribution(name).locate_file('')))
        print(f'{name} locate {loc}')
        message = dist_location_error(name, loc, venv_root)
        if message:
            print(message, file=sys.stderr)
            failed = True

    print('Qt6 QT_VERSION_STR', QT_VERSION_STR)
    qlib = qt_library_version()
    print('Qt6 QLibraryInfo', qlib)
    print('sip ABI SIP_VERSION_STR', sip.SIP_VERSION_STR)
    print('PyQt6.QtGui', os.path.realpath(PyQt6.QtGui.__file__))
    message = qlibrary_error(qlib, pins.get('PyQt6-Qt6'))
    if message:
        print(message, file=sys.stderr)
        failed = True

    maps_path = '/proc/self/maps'
    try:
        mapped = read_mapped_libqt6()
    except FileNotFoundError:
        print(f'::error::{maps_path} is missing', file=sys.stderr)
        failed = True
    else:
        for path in mapped:
            print('libQt6', os.path.realpath(path))
        for message in maps_errors(mapped, venv_root):
            print(message, file=sys.stderr)
            failed = True

    return exit_code(failed)


if __name__ == '__main__':
    raise SystemExit(main())
