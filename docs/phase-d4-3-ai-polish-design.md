# Phase D4.3 — AI polish via Claude API

**Status:** Design. Code follows.
**Scope:** ~1 commit. AI polish phase for the auto-dim pipeline.
**Sponsor:** Andrew. Refine the deterministic auto-dim output by pruning redundant dimensions, adjusting placement, and applying engineering judgment Claude can bring.
**Effort estimate:** 1 commit, ~350 lines code + ~25 tests.

## What this document is

The fifth and last commit of D4 (auto-dim). D4.2's deterministic
phase produces a structured set of DimensionIntent objects;
D4.3 sends that set to the Claude API and gets back a refined
version. The deterministic phase is the substrate; the AI
phase is the polish.

## Why both phases

Deterministic + AI is the right composition for three reasons:

1. **Deterministic is testable; AI isn't.** Without the deterministic
   substrate, every change to the AI prompt would require golden
   outputs and tolerance for variability. With the substrate, we
   can unit-test the rules in isolation and only treat the AI as
   a refinement layer.

2. **The AI's input is bounded.** Sending Claude a free-form "here's
   a part, dimension it" task is far harder than sending "here are
   5 proposed dimensions; tell me which to keep and where to place
   them." The deterministic phase reduces the AI's search space.

3. **The deterministic output is useful on its own.** Users without
   API keys (or ITAR-classified parts) get a complete result from
   `kenforma autodim` without ever calling Claude. The AI is a
   bonus, not a dependency.

## Decisions locked from the user's call

### A. Official `anthropic` SDK (locked)

Use the official Python SDK rather than raw requests. The SDK
handles retries, streaming, error type hierarchy, and version
compatibility. New dependency: ``anthropic>=0.21.0`` in setup.py.

### B. Minimal generic prompt; per-customer rubric is a future commit (locked)

The D4.3 prompt explains what auto-dim is, asks Claude to refine
the proposed intent set on standard Y14.5 grounds, and returns
structured JSON. No customer-specific guidance.

Future commit (post-D4) can add per-customer rubric files loaded via a
`--rubric` CLI flag. Out of scope here. *(As shipped this became
`kenforma/drawing/autodim/rubric_template.md`, scaffolded to
`~/.kenforma/autodim_rubric.md`; the speculative filename this paragraph
originally named was never created.)*

### C. Default OFF; require explicit `--ai` flag (locked)

No accidental API costs. No surprise network calls. Users opt
in via:

    kenforma autodim drawings/bracket.kendraw --ai

Without the flag, behavior is unchanged from D4.2.e — pure
deterministic output.

If the user passes `--ai` but no API key is configured, the
command exits with a clear error message pointing at the env
var or `--api-key` flag rather than silently degrading to
deterministic mode (silent degradation would surprise users
who expected the polish to run).

## Prompt design

The prompt has four sections:

1. **Role + task description.** "You are reviewing auto-generated
   engineering dimensions per Y14.5..."
2. **Context block.** The part's feature catalog summary (cylinder
   count, edge dimensions, hole patterns) and the drawing's sheet
   size + views.
3. **Intent block.** Serialized list of proposed DimensionIntent
   objects with their kind, rationale, position, and code.
4. **Output instructions.** "Return a JSON object with two keys:
   `keep` (list of intent indices to retain) and `adjustments`
   (list of {index, new_pos, reason} for any whose position
   should change)."

The AI is **not** asked to write or rewrite suggested_code. It
can only:
  - Prune (omit an index from `keep`)
  - Reposition (provide a new_pos in `adjustments`)

This narrow scope keeps the AI's output structured, parseable,
and safe — even a hallucinating response can't corrupt the
Python snippets (those come from the deterministic phase).

### Prompt size

For the bracket case: ~5 intents + 3 notes + ~10 catalog summary
lines + ~50 lines of prompt scaffolding = ~80 lines of input
context. Well under the model's context window. For a complex
part with 30+ dimensions, still under 1KB of context.

### Model choice

Default to `claude-haiku-4-5` for cost/speed; allow `--model` CLI
override for users who want Sonnet/Opus for harder parts. Haiku
is sufficient for the structured pruning task; the latency
matters more than reasoning depth.

