"""
tests/hardware_manifest.py
==========================
What the laptop runner is expected to have, in one place.

The problem this solves is not "a package is missing" — it is that a
missing package is **invisible**. Every optional dependency here gates a
skip, so losing one turns tests into skips and the job stays green. Two
rounds running, this seat could only tell whether a package had arrived
by watching a skip line stop appearing, and reasoning backwards from a
skip count is how it got the laptop's skip list wrong in round six
(``docs/hardware-runner-audit-2026-09-06.md`` §4).

So the list lives here rather than in the workflow, and both readers use
it:

* the hardware job runs ``python -m tests.hardware_manifest --check
  laptop`` (laptop-display) or ``--check cloud-gpu`` (full on the T4)
  and **fails** if a required package is absent;
* ``tests/test_hardware_manifest.py`` checks the list against the
  guards that actually gate the suite, so the two cannot drift.

A workflow that carried its own copy of the list would drift from the
suite the first time a tier was added, which is the failure this file
exists to prevent — one list, two readers.

Owned by the QA seat. Importable without any of the packages it names.
"""

from __future__ import annotations

import argparse
import importlib
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Requirement:
    """One thing the runner is expected to have."""

    label: str
    #: Dotted module to import, or ``None`` for an executable.
    module: str | None
    #: Executable to find on PATH, or ``None`` for a module.
    binary: str | None
    #: The pytest marker whose tests this gates. ``''`` for a package the
    #: unmarked suite needs.
    marker: str
    #: How to install it, in the message a failure prints.
    install: str
    #: False while a package is expected but not yet installed: reported,
    #: not enforced. Every entry here needs a named reason and an owner.
    enforced: bool = True
    note: str = ''
    #: Environment variable whose value is a path (or PATH name) to an
    #: executable. Exclusive with ``module`` and ``binary``.
    env: str | None = None


#: What the laptop runner must have. The suite's *behaviour* on that
#: machine is defined by this list: everything here present means no
#: tier skips for want of a package.
LAPTOP: tuple[Requirement, ...] = (
    Requirement('PyQt6', 'PyQt6.QtCore', None, 'display',
                "pip install PyQt6"),
    Requirement('PyQt6-QScintilla', 'PyQt6.Qsci', None, 'display',
                "pip install PyQt6-QScintilla"),
    Requirement('PyOpenGL', 'OpenGL', None, 'display',
                "pip install PyOpenGL PyOpenGL_accelerate"),
    Requirement('osqp', 'osqp', None, 'gpu',
                "pip install osqp"),
    Requirement('hypothesis', 'hypothesis', None, '',
                "pip install -e '.[dev]'"),
    Requirement('pytest-xdist', 'xdist', None, '',
                "pip install -e '.[dev]'",
                note='Gates -n 8 in hardware.yml\'s quick and full jobs. '
                     'Missing it does not skip a tier, it silently drops '
                     'back to a serial run several times slower — this '
                     'entry exists so that shows up as a failed job '
                     'instead of a job that is just quietly late.'),
    Requirement('PyYAML', 'yaml', None, '',
                "pip install -e '.[dev]'",
                note='tests/test_ci_targeted_subset.py parses ci.yml with '
                     'yaml.safe_load. An env set up before #2584 lacks it.'),
    Requirement('pytest-timeout', 'pytest_timeout', None, '',
                "pip install -e '.[dev]'",
                note='The occ marker applies its limit only when this '
                     'plugin is loaded. Missing it leaves that tier '
                     'untimed, and '
                     'test_a_collected_occ_test_carries_the_timeout '
                     'skips instead of passing.'),
    Requirement('pythonocc-core', 'OCC', None, 'occ',
                "conda install -c conda-forge pythonocc-core"),
    Requirement('gmsh', 'gmsh', None, 'occ',
                "pip install -e '.[fem]'",
                note='StudyMesh. Laptop kenforma-801 has gmsh 4.15.2, '
                     'visible from kf-venv. The four FEM occ tests '
                     'hard-fail on KF_RUNNER_KIND=laptop when it is '
                     'missing and skip on ci / pr-tier.'),
    Requirement('KENFORMA_MOOSE_EXE', None, None, 'occ',
                'export KENFORMA_MOOSE_EXE to the MOOSE executable',
                env='KENFORMA_MOOSE_EXE',
                note='QA sets this on the laptop. find_moose_executable '
                     'reads it first; PATH is the fallback. Do not '
                     'hard-code the binary path. The hw-runner solve '
                     'test hard-fails on KF_RUNNER_KIND=laptop when it '
                     'is missing or unset.'),
    Requirement('jax', 'jax', None, 'gpu',
                "pip install 'jax[cuda12]'"),
    Requirement('latexmk', None, 'latexmk', 'latex',
                "apt install texlive-latex-base texlive-latex-recommended "
                "texlive-pictures texlive-fonts-recommended latexmk"),
    Requirement('CuPy', 'cupy', None, 'gpu',
                "pip install cupy-cuda12x",
                enforced=False,
                note='Not installed yet — four tests skip for it '
                     '(test_gpu_new.py). Andrew\'s call; flip enforced to '
                     'True in the same commit that installs it.'),
)

