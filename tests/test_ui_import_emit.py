"""
tests/test_ui_import_emit.py
============================
Writing ``part.import_step(..., s1_naming=2)`` into the source.

New imports take v2 only because the writer emits
``s1_naming=S1_NAMING_CURRENT``. The API default is v1. Pure
Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.geometry.step_import import S1_NAMING_CURRENT
from kenforma.ui.import_emit import apply_import, call_text
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


PART = '''\
from kenforma.part import Part

part = Part(name='housing')
'''


def _edit(source=PART, path='vendor/housing.step', name='Housing'):
    got = apply_import(source, path, name=name)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_import_step_with_current_naming(self):
        got = _edit()
        assert (
            "part.import_step('vendor/housing.step', "
            f"name='Housing', s1_naming={S1_NAMING_CURRENT})"
        ) in got.text
        assert f's1_naming={S1_NAMING_CURRENT}' in got.summary

    def test_call_text_stamps_current(self):
        text = call_text('part', 'vendor/box.stp', name='Imported')
        assert text == (
            "part.import_step('vendor/box.stp', "
            f"name='Imported', s1_naming={S1_NAMING_CURRENT})"
        )

    def test_it_sits_after_the_part_assignment(self):
        got = _edit()
        assert got.text.index('part = Part') < got.text.index(
            'part.import_step(')

    def test_it_refuses_a_file_with_no_part(self):
        got = apply_import('x = 1\n', 'vendor/box.step')
        assert isinstance(got, Refusal)

    def test_it_refuses_an_empty_path(self):
        got = apply_import(PART, '')
        assert isinstance(got, Refusal)