## Response parsing

The AI returns JSON. We parse it strictly:

```python
{
    "keep": [0, 1, 2, 4],       # indices into intent list; 3 was pruned
    "adjustments": [
        {"index": 0, "new_pos": [250, 200], "reason": "..."},
        {"index": 2, "new_pos": [180, 80], "reason": "..."}
    ]
}
```

Validation rules:
- `keep` must be a list of integers, each a valid index.
- `adjustments[*].index` must be in `keep`.
- `adjustments[*].new_pos` must be a 2-element list of numbers.
- `adjustments[*].reason` is optional but encouraged for debugging.

If the response can't be parsed or fails validation, **the polish
is a no-op** — log a warning, return the deterministic intents
unchanged. Resilient to bad API responses by design.

## Failure modes

| Failure | Behavior |
|---|---|
| `ANTHROPIC_API_KEY` missing AND `--api-key` not passed | Exit 1, clear error message |
| API call raises (network, rate limit, auth) | Warn, fall back to deterministic |
| Response not JSON | Warn, fall back to deterministic |
| Response JSON fails validation | Warn, fall back to deterministic |
| `keep` excludes ALL intents | Warn, return deterministic (suspicious AI response) |
| `--ai` passed but `anthropic` not installed | Exit 1, suggest `pip install anthropic` |

The "warn + fall back" pattern is intentional: the AI polish is
a polish, not a critical step. A bad API response shouldn't
break the user's workflow.

## ITAR gate

**Shipped (2026-09-06, seat 6).** The manual warning below is now
backed by a real gate, and the gate is not the warning's replacement —
both fire, for different audiences.

The classification is the `# Classification:` header the runner
already reads (`kenforma.runner.detect_classification`), so export
control has one source of truth across `kenforma run`, STEP export and
the AI paths. No new `Part.classification` metadata was needed.

What the gate does:

- `kenforma autodim --ai` reads the classification of the part the
  `.kendraw` loaded, before it builds a provider or opens a socket.
  `UNCONTROLLED` proceeds. `ITAR CONTROLLED` and `CLASSIFIED` are
  refused: a message on stderr naming the part and the classification,
  exit code 1, and the **deterministic dimensions still print on
  stdout** — the user loses the polish, not their auto-dim run.
- `ai_polish_intents(..., classification=...)` enforces the same rule
  for library callers, ahead of provider construction. A caller that
  passes no classification is not gated (the CLI always passes one).
- The editor's AI panel refuses to send an ITAR-classified file: the
  guard sits on the send path and on the `read_current_file` tool, with
  a status-bar message. Nothing reaches the API.
- A classification that cannot be read (missing or unreadable part
  file) fails closed — it blocks rather than defaulting to
  `UNCONTROLLED`.

The gate lives in `kenforma/ai/_policy.py`
(`ensure_cloud_llm_allowed`, `classification_of_file`,
`classification_of_source`), so the CLI, the polish path and the panel
share one implementation and a future provider inherits it. It raises
`kenforma.ai.CloudPolicyError`, deliberately neither an `ImportError`
nor a `ValueError`, so callers can tell a policy refusal apart from a
missing SDK or a missing key.

This implements the cloud-LLM policy resolved in
`docs/drawings-architecture.md` ("graduated with explicit opt-in":
`--ai` is the headless opt-in for uncontrolled parts; controlled parts
are hard-disabled at the API level, mirroring `export_step(part,
allow_itar=False)`). Local inference for controlled parts remains
unbuilt — the gate refuses, it does not reroute.

The privacy warning still fires, once per `kenforma autodim --ai`
invocation, for the `UNCONTROLLED` parts the gate lets through:

    Warning: sending part 'bracket' to Anthropic's Claude API.
    Do not use --ai for ITAR-classified or export-controlled
    parts. See docs/phase-d4-3-ai-polish-design.md.

## Per-customer rubric

