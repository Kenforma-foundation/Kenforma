"""
tests/_latex.py
===============
One guard for every test that needs a LaTeX toolchain.

The `latex` tier
----------------
Phase D5's TikZ backend renders a drawing to a `.tex` file, and the only
way to know the output is *valid* rather than merely well-formed is to
compile it. That needs `latexmk` and a TeX distribution, which is a
fourth thing the cloud runners have not got — alongside OpenCASCADE,
CUDA and a Qt display. So it gets a marker of its own, and the same
treatment: `pytest.ini` registers `latex`, the cloud jobs deselect it,
and Andrew's laptop (TeX Live installed 2026-09-06) runs it.

Why a helper rather than importorskip
-------------------------------------
`latexmk` is an executable, not an importable module, so `importorskip`
has nothing to work with. And the failure modes are not one thing:

  - not installed at all — `shutil.which` returns None,
  - installed but not on this process's PATH,
  - present and broken, so `latexmk --version` exits non-zero or hangs.

All three mean "this tier is unavailable here" and all three should skip
with a reason that says which. That is the same contract `tests/_qt.py`
provides for the Qt tier, and this file is deliberately its twin: same
shape, same `allow_module_level` argument, same rule that the skip reason
carries the real diagnosis.

Usage
-----
At module level, before importing anything that shells out to LaTeX::

    from ._latex import require_latex

    require_latex()

Inside a single test, where the rest of the module does not need it::

    require_latex(allow_module_level=False)

To use the discovered binary rather than assuming a name::

    latexmk = require_latex()
    subprocess.run([latexmk, '-pdf', path], ...)

What this does NOT do
---------------------
It does not check that any particular LaTeX *package* is installed —
TikZ, pgfplots, whatever the backend ends up needing. A missing package
is a compile error with a message, which is a test failure worth seeing,
not a reason to skip the tier. The guard answers "is there a toolchain
here at all", nothing more.
"""

from __future__ import annotations

import shutil
import subprocess

import pytest


#: The executable the TikZ backend's tests drive. latexmk is preferred
#: over calling pdflatex directly because it handles the multi-pass
#: reruns TikZ needs without the caller counting passes.
LATEXMK = 'latexmk'

#: How long `latexmk --version` may take before we call the toolchain
#: broken. Generous: a cold TeX Live on a spinning disk is slow, but it
#: is not thirty seconds slow.
VERSION_TIMEOUT_S = 30


def require_latex(binary: str = LATEXMK, *, allow_module_level: bool = True) -> str:
    """Return the path to a working `binary`, or skip.

    Parameters
    ----------
    binary
        The executable to look for. Defaults to ``latexmk``.
    allow_module_level
        True (the default) skips the whole calling module, which is what
        a module-level guard wants. Pass False when calling from inside a
        test function, where pytest refuses a module-level skip.

    Returns
    -------
    The resolved absolute path, so a caller can invoke exactly what was
    probed rather than trusting PATH to be the same twice.

    Raises
    ------
    Skipped
        If the binary is absent from PATH, or is present but does not
        answer ``--version`` successfully. The reason names which.
    """
    def _skip(reason: str):
        pytest.skip(reason, allow_module_level=allow_module_level)

    path = shutil.which(binary)
    if path is None:
        _skip(
            f'{binary} is not on PATH: no LaTeX toolchain in this '
            f'environment. Install TeX Live, or run this tier on a '
            f'machine that has it.'
        )

    # Present is not the same as working. A TeX Live that cannot answer
    # --version will not compile a document either, and finding that out
    # here gives a reason rather than a mid-test traceback.
    try:
        proc = subprocess.run(
            [path, '--version'],
            capture_output=True, text=True, timeout=VERSION_TIMEOUT_S,
        )
    except OSError as exc:
        _skip(f'{binary} at {path} could not be executed: '
              f'{type(exc).__name__}: {exc}')
    except subprocess.TimeoutExpired:
        _skip(f'{binary} at {path} did not answer --version within '
              f'{VERSION_TIMEOUT_S}s; treating the toolchain as broken.')
    else:
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or '').strip().splitlines()
            first = detail[0] if detail else f'exit {proc.returncode}'
            _skip(f'{binary} at {path} failed --version: {first}')

    return path
