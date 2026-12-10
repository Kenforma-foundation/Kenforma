# Phase A1 — the local AI tier

**Status:** Design agreed. Andrew approved the second provider and settled §7's four questions on 2026-09-08. A1.a (`OllamaProvider`) is built; A1.b–d are not.
**Scope:** A second implementation of `kenforma.ai.Provider`, served by a local Ollama, so an `ITAR CONTROLLED` file can have AI assistance at all — today it has none, because the only backend is a hosted API and the gate correctly refuses it.
**Author:** seat 6 (AI and collaboration), 2026-09-08.
**Source:** `docs/archive/DESIGN-2026-04.md` §14.1 (three tiers), §14.4 (the data boundary), §15.2 (enforcement at the kernel level), ADR-008.

---

## 1. What exists today

The provider layer shipped in PR #8 and has been extended twice since. It is
already the shape this phase needs; nothing here is a redesign.

`kenforma/ai/_provider.py` defines the surface:

```python
class Provider(ABC):
    name: ClassVar[str]
    def complete(self, prompt, *, model, max_tokens, system=None) -> Completion
    def chat(self, messages, *, model, max_tokens, system=None, tools=None) -> ChatResponse
```

`Completion` carries `text`, `stop_reason`, `truncated`. `ChatResponse` carries
`stop_reason`, `content` (wire-shaped block dicts), `truncated`, and derives
`text` and `tool_uses`. Both `truncated` flags are provider-neutral by
construction: each provider maps its own vocabulary, and no caller matches on a
vendor's string. That decision, made in PR #48 and #60 with one provider in the
tree, is what makes this phase small.

**Two callers, and they differ in what they need.**

| Caller | Call | Needs |
|---|---|---|
| `kenforma/ui/ai_panel.py` | `chat` | Multi-turn, **tool definitions**, tool-use blocks it executes in a loop |
| `kenforma/drawing/autodim/_polish.py` | `complete` | One turn, one JSON object back |

Both build their provider through `get_provider(name, api_key=...)`, which
looks up `_FACTORIES` in `_registry.py` — today `{'claude': ClaudeProvider}`.

**The gate exists and is enforced.** `kenforma/ai/_policy.py` reads the
`# Classification:` header through a **fail-closed** reader
(`classification_of_file`, distinct from the runner's `read_classification_header`,
which fails open because reporting may guess and a gate may not) and raises
`CloudPolicyError` for anything not `UNCONTROLLED`. The panel calls
`ensure_source_cloud_llm_allowed` before building a provider; the polish path
calls `ensure_part_cloud_llm_allowed`. Nothing is sent and no provider is
constructed.

So today an ITAR file gets a refusal. This phase turns that refusal into a
*route*.

---

## 2. What Ollama's API needs

Verified against Ollama's own `docs/api.md`, not from memory.

- **Base URL** `http://localhost:11434`, port 11434. No credential: it is a
  loopback service, and there is no API key to store, leak, or scan for.
- **`POST /api/chat`** — required `model`, `messages`; optional `stream`,
  `format`, `tools`, `options`, `keep_alive`. Messages are
  `{role, content}` with `role` in system/user/assistant/tool. Non-streaming
  response: `{model, message: {role, content, tool_calls}, done, done_reason,
  eval_count, prompt_eval_count, ...}`.
- **`POST /api/generate`** — required `model`, `prompt`; the same optional set
  plus `system`, `raw`, `suffix`.
- **`GET /api/tags`** — lists installed models, each with `name`, `size` and
  `details.parameter_size`. This is the pre-flight: it answers "is the server
  up" and "is the configured model pulled" in one call, with no inference.
- **Tool calling** is native on `/api/chat`: `tools` takes OpenAI-shaped
  function schemas, and the reply's `message.tool_calls` carries name and
  arguments. The panel's tool loop therefore maps rather than being rewritten.
- **Errors:** a missing model is `404`; a server that is not running is a
  connection refusal, not an HTTP status.

**Which endpoint for which call.** `chat` → `/api/chat`. `complete` →
`/api/chat` as well, with the prompt as a single user message, rather than
`/api/generate`. One endpoint means one response shape to normalise and one
place tool support lives; `/api/generate`'s extra `raw` and `suffix` fields buy
this project nothing.

