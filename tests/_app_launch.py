"""Child environment for ``KenformaApplication`` launch tests.

The launch path has to run in a subprocess (one ``QApplication`` per
process). This module builds that child's environment so the parent
can pin it without constructing Qt.

#3478 cleared ``DISPLAY`` / ``XAUTHORITY`` on hardware.yml's serial
GPU/display/latex step. That mix (``QT_QPA_PLATFORM=offscreen`` plus
the laptop's gdm ``DISPLAY=:1``) was the ``TestTheLaunchPath`` /
``no OpenGL display`` crash. The remaining #3481 flake is the same
node under load after that clear: the child can still SIGSEGV in
PyQt teardown and leave the captured pipe empty, so
``assert 'LAUNCH_OK' in first.stdout`` is ``'LAUNCH_OK' in ''``.

The helper therefore:

* unbuffers the child (``PYTHONUNBUFFERED``) so ``LAUNCH_OK`` is not
  sitting in a block-buffered pipe if teardown still dies;
* drops ``DISPLAY`` / ``XAUTHORITY`` when the inherited QPA is a
  no-GL platform (offscreen, minimal, vnc, linuxfb). A leaked
  session ``:1`` cannot recreate the #3478 mix even if a worker
  re-inherits the gdm variables.
"""

from __future__ import annotations

import os
from collections.abc import Mapping


#: Qt platform plugins with no RasterGLSurface. Kept as a local copy
#: of ``kenforma.ui.gl._PLATFORMS_WITHOUT_OPENGL_WIDGET`` so a
#: plain-tier pin can import this module without importing Qt.
NO_GL_QPA_PLATFORMS = frozenset({
    'offscreen', 'minimal', 'vnc', 'linuxfb',
})


def inherited_qpa(env: Mapping[str, str]) -> str:
    """``QT_QPA_PLATFORM`` from *env*, stripped and lowercased."""
    return (env.get('QT_QPA_PLATFORM') or '').strip().lower()


def launch_child_env(
        parent_env: Mapping[str, str],
        *,
        home: str,
        pythonpath: str,
) -> dict[str, str]:
    """Environment for a ``KenformaApplication`` launch subprocess.

    ``HOME`` is redirected so the desktop-entry install writes only
    under the test scratch dir. ``XDG_DATA_HOME`` is dropped so it
    cannot point the child back at the real home. ``PYTHONPATH`` is
    the parent's import path: moving ``HOME`` would otherwise hide a
    user-installed PyQt6 (the original launch-fixture bug).
    """
    env: dict[str, str] = dict(parent_env)
    env['HOME'] = home
    env.pop('XDG_DATA_HOME', None)
    env['PYTHONPATH'] = pythonpath
    env['PYTHONUNBUFFERED'] = '1'
    if inherited_qpa(env) in NO_GL_QPA_PLATFORMS:
        env.pop('DISPLAY', None)
        env.pop('XAUTHORITY', None)
    return env


def parent_pythonpath(entries: list[str] | None = None) -> str:
    """Join existing directory entries from ``sys.path`` (or *entries*)."""
    import sys
    from pathlib import Path

    paths = sys.path if entries is None else entries
    return os.pathsep.join(p for p in paths if p and Path(p).is_dir())
