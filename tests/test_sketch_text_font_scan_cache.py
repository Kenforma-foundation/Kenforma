"""
tests/test_sketch_text_font_scan_cache.py
=========================================
#3651: the system font scan for ``sk.text(font=...)`` walked every
``.ttf``/``.otf`` under the OS font dirs on each ``resolve_font`` that
missed the bundled faces. ``system_catalog`` and ``_system_font_files``
now cache that walk.

Plain tier, no OCC.
"""

from __future__ import annotations

import os

from kenforma.sketch import _font_outlines as fo


def _clear_scan_caches():
    for fn in (fo.system_catalog, fo._system_font_files):
        clear = getattr(fn, 'cache_clear', None)
        if clear is not None:
            clear()


def test_system_catalog_is_cached():
    assert hasattr(fo.system_catalog, 'cache_clear')
    assert hasattr(fo._system_font_files, 'cache_clear')


def test_system_font_scan_walks_once(monkeypatch):
    _clear_scan_caches()
    walks = []
    real_walk = os.walk

    def counting_walk(root, *args, **kwargs):
        walks.append(root)
        return real_walk(root, *args, **kwargs)

    monkeypatch.setattr(os, 'walk', counting_walk)
    first = fo.system_catalog()
    n_walks = len(walks)
    assert n_walks >= 1
    second = fo.system_catalog()
    assert len(walks) == n_walks
    assert second is first
    third = fo._system_font_files()
    assert len(walks) == n_walks
    assert third is fo._system_font_files()


def test_cache_clear_rescans(monkeypatch):
    _clear_scan_caches()
    walks = []
    real_walk = os.walk

    def counting_walk(root, *args, **kwargs):
        walks.append(root)
        return real_walk(root, *args, **kwargs)

    monkeypatch.setattr(os, 'walk', counting_walk)
    fo.system_catalog()
    n_first = len(walks)
    assert n_first >= 1
    _clear_scan_caches()
    fo.system_catalog()
    assert len(walks) == 2 * n_first


def test_bundled_resolve_does_not_walk_the_system_catalog(monkeypatch):
    _clear_scan_caches()
    walks = []
    real_walk = os.walk

    def counting_walk(root, *args, **kwargs):
        walks.append(root)
        return real_walk(root, *args, **kwargs)

    monkeypatch.setattr(os, 'walk', counting_walk)
    ident = fo.resolve_font('DejaVu Sans')
    assert 'kenforma/sketch/fonts' in ident.path.replace('\\', '/')
    assert walks == []
