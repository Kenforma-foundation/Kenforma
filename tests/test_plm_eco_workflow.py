"""Tests for kenforma.plm.eco_workflow (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.plm.bom_diff import BOMNode
from kenforma.plm.eco_workflow import (
    ECOStatus,
    ECOWorkflowError,
    ECOWorkflowManager,
)
from kenforma.plm.vault import LifecycleState, LocalRevisionVault


def _seed_released_part(vault: LocalRevisionVault, tmp_path: Path, pn: str) -> None:
    src = tmp_path / f'{pn}.kenforma'
    src.write_text(f'# part {pn}\n', encoding='utf-8')
    vault.create_or_checkin(pn, src, user='alice', message='Initial release')
    vault.transition_state(pn, LifecycleState.IN_REVIEW, user='alice')
    vault.transition_state(pn, LifecycleState.RELEASED, user='alice')


class TestECOWorkflow:
    def test_full_happy_path_with_bom_diff_and_vault_revision_bump(self, tmp_path: Path) -> None:
        vault = LocalRevisionVault(tmp_path / 'vault')
        _seed_released_part(vault, tmp_path, 'PN-BRACKET')
        _seed_released_part(vault, tmp_path, 'PN-BOLT')
        assert vault.get_item('PN-BRACKET').current_revision == 'A'
        assert vault.get_item('PN-BOLT').current_revision == 'A'

        old_bom = BOMNode(
            'ASM-1', 'A', 'Top Assembly', qty=1, children=(
                BOMNode('PN-BRACKET', 'A', 'Bracket', qty=1, unit_cost_usd=12.0),
                BOMNode('PN-BOLT', 'A', 'M6 Bolt', qty=4, unit_cost_usd=0.5),
            ),
        )
        new_bom = BOMNode(
            'ASM-1', 'A', 'Top Assembly', qty=1, children=(
                BOMNode('PN-BRACKET', 'B', 'Bracket', qty=1, unit_cost_usd=11.0),
                BOMNode('PN-BOLT', 'A', 'M6 Bolt', qty=6, unit_cost_usd=0.5),
            ),
        )

        mgr = ECOWorkflowManager(vault)
        eco = mgr.create_eco(
            'ECO-101',
            'Stiffen bracket & add 2 bolts',
            author='alice',
            old_bom=old_bom,
            new_bom=new_bom,
            required_roles=('mechanical', 'manufacturing', 'quality'),
        )
        assert eco.status == ECOStatus.DRAFT
        assert 'PN-BRACKET' in eco.affected_part_numbers
        assert 'PN-BOLT' in eco.affected_part_numbers
        assert eco.bom_diff_summary is not None

        # Cannot implement while DRAFT
        with pytest.raises(ECOWorkflowError, match='APPROVED'):
            mgr.implement_eco('ECO-101', user='release_eng')

        eco = mgr.submit_eco('ECO-101')
        assert eco.status == ECOStatus.SUBMITTED

        # Partial signoffs stay SUBMITTED
        eco = mgr.record_signoff('ECO-101', 'bob', 'mechanical', True, 'FEA ok')
        assert eco.status == ECOStatus.SUBMITTED
        eco = mgr.record_signoff('ECO-101', 'carol', 'manufacturing', True, 'DFM ok')
        assert eco.status == ECOStatus.SUBMITTED
        with pytest.raises(ECOWorkflowError, match='APPROVED'):
            mgr.implement_eco('ECO-101', user='release_eng')

        # Final required signoff transitions to APPROVED
        eco = mgr.record_signoff('ECO-101', 'dave', 'quality', True, 'QA ok')
        assert eco.status == ECOStatus.APPROVED

        # Implement bumps both released vault parts A -> B
        eco = mgr.implement_eco('ECO-101', user='release_eng')
        assert eco.status == ECOStatus.IMPLEMENTED
        assert eco.implemented_revisions_map == {'PN-BOLT': 'B', 'PN-BRACKET': 'B'}
        assert vault.get_item('PN-BRACKET').current_revision == 'B'
        assert vault.get_item('PN-BRACKET').latest.state == LifecycleState.WIP
        assert vault.get_item('PN-BOLT').current_revision == 'B'

        # Markdown & JSON roundtrip
        md = mgr.to_markdown('ECO-101')
        assert '# ECO-101:' in md
        assert 'IMPLEMENTED' in md
        assert '`PN-BRACKET` -> Rev `B`' in md
        payload = mgr.to_dict('ECO-101')
        assert json.loads(json.dumps(payload)) == payload

    def test_rejection_blocks_implementation_and_invalid_inputs_refused(self, tmp_path: Path) -> None:
        vault = LocalRevisionVault(tmp_path / 'vault_rej')
        _seed_released_part(vault, tmp_path, 'PN-100')
        mgr = ECOWorkflowManager(vault)
        mgr.create_eco(
            'ECO-202', 'Cost down', author='alice',
            affected_part_numbers=('PN-100',),
            required_roles=('mechanical', 'quality'),
        )
        mgr.submit_eco('ECO-202')
        eco = mgr.record_signoff('ECO-202', 'dave', 'quality', False, 'Tolerance risk')
        assert eco.status == ECOStatus.REJECTED

        with pytest.raises(ECOWorkflowError, match='APPROVED'):
            mgr.implement_eco('ECO-202', user='release_eng')
        # Vault part was NOT bumped
        assert vault.get_item('PN-100').current_revision == 'A'

        # Refusals
        with pytest.raises(ECOWorkflowError, match='already exists'):
            mgr.create_eco('ECO-202', 'Dup', author='alice')
        with pytest.raises(ValueError, match='both old_bom and new_bom'):
            mgr.create_eco('ECO-203', 'Half BOM', author='alice', old_bom=BOMNode('A', 'A', 'Part A'))
        with pytest.raises(ECOWorkflowError, match='SUBMITTED'):
            mgr.record_signoff('ECO-202', 'bob', 'mechanical', True)
        with pytest.raises(ECOWorkflowError, match='DRAFT'):
            mgr.submit_eco('ECO-202')
        with pytest.raises(KeyError, match='not found'):
            mgr.get_eco('ECO-999')
        assert [e.eco_id for e in mgr.list_ecos()] == ['ECO-202']


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self, tmp_path: Path) -> None:
        code = (
            "import sys; "
            "from kenforma.plm.vault import LocalRevisionVault; "
            "from kenforma.plm.eco_workflow import ECOWorkflowManager; "
            f"v = LocalRevisionVault({str(tmp_path / 'v')!r}); "
            "m = ECOWorkflowManager(v); "
            "e = m.create_eco('ECO-1', 'Init', 'alice'); "
            "assert e.eco_id == 'ECO-1'; "
            "bad = [k for k in sys.modules if k.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
            "assert not bad, f'Heavy modules loaded: {bad}'"
        )
        proc = subprocess.run(
            [sys.executable, '-c', code],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
