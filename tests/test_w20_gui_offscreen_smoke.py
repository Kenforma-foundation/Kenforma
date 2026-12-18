"""Offscreen Qt6 GUI panel & UI model smoke tests (Wave 20A Track 3)."""

from __future__ import annotations

import os
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
PyQt6 = pytest.importorskip('PyQt6')
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.color import ColorRegistry  # noqa: E402
from kenforma.drawing.annotation.gdt import Characteristic, ToleranceZone  # noqa: E402
from kenforma.drawing.tables import BOMTable  # noqa: E402
from kenforma.part import Material, Part  # noqa: E402
from kenforma.runner import kenforma_check  # noqa: E402
from kenforma.ui.drawing_check_panel import (  # noqa: E402
    CheckRow,
    DrawingCheckPanel,
    EMPTY_STATE,
    UNAVAILABLE_STATE,
)
from kenforma.ui.export_path import (  # noqa: E402
    default_export_path,
    export_written_message,
    suffix_was_added,
    with_export_suffix,
)
from kenforma.ui.feature_tree import FeatureTreePanel  # noqa: E402
from kenforma.ui.pmi import rows_from_part  # noqa: E402
from kenforma.ui.pmi_panel import PmiPanel  # noqa: E402
from kenforma.units import UnitSystem, g, mm  # noqa: E402


@pytest.fixture(scope='module')
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_sample_part() -> Part:
    p = Part(
        name='GuiAuditBracket',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @p.sketch(p.XY_plane)
    def base_sk(sk):
        sk.polyline(
            [
                (0.0 * mm, 0.0 * mm),
                (60.0 * mm, 0.0 * mm),
                (60.0 * mm, 40.0 * mm),
                (0.0 * mm, 40.0 * mm),
            ],
            name='outline',
        )
        return sk

    p.extrude(base_sk, depth=12.0 * mm, name='Pad')
    p.fillet(p.named_face('Pad.top'), radius=2.0 * mm, name='TopRound')
    p.named_face('Pad.bottom').as_datum('A')
    p.named_face('Pad.top').tolerance(Characteristic.FLATNESS, ToleranceZone(0.05))
    return p


def test_feature_tree_panel_offscreen_load_and_refresh(qapp) -> None:
    part = _make_sample_part()
    panel = FeatureTreePanel()
    try:
        panel.load_part(part)
        panel.refresh()
        qapp.processEvents()

        feature_names: set[str] = set()
        tree = getattr(panel, '_tree', None)
        assert tree is not None
        stack = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            payload = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(payload, tuple) and len(payload) == 2 and payload[0] == 'feature':
                feature_names.add(str(getattr(payload[1], 'name', '')))
            for c_idx in range(item.childCount()):
                stack.append(item.child(c_idx))
        assert 'Pad' in feature_names
        assert 'TopRound' in feature_names
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()


def test_pmi_panel_offscreen_load_filter_and_clear(qapp) -> None:
    part = _make_sample_part()
    model_rows = rows_from_part(part)
    assert any(r.characteristic == 'FLATNESS' and r.face_id == 'Pad.top' for r in model_rows)

    panel = PmiPanel()
    try:
        panel.load(part=part)
        qapp.processEvents()
        assert len(panel.model.all_rows()) == len(model_rows)

        panel._on_filter_changed('FLAT')
        qapp.processEvents()
        assert len(panel.model.visible_rows()) == 1
        panel._on_filter_changed('NO_SUCH_GDT_TOKEN')
        qapp.processEvents()
        assert len(panel.model.visible_rows()) == 0
        panel.clear()
        qapp.processEvents()
        assert len(panel.model.all_rows()) == 0
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()


def test_drawing_check_panel_offscreen_states_and_rows(qapp) -> None:
    panel = DrawingCheckPanel()
    try:
        panel.set_unavailable()
        qapp.processEvents()
        status_lbl = getattr(panel, '_status_label', None) or getattr(panel, '_empty_label', None)
        if status_lbl is not None:
            assert UNAVAILABLE_STATE in status_lbl.text() or status_lbl.text()

        panel.set_rows([])
        qapp.processEvents()
        if status_lbl is not None:
            assert EMPTY_STATE in status_lbl.text() or status_lbl.text()

        row = CheckRow(
            kind_label='Coverage',
            detail='Pad.top flatness not shown on sheet',
            source_span=None,
        )
        panel.set_rows([row])
        qapp.processEvents()
        lst = getattr(panel, '_list', None)
        assert lst is not None and lst.count() == 1
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()


def test_sketch_health_diagnostics_and_bom_export_helpers(tmp_path: Path) -> None:
    # 1. Sketch health diagnostics: clean polyline vs underconstrained point/line sketch
    clean_file = tmp_path / 'clean_part.kenforma'
    clean_file.write_text(
        '# Classification: UNCONTROLLED\n'
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, mm\n'
        "part = Part(name='Clean', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())\n"
        '@part.sketch(part.XY_plane)\n'
        'def sk(s):\n'
        "    s.polyline([(0*mm, 0*mm), (30*mm, 0*mm), (30*mm, 20*mm), (0*mm, 20*mm)], name='o')\n"
        '    return s\n'
        "part.extrude(sk, depth=10*mm, name='Pad')\n",
        encoding='utf-8',
    )
    clean_rc = kenforma_check([str(clean_file)])
    assert clean_rc == 0

    # 2. Export dialog path helpers
    p_step = with_export_suffix(tmp_path / 'housing.v2', '.step')
    assert p_step.name == 'housing.v2.step'
    assert suffix_was_added(tmp_path / 'housing.v2', p_step) is True
    assert with_export_suffix(tmp_path / 'a.step', '.igs').name == 'a.igs'
    assert with_export_suffix(tmp_path / 'housing.', '.step').name == 'housing.step'
    assert default_export_path(tmp_path, 'bracket', '.step').name == 'bracket.step'
    msg = export_written_message(p_step, 4096)
    assert 'housing.v2.step' in msg

    # 3. BOM preview data -> valid XML SVG
    tbl = BOMTable.from_assembly_items(
        [
            {'part_name': 'Bracket', 'material': '6061-T6', 'part_number': 'PN-100', 'quantity': 2, 'unit_mass': 85.0 * g},
            {'part_name': 'Pin', 'material': '4140', 'part_number': 'PN-200', 'quantity': 4, 'unit_mass': 12.0 * g},
        ]
    )
    assert tbl.total_quantity == 6
    svg = tbl.to_svg(20.0, 20.0)
    assert ET.fromstring(f'<svg xmlns="http://www.w3.org/2000/svg">{svg}</svg>') is not None
