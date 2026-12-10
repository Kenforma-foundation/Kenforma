"""Byte normaliser for one-sheet export comparisons.

A second render of the same sheet rewrites the PDF document id, the
PDF ``/CreationDate`` and ``/ModDate`` clocks, and the ezdxf clocks.
``stable_export_bytes`` drops those values and nothing else, so a byte
compare stays stable across a second boundary and still fails when the
drawing changes.
"""

from __future__ import annotations

import re

# ezdxf writes these header variables from the clock on every save.
# $TDCREATE and $TDUPDATE are Julian dates to the second, so two renders
# that straddle a second boundary differ there and nowhere else.
_DXF_CLOCK_HEADER_VARS = re.compile(
    br'(\$(?:TDCREATE|TDUCREATE|TDUPDATE|TDUUPDATE|TDINDWG|TDUSRTIMER)'
    br'\r?\n *40\r?\n)[^\r\n]*'
)

# reportlab writes these as a literal string (D:YYYYMMDDHHmmSS+HH'mm').
# A hex string is the other PDF string form. The key stays; the value
# becomes (DATE) or <DATE>. Escapes (\( \) \\ and octal) stay inside
# the literal so a neighbour such as /Producer is not consumed.
_PDF_INFO_DATE = re.compile(
    br'(/(?:CreationDate|ModDate)\s*)'
    br'(\((?:\\(?:[0-7]{1,3}|.)|[^\\)])*\)|<(?:[0-9A-Fa-f\s]*)>)'
)

# A stream is the /Length bytes after the keyword. /Length1 (embedded
# fonts) is a different name and is not the count. Bodies are copied
# through, including a date key that happens to sit in compressed bytes
# or in drawn text.
_PDF_STREAM_OPEN = re.compile(br'>>\s*stream(?:\r\n|\n|\r)')
_PDF_LENGTH = re.compile(br'/Length(?![A-Za-z0-9])\s+(\d+)')


def _pdf_date_value(match: re.Match[bytes]) -> bytes:
    prefix, value = match.group(1), match.group(2)
    if value.startswith(b'<'):
        return prefix + b'<DATE>'
    return prefix + b'(DATE)'


def _pdf_stream_spans(data: bytes) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    cursor = 0
    for match in _PDF_STREAM_OPEN.finditer(data):
        start = match.end()
        if start < cursor:
            continue
        dict_start = data.rfind(b'<<', cursor, match.start())
        if dict_start < 0:
            continue
        lengths = list(_PDF_LENGTH.finditer(data[dict_start:match.start()]))
        if not lengths:
            continue
        end = start + int(lengths[-1].group(1))
        if end > len(data):
            continue
        spans.append((start, end))
        cursor = end
    return spans


def _strip_pdf_info_dates(data: bytes) -> bytes:
    pieces: list[bytes] = []
    cursor = 0
    for start, end in _pdf_stream_spans(data):
        pieces.append(_PDF_INFO_DATE.sub(_pdf_date_value, data[cursor:start]))
        pieces.append(data[start:end])
        cursor = end
    pieces.append(_PDF_INFO_DATE.sub(_pdf_date_value, data[cursor:]))
    return b''.join(pieces)


def stable_export_bytes(data: bytes) -> bytes:
    """Drop the fields a second render of the same sheet rewrites.

    reportlab stamps a fresh document ``/ID`` and the ``/CreationDate``
    and ``/ModDate`` clocks. ezdxf stamps the clock in its CREATED_BY
    and WRITTEN_BY comments and in the header clock variables
    ($TDCREATE, $TDUPDATE, their UTC twins, $TDINDWG and $TDUSRTIMER).
    Everything else, including a one-sheet file that was merged or
    renamed, stays in the comparison.
    """
    data = re.sub(br'/ID\s*\[<[^>]+><[^>]+>\]', b'/ID [<ID><ID>]', data)
    data = re.sub(
        br'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d+\+\d{2}:\d{2}',
        b'TIMESTAMP',
        data,
    )
    data = _DXF_CLOCK_HEADER_VARS.sub(br'\1CLOCK', data)
    data = _strip_pdf_info_dates(data)
    return data
