"""Read FILE_NAME author and organisation out of a STEP HEADER.

ISO 10303-21 order is name, time_stamp, author, organization,
preprocessor_version, originating_system, authorization. The
organisation is the fourth parameter, so an author that happens to
be the same word cannot satisfy an organisation assertion.
"""

from __future__ import annotations


def _header_section(text: str) -> str:
    """The HEADER section, and nothing from DATA."""
    start = text.upper().index('HEADER')
    end = text.upper().index('ENDSEC', start)
    return text[start:end]


def _step_strings(field: str) -> list:
    """Quoted STEP strings in ``field``, with ``''`` read as one quote."""
    out = []
    i = 0
    while i < len(field):
        if field[i] != "'":
            i += 1
            continue
        i += 1
        chars = []
        while i < len(field):
            if field[i] == "'":
                if i + 1 < len(field) and field[i + 1] == "'":
                    chars.append("'")
                    i += 2
                    continue
                i += 1
                break
            chars.append(field[i])
            i += 1
        out.append(''.join(chars))
    return out


def _file_name_arguments(header: str) -> list:
    """The seven FILE_NAME parameters, split at top-level commas."""
    start = header.index('FILE_NAME')
    open_paren = header.index('(', start)
    depth = 0
    in_string = False
    i = open_paren
    body = []
    while i < len(header):
        ch = header[i]
        if in_string:
            body.append(ch)
            if ch == "'":
                if i + 1 < len(header) and header[i + 1] == "'":
                    body.append("'")
                    i += 2
                    continue
                in_string = False
            i += 1
            continue
        if ch == "'":
            in_string = True
            body.append(ch)
        elif ch == '(':
            if depth:
                body.append(ch)
            depth += 1
        elif ch == ')':
            depth -= 1
            if depth == 0:
                break
            body.append(ch)
        else:
            body.append(ch)
        i += 1
    else:
        raise AssertionError('FILE_NAME arguments did not close')
    raw = ''.join(body)
    args = []
    buf = []
    depth = 0
    in_string = False
    i = 0
    while i < len(raw):
        ch = raw[i]
        if in_string:
            buf.append(ch)
            if ch == "'":
                if i + 1 < len(raw) and raw[i + 1] == "'":
                    buf.append("'")
                    i += 2
                    continue
                in_string = False
            i += 1
            continue
        if ch == "'":
            in_string = True
            buf.append(ch)
        elif ch == '(':
            depth += 1
            buf.append(ch)
        elif ch == ')':
            depth -= 1
            buf.append(ch)
        elif ch == ',' and depth == 0:
            args.append(''.join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = ''.join(buf).strip()
    if tail:
        args.append(tail)
    return args


def file_name_fields(text: str) -> dict:
    """Author and organisation lists from HEADER's FILE_NAME."""
    args = _file_name_arguments(_header_section(text))
    if len(args) != 7:
        raise AssertionError(args)
    return {
        'name': _step_strings(args[0]),
        'time_stamp': _step_strings(args[1]),
        'author': _step_strings(args[2]),
        'organization': _step_strings(args[3]),
    }