**`stream: false` always.** Both callers want a whole answer: the polish path
parses one JSON object, and the panel's worker already runs off the GUI thread
and renders on completion. Streaming is a UI feature to add deliberately, on
both providers at once, not a transport detail to inherit here.

**No new dependency.** `urllib.request` from the standard library, with an
explicit timeout, is enough for a JSON POST to loopback. `requests` is not in
`install_requires` and adding one for one loopback call would be a poor trade
(`docs/team-plan.md` §4.4's cost rules are about scarce review capacity, and a
dependency is reviewed forever).

### 2.1 Truncation, which needs care

The provider-neutral `truncated` flag has to be derived, and **Ollama does not
document its `done_reason` values.** Its API reference does not enumerate them;
its `api/types.go` declares the field with only the comment "the reason the
model stopped generating text"; `server/routes.go` sets `load` and `unload`
directly and otherwise passes through whatever the runner returns. `length` is
the conventional value and is very likely right, but this design does not rest
on a string nobody has confirmed.

**Primary test:** the request sends `options.num_predict = max_tokens`, and the
reply carries `eval_count`. `eval_count >= num_predict` means the model ran out
of room — arithmetic, not vocabulary.

**Secondary test:** `done_reason` in a small `TRUNCATED_DONE_REASONS` set,
`{'length', 'limit'}`, as belt and braces. Either test firing sets `truncated`.

The implementation PR must confirm the real value against a running Ollama and
record what it saw in a comment. Until then the arithmetic carries it.

---

## 3. Choosing the tier

One function, one place, and it returns a provider name rather than a provider,
so the choice is testable without constructing anything.

```python
# kenforma/ai/_policy.py
def provider_for(classification) -> Optional[str]:
    """'claude' for UNCONTROLLED, 'ollama' for controlled, None for CLASSIFIED."""
```

| Header | Tier | Provider | Network |
|---|---|---|---|
| `UNCONTROLLED`, or absent | 1 | `claude` | Hosted API, opt-in as today |
| `ITAR CONTROLLED` | 2 | `ollama` | Loopback only |
| `CLASSIFIED` | 3 | none — refuse | None |
| Anything unrecognised | 3 | none — refuse | None |

The last row matters. `is_controlled` in the collab cache already treats an
unrecognised level as controlled, on the principle that a gate treats what it
does not understand as the thing it must protect. A tier chooser must be at
least as strict, and refusing is stricter than routing.

`CLASSIFIED` gets no AI at all. §14.1 says "None / air-gapped" and §15.2 says
"Tier 3 only, all network calls blocked", and a local model is still an
inference engine reading the file. Andrew's call if he wants Tier 2 extended
there; the design refuses until he says so (question 1).

### 3.1 Preventing a controlled file from reaching the cloud, even by misconfiguration

This is the part worth over-engineering, so five independent things have to
hold — not one check in one place.

1. **The existing gate stays exactly as it is.** `ensure_source_cloud_llm_allowed`
   and `ensure_part_cloud_llm_allowed` keep raising `CloudPolicyError` for
   anything controlled. This phase adds a route *around* the refusal at the
   call site; it does not soften the refusal.

2. **Providers declare whether they leave the machine.** A new class attribute:

   ```python
   class Provider(ABC):
       name: ClassVar[str] = ''
       #: True when this backend sends the prompt off this machine.
       remote: ClassVar[bool] = True     # the safe default
   ```

   `ClaudeProvider.remote = True`. `OllamaProvider.remote = False`. The default
   is `True`, so a provider added later that forgets to say is treated as
   remote — a new backend cannot become ITAR-eligible by omission.

3. **The factory enforces it, not the caller.** `get_provider` grows a
   `classification=` keyword. Given one, it checks the constructed provider's
   `remote` against the tier table and raises `CloudPolicyError` before
   returning. A caller that picks the wrong name, or a `kenforma.toml` that
   configures `provider = "claude"` for a controlled file, is refused by the
   layer that hands out providers rather than by the code that asked.

