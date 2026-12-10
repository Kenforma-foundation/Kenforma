"""Dead ``weakref.ref`` coverage for linked-curve ``owning_part``.

``kenforma.sketch._linked.owning_part`` unwraps a live ``_part``
weakref and, when that referent is gone, falls back to ``_part_ref``.
Pierce's ``_owning_part`` is temporary-only: it unwraps ``_part`` and
does not consult ``_part_ref``.

These tests call the production resolver with genuine
``weakref.ref`` objects whose referents have been garbage-collected.
A callable that happens to return ``None`` is not a dead weakref, and
is not used as a stand-in here.

Existing integration coverage in ``tests/test_sketch_linked_curves.py``
(``TestOwningPartWeakref``) keeps live temporary weakrefs and a
missing-``_part`` live fallback. This file is the isolated dead-ref
fixture those reviews asked for; it does not redo those cases.
"""

from __future__ import annotations

import gc
import weakref
from types import SimpleNamespace

from kenforma.sketch._linked import owning_part
from kenforma.sketch._sketch import _owning_part as pierce_owning_part


_OMIT = object()


class _Owner:
    """Tiny weakref-capable host. Not a Part: Part graphs often retain."""

    __slots__ = ('__weakref__', 'label')

    def __init__(self, label):
        self.label = label

    def __repr__(self):
        return f'_Owner({self.label!r})'


def _sketch(*, part=_OMIT, part_ref=_OMIT):
    """A resolver host that stores only the supplied owner slots."""
    sketch = SimpleNamespace()
    if part is not _OMIT:
        sketch._part = part
    if part_ref is not _OMIT:
        sketch._part_ref = part_ref
    return sketch


def _collect(ref, label):
    """Drop cycles then require the referent to be gone."""
    gc.collect()
    assert type(ref) is weakref.ref
    assert ref() is None, f'{label} referent was not collected'


def _unwrapped(found, host):
    """Resolver result is the live host object, not a weakref wrapper."""
    assert found is host
    assert type(found) is _Owner
    assert not isinstance(found, weakref.ref)
    assert not isinstance(found, weakref.ReferenceType)


class TestDeadDirectFallsBackToLivePartRef:
    """Brief item 1: dead ``_part`` weakref plus live ``_part_ref``."""

    def test_dead_direct_weakref_returns_live_fallback_by_identity(self):
        fallback = _Owner('fallback')
        direct = _Owner('direct')
        direct_ref = weakref.ref(direct)
        fallback_ref = weakref.ref(fallback)
        sketch = _sketch(part=direct_ref, part_ref=fallback_ref)
        assert type(direct_ref) is weakref.ref
        assert type(sketch._part) is weakref.ref
        assert type(sketch._part_ref) is weakref.ref
        del direct
        gc.collect()
        assert direct_ref() is None
        assert sketch._part() is None
        assert fallback_ref() is fallback
        found = owning_part(sketch)
        _unwrapped(found, fallback)
        assert found is not direct_ref
        assert found is not fallback_ref
        assert found is not sketch._part
        assert found is not sketch._part_ref


class TestDeadFallbackReturnsNone:
    """Brief item 2: missing/dead direct plus a collected fallback."""

    def test_missing_direct_and_dead_fallback_returns_none(self):
        fallback = _Owner('fallback')
        fallback_ref = weakref.ref(fallback)
        sketch = _sketch(part_ref=fallback_ref)
        assert not hasattr(sketch, '_part')
        assert type(sketch._part_ref) is weakref.ref
        del fallback
        _collect(fallback_ref, 'fallback')
        assert sketch._part_ref() is None
        assert owning_part(sketch) is None

    def test_dead_direct_and_dead_fallback_returns_none(self):
        direct = _Owner('direct')
        fallback = _Owner('fallback')
        direct_ref = weakref.ref(direct)
        fallback_ref = weakref.ref(fallback)
        sketch = _sketch(part=direct_ref, part_ref=fallback_ref)
        del direct
        del fallback
        _collect(direct_ref, 'direct')
        _collect(fallback_ref, 'fallback')
        assert sketch._part() is None
        assert sketch._part_ref() is None
        assert owning_part(sketch) is None


