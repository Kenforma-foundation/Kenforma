# SPDX-License-Identifier: AGPL-3.0-only
"""SVG helpers for the scene: transforms, path flattening, clip paths, inherited style."""

from __future__ import annotations

import math
import re

HALO_STROKES = {'#fff', '#ffffff', 'white'}
NO_STROKE = {'none', '', 'transparent', 'rgba(0,0,0,0)'}
SKIP_TAGS = {'defs', 'clipPath', 'mask', 'symbol', 'metadata', 'title', 'desc', 'style', 'script'}


def _apply(M, x, y):
    a, b, c, d, e, f = M
    return a * x + c * y + e, b * x + d * y + f


def _local_name(tag):
    return tag.split('}')[-1]


def _style_map(el):
    out = {}
    for part in (el.get('style') or '').split(';'):
        if ':' in part:
            k, v = part.split(':', 1)
            out[k.strip()] = v.strip()
    return out


def _attr(el, name, default=None):
    if el.get(name) is not None:
        return el.get(name)
    return _style_map(el).get(name, default)


def _float(val, default=0.0):
    try:
        return float(re.findall(r'[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?', str(val) or '')[0])
    except (IndexError, ValueError, TypeError):
        return default


def _is_halo_text(el):
    fill = (_attr(el, 'fill') or '').lower()
    stroke = (_attr(el, 'stroke') or '').lower()
    return fill in HALO_STROKES and stroke in HALO_STROKES


def _visible_text_fill(el):
    fill = (_attr(el, 'fill') or '#000').lower()
    if fill in NO_STROKE:
        return False
    if _is_halo_text(el):
        return False
    return True


def _parse_points(s):
    nums = [float(x) for x in re.split(r'[,\s]+', (s or '').strip()) if x]
    return list(zip(nums[0::2], nums[1::2]))


