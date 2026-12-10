"""
tests/test_assembly_actions.py
==============================
Pure-Python tests for the assembly view's right-click menu.

No PyQt6 import. ``kenforma.ui.assembly_actions`` decides which entries
appear, which are enabled, and what a toggle does to a ``PartInstance``;
the widget only renders and dispatches. Instances here are real
``PartInstance`` objects, so the transparency toggle is exercised
against the kernel's own ``set_transparency`` and its validation.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.assembly import PartInstance
from kenforma.ui.assembly_actions import (
    ACTION_EXIT_ISOLATE,
    ACTION_FLEXIBLE,
    ACTION_HIDE,
    ACTION_ISOLATE,
    ACTION_MOVE,
    ACTION_OPEN,
    ACTION_TOGGLE_TRANSPARENCY,
    DEFAULT_TRANSPARENT_ALPHA,
    OPAQUE_ALPHA,
    MenuEntry,
    VisibilitySession,
    alpha_of,
    can_open,
    context_menu_entries,
    empty_space_entries,
    exit_isolate_message,
    hide_message,
    instance_label,
    instance_source_path,
    is_flexible,
    is_hidden,
    is_subassembly,
    is_transparent,
    isolate_message,
    open_message,
    set_hidden,
    toggle_hide,
    toggle_transparency,
    transparency_message,
    visibility_entries,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def source_file(tmp_path):
    p = tmp_path / 'bracket.kenforma'
    p.write_text('# Classification: UNCONTROLLED\n', encoding='utf-8')
    return p


@pytest.fixture
def instance(source_file):
    return PartInstance(name='bracket_1', source_path=source_file,
                        part=None, units=None)


@pytest.fixture
def orphan(tmp_path):
    """An instance whose source file is gone — a moved or deleted part."""
    return PartInstance(name='ghost_1', source_path=tmp_path / 'gone.kenforma',
                        part=None, units=None)


def _entry(entries, key) -> MenuEntry:
    return next(e for e in entries if e.key == key)


# ── Reading an instance ───────────────────────────────────────────────────────

class TestReadingAnInstance:

    def test_a_fresh_instance_is_opaque(self, instance):
        assert alpha_of(instance) == OPAQUE_ALPHA
        assert not is_transparent(instance)

    def test_a_lowered_alpha_reads_as_transparent(self, instance):
        instance.set_transparency(0.4)
        assert is_transparent(instance)
        assert alpha_of(instance) == pytest.approx(0.4)

    def test_alpha_zero_is_transparent(self, instance):
        instance.set_transparency(0.0)
        assert is_transparent(instance)

    def test_alpha_exactly_one_is_opaque(self, instance):
        instance.set_transparency(1.0)
        assert not is_transparent(instance)

    def test_a_missing_transparency_attribute_reads_opaque(self):
        class Bare:
            pass
        assert alpha_of(Bare()) == OPAQUE_ALPHA
        assert not is_transparent(Bare())

    def test_a_non_numeric_transparency_reads_opaque(self):
        class Odd:
            transparency = 'very'
        assert alpha_of(Odd()) == OPAQUE_ALPHA

    def test_source_path_comes_back_as_a_path(self, instance, source_file):
        assert instance_source_path(instance) == Path(source_file)

    def test_no_source_path_yields_none(self):
        class Bare:
            pass
        assert instance_source_path(Bare()) is None

    def test_label_prefers_the_instance_name(self, instance):
        assert instance_label(instance) == 'bracket_1'

    def test_label_falls_back_to_the_file_stem(self, source_file):
        inst = PartInstance(name='', source_path=source_file,
                            part=None, units=None)
        assert instance_label(inst) == 'bracket'


class TestCanOpen:

    def test_an_existing_source_can_be_opened(self, instance):
        assert can_open(instance)

    def test_a_missing_source_cannot(self, orphan):
        assert not can_open(orphan)

    def test_a_directory_is_not_openable(self, tmp_path):
        inst = PartInstance(name='d', source_path=tmp_path,
                            part=None, units=None)
        assert not can_open(inst)

    def test_no_source_at_all_cannot(self):
        class Bare:
            pass
        assert not can_open(Bare())


# ── The menu ──────────────────────────────────────────────────────────────────

class TestMenuEntries:

    def test_right_clicking_nothing_offers_no_menu(self):
        assert context_menu_entries(None) == []

    def test_both_entries_are_offered(self, instance):
        keys = [e.key for e in context_menu_entries(instance)]
        assert keys == [
            ACTION_MOVE, ACTION_HIDE, ACTION_ISOLATE,
            ACTION_TOGGLE_TRANSPARENCY, ACTION_OPEN]
        assert ACTION_FLEXIBLE not in keys

    def test_a_subassembly_offers_checkable_flexible(self, source_file):
        class Sub:
            name = 'slide_1'
            source_path = source_file
            flexible = False

            def set_flexible(self, value):
                self.flexible = bool(value)
                return self

        sub = Sub()
        assert is_subassembly(sub)
        assert not is_flexible(sub)
        keys = [e.key for e in context_menu_entries(sub)]
        assert ACTION_FLEXIBLE in keys
        row = _entry(context_menu_entries(sub), ACTION_FLEXIBLE)
        assert row.checkable is True
        assert row.checked is False
        sub.flexible = True
        row = _entry(context_menu_entries(sub), ACTION_FLEXIBLE)
        assert row.checked is True

    def test_transparency_is_a_checkable_toggle(self, instance):
        entry = _entry(context_menu_entries(instance),
                       ACTION_TOGGLE_TRANSPARENCY)
        assert entry.checkable
        assert entry.enabled

    def test_the_toggle_is_unchecked_for_an_opaque_instance(self, instance):
        entry = _entry(context_menu_entries(instance),
                       ACTION_TOGGLE_TRANSPARENCY)
        assert not entry.checked

    def test_the_toggle_is_checked_for_a_transparent_instance(self, instance):
        instance.set_transparency(0.3)
        entry = _entry(context_menu_entries(instance),
                       ACTION_TOGGLE_TRANSPARENCY)
        assert entry.checked

    def test_open_names_the_instance(self, instance):
        entry = _entry(context_menu_entries(instance), ACTION_OPEN)
        assert entry.label == 'Open bracket_1'

    def test_open_is_enabled_and_tooltipped_with_the_path(
            self, instance, source_file):
        entry = _entry(context_menu_entries(instance), ACTION_OPEN)
        assert entry.enabled
        assert entry.tooltip == str(source_file)

    def test_open_is_disabled_but_still_shown_when_the_file_is_gone(self, orphan):
        """Hiding it would leave the user wondering where it went; the
        tooltip says why instead."""
        entry = _entry(context_menu_entries(orphan), ACTION_OPEN)
        assert not entry.enabled
        assert 'missing' in entry.tooltip

    def test_open_explains_a_missing_source_record(self):
        class Bare:
            name = 'x'
        entry = _entry(context_menu_entries(Bare()), ACTION_OPEN)
        assert not entry.enabled
        assert 'no source file' in entry.tooltip

    def test_the_toggle_is_offered_even_for_an_orphan(self, orphan):
        """Transparency is about rendering, not about the file."""
        entry = _entry(context_menu_entries(orphan),
                       ACTION_TOGGLE_TRANSPARENCY)
        assert entry.enabled


# ── Toggling ──────────────────────────────────────────────────────────────────

class TestToggleTransparency:

    def test_an_opaque_instance_becomes_transparent(self, instance):
        alpha = toggle_transparency(instance)
        assert alpha == pytest.approx(DEFAULT_TRANSPARENT_ALPHA)
        assert is_transparent(instance)

    def test_a_transparent_instance_becomes_opaque(self, instance):
        toggle_transparency(instance)
        alpha = toggle_transparency(instance)
        assert alpha == OPAQUE_ALPHA
        assert not is_transparent(instance)

    def test_toggling_twice_returns_to_the_start(self, instance):
        before = alpha_of(instance)
        toggle_transparency(instance)
        toggle_transparency(instance)
        assert alpha_of(instance) == before

    def test_a_custom_alpha_is_honoured(self, instance):
        assert toggle_transparency(instance, alpha=0.75) == pytest.approx(0.75)

    def test_an_instance_transparent_from_the_kenforma_toggles_to_opaque(
            self, instance):
        """A .kenforma can declare set_transparency(0.2); the first
        right-click should make it opaque, not re-apply the default."""
        instance.set_transparency(0.2)
        assert toggle_transparency(instance) == OPAQUE_ALPHA

    def test_it_goes_through_the_kernel_setter(self, instance):
        """So the kernel's range validation applies rather than being
        bypassed by a direct attribute write."""
        seen = []
        original = instance.set_transparency

        def spy(alpha):
            seen.append(alpha)
            return original(alpha)
        instance.set_transparency = spy
        toggle_transparency(instance)
        assert seen == [DEFAULT_TRANSPARENT_ALPHA]

    def test_an_out_of_range_alpha_raises_from_the_kernel(self, instance):
        with pytest.raises(ValueError):
            toggle_transparency(instance, alpha=1.5)

    def test_an_object_without_the_setter_still_toggles(self):
        """Duck-typed instances (older assemblies, test doubles) fall back
        to the attribute."""
        class Bare:
            transparency = 1.0
        bare = Bare()
        toggle_transparency(bare)
        assert bare.transparency == pytest.approx(DEFAULT_TRANSPARENT_ALPHA)


# ── Status messages ───────────────────────────────────────────────────────────

class TestMessages:

    def test_transparency_message_names_the_instance_and_state(self, instance):
        toggle_transparency(instance)
        message = transparency_message(instance)
        assert 'bracket_1' in message and 'transparent' in message

    def test_transparency_message_for_opaque(self, instance):
        assert 'opaque' in transparency_message(instance)

    def test_open_message_names_the_file(self, instance):
        assert 'bracket.kenforma' in open_message(instance)

    def test_open_message_without_a_source(self):
        class Bare:
            name = 'ghost'
        assert 'no source file' in open_message(Bare())


# ── Hide / Isolate pins ───────────────────────────────────────────────────────

class TestHideShow:

    def test_a_fresh_instance_is_shown(self, instance):
        assert not is_hidden(instance)

    def test_hide_then_show_restores_visibility(self, instance):
        assert toggle_hide(instance) is True
        assert is_hidden(instance)
        assert toggle_hide(instance) is False
        assert not is_hidden(instance)

    def test_set_hidden_writes_the_kernel_flag(self, instance):
        set_hidden(instance, True)
        assert instance.hidden is True
        set_hidden(instance, False)
        assert instance.hidden is False

    def test_the_menu_says_hide_when_shown(self, instance):
        entry = _entry(context_menu_entries(instance), ACTION_HIDE)
        assert entry.label == 'Hide'

    def test_the_menu_says_show_when_hidden(self, instance):
        set_hidden(instance, True)
        entry = _entry(context_menu_entries(instance), ACTION_HIDE)
        assert entry.label == 'Show'

    def test_hide_message_names_the_instance(self, instance):
        toggle_hide(instance)
        message = hide_message(instance)
        assert 'bracket_1' in message and 'hidden' in message
        assert 'session only' in message


class TestIsolate:

    def test_isolate_hides_the_others(self, instance, orphan):
        session = VisibilitySession()
        session.isolate(instance, (instance, orphan))
        assert session.isolating
        assert not is_hidden(instance)
        assert is_hidden(orphan)

    def test_exit_isolate_restores_visibility(self, instance, orphan):
        set_hidden(orphan, True)
        session = VisibilitySession()
        session.isolate(instance, (instance, orphan))
        session.exit_isolate()
        assert not session.isolating
        assert not is_hidden(instance)
        assert is_hidden(orphan)

    def test_exit_isolate_restores_a_hide_that_was_already_on(
            self, instance, orphan):
        """The snapshot is the pre-isolate flags, not 'everything shown'."""
        set_hidden(orphan, True)
        session = VisibilitySession()
        session.isolate(orphan, (instance, orphan))
        assert is_hidden(instance)
        assert not is_hidden(orphan)
        session.exit_isolate()
        assert not is_hidden(instance)
        assert is_hidden(orphan)

    def test_a_second_isolate_keeps_the_original_snapshot(
            self, instance, orphan):
        session = VisibilitySession()
        session.isolate(instance, (instance, orphan))
        session.isolate(orphan, (instance, orphan))
        assert is_hidden(instance)
        assert not is_hidden(orphan)
        session.exit_isolate()
        assert not is_hidden(instance)
        assert not is_hidden(orphan)

    def test_the_menu_offers_isolate_until_the_session_is_live(self, instance):
        keys = [e.key for e in context_menu_entries(instance)]
        assert ACTION_ISOLATE in keys
        assert ACTION_EXIT_ISOLATE not in keys
        keys = [e.key for e in context_menu_entries(instance, isolating=True)]
        assert ACTION_EXIT_ISOLATE in keys
        assert ACTION_ISOLATE not in keys

    def test_empty_space_offers_exit_isolate_only_while_isolating(self):
        keys = [e.key for e in empty_space_entries()]
        assert ACTION_EXIT_ISOLATE not in keys
        keys = [e.key for e in empty_space_entries(isolating=True)]
        assert keys[0] == ACTION_EXIT_ISOLATE

    def test_visibility_entries_match_the_flags(self):
        shown = visibility_entries(hidden=False, isolating=False)
        assert [e.key for e in shown] == [ACTION_HIDE, ACTION_ISOLATE]
        assert shown[0].label == 'Hide'
        hidden = visibility_entries(hidden=True, isolating=True)
        assert [e.key for e in hidden] == [ACTION_HIDE, ACTION_EXIT_ISOLATE]
        assert hidden[0].label == 'Show'

    def test_isolate_message_is_session_only(self, instance):
        assert 'isolated' in isolate_message(instance)
        assert 'session only' in isolate_message(instance)
        assert 'restored' in exit_isolate_message()
        assert 'session only' in exit_isolate_message()

    def test_show_during_isolate_is_a_peek(self, instance, orphan):
        """Show is allowed while isolated; Exit Isolate still restores."""
        session = VisibilitySession()
        session.isolate(instance, (instance, orphan))
        set_hidden(orphan, False)
        assert not is_hidden(orphan)
        session.exit_isolate()
        assert not is_hidden(instance)
        assert not is_hidden(orphan)

    def test_viewport_hide_acts_on_the_menu_target(self):
        """RMB names the instance; Hide / Isolate must not use selection."""
        text = Path(__file__).resolve().parents[1].joinpath(
            'kenforma/ui/mainwindow.py').read_text(encoding='utf-8')
        after = text.split('elif key in (ACTION_HIDE, ACTION_ISOLATE):', 1)[1]
        block = after.split('elif key in', 1)[0]
        assert '_move_instance(target)' in block
        assert '_selected_instance()' not in block
        state_fn = text.split('def _menu_state_for(self, target):', 1)[1]
        state_fn = state_fn.split('def ', 1)[0]
        assert 'instance_hidden=is_hidden(inst)' in state_fn
        assert '_instance_named(name)' in state_fn
