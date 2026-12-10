"""
tests/test_drawing_bom.py
==========================
The bill of materials, and the balloon that carries its item number.

``docs/phase-d6-assembly-drawing-design.md`` §4 and two of Andrew's four
answers:

* **Q1 — the roll-up key is the source path**, with a warning when two
  rows share a geometry hash. Both halves are tested: the grouping, and
  the warning that stops the grouping from being silent about what the
  geometry says.
* **Q4 — one balloon per BOM row.** ``Balloon.for_instance`` is the
  constructor that makes that true by looking the number up instead of
  taking it from the author.

The contract worth being strict about
--------------------------------------
**The item number comes from the list.** A wrong quantity is arithmetic
a reader can check against the picture; a balloon reading 3 where it
meant 4 looks exactly like a balloon reading 3. So the number is
assigned in one place and read from there.

Split by cost: the pure-Python half needs no B-rep, and only the tests
that project geometry are marked ``occ``.
"""

from __future__ import annotations

import pytest

from kenforma.drawing.bom import (                             # noqa: E402
    BOMRow,
    BillOfMaterials,
    bill_of_materials,
)


# ── The roll-up, without a kernel ─────────────────────────────────────────────

class _FakePart:
    def __init__(self, name, material=None):
        self.name = name
        self.material = material


class _FakeMaterial:
    def __init__(self, name):
        self.name = name


class _FakeInstance:
    def __init__(self, name, source, part, remote=None):
        self.name = name
        self.source_path = source
        self.part = part
        self.remote = remote


class _FakeAssembly:
    def __init__(self, *instances):
        self.instances = list(instances)
        self.name = 'fake'


def _assembly(*specs):
    """``(instance name, source, part name)`` triples."""
    return _FakeAssembly(*[
        _FakeInstance(n, s, _FakePart(p, _FakeMaterial('Steel')))
        for n, s, p in specs
    ])


class TestTheRollUp:
    """Andrew's Q1: the source path makes the row."""

    def test_one_file_inserted_four_times_is_one_row(self, monkeypatch):
        monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                            lambda part: f'sha256:{part.name}')
        bom = bill_of_materials(_assembly(
            ('hull', '/p/hull.kenforma', 'hull'),
            *[(f'wing_{i}', '/p/wing.kenforma', 'wing') for i in range(4)],
        ))
        assert len(bom) == 2
        hull, wing = bom.rows
        assert (hull.quantity, wing.quantity) == (1, 4)
        assert wing.instances == ('wing_0', 'wing_1', 'wing_2', 'wing_3')

    def test_item_numbers_run_in_order_of_first_appearance(self, monkeypatch):
        monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                            lambda part: f'sha256:{part.name}')
        bom = bill_of_materials(_assembly(
            ('a', '/p/a.kenforma', 'a'),
            ('b', '/p/b.kenforma', 'b'),
            ('a2', '/p/a.kenforma', 'a'),
            ('c', '/p/c.kenforma', 'c'),
        ))
        assert [r.item for r in bom] == [1, 2, 3]
        assert [r.source.rsplit('/', 1)[-1] for r in bom] == [
            'a.kenforma', 'b.kenforma', 'c.kenforma']

    def test_every_instance_lands_in_exactly_one_row(self, monkeypatch):
        monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                            lambda part: f'sha256:{part.name}')
        assembly = _assembly(
            ('hull', '/p/hull.kenforma', 'hull'),
            *[(f'wing_{i}', '/p/wing.kenforma', 'wing') for i in range(4)],
        )
        bom = bill_of_materials(assembly)
        assert bom.total_quantity == len(assembly.instances)
        for instance in assembly.instances:
            assert bom.row_for(instance.name) is not None

    def test_an_unresolved_part_is_reported_not_dropped_quietly(
            self, monkeypatch):
        monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                            lambda part: 'sha256:x')
        assembly = _assembly(('a', '/p/a.kenforma', 'a'))
        assembly.instances.append(_FakeInstance('broken', '/p/b.kenforma',
                                                None))
        bom = bill_of_materials(assembly)
        assert len(bom) == 1
        assert any('broken' in w for w in bom.warnings), (
            'a list that quietly omits a part is worse than one that says '
            'it could not read it')

    def test_row_for_an_unknown_instance_is_none(self, monkeypatch):
        monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                            lambda part: 'sha256:x')
        bom = bill_of_materials(_assembly(('a', '/p/a.kenforma', 'a')))
        assert bom.row_for('nobody') is None