4. **The transport refuses a non-loopback host.** `OllamaProvider` parses its
   base URL and rejects any host that is not `localhost`, `127.0.0.1` or
   `::1`. The check lives in the transport, so it holds however the provider
   is built: a policy layer above can add reasons to refuse but is not the
   only thing that does. A remote Ollama is a network service like any other,
   and naming it "local" in a configuration file does not make it one.

   `allow_remote=True` overrides it, and is deliberately a **provider
   argument rather than a config key** — decision 2 is loopback-only, so
   nothing in `kenforma.toml` turns this on today. When that instance exists,
   `remote` is `True` for it, which makes it ineligible for controlled files
   by rule 3 anyway. A future reviewable host allow-list slots in as
   `[ai] allowed_hosts` without moving any of this.

5. **A test asserts the negative directly.** `ClaudeProvider` is never
   constructed on a controlled path — asserted by monkeypatching its
   `__init__` to fail the test, then exercising every entry point with an ITAR
   file. Same instrument as the collab mirror tests: prove the absence, do not
   infer it from the presence of a check.

Rules 2 and 3 are the ones that survive a refactor. A check at a call site is
one `if` away from being skipped; a factory that will not hand you a remote
provider for a controlled file cannot be.

---

## 4. Configuration

`kenforma.toml`, found by walking up from the file being run — the same
mechanism `[organisation] name` already uses (`kenforma/config.py`). Not
`QSettings`: the model a project's controlled files are assisted by is a
property of the project, reviewable in the repository, and the argument is the
one Andrew already accepted for the C1.d boundary — a header in the repo beats
a setting in someone's home directory.

```toml
[ai]
# The local model used for ITAR CONTROLLED files. Must be pulled:
#   ollama pull qwen2.5-coder:14b
model = "qwen2.5-coder:14b"

# Where the local server listens. Loopback only — a controlled file
# never leaves the engineer's machine (Andrew, 2026-09-08).
ollama_url = "http://localhost:11434"

# Refuse the hosted tier entirely, even for UNCONTROLLED files.
cloud = true

# The hosted model for UNCONTROLLED files. Optional; the built-in
# default tracks what the AI seat has verified.
cloud_model = "claude-opus-5"
```

**Default local model: `qwen2.5-coder:14b`.** Andrew's decision 3 replaced
`llama3.3:70b` with something smaller, because the renderer shares the card,
and left the choice here between that and `llama3.1:8b`.

The two jobs this model actually does are **completing kenforma DSL, which is
Python**, and **returning strict JSON** for auto-dim polish — a reply that does
not parse is a fallback to deterministic output, so format adherence is not a
nicety. Both are what a code-tuned model is tuned for, and 14B of code
specialisation should beat 8B of general capability at them by more than the
extra weights cost. `llama3.1:8b` is the right fallback if the card turns out
tight beside the renderer, and it is a one-line change.

Sizes are deliberately not quoted here: ollama.com is blocked from this
sandbox, and the only number that matters is free VRAM on Andrew's card next to
a running renderer. The ordering is what the decision rests on —
`llama3.1:8b` < `qwen2.5-coder:14b` ≪ `llama3.3:70b`.

**`llama3.3:70b` remains the documented upgrade.** It is what §14.1 and ADR-008
name and what a workstation with the headroom should run; nothing about this
default forecloses it, and it is the same one-line change in the other
direction.

**`cloud = false` refuses the hosted tier**, per decision 4 — for an
`UNCONTROLLED` file too, with a message naming the setting and the file that
holds it. One reviewable switch for a project that wants no hosted model at
all, rather than an argument each caller has to remember to pass.

Resolution order for each value: an explicit argument, then `kenforma.toml`,
then the built-in default. Same order the provider's API key already uses, so
there is one rule to remember.

**Every key needs a call site, and `ollama_url` did not have one.** It
resolved, it was tested, and both callers built their provider without a
`base_url` — so a project that moved its server was talked past in silence,
which is worse than the setting not existing. Two functions now translate
configuration into arguments, and a new key belongs in one of them or it is
inert: `model_for(provider_name)` for the model, `provider_kwargs(
provider_name)` for the transport. Neither caller decides which setting
belongs to which backend, which is what stopped one of them being wired at
all.

---

## 5. Testing without Ollama

