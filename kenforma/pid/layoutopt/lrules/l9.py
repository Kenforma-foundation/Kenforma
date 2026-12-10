# SPDX-License-Identifier: AGPL-3.0-only
"""L9 banned text outside the title block.

Every SVG <text> outside the title block and the keep-outs (tested on the transformed origin),
plus joined wrapped stacks (same owner / role, same x within 0.5 pt, baseline step
<= 1.6 x leading). Kinds are the pattern names: dates, clock times, ruling and call
references, commit and hash ids, @-citations, repository references, source paths and line
citations, person names and approver lines, memo ids and long drive-style ids. History and
sourcing belong in the repository and the lists, not on the drawing; the title block's own
fields are exempt.
"""

from __future__ import annotations

import re

from shapely.ops import unary_union

from kenforma.pid.layoutopt.lrules.geom import hit

MONTHS = r'(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)'
PATTERNS = [
    ('iso-date', re.compile(r'\b20\d\d-\d\d-\d\d\b')),
    ('written-date', re.compile(r'\b' + MONTHS + r'[a-z]*\.? \d{1,2}(, ?20\d\d)?\b(?![\d.])')),
    ('time', re.compile(r'\b\d{1,2}:\d\d\s*(CT|CST|CDT|UTC|Z)\b', re.I)),
    ('ruling', re.compile(r'\brul(ing|ed)\b|\bteam[\s-]+call\b|\b(adopted|agreed|decided)\s+(on|in|at|by)\b|'
                          r'\bper\s+(email|call|meeting|review)\b', re.I)),
    ('direction-remnant', re.compile(r'\(\s*solid:\s*[^)]*direction\s*\)', re.I)),
    ('hash', re.compile(r'(@\s*[0-9a-f]{7,40}\b|\b(md5|sha1?|sha256|commit|rev|pin|hash)\W{0,3}[0-9a-f]{7,40}\b)', re.I)),
    # the sourcing class: @-citations, bare commit-like hex ids, repository references, source-file citations
    ('at-citation', re.compile(r'[A-Za-z0-9_./-]+\s?@\s?[A-Za-z0-9_][A-Za-z0-9_.-]*')),
    ('commit-id', re.compile(r'(?<![A-Za-z0-9_-])(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}(?![A-Za-z0-9_-])')),
    ('repo-ref', re.compile(r'\b(repo|github(\.com)?|gitlab|PR\s?#\d+)\b[^,;]{0,60}', re.I)),
    ('source-path', re.compile(r'(?<![\w-])[\w.-]*(/[\w.-]+)*\.(py|md|tex|txt|csv|ya?ml|json|ipynb|xlsx)\b(\s*(§|l\.)\s*[\d–-]+)?')),
    ('source-line', re.compile(r'[A-Za-z_][\w./-]*\s+l\.\s?\d+([–-]\d+)?')),
    # names and approver lines outside the title block (the title block's own fields are never scanned)
    ('person-name', re.compile(r'(?:^[A-Z]\.\s?[A-Z][a-z]{2,}(?=\s*[,/])|(?:(?<=[:/,(])|(?<=[:/,(] ))[A-Z]\.\s?[A-Z][a-z]{2,}(?=\s*(?:[,/()]|$)))')),
    ('approver', re.compile(r'\b(Approv(?:er|ed|al)s?|Drawn by|Checked by|Reviewed by|Signed(?: off)? by)\b\s*:?', re.I)),
    ('memo-id', re.compile(r'\b(memo|doc|file)[\s_-]*(id|#)\s*[:=]?\s*[A-Za-z0-9_-]{6,}', re.I)),
]
# a commit-id candidate that is a plain number or a tag-like token is not one (needs a hex letter AND a digit, 7+)
TIME_BARE = re.compile(r'(?<![\d:.])\b([01]?\d|2[0-3]):[0-5]\d\b(?![:\d])')
DRIVE = re.compile(r'(?<![A-Za-z0-9_-])(1[A-Za-z0-9_-]{24,}|[A-Za-z0-9_-]{28,})(?![A-Za-z0-9_-])')
CLOCK_CTX = re.compile(r'\b(am|pm|CT|CST|CDT|UTC|at|on|call|meeting)\b', re.I)


def _drive_ok(tok):
    return bool(re.search(r'\d', tok) and re.search(r'[A-Za-z]', tok) and re.search(r'[a-z]', tok)
                and re.search(r'[A-Z]', tok))


def scan(s):
    out = []
    for name, rx in PATTERNS:
        for m in rx.finditer(s):
            out.append((name, m.group(0)))
    # one finding per token: a commit-like hex already reported inside a hash / @-citation is not repeated
    covered = ' '.join(v for n, v in out if n in ('hash', 'at-citation'))
    out = [(n, v) for n, v in out if not (n == 'commit-id' and v in covered)]
    for m in DRIVE.finditer(s):
        if _drive_ok(m.group(0)):
            out.append(('drive-id', m.group(0)))
    for m in TIME_BARE.finditer(s):
        if not any(n == 'time' for n, _ in out) and CLOCK_CTX.search(s):
            out.append(('time-bare', m.group(0)))
    return out


def _stacks(texts):
    groups = {}
    for t in texts:
        k = (t['owner'] or t['role'] or '', round(t['px'], 0), round(t['size'], 1))
        groups.setdefault(k, []).append(t)
    out = []
    for k, ts in groups.items():
        ts.sort(key=lambda t: t['py'])
        cur = [ts[0]]
        for t in ts[1:]:
            if 0 < t['py'] - cur[-1]['py'] <= 1.6 * 1.2 * t['size']:
                cur.append(t)
            else:
                if len(cur) > 1:
                    out.append(cur)
                cur = [t]
        if len(cur) > 1:
            out.append(cur)
    return out


def check(g, ctx=None):
    hits = []
    texts = [t for t in g.vtexts if not t['in_tb']]
    seen = set()
    for t in texts:
        for name, m in scan(t['text']):
            seen.add(m)
            hits.append(hit('L9', g.sheet, name, t['vis'].bounds, t['text'], None, f'banned pattern: {m}', m))
    for st in _stacks(texts):
        joined = ' '.join(t['text'] for t in st)
        single = set(m for t in st for _n, m in scan(t['text']))
        for name, m in scan(joined):
            if m in single or m in seen:
                continue
            b = unary_union([t['vis'] for t in st]).bounds
            seen.add(m)
            hits.append(hit('L9', g.sheet, name, b, joined[:80], None, f'banned pattern across wrapped lines: {m}', m))
    return hits