class TestTheSharedGeometryWarning:
    """The other half of Q1's answer.

    Grouping by source path says what the author said. The warning says
    what the geometry says, so neither is silent — two files that build
    the same solid are one part to a vendor, and that is worth knowing
    whether it was intended or a copy-paste.
    """

    def test_two_files_with_one_geometry_warn(self, monkeypatch):
        monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                            lambda part: 'sha256:identical')
        bom = bill_of_materials(_assembly(
            ('a', '/p/original.kenforma', 'a'),
            ('b', '/p/copy.kenforma', 'b'),
        ))
        assert len(bom) == 2, 'they are still two rows — that is the answer'
        assert len(bom.warnings) == 1
        warning = bom.warnings[0]
        assert 'original.kenforma' in warning and 'copy.kenforma' in warning

    def test_distinct_geometry_does_not_warn(self, monkeypatch):
        monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                            lambda part: f'sha256:{part.name}')
        bom = bill_of_materials(_assembly(
            ('a', '/p/a.kenforma', 'a'),
            ('b', '/p/b.kenforma', 'b'),
        ))
        assert bom.warnings == ()

    def test_one_file_used_twice_does_not_warn(self, monkeypatch):
        """It is one row, so there is nothing to compare."""
        monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                            lambda part: 'sha256:same')
        bom = bill_of_materials(_assembly(
            ('a', '/p/a.kenforma', 'a'),
            ('a2', '/p/a.kenforma', 'a'),
        ))
        assert len(bom) == 1
        assert bom.warnings == ()

    def test_a_hash_that_refuses_does_not_sink_the_list(self, monkeypatch):
        """``part_geometry_hash`` refuses rather than guesses when it
        meets a parameter it cannot serialize. That is right for a
        change-detector and the wrong reason to refuse to draw a list."""
        def refuse(part):
            raise TypeError('mystery parameter')

        monkeypatch.setattr('kenforma.geometry.part_geometry_hash', refuse)
        bom = bill_of_materials(_assembly(('a', '/p/a.kenforma', 'a')))
        assert len(bom) == 1
        assert bom.rows[0].geometry_hash is None
        assert any('hash unavailable' in w for w in bom.warnings)


class TestTheColumnsThatDoNotExistYet:
    """Andrew's Q3 put a part number and a description on the ``Part``;
    the kernel seat is adding them. Read forward so the day they land,
    the list grows two columns and nothing here changes."""

    def test_they_are_none_on_a_part_without_them(self, monkeypatch):
        monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                            lambda part: 'sha256:x')
        row = bill_of_materials(_assembly(('a', '/p/a.kenforma', 'a'))).rows[0]
        assert row.part_number is None
        assert row.description is None

    def test_they_are_read_when_the_part_has_them(self, monkeypatch):
        monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                            lambda part: 'sha256:x')
        assembly = _assembly(('a', '/p/a.kenforma', 'a'))
        assembly.instances[0].part.part_number = 'VAS-1234'
        assembly.instances[0].part.description = 'Machined from bar'
        row = bill_of_materials(assembly).rows[0]
        assert row.part_number == 'VAS-1234'
        assert row.description == 'Machined from bar'


def test_a_remote_row_says_so(monkeypatch):
    """A part pinned in another repository (C1.c) has no other way to
    announce itself on a released sheet."""
    monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                        lambda part: 'sha256:x')
    assembly = _assembly(('a', '/p/a.kenforma', 'a'))
    local = bill_of_materials(assembly).rows[0]
    assert local.is_remote is False

    assembly.instances[0].remote = object()
    assert bill_of_materials(assembly).rows[0].is_remote is True


def test_the_collection_is_iterable_and_sized(monkeypatch):
    monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                        lambda part: f'sha256:{part.name}')
    bom = bill_of_materials(_assembly(
        ('a', '/p/a.kenforma', 'a'), ('b', '/p/b.kenforma', 'b')))
    assert isinstance(bom, BillOfMaterials)
    assert len(bom) == 2
    assert [r.item for r in bom] == [1, 2]
    assert all(isinstance(r, BOMRow) for r in bom)


# ── The balloon ───────────────────────────────────────────────────────────────

