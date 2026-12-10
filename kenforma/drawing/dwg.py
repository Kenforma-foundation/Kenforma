"""
kenforma.drawing.dwg
====================
First-slice DWG interchange — write a drawing, read the entity stream
back, refuse everything that is not that.

This is not AutoCAD binary DWG
------------------------------
Vendor DWG files begin ``AC10xx``. This slice writes ``KF1DWG``: the
same R12 entity stream the DXF backend already emits, wrapped so
write→read is measurable without the ODA File Converter. A wrong
circle in a DWG is a hole cut in the wrong place, same as DXF; the
payload is that DXF, not a second encoding of the geometry.

What this slice will do
-----------------------
* ``Drawing.export(..., backend='kf1dwg')`` writes a KF1DWG file.
* ``read_first_slice_dwg`` reads that file back as an ezdxf document
  so a test can count ``CIRCLE`` entities and their radii.
* ``export`` never refuses for format reasons. A draft is the thing
  you look at while deciding.

What this slice will not do
---------------------------
* Import a vendor ``AC10xx`` DWG. ``read_first_slice_dwg`` and
  ``import_dwg`` both refuse, naming the next slice (ODA / LibreDWG).
* Reconstruct a ``Drawing`` or a Part feature tree. ``import_dwg``
  refuses even a KF1DWG it could otherwise unwrap — entity read-back
  is not a round-trip of the drawing. That is ``DWGRoundTripRefused``.
* AutoCAD parity: paperspace, blocks, xrefs, DIMENSION entities,
  3D, OLE, proxy objects.

Decision 9 (boolean STEP warn-and-write) and DualBrep/CADFS are
untouched. The DXF release gate (D6 Q3, exact-curve) applies to
``backend='kf1dwg'`` the same way: a release of approximated curves is
refused; a draft is not.
"""

from __future__ import annotations

import struct
import tempfile
import zlib
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ezdxf.document import Drawing as DxfDocument


#: Eight bytes including the newline, so a ``file`` / hexdump shows the
#: flavour on the first line. AutoCAD DWG starts ``AC10``; these two
#: cannot be confused.
FIRST_SLICE_MAGIC: bytes = b'KF1DWG\n'

#: Bump only when the header layout after the magic changes. Payload
#: is still R12 DXF bytes; a version bump is a wrapper change, not a
#: new CAD dialect.
FIRST_SLICE_VERSION: int = 1

#: ``version:u8``, ``crc32:u32``, ``payload_len:u32``. Little-endian.
_HEADER = struct.Struct('<BII')

#: Vendor / ODA DWG versions from R13 onward. R12 DWG is ``AC1009``.
_VENDOR_DWG_PREFIX: bytes = b'AC10'


class DWGFormatError(ValueError):
    """The file is not a Kenforma first-slice DWG.

    Raised by :func:`read_first_slice_dwg` for vendor AutoCAD files,
    DXF handed in as DWG, truncated or corrupt KF1DWG, and anything
    else this slice cannot unwrap. A format error is not a round-trip
    refusal: the bytes were never a first-slice DWG.
    """


class DWGRoundTripRefused(ValueError):
    """DWG cannot become a Drawing or a Part.

    Raised by :func:`import_dwg` for every input this slice recognises
    and every input it does not. Entity read-back exists;
    reconstruction does not. A later slice that can import vendor DWG
    as geometry still must not pretend the result is a feature tree.
    """


def write_first_slice_dwg(doc, path: 'str | Path') -> Path:
    """Wrap an ezdxf R12 document as KF1DWG and write ``path``.

    Uses ``doc.saveas`` rather than a text stream: the byte encoder is
    what turns ⌀ into the R12 ``\\U+2300`` escape, and a text stream
    bypasses it. Same reason ``DXFBackend.finalize`` calls ``saveas``.
    """
    path = Path(path)
    payload = _dxf_bytes(doc)
    crc = zlib.crc32(payload) & 0xFFFFFFFF
    header = FIRST_SLICE_MAGIC + _HEADER.pack(
        FIRST_SLICE_VERSION, crc, len(payload))
    path.write_bytes(header + payload)
    return path


def read_first_slice_dwg(path: 'str | Path') -> 'DxfDocument':
    """Read a KF1DWG file back as an ezdxf document.

    Refuses vendor AutoCAD/ODA DWG, DXF, and anything whose CRC or
    length does not match. Does not reconstruct a Drawing.
    """
    import ezdxf

    raw = Path(path).read_bytes()
    payload = _unwrap_payload(raw, path=path)
    with tempfile.TemporaryDirectory() as tmp:
        dxf_path = Path(tmp) / 'sheet.dxf'
        dxf_path.write_bytes(payload)
        return ezdxf.readfile(str(dxf_path))


