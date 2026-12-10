"""Guards for ``tests._stable_export.stable_export_bytes``.

The DXF cases are the ones #2678 shipped next to the one-sheet compare.
The PDF cases pin the same contract for ``/CreationDate`` and
``/ModDate``: clocks one second apart compare equal, and a neighbour
does not.
"""

from __future__ import annotations

import pytest

from tests._stable_export import stable_export_bytes as _stable_export_bytes


def _dxf_header(
    tdcreate: bytes, acadver: bytes = b'AC1009', insbase_x: bytes = b'0.0',
) -> bytes:
    return (
        b'  0\nSECTION\n  2\nHEADER\n  9\n$ACADVER\n  1\n' + acadver
        + b'\n  9\n$TDCREATE\n 40\n' + tdcreate
        + b'\n  9\n$TDUPDATE\n 40\n' + tdcreate
        + b'\n  9\n$TDINDWG\n 40\n0.0\n  9\n$TDUSRTIMER\n 40\n0.0'
        + b'\n  9\n$INSBASE\n 10\n' + insbase_x
        + b'\n  0\nENDSEC\n'
    )


class TestStableExportBytes:
    """The stabilizer drops the DXF clock and nothing else."""

    def test_dxf_clock_header_vars_one_second_apart_compare_equal(self):
        # 1.157e-5 day is the one-second step ezdxf writes.
        assert _stable_export_bytes(_dxf_header(b'2461310.6541203703')) == (
            _stable_export_bytes(_dxf_header(b'2461310.6541319443')))

    def test_crlf_dxf_clock_header_vars_compare_equal(self):
        a = _dxf_header(b'2461310.6541203703').replace(b'\n', b'\r\n')
        b = _dxf_header(b'2461310.6541319443').replace(b'\n', b'\r\n')
        assert _stable_export_bytes(a) == _stable_export_bytes(b)

    @pytest.mark.parametrize('change', [
        {'acadver': b'AC1015'},
        {'insbase_x': b'1.0'},
    ])
    def test_other_header_vars_still_compare(self, change):
        # One variable before the clock block and one after it.
        clock = b'2461310.6541203703'
        assert _stable_export_bytes(_dxf_header(clock)) != (
            _stable_export_bytes(_dxf_header(clock, **change)))


_PRODUCER = b'ReportLab PDF Library - \\(opensource\\)'


def _pdf_string(value: bytes, form: str) -> bytes:
    if form == 'hex':
        return b'<' + value.hex().upper().encode('ascii') + b'>'
    if form == 'hex-spaced':
        hex_digits = value.hex().upper().encode('ascii')
        spaced = b' '.join(hex_digits[i:i + 2] for i in range(0, len(hex_digits), 2))
        return b'<' + spaced + b'>'
    return b'(' + value + b')'


def _pdf_info(
    created: bytes,
    modified: bytes | None = None,
    producer: bytes = _PRODUCER,
    title: bytes = b'Bracket',
    stream: bytes = b'BT (VAS-0001) Tj ET',
    form: str = 'literal',
    doc_id: bytes = b'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
) -> bytes:
    """A one-page PDF whose info dict matches the shape reportlab writes."""
    if modified is None:
        modified = created
    length = str(len(stream)).encode('ascii')
    created_s = _pdf_string(created, form)
    modified_s = _pdf_string(modified, form)
    return (
        b'%PDF-1.4\n'
        b'1 0 obj\n<<\n'
        b'/Author (A. Duggleby) /CreationDate ' + created_s + b' '
        b'/Creator (kenforma) /Keywords () /ModDate ' + modified_s + b' '
        b'/Producer (' + producer + b') \n'
        b'  /Subject (drawing) /Title (' + title + b') /Trapped /False\n'
        b'>>\nendobj\n'
        b'2 0 obj\n<<\n/Filter [ /ASCII85Decode /FlateDecode ] /Length '
        + length + b'\n>>\nstream\n' + stream + b'endstream\nendobj\n'
        b'trailer\n<< /ID \n[<' + doc_id + b'><' + doc_id + b'>] >>\n'
        b'%%EOF\n'
    )


class TestStableExportBytesPdf:
    """The stabilizer drops the PDF clocks and nothing else."""

    def test_pdf_clocks_one_second_apart_compare_equal(self):
        early = b"D:20260927140532+00'00'"
        late = b"D:20260927140533+00'00'"
        assert _stable_export_bytes(_pdf_info(early, doc_id=b'aa' * 16)) == (
            _stable_export_bytes(_pdf_info(late, doc_id=b'bb' * 16)))
        normalised = _stable_export_bytes(_pdf_info(early))
        assert b'/CreationDate (DATE)' in normalised
        assert b'/ModDate (DATE)' in normalised
        assert b"D:20260927140532" not in normalised

    @pytest.mark.parametrize('form', ['hex', 'hex-spaced'])
    def test_pdf_hex_clocks_one_second_apart_compare_equal(self, form):
        early = b"D:20260927140532+00'00'"
        late = b"D:20260927140533+00'00'"
        assert _stable_export_bytes(_pdf_info(early, form=form)) == (
            _stable_export_bytes(_pdf_info(late, form=form)))
        normalised = _stable_export_bytes(_pdf_info(early, form=form))
        assert b'/CreationDate <DATE>' in normalised
        assert b'/ModDate <DATE>' in normalised

    def test_a_changed_producer_still_compares_unequal(self):
        clock = b"D:20260927140532+00'00'"
        assert _stable_export_bytes(_pdf_info(clock)) != (
            _stable_export_bytes(_pdf_info(clock, producer=b'Other')))

    def test_a_changed_title_still_compares_unequal(self):
        clock = b"D:20260927140532+00'00'"
        assert _stable_export_bytes(_pdf_info(clock)) != (
            _stable_export_bytes(_pdf_info(clock, title=b'Plate')))

    def test_a_changed_content_stream_byte_still_compares_unequal(self):
        # One byte in the content stream, outside the info dictionary.
        clock = b"D:20260927140532+00'00'"
        assert _stable_export_bytes(_pdf_info(clock)) != (
            _stable_export_bytes(
                _pdf_info(clock, stream=b'BT (VAS-0002) Tj ET')))

    def test_a_date_inside_a_font_stream_still_compares_unequal(self):
        """``/Length1`` follows ``/Length`` on an embedded font.

        The stream body is drawing content. A clock key in there stays
        in the comparison, so two bodies one second apart still differ.
        """
        def raw(body: bytes) -> bytes:
            length = str(len(body)).encode('ascii')
            return (
                b'1 0 obj\n<< /Length ' + length
                + b' /Length1 99 >>\nstream\n' + body
                + b'\nendstream\nendobj\n'
            )

        early = b"/CreationDate (D:19990101000000+00'00')"
        late = b"/CreationDate (D:19990101000001+00'00')"
        assert _stable_export_bytes(raw(early)) != _stable_export_bytes(raw(late))
