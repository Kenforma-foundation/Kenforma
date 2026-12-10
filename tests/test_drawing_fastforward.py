"""
tests/test_drawing_fastforward.py
=================================
Fast-forward rules 3 and 4, and the three moments a stale pin passes.

``docs/drawings-architecture.md``'s fast-forward table has four rules.
Rule 4 — *drawing-relevant geometry hash differs* — is the hard error
that makes a pin worth having. Rule 3 — *geometry hash differs, the
drawing-relevant one matches* — updates the pins and logs instead, and
until now was **not built**: ``Drawing.load_part`` raised on any
mismatch, which the architecture doc itself called the conservative
fallback, "until then".

The obstacle was sequencing, not difficulty. A ``.kendraw`` loads its
part at the top of the file and builds views and annotations
afterwards, so at ``load_part`` time there is no annotation graph and
nothing can say whether the change touched what the sheet shows.
Andrew's answer (D6 item 2) moves the decision to where the question is
answerable:

    load_part   records the mismatch on the PartRef, and logs
    export      warns, and renders anyway — a draft is what you look at
                while deciding
    release     rule 4 raises; rule 3 fast-forwards the pin and logs

The comparison is ``Drawing.relevance_hash()`` against
``pinned_relevance_hash``. A drawing that declared no relevance pin gets
rule 4, because ``relevance.is_relevant`` treats an unknown state as
relevant — letting a sheet that never said what it was pinned to fast
forward would be trusting a comparison nobody made. That is also why no
drawing shipped before this changes behaviour at release.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.drawing import Drawing, DrawingMetadata, Sheet
from kenforma.drawing.document import PartGeometryChangedError


BRACKET = str(Path('examples/bracket.kenforma').resolve())


def _drawing(pinned_relevance_hash=None, **kw):
    return Drawing(sheet=Sheet.B(),
                   metadata=DrawingMetadata(title='T', drawing_number='X'),
                   pinned_relevance_hash=pinned_relevance_hash, **kw)


def _loaded(geometry_hash=None, **kw):
    """A drawing with the bracket loaded, optionally against a bad pin."""
    d = _drawing(**kw)
    d.load_part('/anywhere/fake.kendraw', BRACKET,
                geometry_hash=geometry_hash)
    return d


# ── Moment 1: load ────────────────────────────────────────────────────────────

class TestLoadRecords:

    def test_a_matching_pin_is_not_stale(self):
        from kenforma.geometry import part_geometry_hash

        part = _loaded().part_refs[0].part
        d = _loaded(geometry_hash=part_geometry_hash(part))

        assert d.stale_part_refs() == []
        assert not d.part_refs[0].geometry_changed

    def test_a_stale_pin_is_recorded_and_does_not_raise(self):
        d = _loaded(geometry_hash='sha256:stale')

        assert len(d.stale_part_refs()) == 1
        assert d.part_refs[0].pinned_geometry_hash == 'sha256:stale'

    def test_no_pin_at_all_is_not_stale(self):
        """Nothing declared is not the same as something that moved."""
        assert _loaded().stale_part_refs() == []

    def test_the_computed_hash_is_still_available(self):
        """`geometry_hash` stays the computed value, as its docstring
        has always promised; the declared one sits beside it."""
        from kenforma.geometry import part_geometry_hash

        d = _loaded(geometry_hash='sha256:stale')
        ref = d.part_refs[0]

        assert ref.geometry_hash == part_geometry_hash(ref.part)


# ── Moment 2: export ──────────────────────────────────────────────────────────

class TestExportWarns:

    def test_a_stale_pin_still_exports(self, tmp_path):
        d = _loaded(geometry_hash='sha256:stale')

        out = d.export(tmp_path / 'sheet.svg')

        assert out.exists()

    def test_and_says_so(self, tmp_path, caplog):
        d = _loaded(geometry_hash='sha256:stale')

        with caplog.at_level(logging.WARNING):
            d.export(tmp_path / 'sheet.svg')

        assert any('sha256:stale' in r.getMessage() for r in caplog.records)

    def test_a_clean_drawing_says_nothing_about_pins(self, tmp_path, caplog):
        d = _loaded()

        with caplog.at_level(logging.WARNING):
            d.export(tmp_path / 'sheet.svg')

        assert not [r for r in caplog.records
                    if 'pinned' in r.getMessage()]


# ── Moment 3: release ─────────────────────────────────────────────────────────

class TestReleaseAdjudicates:

    def test_rule_4_refuses_when_the_relevant_hash_differs(self, tmp_path):
        """The pinned relevance hash is wrong, so the change reaches
        what the sheet shows as far as anyone can tell."""
        d = _loaded(geometry_hash='sha256:stale',
                    pinned_relevance_hash='sha256:not-what-it-is-now')

        with pytest.raises(PartGeometryChangedError) as exc:
            d.release(tmp_path / 'sheet.tex')

        assert 'sha256:stale' in str(exc.value)

    def test_the_refusal_names_both_hashes(self, tmp_path):
        """A stale-drawing error whose message does not say what moved
        sends you back to the terminal to find out."""
        d = _loaded(geometry_hash='sha256:stale',
                    pinned_relevance_hash='sha256:wrong')

        with pytest.raises(PartGeometryChangedError) as exc:
            d.release(tmp_path / 'sheet.tex')

        message = str(exc.value)
        assert 'bracket.kenforma' in message
        assert 'drawing-relevant hash' in message
        assert d.relevance_hash() in message

    def test_no_relevance_pin_still_refuses(self, tmp_path):
        """Every drawing that shipped before this. An unknown state is
        not a match, so rule 4 applies and the behaviour is unchanged."""
        d = _loaded(geometry_hash='sha256:stale')

        with pytest.raises(PartGeometryChangedError):
            d.release(tmp_path / 'sheet.tex')

    def test_rule_3_fast_forwards_when_the_relevant_hash_matches(self,
                                                                 tmp_path):
        """The part moved somewhere this sheet does not look. This is
        the rule that was specified in D2 and unbuilt until now."""
        d = _loaded(geometry_hash='sha256:stale')
        d.pinned_relevance_hash = d.relevance_hash()

        d.release(tmp_path / 'sheet.tex')

        assert d.stale_part_refs() == []
        assert d.part_refs[0].pinned_geometry_hash == \
            d.part_refs[0].geometry_hash

    def test_rule_3_says_what_it_did(self, tmp_path, caplog):
        """'Update the pins and log' — the architecture doc's own audit
        line for this rule is "Part changed; not in any view/annotation"."""
        d = _loaded(geometry_hash='sha256:stale')
        d.pinned_relevance_hash = d.relevance_hash()

        with caplog.at_level(logging.WARNING):
            d.release(tmp_path / 'sheet.tex')

        messages = ' '.join(r.getMessage() for r in caplog.records)
        assert 'not in any view or annotation' in messages
        assert 'sha256:stale' in messages

    def test_rule_3_rewrites_the_pin_in_the_kendraw(self, tmp_path):
        """"Update the pins" is half the rule, and the half that is not
        in memory. Through the same ``_rewrite_hash_in_kendraw`` the
        file-hash path has used since D2, so a fast-forwarded drawing's
        source is updated the way an author would update it and the
        next run is clean."""
        kendraw = tmp_path / 'sheet.kendraw'
        kendraw.write_text(
            "part = Drawing.load_part(__file__, 'bracket.kenforma',\n"
            "                         geometry_hash='sha256:stale')\n", encoding='utf-8')

        d = _drawing()
        d.load_part(str(kendraw), BRACKET, geometry_hash='sha256:stale')
        d.pinned_relevance_hash = d.relevance_hash()
        d.release(tmp_path / 'sheet.tex')

        source = kendraw.read_text(encoding='utf-8')
        assert 'sha256:stale' not in source
        assert d.part_refs[0].geometry_hash in source

    def test_rule_4_leaves_the_kendraw_alone(self, tmp_path):
        """A refused release must not have edited the author's file on
        the way to refusing."""
        kendraw = tmp_path / 'sheet.kendraw'
        kendraw.write_text("geometry_hash='sha256:stale'\n", encoding='utf-8')

        d = _drawing(pinned_relevance_hash='sha256:wrong')
        d.load_part(str(kendraw), BRACKET, geometry_hash='sha256:stale')
        with pytest.raises(PartGeometryChangedError):
            d.release(tmp_path / 'sheet.tex')

        assert 'sha256:stale' in kendraw.read_text(encoding='utf-8')

    def test_a_clean_drawing_releases(self, tmp_path):
        from kenforma.geometry import part_geometry_hash

        part = _loaded().part_refs[0].part
        d = _loaded(geometry_hash=part_geometry_hash(part))

        assert d.release(tmp_path / 'sheet.tex').exists()


# ── The hash itself ───────────────────────────────────────────────────────────

class TestRelevanceHash:

    def test_it_is_a_sha256_string(self):
        assert _loaded().relevance_hash().startswith('sha256:')

    def test_it_is_stable_across_calls(self):
        d = _loaded()

        assert d.relevance_hash() == d.relevance_hash()

    def test_it_is_not_the_part_hash(self):
        """Different questions: one is 'did the part change', the other
        'did anything this drawing shows change'."""
        d = _loaded()

        assert d.relevance_hash() != d.part_refs[0].geometry_hash

    def test_it_is_not_cached(self):
        """A drawing is mutable up to the moment it renders, so a
        cached relevance hash would be a stale one waiting to be
        trusted. Annotating must move it."""
        from kenforma.drawing.annotation.gdt import (
            Characteristic, FeatureControlFrame, ToleranceZone,
        )

        d = _loaded()
        before = d.relevance_hash()
        view = d.view(_top_view(d.part_refs[0].part))
        d.annotate(FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            applies_to=view.face(
                d.part_refs[0].part.named_face('Boss1.top')),
            pos=(240.0, 200.0)))

        assert d.relevance_hash() != before


def _top_view(part):
    from kenforma.drawing.view.orthographic import OrthographicView

    return OrthographicView(part=part, projection='top', pos=(150.0, 150.0))