class TestDeadDirectNoFallbackAndControls:
    """Brief item 3: dead direct with no fallback, plus live controls.

    The two live controls keep a blanket ``return None`` from passing.
    They do not redo the linked-curve integration cases.
    """

    def test_dead_direct_with_no_fallback_returns_none(self):
        direct = _Owner('direct')
        direct_ref = weakref.ref(direct)
        sketch = _sketch(part=direct_ref)
        assert not hasattr(sketch, '_part_ref')
        del direct
        _collect(direct_ref, 'direct')
        assert sketch._part() is None
        assert owning_part(sketch) is None

    def test_explicit_part_wins_over_dead_direct_and_dead_fallback(self):
        explicit = _Owner('explicit')
        direct = _Owner('direct')
        fallback = _Owner('fallback')
        direct_ref = weakref.ref(direct)
        fallback_ref = weakref.ref(fallback)
        sketch = _sketch(part=direct_ref, part_ref=fallback_ref)
        del direct
        del fallback
        _collect(direct_ref, 'direct')
        _collect(fallback_ref, 'fallback')
        found = owning_part(sketch, part=explicit)
        _unwrapped(found, explicit)
        assert found is not direct_ref
        assert found is not fallback_ref

    def test_live_fallback_with_missing_direct_unwraps_part_ref(self):
        fallback = _Owner('fallback')
        fallback_ref = weakref.ref(fallback)
        sketch = _sketch(part_ref=fallback_ref)
        assert not hasattr(sketch, '_part')
        found = owning_part(sketch)
        _unwrapped(found, fallback)
        assert found is not fallback_ref
        assert found is not sketch._part_ref


class TestLiveDirectUnwrapAndPierceStayDistinct:
    """Live ``_part`` still unwraps; Pierce does not use ``_part_ref``."""

    def test_live_direct_weakref_is_unwrapped_and_preferred(self):
        direct = _Owner('direct')
        fallback = _Owner('fallback')
        sketch = _sketch(
            part=weakref.ref(direct),
            part_ref=weakref.ref(fallback),
        )
        found = owning_part(sketch)
        _unwrapped(found, direct)
        assert found is not fallback
        assert found is not sketch._part
        assert found is not sketch._part_ref

    def test_pierce_does_not_fall_back_to_part_ref(self):
        fallback = _Owner('fallback')
        direct = _Owner('direct')
        direct_ref = weakref.ref(direct)
        sketch = _sketch(part=direct_ref, part_ref=weakref.ref(fallback))
        del direct
        _collect(direct_ref, 'direct')
        assert pierce_owning_part(sketch) is None
        found = owning_part(sketch)
        _unwrapped(found, fallback)

    def test_pierce_unwraps_a_live_direct_weakref_without_part_ref(self):
        direct = _Owner('direct')
        sketch = _sketch(part=weakref.ref(direct))
        found = pierce_owning_part(sketch)
        _unwrapped(found, direct)
        assert found is not sketch._part

    def test_dead_ref_fixture_is_weakref_ref_not_a_none_callable(self):
        owner = _Owner('collected')
        ref = weakref.ref(owner)
        del owner
        _collect(ref, 'collected')
        assert type(ref) is weakref.ref
        assert callable(ref)

        def fake():
            return None

        assert type(fake) is not weakref.ref
        assert not isinstance(fake, weakref.ref)
        sketch = _sketch(part=ref)
        assert owning_part(sketch) is None
        # Production would treat a None-callable ``_part`` as a live
        # owner (it is not a ``weakref.ref`` and is not ``None``).
        # That path is not a dead-ref fixture.
        sketch_fake = _sketch(part=fake)
        assert owning_part(sketch_fake) is fake
