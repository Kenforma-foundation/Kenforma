"""
tests/test_drawing_document.py
===============================
Tests for ``kenforma.drawing.document`` (Phase D2 Commit 1).

Covers ``Drawing``, ``DrawingMetadata``, ``PartRef``, and the ABCs
for ``View`` and ``Annotation``. Concrete views and annotations don't
exist yet (Commits 3 and 5), so this file defines tiny mock subclasses
to exercise the Drawing's containment APIs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Optional

import pytest

from kenforma.drawing import (
    Drawing,
    DrawingMetadata,
    PartRef,
    ReleaseInfo,
    Sheet,
    View,
    Annotation,
)
from kenforma.drawing.annotation import (
    LimitTol,
    BilateralTol,
    DEFAULT_TOLERANCE,
)


# ── Mock View / Annotation for testing the containment APIs ──────────────────

@dataclass
class _MockView(View):
    """Minimum concrete View — exists only so Drawing.view() has something
    to accept. Concrete views land in Commit 3."""
    part: object = None
    pos:  tuple = (0.0, 0.0)
    scale: Optional[float] = None

    def endpoint(self, geom_ref, at: str = 'center'):
        # Returning the ref unchanged is sufficient for these tests.
        return (geom_ref, at)


@dataclass
class _MockExplicitTolAnnotation(Annotation):
    """A mock annotation that carries an explicit tolerance."""

    def uses_default_tolerance(self) -> bool:
        return False


@dataclass
class _MockDefaultTolAnnotation(Annotation):
    """A mock annotation that fell back to the drawing's default."""

    def uses_default_tolerance(self) -> bool:
        return True


# ── Drawing construction ─────────────────────────────────────────────────────

class TestDrawingConstruction:
    def test_minimal_drawing(self):
        d = Drawing(sheet=Sheet.B())
        assert d.sheet.width_mm > 0
        assert d.views == []
        assert d.annotations == []
        assert d.part_refs == []
        assert d.release_info is None

    def test_default_tolerance_is_the_module_default(self):
        d = Drawing(sheet=Sheet.B())
        # Identity-equal to the module-level constant — the same frozen
        # object is reused (factory returns the singleton).
        assert d.default_tolerance is DEFAULT_TOLERANCE

    def test_override_default_tolerance(self):
        d = Drawing(sheet=Sheet.B(), default_tolerance=BilateralTol(0.001))
        assert isinstance(d.default_tolerance, BilateralTol)
        assert d.default_tolerance.value == pytest.approx(0.001)

    def test_release_info_always_none_in_d2(self):
        # The release_info attribute exists for type honesty but is
        # never populated in D2. D6 wires it.
        d = Drawing(sheet=Sheet.B())
        assert d.release_info is None

    def test_metadata_defaults(self):
        d = Drawing(sheet=Sheet.B())
        from kenforma.config import organisation_name
        assert d.metadata.customer == organisation_name()
        assert d.metadata.title is None
        assert d.metadata.author is None
        assert d.metadata.revision is None


# ── view() ───────────────────────────────────────────────────────────────────

class TestDrawingViewAPI:
    def test_view_registers(self):
        d = Drawing(sheet=Sheet.B())
        v = _MockView(pos=(50, 100))
        result = d.view(v)
        # Returns the view itself so the caller can hold a reference
        # for annotation construction.
        assert result is v
        assert d.views == [v]

    def test_view_multiple(self):
        d = Drawing(sheet=Sheet.B())
        v1 = _MockView(pos=(50, 100))
        v2 = _MockView(pos=(50, 200))
        d.view(v1)
        d.view(v2)
        assert d.views == [v1, v2]

    def test_view_rejects_non_view(self):
        d = Drawing(sheet=Sheet.B())
        with pytest.raises(TypeError, match='View'):
            d.view('not a view')
        with pytest.raises(TypeError, match='View'):
            d.view(42)
        with pytest.raises(TypeError, match='View'):
            # Annotation is not a View, even though both are ABCs.
            d.view(_MockExplicitTolAnnotation())


# ── annotate() ───────────────────────────────────────────────────────────────

class TestDrawingAnnotateAPI:
    def test_annotate_registers(self):
        d = Drawing(sheet=Sheet.B())
        a = _MockExplicitTolAnnotation()
        result = d.annotate(a)
        assert result is a
        assert d.annotations == [a]

    def test_annotate_multiple(self):
        d = Drawing(sheet=Sheet.B())
        a1 = _MockExplicitTolAnnotation()
        a2 = _MockDefaultTolAnnotation()
        d.annotate(a1)
        d.annotate(a2)
        assert d.annotations == [a1, a2]

    def test_annotate_rejects_non_annotation(self):
        d = Drawing(sheet=Sheet.B())
        with pytest.raises(TypeError, match='Annotation'):
            d.annotate('not an annotation')
        with pytest.raises(TypeError, match='Annotation'):
            d.annotate(_MockView())


