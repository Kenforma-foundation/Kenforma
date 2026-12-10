"""
kenforma.ui.quick_mates
=======================
Two faces selected, and the mates that actually fit them.

U2 step 4. No Qt import: the decision is a filter over the palette the
mate session already computes, so it is testable on the cloud tier and
the widget half is a list at the cursor.

The design note: *"Two faces selected pops a list at the cursor of only
the kinds that apply to that pair; one click applies. Same emission and
preview code as mate mode, which stays as the explicit path on Ctrl+M."*

Why this module is thin, and why that is the point
--------------------------------------------------
"Which kinds apply to this pair" is a question ``MateSession.palette``
has answered since mate mode shipped: it returns every kind with the
dead ones disabled and a tooltip saying what each wanted. Quick mates
is the **same answer, shown differently** — the palette keeps the dead
kinds so a user hunting for Coincident finds it and learns why it is
grey; a popup that appears unbidden under the cursor has no room to
teach and would be mostly grey rows.

So this filters, and does not decide. A second table of which surface
pairs allow which mates would be a second place for the rule to live,
and the two would drift the first time the kernel gained a mate type.

What the note's table asked for
-------------------------------
The note listed **Parallel** for plane+plane and **Tangent** for
plane+cylinder. Parallel, Perpendicular and Tangent now live on
``PALETTE`` and so appear here when the session enables them — the
filter does not name them; the session does. plane+cylinder offers
Tangent. cone / other still offers nothing and falls back to Ctrl+M
with :func:`nothing_applies` saying why.
"""

from __future__ import annotations

from typing import Sequence

#: The gesture's own name, for status lines that need to distinguish it
#: from mate mode.
LABEL = 'Quick mate'


def offered(entries: Sequence) -> list:
    """The kinds that apply, in palette order.

    ``entries`` is whatever ``MateSession.palette`` returned. Only the
    enabled ones survive: the popup is a shortcut, and a shortcut whose
    rows are mostly unusable is slower than the menu it replaces.

    Fixed is dropped even when it is enabled. It anchors **one**
    instance and ignores the second pick — a perfectly good command,
    and a surprising thing to find in a list that appeared because two
    faces were selected. Ctrl+M still offers it.
    """
    return [e for e in entries
            if getattr(e, 'enabled', False) and getattr(e, 'key', '') != 'fixed']


def nothing_applies(entries: Sequence) -> str:
    """Why the pair got no popup, as one sentence ending in the way out.

    Called only when :func:`offered` came back empty, which is the
    note's "cone / other — none, fall back to Ctrl+M, **and say why**".
    Saying why matters more here than anywhere else in the gesture: a
    popup that simply does not appear is indistinguishable from a
    feature that is broken.

    The reasons come from the palette's own tooltips, so this never
    invents an explanation — it repeats the one the session already
    computed. Duplicates are collapsed, because two kinds refusing for
    the same reason is one fact, not two.
    """
    reasons = []
    for entry in entries:
        if getattr(entry, 'enabled', False):
            continue
        reason = str(getattr(entry, 'tooltip', '') or '').strip()
        if reason and reason not in reasons:
            reasons.append(reason)
    if not reasons:
        return ('No mate fits those two faces. Ctrl+M opens the full '
                'palette, which says what each kind wants.')
    return (f'No mate fits those two faces — {reasons[0]} '
            f'Ctrl+M opens the full palette.')