No sandbox in this project runs Ollama, and the laptop runner should not be
made to depend on a 43 GB model download. Every test must pass on the cloud
tier with nothing installed.

**A fake HTTP server**, `http.server.ThreadingHTTPServer` on port 0 in a
fixture, speaking real HTTP on real loopback. The provider is pointed at its
URL and is otherwise unmodified — no monkeypatching of `urllib`, no injected
transport. What that buys over a mocked client is everything that has actually
broken in this seat's code before: the JSON body actually serialises, the
headers are actually right, a timeout is actually a timeout, and a 404 is
actually handled.

The fixture serves canned responses from a per-test queue and records every
request, so a test asserts on what was *sent* as readily as on what came back.

| Test | What it fakes | What it proves |
|---|---|---|
| `chat` round trip | one `/api/chat` reply | messages, model and `stream: false` are on the wire; `ChatResponse` is built |
| tool calls | `message.tool_calls` | Ollama's shape maps to `ToolUse` and the panel's loop is unchanged |
| truncation | `eval_count == num_predict` | `truncated` is True without depending on `done_reason` |
| model missing | `404` | `ProviderUnavailableError` naming `ollama pull <model>` |
| server down | closed port, no server | a clear error naming `ollama serve`, not a traceback |
| slow server | a handler that sleeps | the timeout fires and is reported as one |
| pre-flight | `/api/tags` | a missing model is caught before a prompt is sent |

Plus the negative tests of §3.1, which need no server at all.

**One thing the fake cannot prove**, and the doc should say so rather than
imply otherwise: that `llama3.3:70b` returns *usable* JSON for the polish
prompt, or usable tool calls for the panel. That is a model-quality question,
answerable only on the laptop with the model pulled. The implementation PR will
say what was tried by hand and what came back; the automated suite proves the
transport and the policy, which is what it can honestly prove.

### 5.1 Testing *with* Ollama — the opt-in suite

Written after A1 closed, because "the implementation PR will say what was tried
by hand" is a worse artefact than a test somebody can re-run.
`tests/test_ai_ollama_live.py` asks the questions the fake cannot, against a
real server:

| Test class | What it asks the real model |
|---|---|
| `TestThePreFlight` | the server answers, the configured model is pulled, and the provider reports itself local |
| `TestTruncation` | **what `done_reason` actually is** at the token ceiling — §2.1's guess, turned into an assertion |
| `TestThePolishPromptGetsUsableJson` | does the real `_parse_response` accept the real reply, with and without a customer rubric, and does the whole `ai_polish_intents` path run on an ITAR part |
| `TestThePanelGetsUsableToolCalls` | a tool call at all, with the arguments the real handler needs, and a second turn after a `tool_result` |
| `TestTheBarriersHoldAgainstARealServer` | §3.1's barriers where they can finally be wrong — a working local backend, a real conversation, `ClaudeProvider.__init__` armed as a tripwire |

**The gate is an environment variable, not a marker.** `KENFORMA_OLLAMA_TESTS=1`
turns the file on; without it every test skips with a reason. A marker would
live in `pytest.ini`, which is QA's file, and this switch is about what happens
to be running on the machine rather than about a hardware tier. `hardware.yml`
needs no change: the file is inert everywhere the variable is unset, which is
everywhere.

**Set and unserved, they fail rather than skip.** An opt-in that quietly skips
is worse than no opt-in, because the run looks like it proved something. The
failure names `ollama serve` or `ollama pull <model>`, with `pytrace=False` so
the message is the report.

**What it still cannot do is run itself.** It needs a card, a pulled model and
somebody at the keyboard::

    KENFORMA_OLLAMA_TESTS=1 python -m pytest tests/test_ai_ollama_live.py -v -rs

`KENFORMA_OLLAMA_MODEL` picks a different model for one run, which is how
decision 3's open question — `qwen2.5-coder:14b` against `llama3.1:8b` beside
the renderer — gets compared without editing `kenforma.toml` between runs.

**It asserts mechanical usability, never answer quality.** Whether the model's
pruning is *good* is a judgement for whoever is looking at the drawing, not for
an assertion. What the suite pins is that the JSON parses under the shipped
parser, the tool call carries the keys the shipped handler indexes, and the
truncation flag matches what happened. A model that fails these cannot be used
at all; one that passes may still be the wrong choice.

