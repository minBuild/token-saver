# token-saver

[![ci](https://github.com/minBuild/token-saver/actions/workflows/ci.yml/badge.svg)](https://github.com/minBuild/token-saver/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)

Route every prompt to the cheapest Claude model and effort level that can handle it.
A single call to [Jev](https://docs.typesafe.ai), TypeSafe's System One decision model, judges
the prompt in a few hundred milliseconds for a fraction of a cent; Claude then does the work at
the right size. An open decision model on your own machine can take Jev's place, with no key and no
prompt leaving the machine ([fully local](#fully-local)).

[한국어 README](README.ko.md)

```text
$ token-saver route "Design a rate limiter for a public API across 12 regions and compare token bucket vs sliding window"
claude-opus-5-6 @ xhigh  (tier: hard)
  task        analysis  (confidence 0.37)
  difficulty  2.70 -> level 3  (confidence 0.75)
  reasoning   0.80   sensitive 0.05
  source      heuristic  0 ms
  why         difficulty 2.70 rounds to level 3 -> hard
              task type analysis confidence 0.37 < 0.5 -> floors and ceilings skipped

$ token-saver route "이 문장을 영어로 번역해줘: 회의는 목요일 오후 3시로 변경되었습니다."
claude-sonnet-5-6 @ high  (tier: simple)
  ...
```

## Why

An integration that uses one model and one effort for everything handles "hi" the same way as
"design a multi-region payments system". Effort is now a first-class
API knob (`output_config.effort`, `low` to `max`) on every current model, which means the
cheapest adequate configuration is a two-dimensional choice: which model, and how hard it
should think.

Deciding that with an LLM classifier costs a full model call per prompt. Jev is built for this
kind of decision: instead of generating text it answers typed questions (a choice with a
probability per option, a score on described levels, a yes/no probability) in one request.
In LiteLLM's auto-router benchmark it classified prompts 5x faster than Haiku 4.5 at 4% of the
cost, with higher agreement with the labels ([vendor-run benchmark](https://docs.litellm.ai/blog/jev-auto-router-benchmark),
80 prompts, so read it as an indication rather than a result). Jev bills $0.042 per million
input tokens; a classification of a typical prompt costs well under a thousandth of a cent.

## How it works

```mermaid
flowchart LR
    P[prompt] --> J["Jev or a local model (System One)<br/>4 typed questions, 1 call"]
    J --> S["Signals<br/>task type · difficulty 0-4<br/>deep reasoning · sensitive"]
    S --> R["Policy ladder<br/>default.yaml"]
    R --> D["Decision<br/>model + effort + reasons"]
    D -. optional .-> C["Claude<br/>output_config.effort"]
    J -. unreachable, no key for Jev .-> H[offline heuristic]
    H --> S
```

**One Jev call, four questions.** Questions in a System One request run in parallel, so asking
four costs about the same latency as asking one.

| question | type | what it asks |
|---|---|---|
| `task_type` | choice | chitchat · factual · rewrite · coding · analysis · creative · agentic |
| `difficulty` | score | five *described* levels from "trivial" to "expert"; the answer is probability-weighted, so it can be 2.3 |
| `deep_reasoning` | noul | would a careful expert need several steps of thought before answering well? |
| `sensitive` | noul | secrets or personal data present (reported as a flag, never used for routing) |

**A ladder, not a lookup.** The difficulty level picks a starting tier; the rules then move the
pick up or down and each one that fires leaves a reason on the decision.

| level | tier | model | effort | meant for |
|---|---|---|---|---|
| 0 | trivial | `claude-haiku-5-5` | high | one-line answers, small talk, lookups |
| 1 | simple | `claude-sonnet-5-6` | high | single-step work, short rewrites, small snippets |
| 2 | moderate | `claude-sonnet-5-6` | xhigh | a few steps of reasoning, medium code with design choices |
| 3 | hard | `claude-opus-5-6` | xhigh | multi-step reasoning, cross-component debugging, real trade-offs |
| 4 | expert | `claude-fable-5-2` | xhigh | research-level depth, large designs, correctness that is costly to get wrong |

Rules, in the order they apply:

1. **Low confidence escalates.** If Jev's confidence in the difficulty is below 0.35, go one tier
   up. A wrong cheap answer costs more than a slightly dearer right one. On prompts typed inside a
   coding session this rule fires too often; see Limitations.
2. **Deep reasoning has a floor.** If the probability that the prompt needs several steps of
   thought is above 0.7, never go below `hard`.
3. **Task types have floors and ceilings**, applied only when the task-type confidence is at least
   0.5: coding never below `simple`, analysis never below `moderate`, agentic never below `hard`;
   chitchat never above `trivial`, factual never above `moderate`. Ceilings apply last, so they win.

Everything above lives in [`src/token_saver/policies/default.yaml`](src/token_saver/policies/default.yaml).
Copy it, edit it, pass it with `--policy` or `Policy.load()`. A typo in the file fails loudly.

**It fails open.** If Jev is unreachable, rate limited or not configured, an offline heuristic
(word counts, code markers, English and Korean keyword lists) answers the same four questions and
the decision records that a fallback happened. `route` and `run` print the reason, and `bench`
counts the fallbacks and warns about them. `--strict` turns a fallback into an error instead.

## Quick start

```bash
pip install git+https://github.com/minBuild/token-saver.git
export TYPESAFE_API_KEY=...      # https://console.typesafe.ai/keys  (omit it and the heuristic routes)

token-saver route "Summarize this paragraph in one sentence: ..."
token-saver route - < prompt.txt --json
token-saver policy
```

To let token-saver also *run* the prompt, install the optional Anthropic SDK extra. The answer
goes to stdout and the routing and usage notes to stderr, so it pipes cleanly.

```bash
pip install "token-saver[claude] @ git+https://github.com/minBuild/token-saver.git"
export ANTHROPIC_API_KEY=...

token-saver run "Explain the difference between optimistic and pessimistic locking"
# [token-saver] claude-sonnet-5-6 @ xhigh  (tier: moderate, classifier: jev)
# ...the answer, streamed...
# [token-saver] answered by claude-sonnet-5-6  in 231 / out 612 tokens  cost $0.0066
```

### Fully local

Any server that speaks the System One API can do the judging. With [Ollama](https://ollama.com)
0.40.4 or later and its `clef-flash` model (a 10.6 GB download):

```bash
ollama pull clef-flash
token-saver route "Summarize this paragraph in one sentence: ..." \
  --classifier system-one --base-url http://localhost:11434 --model clef-flash
```

- No API key is needed. If `TYPESAFE_API_KEY` is set, it is not sent to this server.
- The prompt goes to `--base-url` and nowhere else for the judging. `run` still sends it to Claude.
- `TYPESAFE_BASE_URL` and `TYPESAFE_DEFAULT_MODEL` can replace the two options. Both values are
  required, so a forgotten one is an error, not a request to TypeSafe.
- Results are reported under the model's own name and cost nothing in `bench`; `--classifier-price`
  sets a price for a hosted model.
- On an RTX 4070 with 12 GB, 39% of the model ran on the CPU. The first call took 63 seconds while
  the model loaded and later ones about 0.3 seconds, so the timeout for this classifier is 120 seconds.

As a library:

```python
from token_saver import route

decision = route("Translate to Korean: the meeting moved to Thursday 3 pm")
decision.model, decision.effort, decision.tier   # ('claude-sonnet-5-6', 'high', 'simple')
decision.reasons                                  # ('difficulty 1.10 rounds to level 1 -> simple',)
decision.signals.task_type_probabilities          # {'rewrite': 0.91, 'factual': 0.04, ...}
```

```python
from token_saver import Policy, Router
from token_saver.classifiers import JevClassifier
from token_saver.executor import ClaudeExecutor

router = Router(JevClassifier(model="jev-1.13.0"), Policy.load("my-policy.yaml"))
decision = router.route(prompt)

result = ClaudeExecutor(system="Answer briefly.").run(prompt, decision, on_text=print)
result.model, result.input_tokens, result.output_tokens, result.cost_usd
```

`ClaudeExecutor` sends `output_config.effort` from the decision, leaves thinking at the API
default (adaptive), and opts into server-side fallbacks on the models that support them so a
safety refusal is retried on a substitute model inside the same call. `result.model` tells you
who actually answered.

## Benchmark

[`bench/prompts.jsonl`](bench/prompts.jsonl) holds 50 labelled prompts, ten per tier: 32 in
English and 18 in Korean. The labels are the author's own judgement and nobody else has checked
them. `token-saver bench` routes all of them, compares the picked tier with the label, and prices
the outcome against a baseline of sending everything to one configuration.

```bash
token-saver bench --classifier heuristic --markdown --out bench/results/heuristic.md
token-saver bench --classifier system-one --base-url http://localhost:11434 --model clef-flash
token-saver bench --classifier jev --fixtures bench/fixtures/jev.json --record --markdown --out bench/results/jev.md
token-saver bench --classifier fixture --fixtures bench/fixtures/clef-flash.json   # replay, no network
```

### Measured: does it pick the labelled tier?

The heuristic is the offline fallback, not the product. Clef-flash is an open decision model that
answers the same System One questions as Jev; it ran locally in Ollama on an RTX 4070 with 12 GB
([heuristic report](bench/results/heuristic.md), [clef-flash report](bench/results/clef-flash.md),
[raw clef-flash answers](bench/fixtures/clef-flash.json)).

| metric | heuristic | clef-flash, local |
|---|---|---|
| exact tier match | 48% (24/50) | 82% (41/50) |
| within one tier | 88% (44/50) | 98% (49/50) |
| routed below the label | 24 | 3 |
| routed above the label | 2 | 6 |
| exact match, English prompts | 15/32 | 25/32 |
| exact match, Korean prompts | 9/18 | 16/18 |
| median time per decision | under 1 ms | 307 ms |

With 50 prompts, the 82% has a 95% interval of 69% to 90%. Three runs gave identical answers, so
running it again does not narrow that. Jev itself has not been measured: TypeSafe paused new
sign-ups in late September 2026 and this repository was built without a key.

### Estimated: what would it save?

These are estimates, not measurements. Perfect routing means every prompt goes to its labelled tier.

| routed by | estimated spend | saving vs everything on `claude-opus-5-6` |
|---|---|---|
| perfect routing | $0.65 | 19.2% |
| clef-flash | $0.68 | 16.3% |
| heuristic | $0.39 | 51.2% |

The heuristic's 51% is not a saving to expect. It sent 24 of the 50 prompts to a cheaper tier than
their label, and the estimate charges nothing for a worse answer. A figure above the perfect-routing
row means prompts were sent too low, and `bench` now prints a warning when that happens. Following
every label saves only 19.2%, because the expert tier costs twice as much per token as the baseline.

An earlier version of this page gave 49% as the result. That was the heuristic on the previous ladder,
which is still available as `--policy claude-5-5`. There, perfect routing saves 9.1% and clef-flash 6.3%
against everything on `claude-opus-5-5`.

What the estimate does and does not cover: it multiplies list prices (dated in
[`pricing.py`](src/token_saver/pricing.py)) by a rough input token count plus an assumed 800
output tokens per request. Cached tokens are priced as input and thinking tokens are not
modelled, so the per-token side is an upper bound and the effort side is not estimated at all.
`token-saver run` reports the real usage from the API response.

### Real session prompts are a different problem

The 50 prompts above make sense on their own. Prompts typed in the middle of a coding session often
do not ("keep going"). To see how much that matters, 1,335 prompts the author entered in Claude Code
between 31 October and 28 December 2026 were routed on the author's machine and compared with what
each request really used, valued at list prices. A rank correlation of 1 would mean the routing
orders requests exactly by cost; 0 means it says nothing about cost.

| routed by | rank correlation with real cost (95% interval) |
|---|---|
| heuristic tier | 0.16 (0.11 to 0.22) |
| clef-flash tier, default rules | 0.10 (0.05 to 0.15) |
| clef-flash difficulty score, before the rules | 0.23 (0.18 to 0.29) |
| the same score with the end of the conversation added to the question | 0.31 (0.26 to 0.36) |

- All four are weak. In a sample of 99 prompts labelled by Claude, 41 could not be judged without the
  conversation before them.
- 71% of the list-price cost was reading and caching the conversation and 29% was output. A cheaper
  model would have to read the same conversation, so a tier alone does not say what a switch saves.
- The low-confidence rule works against these prompts; see Limitations.

## Design notes

- **Confidence is a second decision axis.** Jev returns a probability distribution, and
  `confidence` summarises how peaked it is. The policy uses it twice: low difficulty confidence
  escalates, and low task-type confidence disables the task-type bounds. This follows TypeSafe's
  [confidence-gated routing](https://docs.typesafe.ai/patterns/confidence-routing) pattern.
- **Levels describe situations, not degrees.** A score question matches each level description
  on its own, so "Hard: careful multi-step reasoning, debugging across components, or real
  trade-offs" works where "somewhat hard" would not.
- **The policy is data.** Models, efforts, thresholds and bounds are YAML; the code only knows
  that tiers are ordered. `--policy` takes a file or the name of a built-in policy. Pin
  `jev-1.13.0` instead of `jev-latest` once thresholds are tuned,
  because aliases move.
- **Costing is honest or absent.** Unknown models have no price rather than a guessed one.
- **Nothing in the test suite touches the network.** Jev is exercised through the real SDK
  client with an `httpx2.MockTransport`; Claude through a fake client.

## Limitations

- Jev's primary training language is English; CJK is accepted with lower accuracy. That is why 18 of
  the 50 prompts are Korean. Record real numbers before trusting Korean routing with Jev; clef-flash
  matched 16 of the 18.
- The low-confidence rule suits self-contained prompts, not session prompts. It fired on 49% of the
  1,335 session prompts and on 2 of the 50 labelled ones. Switching it off raised the correlation with
  real cost from 0.07 to 0.25 on the later half of the session prompts, but cut exact matches on the
  labelled set from 41 to 39 and sent two more prompts below their label. The default therefore keeps
  it. To route session prompts, try a policy file without `low_confidence`. The rule was found on this
  same data, so a clean check needs prompts typed after 29 December 2026.
- The labels come from one person, who also wrote the level descriptions the models are asked to
  match. Agreement with someone else's labels could be lower.
- With Jev, prompts are sent to TypeSafe for classification. Do not route text you cannot share with
  a third party, or classify it locally; the `sensitive` flag is a hint for your own logging, not a
  guard.
- The cheapest tier that *can* answer is not always the cheapest *per completed task*: a newer
  model at low effort sometimes beats a smaller one at high effort, and a cheap answer that needs
  a retry is not cheap. Measure with `run` on your own traffic before trusting the estimate.
- Prices, model ids and effort semantics change. The price table is dated and the policy is yours
  to edit.

## Development

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
ruff check src tests && ruff format --check src tests && mypy && pytest
```

```text
src/token_saver/
  signals.py          the four questions and the Signals dataclass
  confidence.py       TypeSafe's confidence formulas, for the heuristic and the tests
  classifiers/        jev.py, system_one.py (live), heuristic.py (offline), fixture.py (record and replay)
  policy.py           the ladder, its rules and the YAML loader
  policies/           default.yaml, and claude-5-5.yaml (the previous ladder)
  router.py           classifier + policy + fallback
  pricing.py          list prices and the cost estimate
  executor.py         run the decision on Claude
  bench.py, cli.py
bench/prompts.jsonl   50 labelled prompts
bench/fixtures/       recorded decision-model answers, for replay
tests/                138 tests, all offline
```

## Roadmap

- Record Jev results and tune the thresholds per decision model
- Check the low-confidence rule on session prompts typed after 29 December 2026
- Give the classifier the end of the conversation, not only the last prompt
- Async router and batch classification
- A Claude Code hook that suggests `/model` and `/effort` per prompt
- An OpenAI-compatible proxy mode that routes transparently

## License

MIT
