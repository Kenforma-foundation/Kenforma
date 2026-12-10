"""hardware.yml header comments match the job triggers (#4238 QA2 FU-1).

#4238 made the ``quarantine`` job workflow_dispatch only, but two
comments in the ``on:`` block still said the nightly cron runs "the
quarantine report". These pins read the workflow as text, so a comment
that drifts from the job ``if:`` fails here.
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = REPO_ROOT / '.github' / 'workflows' / 'hardware.yml'


def _text() -> str:
    return WORKFLOW.read_text(encoding='utf-8')


def _on_block_comments() -> list[str]:
    """Comment lines from the top of the file down to ``jobs:``."""
    lines = _text().splitlines()
    end = next(i for i, line in enumerate(lines) if line.startswith('jobs:'))
    return [line.strip() for line in lines[:end]
            if line.strip().startswith('#')]


def test_quarantine_job_is_dispatch_only():
    """Precondition: the trigger the comments must describe."""
    lines = _text().splitlines()
    start = lines.index('  quarantine:')
    cond = next(line for line in lines[start + 1:start + 6]
                if line.startswith('    if:'))
    assert cond == "    if: github.event_name == 'workflow_dispatch'"


def test_no_header_comment_says_the_schedule_runs_quarantine():
    joined = ' '.join(c.lstrip('#').strip() for c in _on_block_comments())
    assert 'plus the quarantine report' not in joined


def test_header_says_quarantine_is_dispatch_only():
    joined = ' '.join(c.lstrip('#').strip() for c in _on_block_comments())
    assert 'quarantine report job is workflow_dispatch only' in joined
    assert 'quarantine report is dispatch-only' in joined
