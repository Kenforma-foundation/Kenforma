"""Tests for Wave C PR C2/2: 1-command Windows & Linux/macOS installer scripts."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
WIN_SCRIPT = REPO_ROOT / 'scripts' / 'install_windows.ps1'
UNIX_SCRIPT = REPO_ROOT / 'scripts' / 'install_unix.sh'
INSTALL_MD = REPO_ROOT / 'INSTALL.md'


def test_unix_installer_syntax_executable_and_pins() -> None:
    assert UNIX_SCRIPT.is_file()
    text = UNIX_SCRIPT.read_text(encoding='utf-8')
    assert '--occ' in text and '--plain' in text
    for required in ('python=3.12', 'pythonocc-core=8.0.1.2', 'libblas=*=*openblas', 'kenforma check examples/first_hour.kenforma'):
        assert required in text, f'Missing {required!r} in scripts/install_unix.sh'

    if sys.platform != 'win32':
        mode = stat.S_IMODE(os.stat(UNIX_SCRIPT).st_mode)
        assert bool(mode & stat.S_IXUSR), 'scripts/install_unix.sh must be executable'

    bash_bin = shutil.which('bash')
    if bash_bin is not None:
        proc = subprocess.run([bash_bin, '-n', str(UNIX_SCRIPT)], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stderr


def test_windows_installer_pins_and_miniforge_hint() -> None:
    assert WIN_SCRIPT.is_file()
    text = WIN_SCRIPT.read_text(encoding='utf-8')
    for required in (
        'winget install -e --id CondaForge.Miniforge3',
        'python=3.12',
        'pythonocc-core=8.0.1.2',
        'libblas=*=*openblas',
        'kenforma check examples/first_hour.kenforma',
        'import OCC',
    ):
        assert required in text, f'Missing {required!r} in scripts/install_windows.ps1'


def test_install_md_links_one_command_installers() -> None:
    text = INSTALL_MD.read_text(encoding='utf-8')
    assert 'scripts\\install_windows.ps1' in text or 'scripts/install_windows.ps1' in text
    assert 'scripts/install_unix.sh' in text
    assert '--occ' in text and '--plain' in text
