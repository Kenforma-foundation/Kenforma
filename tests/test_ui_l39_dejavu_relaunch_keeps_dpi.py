"""
tests/test_ui_l39_dejavu_relaunch_keeps_dpi.py
==============================================
#4506 UI MED follow-up: the DejaVu live==fresh tests relaunch their own
node with the PARENT cell's QT_FONT_DPI, and ``_relaunch`` writes that
DPI into the child's environment. Without these pins, dropping ``dpi=``
at a call site still passes (the child silently runs at Qt's default).

No subprocess is started: ``_relaunch`` / ``subprocess.run`` are
replaced with recorders. No display marker. No widget grabs.
"""

from __future__ import annotations

import importlib
import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

# (module, extra positional args after window, qapp) for
# TestTypography.test_live_13_26_13_dejavu-style tests.
_CALL_SITES = [
    ('tests.test_ui_l39_conic',
     'test_live_13_26_13_matches_fresh_dejavu', ('conic',)),
    ('tests.test_ui_l39_conic',
     'test_live_13_26_13_matches_fresh_dejavu', ('parabola',)),
    ('tests.test_ui_l39_linked_curves', 'test_live_13_26_13_dejavu', ()),
    ('tests.test_ui_l39_face_curves', 'test_live_13_26_13_dejavu', ()),
    ('tests.test_ui_l39_sketch_pattern', 'test_live_13_26_13_dejavu', ()),
]

_DEFINERS = [
    'tests.test_ui_l39_conic',
    'tests.test_ui_l39_linked_curves',
    'tests.test_ui_l39_sketch_pattern',
]

_DPIS = [96, 120, 144]


def _box_cell(monkeypatch, dpi):
    monkeypatch.setenv('QT_FONT_DPI', str(dpi))
    monkeypatch.delenv('FONTCONFIG_FILE', raising=False)


@pytest.mark.parametrize('dpi', _DPIS)
@pytest.mark.parametrize('modname, test_name, extra', _CALL_SITES)
def test_the_dejavu_relaunch_passes_the_parent_dpi(
        monkeypatch, modname, test_name, extra, dpi):
    mod = importlib.import_module(modname)
    _box_cell(monkeypatch, dpi)
    calls = []
    monkeypatch.setattr(
        mod, '_relaunch',
        lambda nodeid, **kw: calls.append((nodeid, kw)))
    test = getattr(mod.TestTypography(), test_name)
    request = SimpleNamespace(node=SimpleNamespace(nodeid='n::x'))
    kwargs = {'window': None, 'qapp': None, 'request': request}
    if 'monkeypatch' in test.__code__.co_varnames:
        kwargs['monkeypatch'] = monkeypatch
    if extra:
        kwargs['kind'] = extra[0]
    test(**kwargs)
    assert calls == [('n::x', {'dpi': dpi, 'dejavu': True})]


@pytest.mark.parametrize('dpi', _DPIS)
@pytest.mark.parametrize('modname', _DEFINERS)
def test_relaunch_writes_the_dpi_into_the_child_env(
        monkeypatch, modname, dpi):
    mod = importlib.import_module(modname)
    _box_cell(monkeypatch, 96)
    seen = []

    def _run(args, **kw):
        seen.append((args, kw['env']))
        # sketch_pattern's _relaunch also checks the child really ran.
        return SimpleNamespace(
            returncode=0, stdout='1 passed in 0.01s\n', stderr='')

    monkeypatch.setattr(mod.subprocess, 'run', _run)
    mod._relaunch('n::x', dpi=dpi, dejavu=True)
    assert len(seen) == 1
    args, env = seen[0]
    assert args[-1] == 'n::x' and args[1:3] == ['-m', 'pytest']
    assert env['QT_FONT_DPI'] == str(dpi)
    assert env['FONTCONFIG_FILE']