**Shipped (2026-09-06, seat 6).** `ai_polish_intents` always took a
`rubric=` argument; this is the loader and the CLI surface for it,
implementing Andrew's 2026-05-14 decision (`docs/decisions.md`;
resolved decision 4 in `docs/drawings-architecture.md`).

- `--rubric PATH` reads a Markdown file of house conventions and
  injects it into the prompt. A missing file here is an error: the user
  asked for specific conventions and polishing without them looks like
  success.
- With no flag, `~/.kenforma/autodim_rubric.md` is used when it exists.
  A missing default is silent — no rubric is the documented normal case.
- `--init-rubric` writes the scaffold to that default path and refuses
  to overwrite an existing rubric.
- The scaffold (`kenforma/drawing/autodim/rubric_template.md`) is the 11
  conventions across the five categories the decision names, values
  blank. Kenforma ships no conventions of its own; a blank convention
  falls back to Y14.5 standard practice.
- In the prompt the rubric is its own section, fenced between
  `-----BEGIN RUBRIC-----` and `-----END RUBRIC-----`, with a line
  saying it does not widen what the AI may change. The rubric is
  Markdown with its own headings, so it has to be distinguishable from
  kenforma's instructions.

The loader is `kenforma/drawing/autodim/_rubric.py`
(`load_rubric`, `default_rubric_path`, `rubric_template`,
`write_rubric_template`).

## Module layout

```
kenforma/drawing/autodim/
  __init__.py           (re-export ai_polish_intents)
  _catalog.py           (D4.2.a)
  _rules.py             (D4.2.b-d)
  _layout.py            (D4.2.e)
  _rubric.py            (per-customer rubric loader, 2026-09-06)
  rubric_template.md    (the 11-convention scaffold, values blank)
  _polish.py            (D4.3 — NEW)
    - ai_polish_intents(intents, notes, *, part, drawing,
                         rubric=None, api_key=None, model=...,
                         classification=None, provider=None,
                         provider_name='claude')
    - _build_prompt(intents, notes, part, drawing, rubric)
    - _parse_response(text, n_intents)
    - _apply_polish(intents, parsed_response)
```

Since 2026-09-06 the API call itself is not in `_polish.py`. It goes
through the provider layer, which the AI panel shares:

```
kenforma/ai/
  __init__.py           (public surface + the extension point)
  _provider.py          (Provider ABC, Completion, ChatResponse,
                         ToolUse, errors)
  _claude.py            (ClaudeProvider — the only implementation)
  _registry.py          (get_provider / register_provider)
  _policy.py            (the export-control gate)
```

`_polish.py` asks the provider for one completion
(`provider.complete(prompt, model=..., max_tokens=...)` → a `Completion`
carrying `.text`, `.stop_reason` and `.truncated`) and keeps everything
else it always owned: the prompt, the schema validation, and the soft
fallback to deterministic output. Response-text extraction moved into
`ClaudeProvider` with the SDK it belongs to.

`complete` returned a bare string until round eight. That string could
not say whether a short answer was short on purpose or cut off at
`max_tokens`, so a reply that stopped mid-JSON was reported as a
malformed response — sending the reader after the model's formatting
when the real fix was the token budget. The `Completion` object carries
the same provider-neutral `truncated` flag `ChatResponse` does, set by
each provider from its own vocabulary.

CLI integration in `kenforma/drawing/_runner.py`:
- Add `--ai`, `--api-key`, `--model` flags to `add_autodim_subparser`
- In `run_autodim_subcommand`, after `autodim_drawing()` returns,
  read the part's classification, refuse if it is controlled (exit 1,
  deterministic output still printed), else call `ai_polish_intents()`

## Tests

### Pure-Python (no API call):

1. `test_build_prompt_includes_intent_data` — the prompt mentions
   the rationale of each input intent
2. `test_build_prompt_includes_catalog_summary` — counts of
   cylinders, edges, patterns appear in the prompt
3. `test_build_prompt_includes_sheet_size` — width and height in mm
4. `test_parse_response_valid_json` — parses a well-formed response
5. `test_parse_response_invalid_json_returns_none` — bad JSON → None
6. `test_parse_response_missing_keep_field_invalid` — partial
   schema → None
