"""The window's run of the editor buffer.

``KenformaMainWindow._run`` calls :func:`run_editor_buffer`. The split
click does not. A successful ``KenformaRunner`` exec builds each
uncalled ``@part.sketch`` once, after the sketch checks, and stores
the map on the result. This module does not build that map again.

``Part.sketch`` registers a feature only when the wrapper is called.
The idle build calls the sketch body on a new ``Sketch`` with its own
colour registry, so the part's features, face registry, undo stack,
colour registry, and geometry hash stay as the exec left them. A body
that raises is omitted. The click then treats that sketch as a miss.
"""

from __future__ import annotations


def run_editor_buffer(source: str, *, file_path: str | None = None,
                      should_cancel=None, _warm_document_id=None):
    """Execute ``source`` the way the window's Run / F5 does.

    ``KenformaRunner`` keeps its default sketch and assembly solves.
    This call passes ``build_idle_sketches=True``. A default runner
    leaves that build off. ``should_cancel`` is the window's
    callback, or ``None`` for a headless caller. A saved document
    passes ``file_path`` and still executes ``source`` (the editor
    buffer). An unsaved document uses ``run_source``.

    A failed exec is returned as the runner left it, with an empty
    idle map.

    ``_warm_document_id`` is a private host token the window reuses
    across F5 / mate-drag rebuilds. Not a public argument.
    """
    from kenforma.runner import KenformaRunner

    runner = KenformaRunner(
        should_cancel=should_cancel,
        build_idle_sketches=True,
        _warm_document_id=_warm_document_id,
    )
    if file_path is None:
        return runner.run_source(source)
    return runner.run(str(file_path), source=source)


def attach_idle_sketches(result) -> dict:
    """Build each uncalled sketch on ``result.part`` once.

    The product path builds this map inside ``KenformaRunner`` and
    does not call this. A run with ``build_idle_sketches=False`` can
    attach the same map afterwards. The map is ``result.idle_sketches``.
    Keys are ``(function name, plane)``. Nothing is written onto the part.
    """
    from kenforma.runner import build_idle_sketch_map

    part = getattr(result, 'part', None)
    namespace = getattr(result, 'namespace', None) or {}
    sketches = {}
    if part is not None:
        sketches = build_idle_sketch_map(namespace, part)
    result.idle_sketches = sketches
    return sketches


def idle_sketch_for(run, func_name: str, placed):
    """The idle sketch for this function and plane, or ``None``.

    Face planes match the handle. Reference planes match the plane
    name and the offset within ``1e-9`` m, the same window as the
    feature walk. The last match wins.
    """
    table = getattr(run, 'idle_sketches', None) or {}
    if not table or not func_name:
        return None
    from kenforma.ui.sketch_draw import face_handle, plane_name, plane_offset_si

    handle = face_handle(placed)
    if handle is not None:
        return table.get((func_name, ('face', handle)))
    want = plane_name(placed)
    offset = plane_offset_si(placed)
    found = None
    for (function, plane), sketch in table.items():
        if function != func_name or not plane or plane[0] != 'plane':
            continue
        if plane[1] != want:
            continue
        if abs(float(plane[2]) - offset) > 1e-9:
            continue
        found = sketch
    return found
