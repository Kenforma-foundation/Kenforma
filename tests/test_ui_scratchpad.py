"""
tests/test_ui_scratchpad.py
===========================
The one wording for "this change is gone on the next run".

Three panels change something the source file does not know about --
a face alias, an instance's transparency, a reference plane's
visibility -- and Andrew's round-seven decision is that all three keep
the scratchpad model and say so consistently. Consistently is the part
a test can hold: the user is learning one rule, and three different
phrasings read as three different rules.

No Qt. The strings live in ``kenforma.ui.scratchpad`` precisely so the
cloud python jobs can check them; the panels that show them are covered
on the display tier.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from kenforma.ui.scratchpad import (
    RESETS,
    SESSION_ONLY,
    eye_tooltip,
    session_only,
    with_session_note,
)

UI_DIR = Path(__file__).parent.parent / 'kenforma' / 'ui'


# ── The phrases ───────────────────────────────────────────────────────────────

class TestTheNote:

    def test_it_names_the_key_that_resets_it(self):
        """'the next run' means nothing to someone who has not found F5."""
        assert 'F5' in session_only()

    def test_it_says_the_change_is_temporary(self):
        assert SESSION_ONLY in session_only()
        assert RESETS in session_only()

    def test_a_fix_is_appended_not_substituted(self):
        note = session_only('write it into the file')
        assert RESETS in note
        assert 'write it into the file' in note

    def test_the_fix_is_separated_from_the_note(self):
        """Two clauses, one line: the reader has to see where the
        advice starts."""
        assert '; write it into the file' in session_only(
            'write it into the file')

    def test_no_fix_leaves_no_dangling_punctuation(self):
        assert not session_only().endswith(';')
        assert not session_only().endswith(' ')


class TestAppendingItToAMessage:

    def test_the_message_comes_first(self):
        assert with_session_note('Renamed x').startswith('Renamed x')

    def test_it_does_not_nest_brackets(self):
        """Every one of these messages already ends in a parenthesised
        value -- an alpha, a face id. A second pair around the note
        reads as a typo, so the note is joined with a dash."""
        message = with_session_note('now transparent (alpha 0.3)')
        assert message.count('(alpha 0.3)') == 1
        # The note is joined on, not wrapped: no second bracket opens
        # around it. ('(F5)' inside the note is its own pair.)
        assert f'({SESSION_ONLY}' not in message

    def test_the_note_is_the_shared_one(self):
        assert session_only() in with_session_note('x')


class TestTheEyeTooltip:

    def test_visible_says_what_a_click_does(self):
        assert 'click to hide' in eye_tooltip(True)

    def test_hidden_says_what_a_click_does(self):
        assert 'click to show' in eye_tooltip(False)

    @pytest.mark.parametrize('visible', [True, False])
    def test_it_marks_the_state_as_per_session(self, visible):
        assert SESSION_ONLY in eye_tooltip(visible)

    @pytest.mark.parametrize('visible', [True, False])
    def test_state_that_survives_a_run_says_nothing(self, visible):
        """Sketch visibility persists with the document, so the
        feature-tree eye must not claim to reset on F5."""
        assert SESSION_ONLY not in eye_tooltip(visible, session=False)


# ── The panels that show it ───────────────────────────────────────────────────

class TestTransparencyUsesIt:
    """``assembly_actions`` is Qt-free, so its message is checked here."""

    class Instance:
        def __init__(self, alpha):
            self.name = 'casing'
            self.transparency = alpha

    def test_going_transparent_carries_the_note(self):
        from kenforma.ui.assembly_actions import transparency_message
        assert session_only() in transparency_message(self.Instance(0.3))

    def test_going_opaque_carries_the_note(self):
        """Toggling back is scratchpad state too: the file may well say
        transparent, and the next run will honour the file."""
        from kenforma.ui.assembly_actions import transparency_message
        assert session_only() in transparency_message(self.Instance(1.0))

    def test_it_still_says_what_happened(self):
        from kenforma.ui.assembly_actions import transparency_message
        message = transparency_message(self.Instance(0.3))
        assert 'casing' in message and 'transparent' in message
        assert 'alpha 0.3' in message

    def test_it_names_the_call_that_makes_it_stick(self):
        from kenforma.ui.assembly_actions import transparency_message
        assert 'set_transparency' in transparency_message(self.Instance(0.3))


class TestHideIsolateUsesIt:

    class Instance:
        def __init__(self, hidden=False):
            self.name = 'rotor'
            self.hidden = hidden

    def test_hide_carries_the_note(self):
        from kenforma.ui.assembly_actions import hide_message
        assert session_only() in hide_message(self.Instance(True))

    def test_isolate_carries_the_note(self):
        from kenforma.ui.assembly_actions import (
            exit_isolate_message, isolate_message,
        )
        assert session_only() in isolate_message(self.Instance())
        assert session_only() in exit_isolate_message()


# ── Nothing bypasses the module ───────────────────────────────────────────────

class TestNoPanelInventsItsOwnWording:
    """The consistency this file exists for, checked against the source.

    A panel that hard-codes its own version of the note would pass every
    test above while telling the user a fourth thing.
    """

    # The phrasings that were in the tree before the wording was
    # shared, plus the obvious near-misses.
    STALE = [
        'session only —',
        'Visible — click to hide\'',
        'Hidden — click to show\'',
        'lives on the in-memory',
        'until the next run',
    ]

    def _sources(self):
        return [p for p in UI_DIR.rglob('*.py')
                if 'gl' not in p.relative_to(UI_DIR).parts
                and p.name != 'scratchpad.py']

    @pytest.mark.parametrize('phrase', STALE)
    def test_the_phrase_is_gone(self, phrase):
        offenders = [str(p) for p in self._sources()
                     if phrase in p.read_text(encoding='utf-8')]
        assert offenders == [], (
            f'{phrase!r} is written out instead of coming from '
            f'kenforma.ui.scratchpad: {offenders}')

    def test_every_panel_that_needs_it_imports_it(self):
        """Named faces, assembly transparency, plane visibility."""
        want = {
            'named_face_panel.py',
            'assembly_actions.py',
            'feature_tree.py',
        }
        importers = set()
        for path in self._sources():
            tree = ast.parse(path.read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if (isinstance(node, ast.ImportFrom)
                        and node.module == 'kenforma.ui.scratchpad'):
                    importers.add(path.name)
        assert want <= importers, want - importers