# ── add_part_ref() ───────────────────────────────────────────────────────────

class TestPartRefAPI:
    def test_partref_construction(self):
        r = PartRef(path=Path('examples/bracket.kenforma'))
        assert r.path == Path('examples/bracket.kenforma')
        assert r.git_ref is None
        assert r.file_hash is None
        assert r.geometry_hash is None
        assert r.part is None

    def test_partref_with_pins(self):
        r = PartRef(
            path=Path('examples/bracket.kenforma'),
            git_ref='abc123',
            file_hash='sha256:e4d5',
            geometry_hash='sha256:9f81',
        )
        assert r.git_ref == 'abc123'
        assert r.file_hash == 'sha256:e4d5'
        assert r.geometry_hash == 'sha256:9f81'

    def test_drawing_add_part_ref(self):
        d = Drawing(sheet=Sheet.B())
        r = PartRef(path=Path('p.kenforma'))
        d.add_part_ref(r)
        assert d.part_refs == [r]

    def test_drawing_add_part_ref_rejects_non_partref(self):
        d = Drawing(sheet=Sheet.B())
        with pytest.raises(TypeError, match='PartRef'):
            d.add_part_ref('not a partref')


# ── annotations_using_default_tolerance ──────────────────────────────────────

class TestDefaultToleranceWarning:
    def test_empty(self):
        d = Drawing(sheet=Sheet.B())
        assert d.annotations_using_default_tolerance() == []

    def test_returns_only_default_tol_annotations(self):
        d = Drawing(sheet=Sheet.B())
        explicit_1 = _MockExplicitTolAnnotation()
        default_1  = _MockDefaultTolAnnotation()
        explicit_2 = _MockExplicitTolAnnotation()
        default_2  = _MockDefaultTolAnnotation()
        for a in [explicit_1, default_1, explicit_2, default_2]:
            d.annotate(a)

        result = d.annotations_using_default_tolerance()
        assert result == [default_1, default_2]

    def test_returns_empty_when_all_explicit(self):
        d = Drawing(sheet=Sheet.B())
        d.annotate(_MockExplicitTolAnnotation())
        d.annotate(_MockExplicitTolAnnotation())
        assert d.annotations_using_default_tolerance() == []


# ── DrawingMetadata ──────────────────────────────────────────────────────────

class TestDrawingMetadata:
    def test_defaults(self):
        m = DrawingMetadata()
        assert m.title is None
        assert m.drawing_number is None
        assert m.revision is None
        assert m.author is None
        assert m.date is None
        from kenforma.config import organisation_name
        assert m.customer == organisation_name()
        assert m.notes == ''

    def test_explicit_fields(self):
        m = DrawingMetadata(
            title='Bracket — Mounting',
            drawing_number='VAS-0001-01',
            author='Andrew Duggleby',
            date=date(2026, 5, 15),
            customer='Example Customer',
            notes='See assembly drawing VAS-0001-99.',
        )
        assert m.title == 'Bracket — Mounting'
        assert m.drawing_number == 'VAS-0001-01'
        assert m.date == date(2026, 5, 15)

    def test_metadata_is_mutable(self):
        # Unlike Sheet, DrawingMetadata is intentionally mutable — the
        # user may want to set the author or date after construction.
        m = DrawingMetadata()
        m.author = 'AD'
        assert m.author == 'AD'


# ── ReleaseInfo (D2 placeholder) ─────────────────────────────────────────────

class TestReleaseInfoIsAvailableAsType:
    """The class exists in D2 only so Drawing.release_info has an
    honest type. Construction is testable but no D2 codepath produces
    one — that's D6 work."""

    def test_construction(self):
        r = ReleaseInfo(revision='A', released_date=date(2026, 5, 15))
        assert r.revision == 'A'
        assert r.released_date == date(2026, 5, 15)
        assert r.signed_off_by == []

    def test_drawing_release_info_is_always_none_in_d2(self):
        # Defended by both Drawing's docstring and the D2 design doc.
        d = Drawing(sheet=Sheet.B())
        assert d.release_info is None


# ── View / Annotation ABCs themselves ────────────────────────────────────────

class TestABCs:
    def test_view_cannot_be_instantiated_directly(self):
        with pytest.raises(TypeError):
            View()

    def test_annotation_cannot_be_instantiated_directly(self):
        with pytest.raises(TypeError):
            Annotation()
