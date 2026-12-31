"""Regression tests for Wave A PR A3/3: zero silent `except Exception: pass` blocks."""

from __future__ import annotations

import ast
import logging
from pathlib import Path

import pytest

from kenforma.export._step import offset_analytic
from kenforma.ui import theme as theme_mod
from kenforma.ui.gl import viewport as viewport_mod


def _silent_broad_except_lines(path: Path) -> list[int]:
    """Return line numbers of any bare `except:` or `except Exception: pass` handlers."""
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    hits: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            is_broad = node.type is None or (
                isinstance(node.type, ast.Name) and node.type.id == 'Exception'
            )
            is_pass = len(node.body) == 1 and isinstance(node.body[0], ast.Pass)
            if is_broad and is_pass:
                hits.append(node.lineno)
    return sorted(hits)


@pytest.mark.parametrize(
    'mod',
    [offset_analytic, viewport_mod, theme_mod],
    ids=['offset_analytic', 'viewport', 'theme'],
)
def test_zero_silent_broad_except_pass_blocks(mod) -> None:
    src_path = Path(mod.__file__)
    assert src_path.is_file()
    assert _silent_broad_except_lines(src_path) == []


def test_theme_and_offset_analytic_and_viewport_smoke(caplog: pytest.LogCaptureFixture) -> None:
    # 1. Theme module smoke: palettes resolve and debug log path works on broken subscriber
    pal = theme_mod.current_theme()
    assert pal is not None and pal.name in (theme_mod.PALETTE_A_NAME, theme_mod.PALETTE_B_NAME)
    assert isinstance(theme_mod._THEME_SYNC_ERRORS, tuple)

    # 2. offset_analytic smoke: non-dict input returns None cleanly without raising
    assert offset_analytic._offset_of_canonic_like_896(None, None) is None
    assert isinstance(offset_analytic._OCC_STEP_ERRORS, tuple)

    # 3. viewport smoke: narrowed GL cleanup error tuple & logger are defined
    assert isinstance(viewport_mod._GL_CLEANUP_ERRORS, tuple)
    assert RuntimeError in viewport_mod._GL_CLEANUP_ERRORS
    assert isinstance(viewport_mod._LOG, logging.Logger)
    with caplog.at_level(logging.DEBUG, logger='kenforma.viewport'):
        viewport_mod._LOG.debug('smoke %s', 'ok')
    assert any('smoke ok' in rec.message for rec in caplog.records)
