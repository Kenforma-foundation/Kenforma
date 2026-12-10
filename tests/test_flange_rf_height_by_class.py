"""B16.5 raised-face height by pressure class (#4592 QA2 FU2, LOW).

ASME B16.5 para 6.4.1: Classes 150 and 300 carry a 1/16 in raised face;
Classes 400 and up carry 1/4 in. v1 ships only the Class 150 and 300
tables, so ``flange_spec`` refuses Class 400. These pins keep the
constants, the ``<= 300`` split and the v1 refusal from drifting apart
until Class 400+ tables land. Plain tier, no display mark.
"""
from __future__ import annotations

import pytest

import kenforma.flange as fl


def test_rf_height_constants():
    assert fl._RF_HEIGHT_LOW == 0.0625
    assert fl._RF_HEIGHT_HIGH == 0.25


@pytest.mark.parametrize('pressure_class', [150, 300])
def test_low_classes_get_the_sixteenth_inch_face(pressure_class):
    assert fl.flange_spec(4, pressure_class, 'RF').raised_face_height == 0.0625


@pytest.mark.parametrize('pressure_class', [400, 600])
def test_class_400_and_up_get_the_quarter_inch_face(monkeypatch,
                                                    pressure_class):
    # Borrow the Class 300 rows only to reach the split; the RF height
    # is chosen by class, not by the table rows.
    tables = dict(fl._TABLES)
    tables[pressure_class] = fl._TABLES[300]
    monkeypatch.setattr(fl, '_TABLES', tables)
    assert fl.flange_spec(4, pressure_class, 'RF').raised_face_height == 0.25
    assert fl.flange_spec(4, pressure_class, 'FF').raised_face_height == 0.0
    assert fl.flange_spec(4, pressure_class, 'RTJ').raised_face_height == 0.0


def test_v1_refuses_class_400():
    assert sorted(fl._TABLES) == [150, 300]
    with pytest.raises(ValueError, match=r'^Pressure class 400 not in v1 table\. '
                                         r'Supported: \[150, 300\]$'):
        fl.flange_spec(4, 400)
