"""
kenforma.ui.named_face_hud
==========================
Named-face HUD — hover badge, one-key insert, guided rename.

Seat 5 UX bet #5. Digest §5.2 rank 5, §3 named faces as product
nouns, Decision D1 / U1 named-face story. Hover names the face
(``Pad.top``); a click still reports (U1: report ≠ emit); ``I``
inserts the id into the editor or the active field. A mate (or
any name-requiring op) on an unnamed face is a structured refuse
that teaches ``rename_face``, not a silent no-op.

No Qt. The window and the viewport paint what this module names.
Decision 5 pins the behaviour strings here so tests do not need a
display.

What this slice is
------------------
* A concise hover badge for a named face identifier.
* One-key insert of that name (viewport-scoped ``I``).
* Structured unnamed-face refuse + guided ``rename_face`` snippet.

What this slice is not
----------------------
* Auto-naming ML / CADFS (parked).
* A rewrite of ``ui/gl/`` picking — call ``pick_face_at``.
* DualBrep / Sync clone / sheet-metal ribbons / chat-exec AI.
* sip.delete (disqualified).
"""

from __future__ import annotations

from dataclasses import dataclass


# ── Decision 5 — strings that promise a behaviour ────────────────────────────

#: Stable code. Decision 5: assert this, not a rewordable sentence.
UNNAMED_FACE_CODE = 'UNNAMED_FACE'

UNNAMED_FACE_MESSAGE = 'That face of {instance} has no name.'
RENAME_FACE_CALL = "part.rename_face('Feature.face', 'my_name')"
RENAME_FACE_FIX = (
    f'Name it — {RENAME_FACE_CALL} — and run again (F5).'
)
MATE_UNNAMED_BECAUSE = (
    'A mate to an unnamed face would not survive the next rebuild.'
)
SKETCH_UNNAMED_BECAUSE = 'A sketch has to sit on a named plane.'

UNNAMED_BADGE = '(unnamed)'
INSERT_HINT = 'I inserts the face id'
RENAME_HINT = f'I inserts {RENAME_FACE_CALL}'
HUD_HINT = (
    'Hover a named face to see its id. Click reports it. '
    'I inserts the id at the cursor. '
    'A mate on an unnamed face refuses and teaches rename_face.'
)

INSERT_DONE = 'Inserted face id: {identifier}'
INSERT_EMPTY = (
    'Hover or click a named face first — I inserts that id.'
)
GUIDED_RENAME_DONE = (
    f'Inserted {RENAME_FACE_CALL} — name the face and run again (F5).'
)

SHEET_INSERT = 'I'
SHEET_INSERT_ROW = 'I — insert the hovered face id'
SHEET_HOVER = 'Hover a named face — badge shows the id'
SHEET_UNNAMED = (
    'Mate on an unnamed face refuses — I inserts rename_face'
)
SHEET_SCOPE = '3D view'

# ── Badge / insert state ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class FaceHud:
    """What the hover badge should show, and what ``I`` should write.

    ``named`` is False for an instance hit whose face has no identifier.
    The badge then reads :data:`UNNAMED_BADGE` and ``I`` inserts the
    guided ``rename_face`` snippet rather than a blank id.
    """

    instance_name: str = ''
    identifier: str = ''
    named: bool = False

    @property
    def visible(self) -> bool:
        return bool(self.instance_name or self.identifier)

    @property
    def badge(self) -> str:
        """Concise HUD text — ``Pad.top``, not a status paragraph."""
        if not self.visible:
            return ''
        if not self.named:
            return UNNAMED_BADGE
        return self.identifier

    @property
    def insertable(self) -> str:
        """The id ``I`` writes, or ``''`` when the face is unnamed."""
        return self.identifier if self.named else ''


def hud_from_pick(result) -> FaceHud:
    """A GPU / stub ``PickResult`` (or ``FacePick``) as HUD state.

    Reads public fields only — ``face`` / ``face_identifier`` and
    ``instance_name``. Does not call into ``ui/gl/``.
    """
    if result is None:
        return FaceHud()
    instance = str(getattr(result, 'instance_name', None) or '')
    face = (
        getattr(result, 'face', None)
        or getattr(result, 'face_identifier', None)
        or ''
    )
    face = str(face)
    if face:
        return FaceHud(instance_name=instance, identifier=face, named=True)
    if instance:
        return FaceHud(instance_name=instance, identifier='', named=False)
    return FaceHud()


def hud_from_report(report) -> FaceHud:
    """U1 item 2's :class:`~kenforma.ui.face_inspect.FaceReport` as HUD."""
    if report is None:
        return FaceHud()
    identifier = str(getattr(report, 'identifier', None) or '')
    instance = str(getattr(report, 'instance_name', None) or '')
    if not identifier:
        return FaceHud(instance_name=instance, identifier='', named=False)
    return FaceHud(instance_name=instance, identifier=identifier, named=True)


def unnamed_face_message(instance_name: str) -> str:
    return UNNAMED_FACE_MESSAGE.format(instance=instance_name)


def unnamed_face_fix(because: str = '') -> str:
    extra = (because or '').strip()
    if extra:
        return f'{RENAME_FACE_FIX} {extra}'
    return RENAME_FACE_FIX


def guided_rename_snippet(
    handle: str = 'Feature.face',
    alias: str = 'my_name',
) -> str:
    """The product rename path, as text the editor can take."""
    return f'part.rename_face({handle!r}, {alias!r})'


def is_unnamed_refuse(refusal) -> bool:
    """True when ``refusal`` is the structured unnamed-face refuse."""
    code = getattr(refusal, 'error_code', '') or ''
    if code == UNNAMED_FACE_CODE:
        return True
    fix = getattr(refusal, 'fix', '') or ''
    return 'rename_face' in fix and 'has no name' in (
        getattr(refusal, 'message', '') or ''
    )


def pick_is_unnamed(result) -> bool:
    """True when a pick hit an instance but named no face."""
    if result is None:
        return False
    instance = getattr(result, 'instance_name', None)
    face = (
        getattr(result, 'face', None)
        or getattr(result, 'face_identifier', None)
    )
    return bool(instance) and not face


__all__ = (
    'FaceHud',
    'GUIDED_RENAME_DONE',
    'HUD_HINT',
    'INSERT_DONE',
    'INSERT_EMPTY',
    'INSERT_HINT',
    'MATE_UNNAMED_BECAUSE',
    'RENAME_FACE_CALL',
    'RENAME_FACE_FIX',
    'RENAME_HINT',
    'SHEET_HOVER',
    'SHEET_INSERT',
    'SHEET_INSERT_ROW',
    'SHEET_SCOPE',
    'SHEET_UNNAMED',
    'SKETCH_UNNAMED_BECAUSE',
    'UNNAMED_BADGE',
    'UNNAMED_FACE_CODE',
    'UNNAMED_FACE_MESSAGE',
    'guided_rename_snippet',
    'hud_from_pick',
    'hud_from_report',
    'is_unnamed_refuse',
    'pick_is_unnamed',
    'unnamed_face_fix',
    'unnamed_face_message',
)
