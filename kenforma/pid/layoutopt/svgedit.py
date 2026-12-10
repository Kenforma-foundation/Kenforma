# SPDX-License-Identifier: AGPL-3.0-only
"""Element edits on sheet SVG text by (element name, nth): shift, move ends, replace. Owner: KP-4.

``index`` finds every start tag in document order (comments, CDATA,
processing instructions and declarations are skipped; quoted attribute values
may contain ``>``). ``apply`` rewrites start tags only, back to front, so
offsets stay valid and the element count never changes. The helpers below
build the usual edits: shift a numeric attribute, shift a ``points`` list,
set an attribute.
"""

from __future__ import annotations

import re
from typing import Callable

Edit = Callable[[str], str]

_NAME = r'[A-Za-z_][\w.:-]*'
_ATTR = r'''\s+[^\s=/>]+(?:\s*=\s*(?:"[^"]*"|'[^']*'))?'''
_TOKEN = re.compile(
    r'<!--.*?-->|<!\[CDATA\[.*?\]\]>|<\?.*?\?>|<![^>]*>'
    rf'|<(?P<name>{_NAME})(?:{_ATTR})*\s*/?>',
    re.S,
)
_START = re.compile(rf'^<(?P<name>{_NAME})(?:{_ATTR})*\s*/?>$', re.S)
_NUM = r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?'


def index(svg: str) -> dict[tuple[str, int], tuple[int, int]]:
    """(element name, nth) -> (start, end) offsets of every start tag."""
    out: dict[tuple[str, int], tuple[int, int]] = {}
    count: dict[str, int] = {}
    for m in _TOKEN.finditer(svg):
        name = m.group('name')
        if name is None:
            continue
        n = count.get(name, 0)
        count[name] = n + 1
        out[(name, n)] = (m.start(), m.end())
    return out


def counts(svg: str) -> dict[str, int]:
    """Element name -> number of start tags."""
    out: dict[str, int] = {}
    for name, _ in index(svg):
        out[name] = out.get(name, 0) + 1
    return dict(sorted(out.items()))


def apply(svg: str, edits: dict[tuple[str, int], Edit]) -> str:
    """Apply start-tag edits back to front; the element count never changes."""
    spans = index(svg)
    todo = []
    for key in sorted(edits):
        if key not in spans:
            raise KeyError(f'no start tag {key[0]!r} #{key[1]}')
        start, end = spans[key]
        todo.append((start, end, key, edits[key]))
    for start, end, key, fn in sorted(todo, key=lambda r: -r[0]):
        old = svg[start:end]
        new = fn(old)
        m = _START.match(new)
        if m is None or m.group('name') != key[0] or new.endswith('/>') != old.endswith('/>'):
            raise ValueError(f'edit of {key[0]!r} #{key[1]} must return one start tag of the same element')
        svg = svg[:start] + new + svg[end:]
    return svg


def fmt(v: float) -> str:
    """Compact fixed-point number (3 decimals, no trailing zeros, no '-0')."""
    s = f'{v:.3f}'.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def get_attr(tag: str, name: str) -> str | None:
    m = re.search(r'''\s''' + re.escape(name) + r'''\s*=\s*(?:"([^"]*)"|'([^']*)')''', tag)
    if not m:
        return None
    return m.group(1) if m.group(1) is not None else m.group(2)


def set_attr(tag: str, name: str, value: str) -> str:
    """Set (or add before the closing bracket) an attribute on a start tag."""
    m = re.search(r'''(\s''' + re.escape(name) + r'''\s*=\s*)(?:"[^"]*"|'[^']*')''', tag)
    if m:
        return tag[:m.start()] + f'{m.group(1)}"{value}"' + tag[m.end():]
    close = len(tag) - (2 if tag.endswith('/>') else 1)
    return tag[:close].rstrip() + f' {name}="{value}"' + tag[close:]


def shift_attr(tag: str, name: str, d: float) -> str:
    """Add d to a numeric attribute (first number of a list); unchanged when absent."""
    val = get_attr(tag, name)
    if val is None:
        return tag
    m = re.match(r'\s*(' + _NUM + ')', val)
    if not m:
        return tag
    new = fmt(float(m.group(1)) + d) + val[m.end():]
    return set_attr(tag, name, new)


def shift_points(tag: str, dx: float, dy: float) -> str:
    """Shift every point of a ``points`` attribute."""
    val = get_attr(tag, 'points')
    if val is None:
        return tag
    nums = [float(v) for v in re.findall(_NUM, val)]
    pts = ' '.join(f'{fmt(nums[i] + dx)},{fmt(nums[i + 1] + dy)}' for i in range(0, len(nums) - 1, 2))
    return set_attr(tag, 'points', pts)


def shift(dx: float, dy: float, xname: str = 'x', yname: str = 'y') -> Edit:
    """Edit that shifts an (x, y) attribute pair."""
    def fn(tag: str) -> str:
        return shift_attr(shift_attr(tag, xname, dx), yname, dy)
    return fn


def compose(*fns: Edit) -> Edit:
    def fn(tag: str) -> str:
        for f in fns:
            tag = f(tag)
        return tag
    return fn
