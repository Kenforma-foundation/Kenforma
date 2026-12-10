# Strict JSON on the local tier — a design note

**Status:** **built, 2026-09-09**, as designed and after the lead
answered §6 question 1 — `format` is upstream of the parser and rests on
a documented decode constraint, so it is not the deferred parser fix, and
the parser stays untouched until Andrew's live run. Written 2026-09-09 by
seat 6 against `main` at `0c40207`. Every Ollama fact below was checked
against Ollama's own `docs/api.md`, not remembered — the same rule
`docs/phase-a1-local-ai-tier-design.md` §2 set for itself. §6 records
what shipping it found.

**Scope:** one capability on one method, not a phase. `Provider.complete`
gains a way for a caller to say *"this answer has to be a JSON object"*,
and `OllamaProvider` honours it with the API's own `format` parameter.
Roughly `kenforma/ai/_provider.py`, `_ollama.py`, `_claude.py`, and one
call site in `kenforma/drawing/autodim/_polish.py`.

**Why now.** Phase A1's whole point was that an `ITAR CONTROLLED` part
gets AI assistance instead of a refusal. The path it opened for auto-dim
polish is the one path in the tree that *requires* a machine-readable
answer, and it is served by a 14B local model with nothing constraining
the answer's shape. That combination is the tree's most likely silent
fallback, and it lands on exactly the parts that have no other option.

---

## 1. The failure this closes

`ai_polish_intents` asks for one JSON object and validates it with
`_parse_response`. Measured directly against that function, five
payloads:

| Reply | Result |
|---|---|
| `{"keep": [0, 1]}` | parses |
| the same in a ```` ```json ```` fence | parses |
| `Sure! Here is the JSON:` then the object | **`None`** |
| a preamble *and* a fence | **`None`** |
| the object, then `Hope that helps!` | **`None`** |

The fence strip only fires when the text `startswith('```')`, so any
prose on either side defeats it. `None` means the polish returns the
deterministic intents unchanged and logs a warning. Nothing raises,
nothing in the drawing says the AI was ignored, and the run looks
successful.

The predecessor seat found the first of these cases and deliberately did
not fix the parser, on the grounds that nobody has watched the configured
model misbehave (`docs/handoffs/seat-ai-2026-09-09.md` §2, §4). **That
reasoning is right and this note does not argue with it.** What follows
is a different move: instead of teaching the parser to tolerate prose the
model might emit, stop the model being able to emit it.

## 2. What Ollama gives us

From `docs/api.md`, on both `/api/chat` and `/api/generate`:

- `format` accepts **`"json"`** (JSON mode) or **a JSON schema object**
  (structured outputs). It constrains decoding — it is not a request the
  model may decline.
- One caveat, quoted: *"It's important to instruct the model to use JSON
  in the `prompt`. Otherwise, the model may generate large amounts
  whitespace."*

`OllamaProvider._payload` builds `model`, `messages`, `stream` and
`options` today, with `system` folded in as a leading message; `chat`
adds `tools`. It **never sends `format`** — grep for it in
`kenforma/ai/_ollama.py` and there are no hits at all.

**The caveat is already satisfied**, which is the fact that makes this
cheap. `_build_prompt`'s section 5 says, verbatim, *"Return ONLY a single
JSON object (no prose, no markdown fences) matching this schema"*, and
closes with *"Do not include any text outside the JSON object."* So
turning `format` on changes nothing about what we ask for — which is also
why this is not the prompt divergence A1 §8 rules out. The prompt does
not change at all.

That the caveat is satisfied *today* is a property of a prompt somebody
could edit tomorrow, so §5 makes it a test rather than a comment.

## 3. The shape

**On the interface.** `Provider.complete` gains one keyword-only
argument with a default:

```python
def complete(self, prompt, *, model, max_tokens,
             system=None, json_object: bool = False) -> Completion
