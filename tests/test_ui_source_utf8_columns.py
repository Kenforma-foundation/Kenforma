"""Source rewrites splice at the right place after non-ASCII text.

``ast`` column offsets are UTF-8 byte offsets.  The three ``_abs_offset``
helpers in ``configuration_emit``, ``drawing_configuration`` and
``subassembly_emit`` used to add that byte column to a character count,
so a name such as ``'Straße'`` earlier on the line shifted the splice to
the right and wrote source that no longer parsed (or refused a valid
edit).  Each case below runs the real public rewrite and checks the
exact line it writes.
"""
from __future__ import annotations

import ast

import pytest

from kenforma.ui.configuration_emit import apply_rename, apply_switch
from kenforma.ui.drawing_configuration import apply_configuration
from kenforma.ui.picking import Refusal
from kenforma.ui.subassembly_emit import apply_set_flexible
from tests.test_drawing_configuration_emit import _SINGLE
from tests.test_ui_l15_configuration_rename_delete import _BODY
from tests.test_ui_subassembly_emit import ASSEMBLY

NAMES = ['Straße', 'Größe', 'é', '日本', '😀', 'Plain']
CONFIGS = ('Default', 'Thin')


def _ok(edit) -> str:
    assert not isinstance(edit, Refusal), getattr(edit, 'message', edit)
    ast.parse(edit.text)
    return edit.text


@pytest.mark.parametrize('name', NAMES)
def test_rename_non_ascii_configuration(name):
    source = (
        _BODY
        + f"part.add_configuration('{name}')\n"
        + f"part.configure('{name}', suppress=['Fillet1'])\n"
    )
    text = _ok(apply_rename(source, name, 'Slim'))
    assert text == (
        _BODY
        + "part.add_configuration('Slim')\n"
        + "part.configure('Slim', suppress=['Fillet1'])\n"
    )


@pytest.mark.parametrize('name', NAMES)
def test_rename_to_non_ascii_and_back_is_byte_identical(name):
    source = (
        _BODY
        + "part.add_configuration('Slim')\n"
        + "part.configure('Slim', suppress=['Fillet1'])\n"
    )
    there = _ok(apply_rename(source, 'Slim', name))
    assert f"part.add_configuration('{name}')" in there
    assert _ok(apply_rename(there, name, 'Slim')) == source


@pytest.mark.parametrize('name', NAMES)
def test_switch_rewrites_after_non_ascii_active_name(name):
    source = (
        _BODY
        + f"part.add_configuration('{name}')\n"
        + f"part.activate_configuration('{name}')\n"
    )
    text = _ok(apply_switch(source, 'Default'))
    assert text.endswith("part.activate_configuration('Default')\n")
    assert text.count('activate_configuration') == 1


def _drawing(path: str, keyword: str = '') -> str:
    return _SINGLE.replace(
        "'block.kenforma')", f"'{path}'{keyword})")


@pytest.mark.parametrize('name', NAMES)
def test_drawing_configuration_add_after_non_ascii_path(name):
    path = f'{name}.kenforma'
    text = _ok(apply_configuration(_drawing(path), 'Thin', names=CONFIGS))
    assert text == _drawing(path, ", configuration='Thin'")


@pytest.mark.parametrize('name', NAMES)
def test_drawing_configuration_replace_after_non_ascii_path(name):
    path = f'{name}.kenforma'
    source = _drawing(path, ", configuration='Thin'")
    text = _ok(apply_configuration(source, 'Default', names=CONFIGS))
    assert text == _drawing(path, ", configuration='Default'")


@pytest.mark.parametrize('name', NAMES)
def test_drawing_configuration_remove_after_non_ascii_path(name):
    path = f'{name}.kenforma'
    source = _drawing(path, ", configuration='Thin'")
    text = _ok(apply_configuration(source, None, names=CONFIGS))
    assert text == _drawing(path)


def _insert(path: str, tail: str = '') -> str:
    return (
        ASSEMBLY
        + f"assy.insert_assembly('{path}', name='child_1'{tail})\n"
    )


@pytest.mark.parametrize('name', NAMES)
@pytest.mark.parametrize(
    ('before', 'value', 'after'),
    [
        ('', True, ', flexible=True'),
        (', flexible=True', False, ''),
        (', flexible=False', True, ', flexible=True'),
    ],
    ids=['add', 'drop', 'flip'],
)
def test_set_flexible_after_non_ascii_path(name, before, value, after):
    path = f'{name}.kenforma'
    edit = apply_set_flexible(_insert(path, before), 'child_1', value)
    assert _ok(edit) == _insert(path, after)
