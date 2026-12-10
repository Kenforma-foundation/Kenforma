"""
kenforma.ui.scratchpad
======================
One phrase for "this change lives until the next run".

Three panels let you change something that is not written to the source
file -- a face alias, an instance's transparency or Hide / Isolate, a
reference plane's visibility -- and each used to say so in its own
words, or not at all.
Andrew's round-seven decision is that the scratchpad model stays, so
the UI has to be consistent about it: the same wording everywhere,
because the user is learning one rule, not three.

The rule: **anything you change in a panel is gone on the next run.**
``F5`` re-executes the source file and builds a fresh Part or Assembly,
and the fresh objects know nothing about what you clicked.

Two things deliberately do *not* use this wording, because they do
survive a run: feature suppression and the rollback bar. The feature
tree re-applies both by feature name after the rerun they trigger --
without that, the toggle would undo itself.

No Qt here, so the strings are testable on the cloud tier.
"""

from __future__ import annotations

# The words themselves, in one place. Kept short: these land in a status
# bar next to the message they qualify, not on a line of their own.
SESSION_ONLY = 'session only'
RESETS = 'resets on the next run (F5)'


def session_only(fix: str = '') -> str:
    """The note for a change that will not survive a run.

    ``fix``, when given, says what to write into the source file to make
    the change permanent -- the only genuinely useful thing to tell
    someone who wanted it to stick.

    >>> session_only()
    'session only, resets on the next run (F5)'
    >>> session_only('write part.rename_face(...) into the file to keep it')
    'session only, resets on the next run (F5); write part.rename_face(...) into the file to keep it'
    """
    base = f'{SESSION_ONLY}, {RESETS}'
    return f'{base}; {fix}' if fix else base


def with_session_note(message: str, fix: str = '') -> str:
    """``message`` with the scratchpad note appended after a dash.

    A dash rather than brackets, because every one of these messages
    already ends in a parenthesised value -- an alpha, a face id -- and
    nesting a second pair inside the first reads as a typo.

    >>> with_session_note('XY plane hidden')
    'XY plane hidden — session only, resets on the next run (F5)'
    """
    return f'{message} — {session_only(fix)}'


def eye_tooltip(visible: bool, *, session: bool = True) -> str:
    """Tooltip for a visibility eye button.

    ``session=False`` is for anything whose state is restored after a
    rerun; nothing uses it yet, and it exists so that adding such a
    control does not mean copying the wrong tooltip.
    """
    action = 'Visible — click to hide' if visible else 'Hidden — click to show'
    return f'{action} ({SESSION_ONLY})' if session else action
