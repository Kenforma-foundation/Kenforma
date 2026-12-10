"""
tests/_viewport_api.py
======================
KenformaGLViewport methods on a plain object.

``QOpenGLWidget.__init__`` is what makes the C++ object. ``__new__``
without it leaves the base uninitialised, and the next attribute touch
raises ``super-class __init__() of type KenformaGLViewport was never
called``. ``getattr`` with a default raises that too. Offscreen
construction aborts for the same reason: there is no GL surface.

This is the proxy PR #2566 builds inline. ``__getattr__`` reads the
viewport class ``__dict__`` (and the next Python base, if the name is
inherited) and returns ``attr.__get__(self, KenformaGLViewport)``.
A class attribute that is not a descriptor — ``_GPU_QUERY_INFLIGHT``,
or a monkeypatched ``_measurement_swap_interval`` — is that ``__dict__``
entry, so the patch is visible. A name that is not there raises
``AttributeError``.

The walk stops before PyQt or sip. ``format``, ``screen`` and
``windowHandle`` live on the widget, so an unset one is
``AttributeError``. ``timing_environment`` already turns that into
``None`` (``except Exception`` around each widget call). Tests that
need those calls set them on the instance.
"""

from __future__ import annotations

_QT_MODULES = ('PyQt6', 'PyQt5', 'PySide2', 'PySide6', 'sip', 'shiboken')


def _python_mro(cls):
    """Viewport bases, stopping before a Qt wrapper."""
    for base in cls.__mro__:
        module = getattr(base, '__module__', '') or ''
        if module.startswith(_QT_MODULES):
            break
        yield base


def _lookup(name):
    """The raw ``__dict__`` entry, or ``None`` if the name is absent."""
    from kenforma.ui.gl.viewport import KenformaGLViewport

    for base in _python_mro(KenformaGLViewport):
        if name in base.__dict__:
            return base.__dict__[name], True
    return None, False


class _ViewportApiMeta(type):
    """``type(self).name = value`` must not hide the viewport ``__dict__``.

    ``request_measurement_swap_interval`` assigns
    ``_measurement_swap_interval`` on ``type(self)``. Storing that on
    this proxy would shadow ``KenformaGLViewport.__dict__``, so a
    monkeypatch of the viewport class would no longer be what a read
    sees. The assignment is not copied onto the viewport class either:
    a later real constructor must not inherit a value this stand-in wrote.
    """

    def __setattr__(cls, name, value):
        current, found = _lookup(name)
        if found and getattr(current, '__get__', None) is None:
            return
        super().__setattr__(name, value)


class _ViewportApi(metaclass=_ViewportApiMeta):
    """No Qt base. Viewport callables run bound to this object."""

    def __getattr__(self, name):
        from kenforma.ui.gl.viewport import KenformaGLViewport

        attr, found = _lookup(name)
        if not found:
            raise AttributeError(name)
        get = getattr(attr, '__get__', None)
        if get is None:
            return attr
        return attr.__get__(self, KenformaGLViewport)
