# CI flake quarantine

Owned by QA. A quarantined test is not deleted and is not a silent
skip. It stays in the tree, runs under a marker, and is watched.

## When to quarantine

A test that is **red on `main` twice within 7 days** gets:

1. An issue (title names the node id; body links the two runs).
2. `@pytest.mark.quarantine(issue="#N")` on that node (not the
   whole module unless every test in the file is the flake).
3. A one-line entry in `docs/flake-register.md`.

Do not start a fix chain that blocks other merges. The real fix
follows under the issue. Remove the marker in the PR that closes it.

This is the same-day main-red rule in `docs/team-plan.md` (rule 3,
2026-10-02), with the twice-in-7-days bar and the report job added
2026-10-31 (workflow_dispatch only since Andrew 2026-11-21).

## How the marker works

Registered in `pytest.ini` and `tests/conftest.py`. The hook applies
`xfail(strict=False)` so a flake is XFAIL and an unexpected pass is
XPASS that does not fail the run.

The `hardware.yml` job `quarantine` is workflow_dispatch only
(Andrew 2026-11-21; run when a laptop proof is truly needed). It
sets `KENFORMA_QUARANTINE_REPORT=1`, runs `-m quarantine`, and is
`continue-on-error`. It reports the real pass/fail. It does not
block `full`, a merge, or a PR.

```text
# default CI (non-strict xfail)
python -m pytest tests -m "not occ and not gpu and not display and not latex"

# dispatch report (real results; hardware.yml quarantine job)
KENFORMA_QUARANTINE_REPORT=1 python -m pytest tests -m quarantine
```

## Current quarantines

| Node | Issue |
|---|---|
| `tests/test_real_display_focus_workers.py::test_plain_n2_puts_the_real_display_focus_tests_on_one_worker` | #3567 |
| `tests/test_ui_extrude_place.py::test_select_sketch_extrude_writes_source_and_volume` | #3050 (Qt lifecycle family) |
| `tests/test_ui_sketch_trim_preview.py::test_trim_hover_recomputes_when_geometry_under_the_same_name_changes` | #3243 |
| `tests/test_ui_sketch_typed_dimension_display.py::test_not_created_status_sticks_after_real_auto_run_on_extrude` | #3613 (xvfb quick only) |

`tests/test_quarantine_marker.py` pins this table.

## CI-tier quarantine (not a node)

A native crash that kills the process cannot take
`@pytest.mark.quarantine`. The hardware-quick display tier on CPU
runners (`kf-runner-cpu-1` and the other GCE CPU names) is that case:
exit 139, `Fatal Python error: Segmentation fault`, only pytest frames.

Ticket: #3579 (`cpu-runner display tier native segfault (Qt/llvmpipe)`).
`hardware.yml` quick's `Quick display tier (xvfb, llvmpipe)` step is
`continue-on-error` on those CPU runner names only. Pure-Python and
every other tier stay required. GPU and laptop display paths are
unchanged. The step still runs; a red CPU display upload keeps
faulthandler output and any core. Restore the step as required when
the ticket closes.
