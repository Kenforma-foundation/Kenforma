"""
kenforma.ui.assembly_actions
============================
The right-click menu on a part in the assembly view, as plain Python.

No Qt import: this module decides *what* the menu offers for a given
``PartInstance`` and *what happens* when an entry is chosen. The widget
in ``assembly_view.py`` renders the entries and dispatches by key, so
the rules — which entries appear, which are enabled, what a toggle does
to the instance — are testable without a display.

Instance entries:

- **Move** — start the manipulator triad on this component. Placement
  is written with the shared span writer; this module only offers the
  row.
- **Hide / Show** — flip the kernel ``PartInstance.hidden`` flag on
  that one instance. Session only; F5 rebuilds the instances visible.
- **Isolate / Exit Isolate** — hide every other instance, then restore
  the pre-isolate visibility. The snapshot lives on
  :class:`VisibilitySession`, not in a file.
- **Transparent** — a checkable toggle on that one instance, so you can
  see through a casing to the parts it encloses. Drives the kernel's
  own ``PartInstance.set_transparency``; no new kernel API.
- **Open** — load that instance's ``.kenforma`` in the editor, which
  today means leaving the assembly, finding the file in a dialog, and
  opening it by hand.

Empty space offers Insert part… and Insert new part…
(:func:`empty_space_entries`). Exit Isolate is added there while an
isolate session is live, so a click that names no instance can still
bring everything back. The instance menu does not offer Insert.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from kenforma.ui.scratchpad import with_session_note
from typing import Optional

#: Alpha applied when an instance is switched to transparent. Matches
#: the value the docstring of ``PartInstance.set_transparency`` uses for
#: "mostly see-through" — enough to read the parts behind without
#: losing the shell's own silhouette.
DEFAULT_TRANSPARENT_ALPHA = 0.3

#: Fully opaque.
OPAQUE_ALPHA = 1.0

#: Alpha is a float the user can also set from a ``.kenforma``; compare
#: against opaque with a tolerance rather than ``== 1.0``.
_ALPHA_EPS = 1e-9

#: Entry keys. The widget dispatches on these, never on label text.
ACTION_MOVE = 'move_triad'
ACTION_HIDE = 'hide'
ACTION_ISOLATE = 'isolate'
ACTION_EXIT_ISOLATE = 'exit_isolate'
ACTION_TOGGLE_TRANSPARENCY = 'toggle_transparency'
ACTION_OPEN = 'open'
ACTION_INSERT_PART = 'insert_part'
ACTION_NEW_PART = 'new_part_in_context'
ACTION_FLEXIBLE = 'flexible'


@dataclass(frozen=True)
class MenuEntry:
    """One row of the context menu.

    ``checkable`` entries render with a checkmark reflecting ``checked``;
    a disabled entry still appears, with ``tooltip`` saying why, rather
    than vanishing and leaving the user wondering where it went.
    """

    key:       str
    label:     str
    enabled:   bool = True
    checkable: bool = False
    checked:   bool = False
    tooltip:   str = ''
    icon:      str = ''


# ── Reading an instance ───────────────────────────────────────────────────────

def alpha_of(instance) -> float:
    """This instance's alpha, defaulting to opaque."""
    try:
        return float(getattr(instance, 'transparency', OPAQUE_ALPHA))
    except (TypeError, ValueError):
        return OPAQUE_ALPHA


def is_transparent(instance) -> bool:
    """True when the instance is rendered see-through at all."""
    return alpha_of(instance) < OPAQUE_ALPHA - _ALPHA_EPS


def instance_source_path(instance) -> Optional[Path]:
    """The ``.kenforma`` this instance was loaded from, or None."""
    raw = getattr(instance, 'source_path', None)
    if not raw:
        return None
    try:
        return Path(raw)
    except (OSError, ValueError, TypeError):
        return None


def can_open(instance) -> bool:
    """True when Open has a file to give the editor."""
    path = instance_source_path(instance)
    if path is None:
        return False
    try:
        return path.is_file()
    except (OSError, ValueError):
        return False


