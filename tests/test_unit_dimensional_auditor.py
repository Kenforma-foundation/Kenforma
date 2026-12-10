"""Tests for kenforma.part.unit_dimensional_auditor."""

from __future__ import annotations

from kenforma.part.unit_dimensional_auditor import audit_kenforma_source_units


CLEAN_SOURCE = """
from kenforma.units import mm, degree
part.extrude(sk, depth=12.0 * mm, name='Pad')
part.fillet(part.named_face('Pad.top'), radius=2.0 * mm, name='F1')
part.pattern_linear(feat, count=4, spacing=20.0 * mm)
sk.point(0.0 * mm, 10.0 * mm)
sk.polyline([(0, 0), (10, 0), (10, 10)] * mm)
"""

BAD_SOURCE = """
part.extrude(sk, depth=12.0, name='Pad')
part.fillet(face, radius=3)
sk.point(0, 10.0 * mm)
sk.polyline([(0, 0), (10 * mm, 0)])
"""


def test_clean_kenforma_source_passes_dimensional_audit() -> None:
    rep = audit_kenforma_source_units(CLEAN_SOURCE)
    assert rep.is_clean is True
    assert rep.findings == ()
    assert rep.n_calls_checked >= 5


def test_bare_numeric_dimensions_caught_statically() -> None:
    rep = audit_kenforma_source_units(BAD_SOURCE)
    assert rep.is_clean is False
    found_pairs = {(f.call_name, f.arg_name) for f in rep.findings}
    assert ("extrude", "depth") in found_pairs
    assert ("fillet", "radius") in found_pairs
    assert ("point", "arg[0]") in found_pairs
    assert ("polyline", "point[0]") in found_pairs


def test_syntax_error_reported_cleanly() -> None:
    rep = audit_kenforma_source_units("part.extrude(")
    assert rep.is_clean is False
    assert rep.syntax_error is not None
