# SPDX-License-Identifier: AGPL-3.0-only
"""Regenerate the hand-made P0 label fixtures: python make_fixtures.py <this folder>."""
import sys
from html import escape as E
out = sys.argv[1]
HEAD = ('<!-- SPDX-License-Identifier: AGPL-3.0-only -->\n<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2448 1584" width="2448pt" height="1584pt">\n'
        '<defs><clipPath id="view1"><rect x="36" y="36" width="2376" height="1512"/></clipPath></defs>\n'
        '<rect x="36" y="36" width="2376" height="1512" fill="none" stroke="black" stroke-width="1.5" data-role="box"/>\n'
        '<g data-role="title-block">'
        '<rect x="1836" y="1404" width="576" height="144" fill="none" stroke="black"/>'
        '<text x="1850" y="1430" font-size="12" font-family="DejaVu Sans">Kenforma example</text>'
        '<text x="1850" y="1530" font-size="10" font-family="DejaVu Sans">SHEET 1 OF 4</text></g>\n'
        '<g data-view="1" clip-path="url(#view1)">\n')
TAIL = '</g>\n</svg>\n'
F = 'font-family="DejaVu Sans" font-size="8"'


def pipe(x1, y1, x2, y2, line, edge, role='pipe', kind='process'):
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="black" stroke-width="1.2" '
            f'data-role="{role}" data-line="{E(line)}" data-edge="{edge}" data-kind="{kind}"/>\n')


def valve(cx, cy, tag):
    pts = f'{cx-8},{cy-6} {cx+8},{cy+6} {cx+8},{cy-6} {cx-8},{cy+6}'
    return f'<polygon points="{pts}" fill="white" stroke="black" data-role="symbol" data-tag="{tag}" data-kind="isolation_valve"/>\n'


def text(x, y, s, role, owner=None, tag=None, anchor=None, halo=False):
    a = f' data-role="{role}"'
    if tag:
        a += f' data-tag="{tag}"'
    if owner:
        a += f' data-owner="{E(owner)}"'
    if anchor:
        a += f' text-anchor="{anchor}"'
    h = ' fill="white" stroke="white" stroke-width="3"' if halo else ' fill="black"'
    return f'<text x="{x}" y="{y}" {F}{h}{a}>{E(s, quote=False)}</text>\n'


def bubble(cx, cy, tag, letters, loop):
    return (f'<circle cx="{cx}" cy="{cy}" r="12" fill="white" stroke="black" data-role="symbol" data-tag="{tag}" data-kind="transmitter"/>\n'
            f'<text x="{cx}" y="{cy-1}" {F} text-anchor="middle" data-role="tag-part" data-owner="{tag}">{letters}</text>\n'
            f'<text x="{cx}" y="{cy+8}" {F} text-anchor="middle" data-role="tag-part" data-owner="{tag}">{loop}</text>\n')


# ---- overlap fixture: known label / pipe and label / label overlaps ----
s = HEAD
s += pipe(300, 400, 900, 400, '2"-RW-1101', 'C-0001')
s += valve(500, 400, 'V-1101')
s += text(492, 403, 'V-1101', 'tag', tag='V-1101', halo=True)
s += text(492, 403, 'V-1101', 'tag', tag='V-1101')            # tag text across the pipe
s += text(640, 403, '2"-RW-1101', 'label', owner='2"-RW-1101')  # line number on its own pipe
s += bubble(760, 300, 'PT-1101', 'PT', '1101')
s += pipe(760, 312, 760, 400, '1/2"-RW-1102', 'C-0002', role='impulse', kind='tap')
s += text(745, 340, 'PT-1101 0-10 bar', 'label', owner='PT-1101')   # crosses the impulse line
# tank with a leadered label crossing a vertical pipe
s += '<rect x="1100" y="300" width="120" height="200" fill="none" stroke="black" data-role="box" data-tag="TK-1101" data-kind="tank"/>\n'
s += text(1160, 520, 'TK-1101', 'tag', tag='TK-1101', anchor='middle')
s += pipe(1300, 250, 1300, 650, '2"-RW-1103', 'C-0003')
s += text(1280, 580, '500 gal (ESTIMATE)', 'label', owner='TK-1101')
s += ('<line x1="1278" y1="577" x2="1222" y2="480" stroke="black" stroke-width="0.5" '
      'data-role="leader" data-owner="TK-1101" data-target="TK-1101"/>\n')
# two labels on top of each other
s += valve(1500, 400, 'V-1102')
s += pipe(1400, 400, 1700, 400, '2"-RW-1104', 'C-0004')
s += text(1490, 385, 'V-1102', 'tag', tag='V-1102')
s += text(1494, 388, 'NC', 'label', owner='V-1102')
# multi-line note block crossing a pipe
s += pipe(1900, 200, 1900, 600, '2"-RW-1105', 'C-0005')
s += text(1880, 300, 'NOTE A', 'label', owner='V-1103')
s += text(1880, 310, 'TBD', 'label', owner='V-1103')
s += valve(1870, 330, 'V-1103')
s += TAIL
open(f'{out}/overlap_sheet.svg', 'w', encoding='utf-8').write(s)

# ---- keep-out fixture: the cheapest escape for a label is into the title block ----
s = HEAD
s += pipe(1700, 1398, 2300, 1398, '2"-CWS-3101', 'C-0006')
s += valve(1900, 1398, 'V-3101')
s += text(1890, 1401, 'V-3101', 'tag', tag='V-3101')
s += pipe(1960, 1300, 1960, 1398, '1"-CWS-3102', 'C-0007')
s += text(1950, 1392, 'FLOW', 'label', owner='1"-CWS-3102')
s += TAIL
open(f'{out}/keepout_sheet.svg', 'w', encoding='utf-8').write(s)

# ---- clean fixture: nothing overlaps ----
s = HEAD
s += pipe(300, 400, 900, 400, '2"-RW-1101', 'C-0001')
s += valve(500, 400, 'V-1101')
s += text(492, 385, 'V-1101', 'tag', tag='V-1101')
s += text(640, 390, '2"-RW-1101', 'label', owner='2"-RW-1101')
s += TAIL
open(f'{out}/clean_sheet.svg', 'w', encoding='utf-8').write(s)