def instance_label(instance) -> str:
    """Display name for an instance, falling back to its file stem."""
    name = getattr(instance, 'name', None)
    if name:
        return str(name)
    path = instance_source_path(instance)
    return path.stem if path is not None else 'instance'


def menu_text(text: str) -> str:
    """A name as menu-item text: a literal ``&`` is doubled.

    QMenu reads a single ``&`` as a mnemonic marker, so "Open R&D" would
    show as "Open RD" with D underlined. The doubled form shows as typed.
    """
    return str(text).replace('&', '&&')


def is_subassembly(instance) -> bool:
    """True when ``instance`` is a nested insert with ``set_flexible``."""
    return callable(getattr(instance, 'set_flexible', None))


def is_flexible(instance) -> bool:
    """True when a subassembly's child mates join the parent solve."""
    return bool(getattr(instance, 'flexible', False))


def find_assembly_instance(assembly, name: str):
    """Find a top-level or nested leaf/subassembly matching ``name`` (bare or qualified)."""
    if not name or assembly is None:
        return None
    bare_fallback = None
    leaf_tail = name.rsplit('.', 1)[-1] if '.' in name else name

    def _walk(asm, prefix: str):
        nonlocal bare_fallback
        for inst in getattr(asm, 'instances', ()) or ():
            raw = str(getattr(inst, 'name', '') or '')
            qual = (
                f'{prefix}.{raw}'
                if (prefix and raw and not raw.startswith(f'{prefix}.'))
                else raw
            )
            if raw == name or qual == name:
                return inst
            if bare_fallback is None and raw == leaf_tail:
                bare_fallback = inst
        for sub in getattr(asm, 'subassemblies', ()) or ():
            sname = str(getattr(sub, 'name', '') or '')
            squal = (
                f'{prefix}.{sname}'
                if (prefix and sname and not sname.startswith(f'{prefix}.'))
                else sname
            )
            if sname == name or squal == name:
                return sub
            child = getattr(sub, 'assembly', None)
            if child is not None:
                found = _walk(child, squal)
                if found is not None:
                    return found
        return None

    exact = _walk(assembly, '')
    return exact if exact is not None else bare_fallback


def collect_isolate_targets(assembly, keep) -> list:
    """Return the sibling/leaf collection that ``ACTION_ISOLATE`` hides around ``keep``."""
    if assembly is None:
        return []
    top_insts = list(getattr(assembly, 'instances', ()) or ())
    top_subs = list(getattr(assembly, 'subassemblies', ()) or ())
    top_all = top_insts + top_subs
    if any(item is keep for item in top_all):
        return top_all

    leaves: list = []

    def _walk_leaves(asm) -> None:
        for inst in getattr(asm, 'instances', ()) or ():
            if inst is not None and not bool(getattr(inst, 'suppressed', False)):
                leaves.append(inst)
        for sub in getattr(asm, 'subassemblies', ()) or ():
            if bool(getattr(sub, 'suppressed', False)):
                continue
            child = getattr(sub, 'assembly', None)
            if child is not None:
                _walk_leaves(child)

    _walk_leaves(assembly)
    return leaves if leaves else top_all


def is_hidden(instance) -> bool:
    """True when the viewport would not paint this instance as a hide.

    Matches the kernel hide hook: ``visible`` is False (the eye) or
    ``hidden`` is True (this menu). Transparency is a different action.
    """
    if getattr(instance, 'visible', True) is False:
        return True
    return bool(getattr(instance, 'hidden', False))


def set_hidden(instance, hidden: bool) -> bool:
    """Write the kernel hide flag. Returns the hidden state now in effect."""
    instance.hidden = bool(hidden)
    return is_hidden(instance)


def toggle_hide(instance) -> bool:
    """Flip Hide / Show on ``instance``. Returns True when it is now hidden."""
    return set_hidden(instance, not is_hidden(instance))