def _arc_segments(x0, y0, x1, y1, rx, ry, phi_deg, large, sweep, n=12):
    """SVG elliptical arc to short line segments (user space)."""
    rx, ry = abs(float(rx)), abs(float(ry))
    if rx < 1e-9 or ry < 1e-9:
        return [(x0, y0, x1, y1)]
    phi = math.radians(phi_deg or 0.0)
    cos_p, sin_p = math.cos(phi), math.sin(phi)
    dx, dy = (x0 - x1) / 2.0, (y0 - y1) / 2.0
    x1p =  cos_p * dx + sin_p * dy
    y1p = -sin_p * dx + cos_p * dy
    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1:
        sc = math.sqrt(lam)
        rx, ry = rx * sc, ry * sc
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    if den <= 0:
        return [(x0, y0, x1, y1)]
    co = math.sqrt(max(0.0, num / den))
    if int(large) == int(sweep):
        co = -co
    cxp =  co * rx * y1p / ry
    cyp = -co * ry * x1p / rx
    cx = cos_p * cxp - sin_p * cyp + (x0 + x1) / 2.0
    cy = sin_p * cxp + cos_p * cyp + (y0 + y1) / 2.0

    def _angle(ux, uy, vx, vy):
        nrm = math.hypot(ux, uy) * math.hypot(vx, vy)
        if nrm < 1e-15:
            return 0.0
        c = max(-1.0, min(1.0, (ux * vx + uy * vy) / nrm))
        ang = math.acos(c)
        if ux * vy - uy * vx < 0:
            ang = -ang
        return ang

    th1 = _angle(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dth = _angle((x1p - cxp) / rx, (y1p - cyp) / ry,
                 (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if sweep and dth < 0:
        dth += 2 * math.pi
    elif not sweep and dth > 0:
        dth -= 2 * math.pi
    steps = max(4, int(round(n * abs(dth) / math.pi)))
    segs, px, py = [], x0, y0
    for i in range(1, steps + 1):
        t = th1 + dth * i / steps
        xt, yt = rx * math.cos(t), ry * math.sin(t)
        x = cos_p * xt - sin_p * yt + cx
        y = sin_p * xt + cos_p * yt + cy
        segs.append((px, py, x, y))
        px, py = x, y
    return segs


def _path_segments(d):
    """M/L/H/V/Z/A (absolute and relative). Skip cubics (C/S/Q/T)."""
    segs = []
    tokens = re.findall(r'[MmLlHhVvZzCcSsQqTtAa]|[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?', d or '')
    i = 0
    cx = cy = 0.0
    cmd = None
    start = None
    def iscmd(t):
        return bool(t) and t[0].isalpha()
    def num():
        nonlocal i
        if i >= len(tokens) or iscmd(tokens[i]):
            return None
        v = float(tokens[i]); i += 1
        return v
    def pair():
        x, y = num(), num()
        if x is None or y is None:
            return None
        return x, y
    while i < len(tokens):
        if iscmd(tokens[i]):
            cmd = tokens[i]; i += 1
            if cmd in 'Zz':
                if start is not None:
                    segs.append((cx, cy, start[0], start[1]))
                    cx, cy = start
                continue
        if cmd is None:
            break
        if cmd in 'Mm':
            p = pair()
            if not p:
                break
            x, y = p
            if cmd == 'm':
                x += cx; y += cy
            cx, cy = x, y
            start = (cx, cy)
            cmd = 'l' if cmd == 'm' else 'L'
        elif cmd in 'Ll':
            p = pair()
            if not p:
                break
            x, y = p
            if cmd == 'l':
                x += cx; y += cy
            segs.append((cx, cy, x, y))
            cx, cy = x, y
        elif cmd in 'Hh':
            x = num()
            if x is None:
                break
            if cmd == 'h':
                x += cx
            segs.append((cx, cy, x, cy))
            cx = x
        elif cmd in 'Vv':
            y = num()
            if y is None:
                break
            if cmd == 'v':
                y += cy
            segs.append((cx, cy, cx, y))
            cy = y
        elif cmd in 'Aa':
            rx, ry, rot, laf, swf = num(), num(), num(), num(), num()
            endp = pair()
            if any(v is None for v in (rx, ry, rot, laf, swf)) or not endp:
                break
            x, y = endp
            if cmd == 'a':
                x += cx; y += cy
            for seg in _arc_segments(cx, cy, x, y, rx, ry, rot or 0.0,
                                     int(laf or 0), int(swf or 0)):
                segs.append(seg)
            cx, cy = x, y
        else:
            while i < len(tokens) and not iscmd(tokens[i]):
                i += 1
            cmd = None
    return segs


def _inherit(el, inh):
    sm = _style_map(el)
    display = el.get('display') or sm.get('display') or inh.get('display') or 'inline'
    vis = el.get('visibility') or sm.get('visibility') or inh.get('visibility') or 'visible'
    try:
        op = float(el.get('opacity') or sm.get('opacity') or inh.get('opacity') or 1)
    except ValueError:
        op = float(inh.get('opacity') or 1)
    clip = el.get('clip-path') or sm.get('clip-path') or inh.get('clip-path')
    hidden = display == 'none' or vis == 'hidden' or op <= 0
    return hidden, {'display': display, 'visibility': vis, 'opacity': op, 'clip-path': clip}


def _clip_id(url):
    if not url:
        return None
    m = re.search(r'url\(#([^)]+)\)', url)
    return m.group(1) if m else None


def _collect_clip_paths(root):
    """id -> list of axis-aligned rects in the clipPath's own user space (pre-transform)."""
    out = {}
    for el in root.iter():
        if _local_name(el.tag) != 'clipPath':
            continue
        cid = el.get('id')
        if not cid:
            continue
        rects = []
        for ch in el.iter():
            if _local_name(ch.tag) == 'rect':
                x, y = _float(ch.get('x')), _float(ch.get('y'))
                w, h = _float(ch.get('width')), _float(ch.get('height'))
                if w > 0 and h > 0:
                    rects.append((x, y, x + w, y + h))
        out[cid] = rects
    return out


def _mat_mul(A, B):
    a, b, c, d, e, f = A
    a2, b2, c2, d2, e2, f2 = B
    return (a*a2 + c*b2, b*a2 + d*b2,
            a*c2 + c*d2, b*c2 + d*d2,
            a*e2 + c*f2 + e, b*e2 + d*f2 + f)


def parse_transform(s):
    """Compose SVG transform list to a matrix (a,b,c,d,e,f)."""
    M = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    if not s:
        return M
    for kind, args in re.findall(r'(matrix|translate|scale|rotate|skewX|skewY)\s*\(([^)]*)\)', s):
        nums = [float(x) for x in re.split(r'[,\s]+', args.strip()) if x]
        if kind == 'translate':
            tx = nums[0]; ty = nums[1] if len(nums) > 1 else 0.0
            m = (1.0, 0.0, 0.0, 1.0, tx, ty)
        elif kind == 'scale':
            sx = nums[0]; sy = nums[1] if len(nums) > 1 else sx
            m = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif kind == 'matrix' and len(nums) >= 6:
            m = tuple(nums[:6])
        elif kind == 'rotate':
            ang = math.radians(nums[0])
            ca, sa = math.cos(ang), math.sin(ang)
            m = (ca, sa, -sa, ca, 0.0, 0.0)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                m = _mat_mul((1, 0, 0, 1, cx, cy), _mat_mul(m, (1, 0, 0, 1, -cx, -cy)))
        else:
            continue
        M = _mat_mul(M, m)
    return M


def transform_scale(M):
    a, b, c, d, e, f = M
    return (a * a + b * b) ** 0.5


