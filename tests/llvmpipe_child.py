"""Mesa's EGL vendor file for an llvmpipe child, and only that child.

On the laptop, EGL hands a software-GL child the NVIDIA driver, so the
child skips. Pointing ``__EGL_VENDOR_LIBRARY_FILENAMES`` at Mesa's
glvnd JSON makes the same child use llvmpipe. The file is not on every
machine. When it is missing the child env is left unchanged and the
existing capability skip still applies. The parent job stays on NVIDIA.
"""

from __future__ import annotations

import os

import pytest

MESA_EGL_VENDOR = '/usr/share/glvnd/egl_vendor.d/50_mesa.json'
EGL_VENDOR_KEY = '__EGL_VENDOR_LIBRARY_FILENAMES'
#: Set by ci/runner_kind.sh in hardware.yml. Any non-empty value means
#: this process is a hardware job (laptop or cloud-gpu).
HARDWARE_RUNNER_ENV = 'KF_RUNNER_KIND'


def mesa_egl_vendor_installed() -> bool:
    """True when glvnd can load Mesa from the distro vendor file."""
    return os.path.isfile(MESA_EGL_VENDOR)


def pin_mesa_egl_vendor(env: dict) -> None:
    """Set the Mesa vendor file on a child env when that file exists."""
    if mesa_egl_vendor_installed():
        env[EGL_VENDOR_KEY] = MESA_EGL_VENDOR


def ensure_headless_egl(env: dict) -> None:
    """Give a pbuffer child Mesa surfaceless EGL when it has no X display.

    ``eglGetDisplay(EGL_DEFAULT_DISPLAY)`` needs a ``DISPLAY`` or
    ``EGL_PLATFORM=surfaceless``. hardware.yml's serial GPU/display/latex
    step unsets ``DISPLAY`` (#3478) so the offscreen Qt parent cannot
    inherit the laptop session. The llvmpipe child must not inherit that
    emptiness without a platform — that is ``EGL_NOT_INITIALIZED``.
    A set ``DISPLAY`` (xvfb or a session) is left alone. An empty value
    is treated as unset.
    """
    if env.get('DISPLAY'):
        return
    env.pop('DISPLAY', None)
    env.setdefault('EGL_PLATFORM', 'surfaceless')


def prepare_llvmpipe_child_env(env: dict) -> None:
    """Mesa vendor pin plus a DISPLAY-less EGL platform for the child."""
    pin_mesa_egl_vendor(env)
    ensure_headless_egl(env)


def on_hardware_runner() -> bool:
    """True when hardware.yml has marked this process via KF_RUNNER_KIND."""
    return bool(os.environ.get(HARDWARE_RUNNER_ENV, '').strip())


def egl_error_type():
    """``EGLError`` from OpenGL.EGL, or OpenGL.error, or ``None``."""
    try:
        from OpenGL.EGL import EGLError
        return EGLError
    except Exception:
        pass
    try:
        from OpenGL.error import EGLError
        return EGLError
    except Exception:
        return None


def egl_failure_reason(exc=None) -> str:
    """Skip/fail text; keeps the EGL error code when PyOpenGL raised."""
    if exc is None:
        return 'eglInitialize failed'
    return f'eglInitialize failed: {exc}'


def report_egl_initialize_failure(exc=None):
    """Fail on a hardware runner; skip elsewhere. Never returns."""
    reason = egl_failure_reason(exc)
    if on_hardware_runner():
        pytest.fail(reason)
    pytest.skip(reason)


def egl_initialized(eglInitialize, dpy, major, minor) -> bool:
    """True when ``eglInitialize`` succeeds.

    PyOpenGL's error checker raises ``EGLError(EGL_NOT_INITIALIZED)``
    instead of returning False when the display has no EGL. A hardware
    runner must fail that (it would otherwise skip the llvmpipe suite);
    a local run skips with the EGL error code in the reason.
    """
    caught = egl_error_type() or ()
    try:
        ok = bool(eglInitialize(dpy, major, minor))
    except caught as exc:
        report_egl_initialize_failure(exc)
        return False
    if not ok:
        report_egl_initialize_failure(None)
        return False
    return True
