# SPDX-License-Identifier: AGPL-3.0-only
"""SVG attribute vocabulary written by the emitter and read by scene, rules and labels. Frozen.

Every drawn element carries ``data-role``. The other attributes are written
where they apply. A reader must not infer what an attribute already says.
"""

from __future__ import annotations

# data-role values
ROLE_PIPE = 'pipe'  # process or utility stroke
ROLE_IMPULSE = 'impulse'  # tap line to an instrument
ROLE_SIGNAL = 'signal'
ROLE_HOP = 'hop'  # crossing arc on a pipe
ROLE_JUNCTION = 'junction'  # tee dot
ROLE_SYMBOL = 'symbol'  # small closed symbol part
ROLE_BOX = 'box'  # large closed shape (equipment outline, frame, title block)
ROLE_TAG = 'tag'  # text equal to a model tag
ROLE_TAG_PART = 'tag-part'  # text inside a small symbol (bubble letters, loop number)
ROLE_LABEL = 'label'  # other text owned by an item or line
ROLE_LEADER = 'leader'
ROLE_LABEL_LEADER = 'label-leader'
ROLE_RULE = 'rule'  # table and notes rules
ROLE_FLAG = 'offsheet-flag'
ROLE_FLAG_LETTER = 'offsheet-letter'
ROLE_FLAG_CAPTION = 'offsheet-caption'
ROLE_NOTES_BOX = 'notes-box'
ROLE_TITLE_BLOCK = 'title-block'

ROLES = frozenset({
    ROLE_PIPE, ROLE_IMPULSE, ROLE_SIGNAL, ROLE_HOP, ROLE_JUNCTION, ROLE_SYMBOL, ROLE_BOX,
    ROLE_TAG, ROLE_TAG_PART, ROLE_LABEL, ROLE_LEADER, ROLE_LABEL_LEADER, ROLE_RULE,
    ROLE_FLAG, ROLE_FLAG_LETTER, ROLE_FLAG_CAPTION, ROLE_NOTES_BOX, ROLE_TITLE_BLOCK,
})

# attributes
ATTR_ROLE = 'data-role'
ATTR_TAG = 'data-tag'  # symbols, tag texts, junction dots
ATTR_LINE = 'data-line'  # line number on pipes and flags
ATTR_EDGE = 'data-edge'  # connection id(s); ';'-joined on flags
ATTR_OWNER = 'data-owner'  # labels, tag-parts, leaders: tag or line that owns the text
ATTR_TARGET = 'data-target'  # leaders: tag of the symbol the leader lands on
ATTR_FLAG = 'data-flag'  # flag polygon, letter and captions: the flag letter
ATTR_FLAG_END = 'data-end'  # 'a' or 'b'
ATTR_FLAG_MATE = 'data-mate'  # sheet id at the other end
ATTR_FLAG_ROLE = 'data-flag-role'  # 'src' or 'dst' (flow direction)
ATTR_VIEW = 'data-view'  # on the clipped process-view group: the sheet id
ATTR_KIND = 'data-kind'  # model type on symbols; connection class on strokes

# text never drawn smaller than this on a detail sheet; SheetSet.min_pt wins if larger
DETAIL_MIN_PT = 8.0
