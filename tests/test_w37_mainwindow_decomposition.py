"""Wave 37 regression tests for KenformaMainWindow decomposition."""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
UI_DIR = REPO_ROOT / 'kenforma' / 'ui'
MAINWINDOW = UI_DIR / 'mainwindow.py'
MIXIN_FILES = (
    ('_DrawingAnnotationsMixin', UI_DIR / '_mw_drawing_annotations.py'),
    ('_SketchToolsMixin', UI_DIR / '_mw_sketch_tools.py'),
    ('_AnalysisDocksMixin', UI_DIR / '_mw_analysis_docks.py'),
)

# _drawing_hit is a property getter+setter pair on KenformaMainWindow.
ALLOWED_DUPLICATES = frozenset({'_drawing_hit'})


def _class_methods(path: Path, class_name: str) -> list[str]:
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    cls = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == class_name
    )
    return [
        node.name for node in cls.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]


def test_mainwindow_file_size_well_below_650kb() -> None:
    size = MAINWINDOW.stat().st_size
    assert size < 650_000, (
        f'kenforma/ui/mainwindow.py is {size:,} bytes; expected < 650,000 bytes'
    )


def test_mixin_modules_exist_and_have_no_duplicate_methods_across_mro() -> None:
    all_names = _class_methods(MAINWINDOW, 'KenformaMainWindow')
    for cls_name, path in MIXIN_FILES:
        assert path.is_file(), f'Missing mixin module: {path}'
        mixin_methods = _class_methods(path, cls_name)
        assert len(mixin_methods) >= 50, f'{cls_name} has unexpectedly few methods'
        all_names.extend(mixin_methods)

    counts = Counter(all_names)
    dupes = {
        name: n for name, n in counts.items()
        if n > 1 and name not in ALLOWED_DUPLICATES
    }
    assert dupes == {}, f'Duplicate method definitions across MainWindow + mixins: {sorted(dupes)}'


def test_mainwindow_inherits_all_mixins_and_preserves_methods() -> None:
    pytest.importorskip('PyQt6')
    from kenforma.ui._mw_analysis_docks import _AnalysisDocksMixin, _FINDINGS_UNSET
    from kenforma.ui._mw_drawing_annotations import _DrawingAnnotationsMixin
    from kenforma.ui._mw_sketch_tools import _SketchToolsMixin
    from kenforma.ui import mainwindow as mw_mod
    from kenforma.ui.mainwindow import KenformaMainWindow

    assert issubclass(KenformaMainWindow, _DrawingAnnotationsMixin)
    assert issubclass(KenformaMainWindow, _SketchToolsMixin)
    assert issubclass(KenformaMainWindow, _AnalysisDocksMixin)
    assert mw_mod._FINDINGS_UNSET is _FINDINGS_UNSET

    for method_name in (
        '_place_datum_from_menu',
        '_place_nts_from_menu',
        '_place_ors_from_menu',
        '_set_sketch_tool',
        '_start_smart_dimension',
        '_start_sketch_on_plane',
        '_setup_interference_dock',
        '_setup_draft_analysis_dock',
        '_setup_explode_dock',
        '_repair_sketch',
    ):
        assert callable(getattr(KenformaMainWindow, method_name, None)), method_name