7. `test_parse_response_keep_not_a_list_invalid` — type errors → None
8. `test_parse_response_index_out_of_range_invalid` — invalid
   indices → None
9. `test_parse_response_adjustment_index_not_in_keep_invalid` —
   inconsistent → None
10. `test_apply_polish_keeps_indicated` — `keep=[0,2]` returns
    intents 0 and 2, drops 1
11. `test_apply_polish_applies_adjustments` — new_pos overrides
    suggested_pos, suggested_code regenerated
12. `test_apply_polish_empty_keep_returns_unchanged` — degenerate
    case; AI said "keep nothing" → fall back to deterministic

### Mocked API:

13. `test_ai_polish_calls_api_with_prompt` — monkeypatch the
    anthropic client; verify it was called once with a sane
    request shape
14. `test_ai_polish_returns_polished_intents` — happy path; canned
    API response yields the expected refined intent list
15. `test_ai_polish_api_error_falls_back` — API raises → return
    original intents unchanged, log warning
16. `test_ai_polish_invalid_response_falls_back` — non-JSON
    response → return original intents
17. `test_ai_polish_missing_anthropic_raises_clear_error` —
    monkeypatch `anthropic` import to fail; expect ImportError
    with install hint
18. `test_ai_polish_no_api_key_raises` — no key in env or
    parameter → raise

### CLI integration:

19. `test_cli_no_ai_flag_no_polish_called` — without `--ai`,
    polish function not invoked
20. `test_cli_ai_flag_calls_polish` — with `--ai`, polish is
    invoked (mocked)
21. `test_cli_ai_without_anthropic_installed_exits_1` — `--ai` +
    missing dep → clear error
22. `test_cli_ai_without_api_key_exits_1` — `--ai` + no key →
    clear error

### Integration smoke (optional, OCC-gated, not run in sandbox):

23. `test_ai_polish_on_bracket_end_to_end` — real `--ai` call
    against bracket; requires API key + network. Skipped in CI;
    runnable locally for manual verification. Doesn't assert
    specific output (AI is non-deterministic), just verifies:
    (a) the call succeeds
    (b) the returned intent count is in `[1, len(originals)]`
    (c) every returned intent has a valid `suggested_pos`

## What this does NOT ship

- ~~Per-customer rubric loading (`--rubric`)~~ — shipped 2026-09-06;
  see "Per-customer rubric" below.
- Streaming responses (single-shot for D4.3)
- Cost reporting (the API returns token counts; D4.3 doesn't
  surface them; future commit can add `--show-cost`)
- ~~Automatic ITAR gating from Part metadata (manual warning only)~~
  — shipped 2026-09-06; see "ITAR gate" above. It reads the
  `# Classification:` header rather than Part metadata.
- Caching of API responses (every `kenforma autodim --ai` is a
  fresh call)
- Multi-model fallback (e.g. Haiku → Sonnet on parse failure)
- Tuning the temperature (default to 0.0 for reproducibility)

## What success looks like

After D4.3:

    $ kenforma autodim drawings/bracket.kendraw --ai
    # Auto-dim suggestions for bracket.kendraw
    # 1 diametral, 1 linear, 3 baseline + 2 notes
    # (refined by Claude API in 1.2s)
    ...

For the bracket, AI polish should:
- Keep all 5 intents (none redundant on a simple part)
- Maybe nudge the diametral position closer to the holes
- No structural change

For a more complex part where the deterministic phase emits 20
proposals, polish should prune to ~10 and tighten placement.

## Followups deferred

Beyond D4 entirely:

- **D5 — LaTeX/TikZ backend.** Independent of D4.
- **D6 — formal revision letters, sign-offs, DXF/BOM exports.**
  Builds on D4.1 autocommit + D4.3 polish.
- ~~**Per-customer rubric** — load and inject into the AI prompt.~~
  Shipped 2026-09-06.
- **Caching by part hash + intent set hash** — same input → same
  output without re-calling the API.
- **expected_attrs refinement** — predict per-side-face geometry
  from sketch lines so the bracket's X/Y bbox dims become
  addressable (no longer an info note).