class TestTheBalloonTakesItsNumberFromTheList:

    @staticmethod
    def _bom(monkeypatch):
        monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                            lambda part: f'sha256:{part.name}')
        return bill_of_materials(_assembly(
            ('hull', '/p/hull.kenforma', 'hull'),
            *[(f'wing_{i}', '/p/wing.kenforma', 'wing') for i in range(4)],
        ))

    def test_for_instance_looks_the_item_up(self, monkeypatch):
        from kenforma.drawing.annotation import Balloon

        bom = self._bom(monkeypatch)
        balloon = Balloon.for_instance(bom, 'wing_2', applies_to=object(),
                                       pos=(10, 20))
        assert balloon.item == 2, 'the wing row, not the wing instance index'

    def test_every_instance_in_a_row_gets_that_row_s_number(self,
                                                            monkeypatch):
        """Q4: one balloon per row. Whichever of the four wings an
        author balloons, the number is the same."""
        from kenforma.drawing.annotation import Balloon

        bom = self._bom(monkeypatch)
        items = {Balloon.for_instance(bom, f'wing_{i}', applies_to=object()).item
                 for i in range(4)}
        assert items == {2}

    def test_an_instance_in_no_row_raises_rather_than_guessing(self,
                                                               monkeypatch):
        from kenforma.drawing.annotation import Balloon

        bom = self._bom(monkeypatch)
        with pytest.raises(KeyError) as excinfo:
            Balloon.for_instance(bom, 'wing_9', applies_to=object())
        message = str(excinfo.value)
        assert 'wing_9' in message
        assert 'wing_0' in message, 'the error should list what is there'

    def test_a_balloon_with_no_item_refuses_to_exist(self):
        from kenforma.drawing.annotation import Balloon

        with pytest.raises(ValueError) as excinfo:
            Balloon(applies_to=object())
        assert 'for_instance' in str(excinfo.value), (
            'the error should point at the constructor that keeps the '
            'sheet and the list in agreement')

    def test_it_carries_no_tolerance(self, monkeypatch):
        from kenforma.drawing.annotation import Balloon

        bom = self._bom(monkeypatch)
        assert Balloon.for_instance(
            bom, 'hull', applies_to=object()).uses_default_tolerance() is False

    def test_its_text_form_is_the_number_in_parentheses(self, monkeypatch):
        from kenforma.drawing.annotation import Balloon

        bom = self._bom(monkeypatch)
        assert str(Balloon.for_instance(bom, 'hull',
                                        applies_to=object())) == '(1)'


# ── On a real assembly, through every backend ─────────────────────────────────

@pytest.mark.occ
class TestTheBalloonOnARealAssembly:
    """The pure-Python tests above prove the contract; this proves it
    draws. Every backend, because a balloon that renders in SVG and
    fails in reportlab is a released sheet that fails at release."""

    @staticmethod
    @pytest.fixture(scope='class')
    def sheet():
        # staticmethod: a class-scoped fixture defined as an instance
        # method is deprecated, because the instance it runs on is not
        # the one the tests get.
        pytest.importorskip('OCC.Core')

        from kenforma.drawing import (
            AssemblyView, Drawing, DrawingMetadata, Sheet,
        )
        from kenforma.drawing.annotation import Balloon
        from kenforma.runner import KenformaRunner

        assembly = KenformaRunner().run('examples/starfighter.kenforma').assembly
        drawing = Drawing(sheet=Sheet.D(scale='1:2'),
                          metadata=DrawingMetadata(title='Starfighter'))
        view = drawing.view(AssemblyView(assembly=assembly, projection='front',
                                         pos=(420, 300), scale=0.5))
        bom = bill_of_materials(assembly)
        for instance, face, pos in (
                ('hull', 'HullBarrel', (250, 470)),
                ('wing_0', 'WingRoot', (150, 250)),
                ('engine_0', 'Nacelle.lateral_0', (140, 150)),
                ('cannon_0', 'Barrel.lateral_0', (610, 470))):
            drawing.annotate(Balloon.for_instance(
                bom, instance,
                applies_to=view.face(view.named_face(instance, face)),
                pos=pos))
        return drawing, bom

    def test_the_starfighter_rolls_up_to_four_rows(self, sheet):
        _drawing, bom = sheet
        assert [(r.item, r.quantity) for r in bom] == [
            (1, 1), (2, 4), (3, 4), (4, 4)]
        assert bom.total_quantity == 13
        assert bom.warnings == (), bom.warnings

    def test_the_wings_are_one_row_of_four(self, sheet):
        _drawing, bom = sheet
        wings = bom.row_for('wing_0')
        assert wings.quantity == 4
        assert set(wings.instances) == {f'wing_{i}' for i in range(4)}
        assert bom.row_for('wing_3') is wings

    @pytest.mark.parametrize('backend,suffix',
                             [('svg', '.svg'), ('pdf', '.pdf'),
                              ('latex', '.tex')])
    def test_every_balloon_draws_in_every_backend(self, sheet, backend,
                                                  suffix, tmp_path):
        drawing, _bom = sheet
        out = tmp_path / f'assembly{suffix}'
        drawing.export(out, backend=backend)
        assert out.exists() and out.stat().st_size > 0
        assert drawing.last_export_skips == (), (
            f'{backend} skipped {len(drawing.last_export_skips)} balloon(s): '
            + '; '.join(str(s) for s in drawing.last_export_skips))

    def test_the_svg_carries_one_group_per_balloon(self, sheet, tmp_path):
        drawing, _bom = sheet
        out = tmp_path / 'assembly.svg'
        drawing.export(out, backend='svg')
        assert out.read_text(encoding='utf-8').count('class="balloon"') == 4