#: T4 full (``--check cloud-gpu``). Same as the laptop minus TeX and
#: MOOSE: the Spot image has no latexmk (docs/self-hosted-runner.md
#: §5.2) and MOOSE stays on kf-fem. jax and gmsh stay enforced so a
#: missing package fails the job instead of turning a tier into skips.
CLOUD_GPU: tuple[Requirement, ...] = tuple(
    req for req in LAPTOP
    if req.label not in ('latexmk', 'KENFORMA_MOOSE_EXE')
)


def check(requirement: Requirement) -> str | None:
    """``None`` if satisfied, else a one-line reason."""
    if requirement.env is not None:
        raw = os.environ.get(requirement.env)
        if not raw:
            return f'{requirement.env} is missing or unset'
        path = Path(raw).expanduser()
        if path.is_file() and os.access(path, os.X_OK):
            return None
        if shutil.which(raw) is not None:
            return None
        return f'{requirement.env}={raw} is missing or not executable'
    if requirement.binary is not None:
        if shutil.which(requirement.binary) is not None:
            return None
        return f'{requirement.binary} is not on PATH'
    assert requirement.module is not None
    try:
        importlib.import_module(requirement.module)
    except Exception as exc:                       # noqa: BLE001
        return f'{type(exc).__name__}: {exc}'
    return None


def report(requirements=None) -> tuple[list[Requirement], list[str]]:
    """Print one line per requirement; return what is missing.

    ``requirements`` defaults to ``LAPTOP`` read at call time, not at
    definition time, so a test can substitute the list.
    """
    requirements = LAPTOP if requirements is None else requirements
    missing: list[Requirement] = []
    lines: list[str] = []
    for req in requirements:
        reason = check(req)
        if reason is None:
            state = 'present'
        elif req.enforced:
            state = 'MISSING'
            missing.append(req)
        else:
            state = 'absent (not enforced)'
        marker = f'-m {req.marker}' if req.marker else 'unmarked'
        line = f'{req.label:18} {state:22} {marker:12} {reason or ""}'.rstrip()
        lines.append(line)
        print(line)
    return missing, lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--check', choices=('laptop', 'cloud-gpu'), default='laptop')
    args = parser.parse_args(argv)
    requirements = LAPTOP if args.check == 'laptop' else CLOUD_GPU

    print('Hardware manifest — what this machine is expected to have\n')
    missing, _ = report(requirements)
    if not missing:
        print('\nAll enforced requirements present.')
        return 0

    print(f'\n{len(missing)} required package(s) missing on this runner.')
    print('Each one turns a tier into skips while the job stays green, '
          'which is what this check exists to stop.\n')
    for req in missing:
        print(f'  {req.label}: {req.install}')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