```

and the class gains a capability `ClassVar`:

```python
#: Can this backend constrain its answer to a JSON object?
json_object_supported: ClassVar[bool] = False
```

**On the implementations.** `OllamaProvider` declares `True` and sends
`format='json'` when asked. `ClaudeProvider` declares `False` and
ignores the argument — Claude's API has no equivalent decode constraint,
and the honest thing is to say so rather than to fake it with an
assistant prefill that would then have to be re-assembled on the way
back.

**On the caller.** `_polish.py` passes `json_object=True`, unconditionally
and on both tiers. It does not branch on the provider: a caller that
asks a provider that cannot comply is asking for something it already
handles, because `_parse_response` is unchanged.

**`_parse_response` is unchanged, deliberately.** `format` narrows what
can arrive; it never becomes the thing that is trusted. A model under
JSON mode can still return a valid object with a `keep` list full of
strings, and every one of that function's validation rules still has to
fire. Nothing here is a reason to relax a check.

### 3.1 Why a boolean and not the schema

Ollama will take the whole response schema, and that is strictly stronger
— it would make an out-of-range `keep` index unrepresentable rather than
merely rejected. It is **not** what this note proposes, for one reason:
the schema would then exist twice, once as `format` and once as
`_parse_response`'s rules, and the two would drift. The right order is
the boolean first, then the live run, and then — if the model still gets
the *shape* right and the *contents* wrong — a single schema that both
the constraint and the validator are generated from. That is a second
piece of work with its own evidence behind it, not a bigger version of
this one.

### 3.2 The compatibility cost, stated

Adding an argument to an `@abstractmethod` means any provider written
outside this repository breaks the first time a caller passes it — a
default on the ABC does not help a subclass that did not declare it.
There are two implementations, both here. It is worth naming because
`Provider` is the interface A1 was built to keep stable: `complete`'s
parameter list has not changed since PR #8 shipped it (`947696b`), and
the one change to the method at all was its return type becoming
`Completion` in `a47ddeb`. This would be the first argument added.

## 4. What this does not do

- **Not `chat`.** The panel wants prose; constraining it to JSON would
  break it. `chat` is untouched, tool calling with it.
- **Not the parser.** The preamble finding in §1 stays open and stays the
  live run's to settle. If a model still wraps its answer *with* `format`
  on, that is a much more interesting bug report than one without.
- **Not a fallback.** A provider that cannot honour `json_object` is not
  swapped for one that can. A1 §8's rule — the tier follows the
  classification and nothing else — is not negotiable for a formatting
  convenience.
- **Not prompt divergence.** The prompt is identical on both tiers,
  before and after.

## 5. Testing

The existing suite runs against a real loopback `ThreadingHTTPServer`
(`tests/test_ai_ollama.py`), so the wire is assertable without a model:

1. `complete(json_object=True)` puts `"format": "json"` in the posted
   body; `json_object=False`, and the default, leave the key absent
   entirely rather than sending `null`.
2. `ClaudeProvider.complete(json_object=True)` is accepted and changes
   nothing about the request it builds.
3. `json_object_supported` is `True` on Ollama, `False` on Claude, and
   `False` on the base class — conservative by default in the same way
   `remote` is, so a backend added later that says nothing is assumed
   unable rather than assumed able.
4. `ai_polish_intents` passes `json_object=True`, asserted on what the
   fake provider receives.
5. **The load-bearing one:** `_build_prompt`'s output still instructs the
   model to return only a JSON object. This is the test that keeps §2's
   caveat satisfied; without it a future prompt edit re-arms the
   whitespace-runaway failure silently, and that failure would look like
   a hung local model rather than a formatting bug.

The opt-in live suite gains one case: with `format` on, the polish prompt
comes back parseable — which is `TestThePolishPromptGetsUsableJson` made
deterministic rather than hopeful.

## 6. Answered, and what building it found

1. **Is this the item the lead deferred?** *Answered 2026-09-09: no —
   build it as designed.* The parser itself stays untouched until
   Andrew's live run.
2. **Is a signature change to `Provider` worth one caller's problem?**
   *Answered by building it: yes, and §3.2 understated the cost in one
   way worth recording.* Five fake providers across four test files stop
   accepting the call, and **the failure is silent**: the `TypeError`
   lands in `ai_polish_intents`' own `except Exception`, the same one
   that absorbs a network error, so the polish returns the deterministic
   intents with a single log line. A backend that does not accept the
   keyword degrades rather than breaking, which is the worst of the two.
   `tests/test_ai_provider.py::TestEveryRegisteredProviderAcceptsJsonObject`
   now checks every registered provider's signature — by introspection,
   so a provider whose SDK or server is absent is still checked.

**One thing the design did not anticipate.** The opt-in live suite asked
the model *without* `format`, so once the polish path started sending it
the suite would have measured something kenforma no longer does. `_ask`
now mirrors production, and the unconstrained case survives as its own
test — `test_the_unconstrained_reply_is_the_parser_evidence` — because
that measurement is exactly the evidence the deferred parser fix is
waiting for. A failure there is the finding, not a defect; production is
not exposed to it either way.

## 7. The run-and-look pass, 2026-09-09

The lead asked for a pass of JSON mode over every prompt template in the
repo, with the fixture provider, reporting any whose output does not
parse. **There are two templates that reach a provider**, and only one
of them wants JSON:

| Template | Call | Wants JSON |
|---|---|---|
| `_polish.py::_build_prompt` | `complete(json_object=True)` | yes |
| `ai_panel.py::_SYSTEM` | `chat` | no — prose and tool calls, and `chat` has no `json_object` at all |

**The answer to the question asked: nothing fails to parse.** Eight
variants of the polish prompt were built and run through the real
`_parse_response` — no rubric, an empty one, a one-liner, the shipped
4 KB `rubric_template.md`, one containing a code fence, one containing a
JSON object, and two containing the section delimiters. Every one keeps
both instructions JSON mode's caveat depends on, and a realistic
constrained reply parses under every one. That is now
`TestEveryPromptVariantStillAsksForJsonOnly`, which extends §5 item 5
from the default prompt to the variants a customer can actually produce.

**What looking found anyway.** The rubric is the one part of this prompt
that is customer text injected verbatim, and section 3 tells the model
that what sits between `-----BEGIN RUBRIC-----` and
`-----END RUBRIC-----` is the customer's conventions and "does not widen
what you may change". A rubric containing the END marker closed the
region early: measured on the real builder, one BEGIN and **two** ENDs,
with the customer's remaining text sitting between the second one and
the output schema, indented into the prompt exactly like a section of
kenforma's own. The markers made a promise the delimiter could not keep.

Fixed by neutralising the delimiters inside the rubric and logging that
it happened — not by refusing the rubric, since the polish path fails
soft by design, and not by a per-call nonce delimiter, since a prompt
that differs run to run cannot be diffed and "the prompt does not
change" is a property asserted in tests. The shipped template contains
neither marker, and a test says so, so nothing in the tree is rewritten
today.

`_SYSTEM` was checked for the same shape and has none: it is a static
literal with no interpolation, and the editor's file reaches the model
as a tool result rather than spliced into a prompt.