# ── The parts list ────────────────────────────────────────────────────────────

class TestThePartsListLayout:
    """Pure arithmetic — ``compute_parts_list_geometry`` decides every
    coordinate and the three emitters draw what they are given, so the
    layout is testable without a backend or a kernel."""

    @staticmethod
    def _bom(monkeypatch, rows=3):
        monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                            lambda part: f'sha256:{part.name}')
        return bill_of_materials(_assembly(*[
            (f'i{n}', f'/p/{n}.kenforma', f'part_{n}') for n in range(rows)]))

    def test_there_is_a_header_row_and_one_row_per_item(self, monkeypatch):
        from kenforma.drawing.annotation import (
            PartsList, compute_parts_list_geometry,
        )
        from kenforma.drawing.annotation.parts_list import (
            PARTS_LIST_COLUMNS, PARTS_LIST_ROW_HEIGHT_MM,
        )

        bom = self._bom(monkeypatch, rows=3)
        geom = compute_parts_list_geometry(PartsList(bom=bom, pos=(10, 20)))
        xmin, ymin, xmax, ymax = geom.bbox
        assert (xmin, ymin) == (10, 20)
        assert ymax - ymin == pytest.approx(4 * PARTS_LIST_ROW_HEIGHT_MM)
        assert xmax - xmin == pytest.approx(
            sum(c[1] for c in PARTS_LIST_COLUMNS))

    def test_every_heading_is_drawn_once(self, monkeypatch):
        from kenforma.drawing.annotation import (
            PartsList, compute_parts_list_geometry,
        )
        from kenforma.drawing.annotation.parts_list import PARTS_LIST_COLUMNS

        geom = compute_parts_list_geometry(
            PartsList(bom=self._bom(monkeypatch), pos=(0, 0)))
        drawn = [t[2] for t in geom.texts if t[4]]        # bold == header
        assert drawn == [c[0] for c in PARTS_LIST_COLUMNS]

    def test_item_one_is_at_the_top(self, monkeypatch):
        """The layout choice this module documents rather than claims a
        standard for: the list reads downward from the header."""
        from kenforma.drawing.annotation import (
            PartsList, compute_parts_list_geometry,
        )

        from kenforma.drawing.annotation.parts_list import (
            PARTS_LIST_COLUMNS, PARTS_LIST_PADDING_MM,
        )

        geom = compute_parts_list_geometry(
            PartsList(bom=self._bom(monkeypatch, rows=3), pos=(0, 0)))

        # Selected by column, not by text: every row here has QTY 1, so
        # matching on the string '1' finds the quantity cell as well as
        # the item cell — which a first draft of this test did, and read
        # the table as upside down.
        item_x = PARTS_LIST_PADDING_MM
        qty_x = PARTS_LIST_COLUMNS[0][1] + PARTS_LIST_PADDING_MM
        items = [t for t in geom.texts if t[0] == item_x and not t[4]]
        assert [t[2] for t in items] == ['1', '2', '3']
        assert items[0][1] > items[1][1] > items[2][1]
        assert any(t[0] == qty_x for t in geom.texts), 'QTY column is drawn'

    def test_the_part_column_falls_back_to_the_name(self, monkeypatch):
        """Until the kernel seat lands Andrew's Q3 ``part_number`` there
        is nothing else to put there, and an empty column is worse than
        the name."""
        from kenforma.drawing.annotation import (
            PartsList, compute_parts_list_geometry,
        )

        geom = compute_parts_list_geometry(
            PartsList(bom=self._bom(monkeypatch, rows=1), pos=(0, 0)))
        assert any(t[2] == 'part_0' for t in geom.texts)

    def test_the_part_column_prefers_a_real_part_number(self, monkeypatch):
        from kenforma.drawing.annotation import (
            PartsList, compute_parts_list_geometry,
        )

        monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                            lambda part: 'sha256:x')
        assembly = _assembly(('a', '/p/a.kenforma', 'a_part'))
        assembly.instances[0].part.part_number = 'VAS-1234'
        bom = bill_of_materials(assembly)
        geom = compute_parts_list_geometry(PartsList(bom=bom, pos=(0, 0)))
        drawn = [t[2] for t in geom.texts]
        assert 'VAS-1234' in drawn
        assert 'a_part' not in drawn

    def test_an_empty_list_still_draws_its_header(self, monkeypatch):
        from kenforma.drawing.annotation import (
            PartsList, compute_parts_list_geometry,
        )

        monkeypatch.setattr('kenforma.geometry.part_geometry_hash',
                            lambda part: 'sha256:x')
        geom = compute_parts_list_geometry(
            PartsList(bom=bill_of_materials(_FakeAssembly()), pos=(0, 0)))
        assert geom.lines
        assert all(t[4] for t in geom.texts), 'only the header should be there'

    def test_it_refuses_to_exist_without_a_bom(self):
        from kenforma.drawing.annotation import PartsList

        with pytest.raises(ValueError) as excinfo:
            PartsList(pos=(0, 0))
        assert 'bill_of_materials' in str(excinfo.value)


