"""
tests/test_edge_pick.py
=======================
No-OCC half of the solid edge pick (decision 2026-09-13).

Route 2 — a CPU ``expected_edges`` predictor — is not called here.
No-OCC behaviour is explicitly deferred; this file pins that deferral
so a later seat cannot "helpfully" wire the predictor in. The OCC
half (``tests/test_edge_pick_occ.py``) is the one that names edges.

The resolver lives in ``kenforma.gpu.edge_pick`` next to
``FaceResolver`` because that is the pick path a later UI will call.
It reads ``NamedFace.edges`` from the solid; it does not invent a
second identifier scheme.
"""

from __future__ import annotations

import inspect
import sys

import pytest

from kenforma.gpu.edge_pick import (
    OCC_UNAVAILABLE,
    EdgePick,
    EdgeResolver,
    pick_edge_at,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch


HAS_OCC = True
try:                                          # pragma: no cover - environmental
    import OCC.Core.BRepExtrema  # noqa: F401
except ImportError:                           # pragma: no cover - environmental
    HAS_OCC = False


def _boxed():
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='edge_pick_box', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='box_sk')
    def box_sk(sk):
        sk.polyline([
            (0 * inch, 0 * inch),
            (1 * inch, 0 * inch),
            (1 * inch, 1 * inch),
            (0 * inch, 1 * inch),
        ])
        return sk

    part.extrude(box_sk, depth=0.5 * inch, name='Box')
    return part


# ── Route 2 stays uncalled ───────────────────────────────────────────────────

class TestRoute2IsNotOnThePath:
    """Decision 2026-09-13: do not ship or keep tuning ``expected_edges``.

    The no-OCC path must not grow a predictor "just to have an
    answer". These tests read the module and the import table, not a
    message string — a later rewrite that calls Route 2 under another
    name still has to import it.
    """

    def test_the_module_does_not_import_or_call_expected_edges(self):
        import ast

        import kenforma.gpu.edge_pick as mod
        tree = ast.parse(inspect.getsource(mod))
        hits = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if 'expected_edges' in alias.name:
                        hits.append(alias.name)
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ''
                if 'expected_edges' in module:
                    hits.append(module)
                for alias in node.names:
                    if 'expected_edges' in alias.name:
                        hits.append(alias.name)
            elif isinstance(node, ast.Name) and node.id == 'expected_edges':
                hits.append(node.id)
            elif (isinstance(node, ast.Attribute)
                  and node.attr == 'expected_edges'):
                hits.append(node.attr)
        assert hits == []

    def test_resolve_does_not_import_expected_edges(self, monkeypatch):
        """A load-time or call-time import of Route 2 is a regression.

        ``expected_edges`` was never shipped; the name is still the
        one #397 reserved. Planting a bomb under that module name
        means any future ``import expected_edges`` fails this test
        rather than silently predicting a phantom edge.
        """
        class _Bomb:
            def __getattr__(self, name):
                raise AssertionError(
                    f'Route 2 must stay uncalled; tried to read {name!r}'
                )

        monkeypatch.setitem(
            sys.modules,
            'kenforma.drawing.binding.expected_edges',
            _Bomb(),
        )

        ident, reason = pick_edge_at(_boxed(), (0.0, 0.0, 0.0))
        if not HAS_OCC:
            assert ident is None
            assert reason == OCC_UNAVAILABLE
        # On an OCC tier the call may name a real solid edge;
        # ``expected_attrs`` is how faces bind, and is not Route 2.
        # The bomb above is the assertion either way.

    def test_edge_resolver_does_not_import_expected_edges_on_init(
            self, monkeypatch):
        class _Bomb:
            def __getattr__(self, name):
                raise AssertionError(
                    f'Route 2 must stay uncalled; tried to read {name!r}'
                )

        monkeypatch.setitem(
            sys.modules,
            'kenforma.drawing.binding.expected_edges',
            _Bomb(),
        )
        resolver = EdgeResolver(_boxed())
        resolver.resolve((0.0, 0.0, 0.0))
        assert 'kenforma.drawing.binding.expected_edges' in sys.modules
        assert isinstance(
            sys.modules['kenforma.drawing.binding.expected_edges'], _Bomb
        )


@pytest.mark.skipif(HAS_OCC, reason='asserts the no-OCC behaviour specifically')
class TestWithoutOccThePickIsSilent:
    """No edge, and the reason names the missing library.

    Not ``IndexError``, not a guessed ``Box.top.edge_0``. The same
    part will name edges where OCC is installed.
    """

    def test_pick_edge_at_returns_no_identifier(self):
        ident, reason = pick_edge_at(_boxed(), (0.0, 0.0, 0.0))
        assert ident is None
        assert reason == OCC_UNAVAILABLE

    def test_resolve_pick_returns_none(self):
        assert EdgeResolver(_boxed()).resolve_pick((0.0, 0.0, 0.0)) is None

    def test_solid_edge_count_is_zero(self):
        assert EdgeResolver(_boxed()).solid_edge_count == 0

    def test_the_reason_is_the_published_constant(self):
        """A later UI will show this string; pin the constant, not a
        substring of whatever the implementation happens to say."""
        _ident, reason = EdgeResolver(_boxed()).resolve((0.0127, 0.0127, 0.0))
        assert reason is OCC_UNAVAILABLE


class TestThePayloadShape:
    """What a later UI stores: identifier, face, index."""

    def test_fields_split_the_named_edge_identifier(self):
        pick = EdgePick(identifier='Handle.side_0.edge_2',
                        face_identifier='Handle.side_0',
                        index=2)
        assert pick.identifier == 'Handle.side_0.edge_2'
        assert pick.face_identifier == 'Handle.side_0'
        assert pick.index == 2

    def test_it_is_frozen(self):
        pick = EdgePick(identifier='Box.top.edge_0',
                        face_identifier='Box.top',
                        index=0)
        with pytest.raises(AttributeError):
            pick.index = 1
