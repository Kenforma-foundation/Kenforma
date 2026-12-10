"""Hw-lane gate for the StudyMesh / MOOSE consume tests.

On ``KF_RUNNER_KIND=laptop`` (hardware.yml ``full``) or
``KENFORMA_FEM_HW=1`` (hardware.yml ``fem``) a missing gmsh or a
missing/unset ``KENFORMA_MOOSE_EXE`` is a hard fail that names the
missing dependency. Off that lane (ci, pr-tier, unset) the same
gap is a skip.
"""

from __future__ import annotations

import os

import pytest

from kenforma.fem.study import KENFORMA_MOOSE_EXE, find_moose_executable

HW_KIND = 'laptop'
OCC_MISSING = 'pythonocc-core is missing'
GMSH_MISSING = 'gmsh is missing'
MOOSE_MISSING = 'KENFORMA_MOOSE_EXE is missing or unset'


def on_hardware_lane() -> bool:
    return (
        os.environ.get('KF_RUNNER_KIND') == HW_KIND
        or os.environ.get('KENFORMA_FEM_HW') == '1'
    )


def missing_dep(reason: str) -> None:
    if on_hardware_lane():
        pytest.fail(reason)
    pytest.skip(reason)


def _occ_available() -> bool:
    try:
        import OCC.Core.BRep  # noqa: F401
    except ImportError:
        return False
    return True


def _gmsh_available() -> bool:
    try:
        import gmsh  # noqa: F401
    except ImportError:
        return False
    return True


def require_occ() -> None:
    if not _occ_available():
        missing_dep(OCC_MISSING)


def require_gmsh() -> None:
    if not _gmsh_available():
        missing_dep(GMSH_MISSING)


def require_moose_exe() -> str:
    """The MOOSE executable, or hard-fail / skip naming the env var.

    On the hw lane the env var must be set. PATH is not a substitute
    for an unset ``KENFORMA_MOOSE_EXE`` here; that fallback lives in
    ``find_moose_executable`` for off-hw machines.
    """
    raw = os.environ.get(KENFORMA_MOOSE_EXE)
    if not raw:
        missing_dep(MOOSE_MISSING)
    exe = find_moose_executable()
    if exe is None:
        missing_dep(f'{KENFORMA_MOOSE_EXE}={raw} is missing or not executable')
    return exe


def require_occ_and_gmsh() -> None:
    require_occ()
    require_gmsh()


def require_fem_hw(*, moose: bool = False) -> None:
    require_occ_and_gmsh()
    if moose:
        require_moose_exe()