def import_dwg(path: 'str | Path') -> None:
    """Refuse to reconstruct a Drawing or Part from any DWG.

    Classifies the file first so the error names what arrived, then
    refuses. A KF1DWG can be read with :func:`read_first_slice_dwg`;
    that is entity census, not import.
    """
    path = Path(path)
    try:
        head = path.read_bytes()[:16]
    except OSError as exc:
        raise DWGFormatError(f'cannot read {path}: {exc}') from exc

    if _looks_like_vendor_dwg(head):
        raise DWGRoundTripRefused(
            f'{path} is a vendor AutoCAD/ODA DWG (AC10xx). The first '
            f'slice cannot import vendor DWG into a Drawing or a Part '
            f'feature tree. Entity read-back is KF1DWG-only; ODA / '
            f'LibreDWG is a later slice.')
    if head.startswith(FIRST_SLICE_MAGIC):
        raise DWGRoundTripRefused(
            f'{path} is a Kenforma first-slice DWG. '
            f'read_first_slice_dwg() returns the entity stream; '
            f'reconstructing a Drawing or a Part is out of this slice. '
            f'Export is one-way.')
    raise DWGRoundTripRefused(
        f'{path} is not a recognised DWG. The first slice does not '
        f'reconstruct a Drawing or a Part from DWG.')


def entity_census(doc) -> dict:
    """``{DXF type: count}`` over modelspace.

    The measurement the first slice exists for: write, read, count
    CIRCLE / ARC / POLYLINE / TEXT. A dict rather than a custom type
    so a test can assert ``census['CIRCLE'] == 4`` without another
    import.
    """
    counts: dict = {}
    for entity in doc.modelspace():
        kind = entity.dxftype()
        counts[kind] = counts.get(kind, 0) + 1
    return counts


def _dxf_bytes(doc) -> bytes:
    """The R12 file ``DXFBackend.finalize`` would have written."""
    with tempfile.TemporaryDirectory() as tmp:
        dxf_path = Path(tmp) / 'sheet.dxf'
        doc.saveas(str(dxf_path))
        return dxf_path.read_bytes()


def _unwrap_payload(raw: bytes, *, path) -> bytes:
    if _looks_like_vendor_dwg(raw):
        raise DWGFormatError(
            f'{path} looks like a vendor AutoCAD/ODA DWG (AC10xx). '
            f'The first slice cannot import vendor DWG; it only reads '
            f"Kenforma KF1DWG files written by backend='kf1dwg'.")
    if _looks_like_dxf(raw):
        raise DWGFormatError(
            f'{path} is a DXF, not a KF1DWG. Use backend=\'dxf\' '
            f'to write one, or backend=\'kf1dwg\' for the wrapped '
            f'entity stream.')
    if not raw.startswith(FIRST_SLICE_MAGIC):
        raise DWGFormatError(
            f'{path} is not a Kenforma first-slice DWG (KF1DWG). '
            f'Vendor DWG and unknown binaries are refused.')
    rest = raw[len(FIRST_SLICE_MAGIC):]
    if len(rest) < _HEADER.size:
        raise DWGFormatError(f'{path} has a truncated KF1DWG header.')
    version, crc, payload_len = _HEADER.unpack(rest[:_HEADER.size])
    if version != FIRST_SLICE_VERSION:
        raise DWGFormatError(
            f'{path} is KF1DWG version {version}; this reader '
            f'understands {FIRST_SLICE_VERSION}.')
    payload = rest[_HEADER.size:]
    if len(payload) != payload_len:
        raise DWGFormatError(
            f'{path} KF1DWG payload is {len(payload)} bytes; '
            f'header declares {payload_len}.')
    actual = zlib.crc32(payload) & 0xFFFFFFFF
    if actual != crc:
        raise DWGFormatError(
            f'{path} KF1DWG CRC mismatch — the file is corrupt.')
    return payload


def _looks_like_vendor_dwg(raw: bytes) -> bool:
    return raw.startswith(_VENDOR_DWG_PREFIX)


def _looks_like_dxf(raw: bytes) -> bool:
    """ASCII DXF starts with a group-code line, usually ``  0`` + SECTION.

    A KF1DWG never does: its first bytes are the magic. Checking this
    before the magic-miss error means a renamed ``.dxf`` is named as
    a DXF rather than as an unknown binary.
    """
    try:
        head = raw[:64].decode('ascii', errors='strict')
    except UnicodeDecodeError:
        return False
    return head.lstrip().startswith('0') and 'SECTION' in head


def export(drawing, path, *, strict: bool = False, compile: bool = False):
    """Write ``drawing`` as first-slice DWG.

    This is the one DWG entry point. ``kenforma.drawing.backend.dwg.export``
    re-exports it. Same signature as the SVG and PDF entry points
    (``path``, ``strict``, ``compile``). The bytes are
    ``Drawing.export(..., backend='kf1dwg')``. ``compile`` is only
    meaningful for the LaTeX backend; passing it here raises the same
    ``ValueError``.
    """
    return drawing.export(path, backend='kf1dwg', strict=strict, compile=compile)