def hide_message(instance) -> str:
    """Status-bar line for Hide / Show.

    Session only — there is no file form for instance hide yet, the
    same rule as a reference-plane eye toggle.
    """
    label = instance_label(instance)
    state = f'{label} is now hidden' if is_hidden(instance) else f'{label} is now shown'
    return with_session_note(state) + '.'


class VisibilitySession:
    """Pre-isolate visibility snapshot. Scratchpad — not a file format.

    The first :meth:`isolate` records each instance's hidden flag.
    Later isolates keep that snapshot and only change who is shown.
    :meth:`exit_isolate` writes the snapshot back. Show during Isolate
    is allowed (a peek); Exit Isolate still restores the snapshot.
    ``F5`` builds new instances, so the assembly view clears this
    session on load.
    """

    def __init__(self) -> None:
        self._snapshot: Optional[tuple] = None

    @property
    def isolating(self) -> bool:
        return self._snapshot is not None

    def clear(self) -> None:
        self._snapshot = None

    def isolate(self, keep, instances) -> None:
        """Hide every instance except ``keep``. Snapshot once."""
        instances = tuple(instances)
        if self._snapshot is None:
            self._snapshot = tuple(
                (inst, is_hidden(inst)) for inst in instances)
        for inst in instances:
            set_hidden(inst, inst is not keep)

    def exit_isolate(self) -> None:
        """Restore the pre-isolate hidden flags and end the session."""
        if self._snapshot is None:
            return
        for inst, hidden in self._snapshot:
            set_hidden(inst, hidden)
        self._snapshot = None


def isolate_message(instance) -> str:
    """Status-bar line after Isolate."""
    return with_session_note(
        f'{instance_label(instance)} isolated') + '.'


def exit_isolate_message() -> str:
    """Status-bar line after Exit Isolate."""
    return with_session_note('Visibility restored') + '.'


def visibility_entries(*, hidden: bool, isolating: bool) -> list[MenuEntry]:
    """Hide / Show and Isolate / Exit Isolate, from flags only.

    The viewport menu and the assembly tree both call this so the
    two cannot drift on label or key. Flags rather than an instance
    so :class:`~kenforma.ui.context_menu.MenuState` stays a bag of
    booleans.
    """
    if hidden:
        hide = MenuEntry(
            key=ACTION_HIDE,
            label='Show',
            tooltip='Show this instance in the viewport',
        )
    else:
        hide = MenuEntry(
            key=ACTION_HIDE,
            label='Hide',
            tooltip='Hide this instance in the viewport',
        )
    if isolating:
        isolate = MenuEntry(
            key=ACTION_EXIT_ISOLATE,
            label='Exit Isolate',
            tooltip='Restore visibility from before Isolate',
        )
    else:
        isolate = MenuEntry(
            key=ACTION_ISOLATE,
            label='Isolate',
            tooltip='Hide every other instance',
        )
    return [hide, isolate]


# ── Building the menu ─────────────────────────────────────────────────────────

def context_menu_entries(instance, *, isolating: bool = False) -> list[MenuEntry]:
    """The entries to show for a right click on ``instance``.

    An empty list for None — the instance menu is only for a part
    row. Empty space uses :func:`empty_space_entries`.
    """
    if instance is None:
        return []

    path = instance_source_path(instance)
    openable = can_open(instance)
    if openable:
        open_tooltip = str(path)
    elif path is None:
        open_tooltip = 'This instance has no source file recorded.'
    else:
        open_tooltip = f'{path} is missing — it may have been moved or deleted.'

    label = instance_label(instance)
    rows = [
        MenuEntry(
            key=ACTION_MOVE,
            label='Move',
            tooltip=f'Move {label} with the triad',
        ),
        *visibility_entries(
            hidden=is_hidden(instance), isolating=isolating),
        MenuEntry(
            key=ACTION_TOGGLE_TRANSPARENCY,
            label='Transparent',
            checkable=True,
            checked=is_transparent(instance),
            tooltip=(f'Show {label} see-through so you '
                     f'can inspect what it encloses'),
        ),
    ]
    if is_subassembly(instance):
        rows.append(MenuEntry(
            key=ACTION_FLEXIBLE,
            label='Flexible',
            checkable=True,
            checked=is_flexible(instance),
            tooltip=(
                f'Join {label} child mates to the parent solve'
                if not is_flexible(instance)
                else f'Freeze {label} child poses (6 DOF)'),
        ))
    rows.append(MenuEntry(
        key=ACTION_OPEN,
        label=f'Open {menu_text(label)}',
        enabled=openable,
        tooltip=open_tooltip,
    ))
    return rows