class TestCellsAreElidedNotOverrun:
    """Counted, not measured — the same deterministic estimate the
    title block's NOTES cell wraps by, for the same reason: three
    backends have three sets of real font metrics, and a table that
    fitted by measurement would be a different table in each."""

    def test_a_long_value_is_elided(self):
        from kenforma.drawing.annotation.parts_list import _fit

        out = _fit('a' * 200, column_width=40.0, height_mm=2.5)
        assert out.endswith('...')
        assert len(out) < 200

    def test_a_short_value_is_untouched(self):
        from kenforma.drawing.annotation.parts_list import _fit

        assert _fit('CFRP', column_width=40.0, height_mm=2.5) == 'CFRP'

    def test_a_column_with_no_room_draws_nothing(self):
        from kenforma.drawing.annotation.parts_list import _fit

        assert _fit('anything', column_width=1.0, height_mm=2.5) == ''

    def test_none_is_empty_not_the_word_none(self):
        from kenforma.drawing.annotation.parts_list import _fit

        assert _fit(None, column_width=40.0, height_mm=2.5) == ''


@pytest.mark.occ
def test_the_parts_list_draws_in_every_backend(tmp_path):
    """A table that renders in SVG and fails in reportlab is a released
    sheet that fails at release."""
    pytest.importorskip('OCC.Core')

    from kenforma.drawing import (
        AssemblyView, Drawing, DrawingMetadata, Sheet,
    )
    from kenforma.drawing.annotation import PartsList
    from kenforma.runner import KenformaRunner

    assembly = KenformaRunner().run('examples/starfighter.kenforma').assembly
    bom = bill_of_materials(assembly)
    drawing = Drawing(sheet=Sheet.D(scale='1:2'),
                      metadata=DrawingMetadata(title='Starfighter'))
    drawing.view(AssemblyView(assembly=assembly, projection='front',
                              pos=(400, 330), scale=0.5))
    drawing.annotate(PartsList(bom=bom, pos=(678.6, 60)))

    for backend, suffix in (('svg', '.svg'), ('pdf', '.pdf'),
                            ('latex', '.tex')):
        out = tmp_path / f'assembly{suffix}'
        drawing.export(out, backend=backend)
        assert out.stat().st_size > 0
        assert drawing.last_export_skips == (), backend

    svg = (tmp_path / 'assembly.svg').read_text(encoding='utf-8')
    assert svg.count('class="parts-list"') == 1
    for material in ('CFRP', 'Inconel 718', 'Ti-6Al-4V'):
        assert material in svg, f'{material} missing from the list'
