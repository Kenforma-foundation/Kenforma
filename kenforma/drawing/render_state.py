"""Per-render state for a drawing.

A rebuild worker renders on its own thread. The placed text, the skip
list, and the ``(geometry, text)`` each dimension emitter already
computed live in a :class:`contextvars.ContextVar`. That state is local
to the thread. It is not an attribute of the shared annotations or of
the drawing.

The record is one face. A later face on the same thread replaces it.

The witness-gap scan belongs to #2606. It is not here. After #2606
merges, a follow-up replaces that branch's ``_in_gap_scan`` attribute
with a context variable and extends
``test_two_renders_of_the_same_dimensions_agree`` to compare gap spans.
"""

from __future__ import annotations

from contextvars import ContextVar

# (id(drawing), placed, skips) published by the backend on this thread.
_render_record: ContextVar[tuple | None] = ContextVar(
    'kenforma_render_record', default=None,
)

# id(annotation) -> the pair ``render`` / ``render_pdf`` / ``render_latex``
# / ``render_dxf`` already computed. A missing key is not a cached None.
_laid: ContextVar[dict | None] = ContextVar(
    'kenforma_laid', default=None,
)


def begin_face() -> None:
    """Drop this thread's layout cache at the start of a face."""
    _laid.set({})


def remember_laid(annotation, laid) -> None:
    """Keep the pair the emitter just computed for ``annotation``."""
    cache = _laid.get()
    if cache is None:
        cache = {}
        _laid.set(cache)
    cache[id(annotation)] = laid


def laid_cached(annotation) -> bool:
    """True when this face already stored a layout for ``annotation``."""
    cache = _laid.get()
    return cache is not None and id(annotation) in cache


def laid_for(annotation):
    """The stored pair, or ``None`` when this face has not laid it out.

    A stored ``None`` (the emitter had nothing to draw) is also
    ``None``. :func:`laid_cached` tells those two apart.
    """
    cache = _laid.get()
    if cache is None:
        return None
    return cache.get(id(annotation))


def publish_render_record(drawing, placed, skips) -> None:
    """Remember this thread's placed text and skips for ``drawing``."""
    _render_record.set((
        id(drawing),
        tuple(placed),
        tuple(skips),
    ))


def render_record_for(drawing):
    """``(placed, skips)`` when this thread just rendered ``drawing``.

    ``None`` when this thread has not rendered it, so a caller falls
    back to attributes a caller stored itself.
    """
    record = _render_record.get()
    if record is None or record[0] != id(drawing):
        return None
    return record[1], record[2]
