"""Literal shop-drill pins for every ISO fine-pitch combo not already
pinned in tests/test_thread.py.

Independent literals typed from the ISO charts (not imported from
kenforma.thread). The 11 names in tests/test_thread.py::_ISO_FINE_SHOP_MM
stay there; this module pins the remaining 49 and asserts the union is
every fine pitch derived from _ISO_TABLE (60 names). Values are compared
through tap_drill_mm (inch round-trip, #3920 N3).
"""

import ast
from pathlib import Path

import pytest

from kenforma.thread import _ISO_TABLE, thread_spec

_TEST_THREAD_PY = Path(__file__).resolve().parent / 'test_thread.py'


# The 11 fine names already pinned in tests/test_thread.py. Literals, not
# imported from that module, so a rename there cannot silently drop a row.
_ISO_FINE_SHOP_MM_EXISTING_NAMES = (
    'M6x0.75',
    'M8x1',
    'M8x0.75',
    'M10x1.25',
    'M10x1',
    'M12x1.5',
    'M12x1.25',
    'M16x1.5',
    'M20x1.5',
    'M36x3',
    'M52x4',
)

# Remaining 49 fine combos. Literals from _ISO_TAP_DRILL_MM on main
# d8e023b7, cross-checked against the sources named above that table
# in kenforma/thread.py (engineerutility.com/threadMetF.php, CSQ
# Metric_Thread_Chart.pdf, Allied tdc-iso-metric.pdf, Standard Tools
# Industries threadcutting.pdf). Unlisted combos use the ISO 2306
# D − P fallback recorded in that comment.
_ISO_FINE_UNPINNED_MM = (
    ('M1.6x0.2', 1.4),
    ('M2x0.25', 1.75),
    ('M2.5x0.35', 2.1),
    ('M3x0.35', 2.6),
    ('M4x0.5', 3.5),
    ('M5x0.5', 4.5),
    ('M6x0.5', 5.5),
    ('M10x0.75', 9.3),
    ('M12x1', 11),
    ('M14x1.5', 12.5),
    ('M14x1.25', 12.75),
    ('M14x1', 13),
    ('M16x1', 15),
    ('M18x2', 16),
    ('M18x1.5', 16.5),
    ('M18x1', 17),
    ('M20x2', 18),
    ('M20x1', 19),
    ('M22x2', 20),
    ('M22x1.5', 20.5),
    ('M22x1', 21),
    ('M24x2', 22),
    ('M24x1.5', 22.5),
    ('M24x1', 23),
    ('M27x2', 25),
    ('M27x1.5', 25.5),
    ('M27x1', 26),
    ('M30x2', 28),
    ('M30x1.5', 28.5),
    ('M30x1', 29),
    ('M33x2', 31),
    ('M33x1.5', 31.5),
    ('M36x2', 34),
    ('M36x1.5', 34.5),
    ('M39x3', 36),
    ('M39x2', 37),
    ('M39x1.5', 37.5),
    ('M42x3', 39),
    ('M42x2', 40),
    ('M42x1.5', 40.5),
    ('M45x3', 42),
    ('M45x2', 43),
    ('M45x1.5', 43.5),
    ('M48x3', 45),
    ('M48x2', 46),
    ('M48x1.5', 46.5),
    ('M52x3', 49),
    ('M52x2', 50),
    ('M52x1.5', 50.5),
)


class TestIsoFineTapDrillPins:
    """Every ISO fine-pitch tap drill is an independent shop-size literal."""

    @pytest.mark.parametrize('name, drill_mm', _ISO_FINE_UNPINNED_MM)
    def test_fine_shop_drill(self, name, drill_mm):
        got = thread_spec(name).tap_drill_mm
        assert got == pytest.approx(drill_mm, abs=1e-9)

    def test_union_covers_every_iso_fine_combo(self):
        fine = {
            f'M{d:g}x{p:g}'
            for d, (_coarse, fines) in _ISO_TABLE.items()
            for p in fines
        }
        new_names = {name for name, _drill in _ISO_FINE_UNPINNED_MM}
        existing = set(_ISO_FINE_SHOP_MM_EXISTING_NAMES)
        assert existing | new_names == fine
        assert len(fine) == 60
        assert len(existing) == 11
        assert len(new_names) == 49
        assert not existing & new_names

    def test_existing_names_match_test_thread_assignment(self):
        # Do not import tests.test_thread (avoid import side effects).
        # The local literal copy stays; AST of the module-level assignment
        # is the drift guard if a row is deleted or reordered there.
        tree = ast.parse(_TEST_THREAD_PY.read_text(encoding='utf-8'))
        found = None
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == '_ISO_FINE_SHOP_MM':
                        found = node.value
                        break
            if found is not None:
                break
        assert found is not None
        rows = ast.literal_eval(found)
        names = tuple(name for name, _drill in rows)
        assert names == _ISO_FINE_SHOP_MM_EXISTING_NAMES
        assert rows == (
            ('M6x0.75', 5.2),
            ('M8x1', 7.0),
            ('M8x0.75', 7.2),
            ('M10x1.25', 8.8),
            ('M10x1', 9.0),
            ('M12x1.5', 10.5),
            ('M12x1.25', 10.8),
            ('M16x1.5', 14.5),
            ('M20x1.5', 18.5),
            ('M36x3', 33),
            ('M52x4', 48),
        )