def empty_space_entries(*, new_part_built: bool = False,
                        insert_enabled: bool = False,
                        insert_reason: str = '',
                        new_part_enabled: Optional[bool] = None,
                        new_part_reason: str = '',
                        isolating: bool = False) -> list[MenuEntry]:
    """The two insert rows for a right-click on empty tree space.

    Fail closed: Insert part… is disabled until the window passes
    the ``insert_gate`` result. An unsaved assembly uses the same
    sentence as File and Ctrl+K.
    """
    from kenforma.ui.insert_part import (
        ACTION_INSERT_PART as INSERT_KEY,
        ACTION_NEW_PART as NEW_KEY,
        ICON_INSERT, ICON_NEW_PART, INSERT_TITLE, NEW_PART_NOT_BUILT,
        NEW_PART_TITLE, UNSAVED_ASSEMBLY,
    )

    if insert_enabled:
        insert_tip = insert_reason or 'Insert an existing .kenforma part'
    else:
        insert_tip = insert_reason or UNSAVED_ASSEMBLY
    enabled = new_part_built if new_part_enabled is None else new_part_enabled
    if enabled:
        new_tip = new_part_reason or ''
    else:
        new_tip = new_part_reason or NEW_PART_NOT_BUILT
    rows = []
    if isolating:
        rows.append(MenuEntry(
            key=ACTION_EXIT_ISOLATE,
            label='Exit Isolate',
            tooltip='Restore visibility from before Isolate',
        ))
    rows.extend([
        MenuEntry(
            key=INSERT_KEY,
            label=INSERT_TITLE,
            enabled=insert_enabled,
            tooltip=insert_tip,
            icon=ICON_INSERT,
        ),
        MenuEntry(
            key=NEW_KEY,
            label=NEW_PART_TITLE,
            enabled=enabled,
            tooltip=new_tip,
            icon=ICON_NEW_PART,
        ),
    ])
    return rows


# ── Acting on a choice ────────────────────────────────────────────────────────

def toggle_transparency(
    instance,
    *,
    alpha: float = DEFAULT_TRANSPARENT_ALPHA,
) -> float:
    """Flip the instance between transparent and opaque.

    Goes through the kernel's ``PartInstance.set_transparency`` when the
    instance has it, so the kernel's range validation applies and a bad
    alpha raises ``ValueError`` here rather than producing a silently
    broken render.

    Returns the alpha now in effect.
    """
    target = OPAQUE_ALPHA if is_transparent(instance) else alpha
    setter = getattr(instance, 'set_transparency', None)
    if callable(setter):
        setter(target)
    else:
        instance.transparency = target
    return alpha_of(instance)


def transparency_message(instance) -> str:
    """Status-bar line describing the instance's current state.

    Carries the scratchpad note: the alpha lives on the running
    assembly, and F5 rebuilds the instances opaque. The wording is
    shared with the other two panels that change something the source
    file does not know about -- see kenforma.ui.scratchpad.
    """
    label = instance_label(instance)
    if is_transparent(instance):
        state = f'{label} is now transparent (alpha {alpha_of(instance):.2g})'
    else:
        state = f'{label} is now opaque'
    return with_session_note(
        state, 'write set_transparency(...) into the file to keep it') + '.'


def open_message(instance) -> str:
    """Status-bar line for the Open action."""
    path = instance_source_path(instance)
    if path is None:
        return f'{instance_label(instance)} has no source file to open.'
    return f'Opening {path.name}'
