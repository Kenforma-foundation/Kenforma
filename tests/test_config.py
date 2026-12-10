"""
tests/test_config.py
====================
``kenforma.toml`` -- the project's organisation name.

The name lands in a drawing's title block and a STEP file's header, so
it is what an outside reader sees. Two properties matter more than the
parsing: the **shipped default is Kenforma**, and a name set in
``kenforma.toml`` (or an explicit customer / STEP organisation)
replaces it, and **nothing here raises** -- a typo in a config file
must not take down an export.

No Qt, no OpenCASCADE: pure stdlib, so this runs on every tier.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kenforma.config import (
    CONFIG_FILENAME,
    DEFAULT_ORGANISATION,
    find_config_file,
    load_config,
    organisation_name,
)


def write_config(directory: Path, body: str) -> Path:
    path = directory / CONFIG_FILENAME
    path.write_text(body, encoding='utf-8')
    return path


NAMED = '[organisation]\nname = "Acme Engineering"\n'


# ── Finding it ────────────────────────────────────────────────────────────────

class TestFindingTheFile:

    def test_it_finds_one_beside_the_start(self, tmp_path):
        written = write_config(tmp_path, NAMED)
        assert find_config_file(tmp_path) == written

    def test_it_walks_up_like_git(self, tmp_path):
        written = write_config(tmp_path, NAMED)
        deep = tmp_path / 'parts' / 'brackets'
        deep.mkdir(parents=True)
        assert find_config_file(deep) == written

    def test_a_file_start_searches_from_its_directory(self, tmp_path):
        written = write_config(tmp_path, NAMED)
        part = tmp_path / 'bracket.kenforma'
        part.write_text('# part\n', encoding='utf-8')
        assert find_config_file(part) == written

    def test_the_nearest_one_wins(self, tmp_path):
        write_config(tmp_path, NAMED)
        inner = tmp_path / 'subproject'
        inner.mkdir()
        nearer = write_config(inner, '[organisation]\nname = "Inner"\n')
        assert find_config_file(inner) == nearer

    def test_none_anywhere_is_none(self, tmp_path):
        assert find_config_file(tmp_path) is None

    def test_a_missing_start_does_not_raise(self, tmp_path):
        assert find_config_file(tmp_path / 'gone' / 'deeper') is None


# ── Reading it ────────────────────────────────────────────────────────────────

class TestTheOrganisationName:

    def test_a_configured_name_is_used(self, tmp_path):
        write_config(tmp_path, NAMED)
        assert organisation_name(tmp_path) == 'Acme Engineering'

    def test_the_nearer_file_wins(self, tmp_path):
        write_config(tmp_path, NAMED)
        inner = tmp_path / 'subproject'
        inner.mkdir()
        write_config(inner, '[organisation]\nname = "Inner"\n')
        assert organisation_name(inner) == 'Inner'

    def test_no_file_is_kenforma(self, tmp_path):
        assert organisation_name(tmp_path) == 'Kenforma'
        assert organisation_name(tmp_path) == DEFAULT_ORGANISATION

    def test_the_shipped_default_is_kenforma(self):
        assert DEFAULT_ORGANISATION == 'Kenforma'

    @pytest.mark.parametrize('body, why', [
        ('', 'empty file'),
        ('name = "Acme"\n', 'no [organisation] table'),
        ('[organisation]\n', 'table with no name'),
        ('[organisation]\nname = 42\n', 'name is not a string'),
        ('[organisation]\nname = ""\n', 'name is empty'),
        ('[organisation]\nname = "   "\n', 'name is whitespace'),
        ('[organisation\nname = "Acme"\n', 'malformed TOML'),
        ('organisation = "Acme"\n', 'organisation is not a table'),
    ])
    def test_anything_unusable_falls_back(self, tmp_path, body, why):
        write_config(tmp_path, body)
        assert organisation_name(tmp_path) == DEFAULT_ORGANISATION, why

    def test_a_malformed_file_does_not_raise(self, tmp_path):
        """An export that was going to succeed must not die of a typo
        in a config file."""
        write_config(tmp_path, '[organisation\nname = "Acme"\n')
        organisation_name(tmp_path)          # must not raise

    def test_a_malformed_file_says_so(self, tmp_path, caplog):
        write_config(tmp_path, '[organisation\nname = "Acme"\n')
        with caplog.at_level('WARNING', logger='kenforma.config'):
            organisation_name(tmp_path)
        assert CONFIG_FILENAME in caplog.text

    def test_other_keys_are_kept(self, tmp_path):
        """The loader hands back the whole document, so later sections
        do not need it changed."""
        write_config(tmp_path, NAMED + '\n[drawing]\nsheet = "A3"\n')
        assert load_config(tmp_path)['drawing']['sheet'] == 'A3'


# ── What reads it ─────────────────────────────────────────────────────────────

class TestTheShippedFile:

    def test_the_repository_has_one(self):
        root = Path(__file__).parent.parent
        assert (root / CONFIG_FILENAME).is_file()

    def test_the_shipped_file_names_kenforma(self):
        """The template and the loader default are the same name."""
        root = Path(__file__).parent.parent
        assert organisation_name(root) == 'Kenforma'
        assert organisation_name(root) == DEFAULT_ORGANISATION


class TestTheDefaultsThatUseIt:

    def test_a_drawing_takes_its_customer_from_the_config(self):
        from kenforma.drawing.document import DrawingMetadata
        assert DrawingMetadata().customer == organisation_name()

    def test_a_step_export_takes_its_organization_from_the_config(self):
        from kenforma.export.step import StepExportConfig
        assert StepExportConfig().organization == organisation_name()

    def test_an_explicit_value_still_wins(self):
        from kenforma.drawing.document import DrawingMetadata
        assert DrawingMetadata(customer='Someone Else').customer == \
            'Someone Else'

    def test_the_two_agree(self):
        """One name, two outputs: a title block and a STEP header that
        disagree would be worse than either being wrong."""
        from kenforma.drawing.document import DrawingMetadata
        from kenforma.export.step import StepExportConfig
        assert DrawingMetadata().customer == StepExportConfig().organization


_OLD_PLACEHOLDER = '<org name>'
_USER_ORG = 'Acme Engineering'

_CUSTOMER_CELL = re.compile(
    r'<text[^>]*>CUSTOMER</text>\s*<text[^>]*>([^<]*)</text>'
)


def _customer_cell(svg: str) -> str:
    from xml.sax.saxutils import unescape
    found = _CUSTOMER_CELL.findall(svg)
    assert found, 'title block has no CUSTOMER value'
    return unescape(found[0])


def _pdf_page_texts(path: Path) -> list:
    """Decoded page content streams. Same ASCII85+Flate shape as the
    title-block PDF tests."""
    import base64
    import re
    import zlib

    data = Path(path).read_bytes()
    pattern = re.compile(
        br'/Filter\s*\[\s*/ASCII85Decode\s*/FlateDecode\s*\]'
        br'\s*/Length\s+(\d+)\s*>>\s*stream\r?\n'
    )
    pages = []
    for match in pattern.finditer(data):
        raw = data[match.end():match.end() + int(match.group(1))]
        inflated = zlib.decompress(base64.a85decode(raw, adobe=True))
        pages.append(inflated.decode('latin-1'))
    if pages:
        return pages
    return [data.decode('latin-1', errors='replace')]


def _dxf_texts(path: Path) -> list:
    ezdxf = pytest.importorskip('ezdxf')
    doc = ezdxf.readfile(path)
    return [entity.dxf.text for entity in doc.modelspace().query('TEXT')]


class TestTheTitleBlockStampsKenforma:
    """The shipped default reaches the title block, and a set name wins.

    SVG is the template backend. DXF, PDF, and LaTeX draw the same
    slots from ``title_block_spec``, so the name has to agree on all
    four. None of these compare exported bytes, so header timestamps
    stay unpinned on purpose.
    """

    def _drawing(self, customer=None):
        from kenforma.drawing import Drawing, DrawingMetadata, Sheet
        metadata = (DrawingMetadata() if customer is None
                    else DrawingMetadata(customer=customer))
        return Drawing(sheet=Sheet(431.8, 279.4), metadata=metadata)

    def _export(self, tmp_path, backend, customer=None):
        suffix = {'svg': '.svg', 'dxf': '.dxf', 'pdf': '.pdf',
                  'latex': '.tex'}[backend]
        tag = 'default' if customer is None else 'user'
        out = tmp_path / f'{tag}-{backend}{suffix}'
        self._drawing(customer).export(out, backend=backend)
        return out

    def test_svg_defaults_to_kenforma_and_a_user_value_wins(self, tmp_path,
                                                            monkeypatch):
        monkeypatch.chdir(tmp_path)
        default = self._export(tmp_path, 'svg').read_text(encoding='utf-8')
        user = self._export(tmp_path, 'svg', _USER_ORG).read_text(
            encoding='utf-8')
        assert _customer_cell(default) == 'Kenforma'
        assert _customer_cell(user) == _USER_ORG
        assert _OLD_PLACEHOLDER not in default
        assert _OLD_PLACEHOLDER not in user
        assert '&lt;org name&gt;' not in default
        assert '&lt;org name&gt;' not in user

    def test_dxf_defaults_to_kenforma_and_a_user_value_wins(self, tmp_path,
                                                            monkeypatch):
        monkeypatch.chdir(tmp_path)
        default_path = self._export(tmp_path, 'dxf')
        user_path = self._export(tmp_path, 'dxf', _USER_ORG)
        default_texts = _dxf_texts(default_path)
        user_texts = _dxf_texts(user_path)
        assert 'Kenforma' in default_texts
        assert _USER_ORG in user_texts
        assert 'Kenforma' not in user_texts
        for path in (default_path, user_path):
            body = path.read_text(encoding='utf-8', errors='replace')
            assert _OLD_PLACEHOLDER not in body

    def test_pdf_and_latex_agree(self, tmp_path, monkeypatch):
        pytest.importorskip('reportlab')
        monkeypatch.chdir(tmp_path)
        pdf = _pdf_page_texts(self._export(tmp_path, 'pdf'))
        user_pdf = _pdf_page_texts(self._export(tmp_path, 'pdf', _USER_ORG))
        tex = self._export(tmp_path, 'latex').read_text(encoding='utf-8')
        user_tex = self._export(tmp_path, 'latex', _USER_ORG).read_text(
            encoding='utf-8')
        assert any('Kenforma' in page for page in pdf)
        assert any(_USER_ORG in page for page in user_pdf)
        assert all(_OLD_PLACEHOLDER not in page for page in pdf + user_pdf)
        assert 'Kenforma' in tex
        assert _USER_ORG in user_tex
        assert _OLD_PLACEHOLDER not in tex
        assert _OLD_PLACEHOLDER not in user_tex
        assert '[T1]{fontenc}' in tex

    def test_tex_escape_leaves_kenforma_alone(self):
        from kenforma.drawing.annotation._latex_helpers import tex_escape
        assert tex_escape(DEFAULT_ORGANISATION) == 'Kenforma'
        assert tex_escape('Smith & Co') == r'Smith \& Co'


class TestNoShippedDefaultCarriesTheOldPlaceholder:
    """The literal that used to be the unconfigured name is not a
    shipped default anymore: not the template, not the loader, and
    not a string any production module can emit."""

    def test_the_template_and_the_loader_agree(self):
        import tomllib

        root = Path(__file__).resolve().parents[1]
        template = (root / 'kenforma.toml').read_text(encoding='utf-8')
        assert _OLD_PLACEHOLDER not in template
        loaded = tomllib.loads(template)
        assert loaded['organisation']['name'] == 'Kenforma'
        assert DEFAULT_ORGANISATION == 'Kenforma'
        assert _OLD_PLACEHOLDER not in DEFAULT_ORGANISATION

    def test_no_production_source_still_ships_it(self):
        root = Path(__file__).resolve().parents[1]
        offenders = []
        for path in (root / 'kenforma').rglob('*'):
            if not path.is_file():
                continue
            if path.suffix not in {'.py', '.template', '.tex', '.toml',
                                   '.json', '.md'}:
                continue
            text = path.read_text(encoding='utf-8')
            if _OLD_PLACEHOLDER in text:
                offenders.append(str(path.relative_to(root)))
        assert offenders == []