---

## 6. The plan

Small PRs, each green on its own, each testable with no Ollama running.

| # | What | Touches |
|---|---|---|
| A1.a | `OllamaProvider`: transport, `chat`, `complete`, errors, truncation. Registry entry. The fake-server fixture. | `kenforma/ai/_ollama.py`, `_registry.py`, new test file |
| A1.b | The tier: `provider_for`, `Provider.remote`, `get_provider(classification=)`, and the negative tests. | `kenforma/ai/_policy.py`, `_provider.py`, `_registry.py` |
| A1.c | Config: `[ai]` in `kenforma.toml` (`model`, `ollama_url`, `cloud`, `cloud_model`), resolution order, `INSTALL.md`. | `kenforma/ai/_config.py`, `INSTALL.md` |
| A1.d | The callers: the panel routes to Tier 2 instead of refusing; the polish path likewise. | `ui/ai_panel.py`, `autodim/_polish.py` |

A1.d is last on purpose. Until the tier chooser and the config are in and
tested, the panel keeps refusing controlled files — which is the behaviour that
is correct today, and the one to fall back to if this phase stalls.

**Data boundary.** §14.4 is unchanged and unchallenged by any of this: the
provider receives DSL text and nothing else. Both callers already send only
source and prompt text; no geometry, no SDF field, no STEP. Tier 2 does not
relax it. A local model is a smaller exposure, not a licence to send more.

---

## 7. Decisions

Put to Andrew with the recommendations below on 2026-09-08; his answer was
"agreed on all four recommendations, go". Recorded here as decided, with the
reasoning kept because a decision without its reasoning gets relitigated.

**1. `CLASSIFIED` gets no AI tier at all** — not even loopback Ollama.
§14.1 gives Tier 3 "None / air-gapped" and §15.2 says all network calls
blocked. A local model makes no network call, so the strict reading was a
choice rather than a reading of the text: "air-gapped" was written about the
machine, and the safest reading of a rule about the highest classification is
the strict one. Shipped strict.

**2. Loopback only.** A controlled file never leaves the engineer's machine. A
shared Ollama on a GPU box inside a cleared network is a real thing teams do,
and it is still a network service — so it is treated as remote and is
ineligible for controlled files. **Not built now:** if a customer asks, the
shape is a reviewable host allow-list in `kenforma.toml`, not a boolean. The
config is designed so adding that later is additive — `allow_remote` is a
provider argument rather than a config key, so a future `[ai] allowed_hosts`
list slots in without moving anything.

**3. A smaller default than `llama3.3:70b`**, because the renderer shares the
card. Andrew left the choice between `llama3.1:8b` and `qwen2.5-coder:14b`;
this design picks **`qwen2.5-coder:14b`** and §4 gives the reason — the two
jobs are Python DSL completion and strict JSON, both of which a code-tuned
model is tuned for. It is a plain `[ai] model = "..."` key, so changing it is
one line. `llama3.1:8b` is the lighter fallback; `llama3.3:70b` stays the
documented upgrade.

**4. The cloud opt-out ships now.** `[ai] cloud = false` refuses the hosted
tier, for `UNCONTROLLED` files too, with a message naming the setting. One
reviewable switch, in the repository, for a project that wants no hosted model
at all.

Nothing in A1 is open. A question that arises during implementation goes in
`docs/decisions.md` under "Open, needing Andrew" rather than here, so this
section stays a record of what was decided.

---

## 8. What this phase does not do

- **No streaming.** Both providers or neither; a separate, deliberate change.
- **No model management.** Kenforma does not pull, list-and-choose, or update
  models. `ollama pull` is the user's, and the error messages say so.
- **No prompt divergence.** Both tiers get the same prompts. If the local model
  needs different phrasing to produce usable JSON, that is a finding to report
  with evidence, not something to design around in advance.
- **No Tier 2 for the cloud's failures.** Falling back to the local model when
  the hosted API is down sounds helpful and is a way for a controlled prompt to
  end up somewhere unexpected the day the routing is wrong. The tier follows
  the classification and nothing else.
