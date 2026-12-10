"""Dialog seeds and the thread span copy in micrometre documents (#4406 UI MED).

A seed is the same physical size in every unit. Before this change a
micrometre document seeded the millimetre numbers (a 10 µm extrude, a
1e-10 m knit tolerance, a 2 µm vent) and the modelled-thread span
message was 1000x off. Counts never scale. cm and m documents convert
Vent, Snap Hook and Mounting Boss seeds too (Andrew 17:24 CT Nov 25,
#4406 FU): before, a cm document opened a 2 cm vent and an m document
a 2 m vent.
"""

from __future__ import annotations

import pytest

from kenforma.ui import (
    product_extrude_conditions as extrude,
    product_knit as knit,
    product_modelled_thread as thread,
    product_mounting_boss as boss,
    product_revolve as revolve,
    product_snap_hook as snap,
    product_vent as vent,
)
from kenforma.ui._unit_seed import mm_seed_text, mm_seed_texts


def test_extrude_seeds_are_10_mm_and_1_mm_in_um():
    assert extrude.default_depth('um') == 10000.0
    assert extrude.default_thickness('um') == 1000.0
    assert revolve.default_thickness_text('um') == '1000'


def test_knit_seed_is_the_api_default_in_um():
    assert knit.seed_tolerance_text('um') == '0.1'
    assert knit.seed_tolerance_text('mm') == '0.0001'


@pytest.mark.parametrize('unit, seeds', [
    ('mm', ('2', '2', '2', '8')),
    ('cm', ('0.2', '2', '2', '0.8')),
    ('m', ('0.002', '2', '2', '0.008')),
    ('um', ('2000', '2', '2', '8000')),
    ('inch', ('0.08', '2', '2', '0.3')),
])
def test_vent_seeds_scale_lengths_not_counts(unit, seeds):
    assert vent.seed_size_texts(unit) == seeds


@pytest.mark.parametrize('unit, seeds', [
    ('mm', ('4', '8', '2', '1.5')),
    ('cm', ('0.4', '0.8', '0.2', '0.15')),
    ('m', ('0.004', '0.008', '0.002', '0.0015')),
    ('um', ('4000', '8000', '2000', '1500')),
    ('inch', ('0.16', '0.32', '0.08', '0.06')),
])
def test_snap_hook_seeds_follow_the_unit(unit, seeds):
    assert snap.seed_size_texts(unit) == seeds


@pytest.mark.parametrize('unit, seeds', [
    ('mm', ('20', '20', '10', '5', '6', '4')),
    ('cm', ('2', '2', '1', '0.5', '0.6', '4')),
    ('m', ('0.02', '0.02', '0.01', '0.005', '0.006', '4')),
    ('um', ('20000', '20000', '10000', '5000', '6000', '4')),
    ('inch', ('0.8', '0.8', '0.4', '0.2', '0.24', '4')),
])
def test_mounting_boss_seeds_keep_the_fin_count(unit, seeds):
    assert boss.seed_size_texts(unit) == seeds


def test_thread_span_message_is_in_um():
    draft = thread.ThreadDraft(
        selector='Shaft.side', spec='M6x1', length=30000, method='cut',
        length_unit='um')
    text = 'Part.thread(offset+length) is too long (30 mm > 20 mm).'
    assert thread._user_facing_host_error(text, draft) == (
        thread.span_exceeded_message(30000, 20000, 'um'))


@pytest.mark.parametrize('unit', ['mm', 'MM', 'inch', 'in', 'parsec'])
def test_mm_seed_text_leaves_mm_inch_and_unknown_units(unit):
    assert mm_seed_text('1.5', unit) == '1.5'


@pytest.mark.parametrize('unit, text', [
    ('cm', '0.15'), ('centimetre', '0.15'), ('m', '0.0015'),
    ('meter', '0.0015'), ('metre', '0.0015'), ('um', '1500'),
])
def test_mm_seed_text_converts_metric_units(unit, text):
    assert mm_seed_text('1.5', unit) == text


def test_mm_seed_texts_keeps_counts():
    assert mm_seed_texts(('2', '3'), 'um', counts=(1,)) == ('2000', '3')
