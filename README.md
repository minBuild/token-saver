# token-saver

[![ci](https://github.com/minBuild/token-saver/actions/workflows/ci.yml/badge.svg)](https://github.com/minBuild/token-saver/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)

token-saver compares what a model-routing policy is estimated to save with what it saves when the
prompts are really answered. It prices a policy before anything is run, then runs it on Claude next to
plain policies that send everything to one model, and has the answers compared blind.

[한국어 README](README.ko.md)

## What the comparison has shown so far

Every policy was compared with sending everything to Opus 5.6 at xhigh effort. The prompts were one-shot
requests, and the savings are list-price equivalents.

| policy | 50 prompts: estimated | 50 prompts: measured | 29 new prompts: estimated | 29 new prompts: measured | clearly worse answers |
|---|---|---|---|---|---|
| route by difficulty, up to Opus 5.6 | 36.4% | **6.2%** | 32.1% | **3.4%** | 1 of 50, 1 of 29 |
| everything on Sonnet 5.6, high | 50.0% | **54.4%** | 50.0% | **55.3%** | 5 of 50, 3 of 29 |
| cheaper ladder: Sonnet 5.6 for all but the easiest and the hardest | | not run | 51.1% | **34.7%** | 3 of 29 |

The estimates assume 800 output tokens for every answer. An answer is "clearly worse" when a blind judge,
Opus 5.6, preferred the Opus answer in both orders.

- Routing by difficulty saved 6.2% and 3.4%. The middle model alone saved about 55% both times. Its
  clearly worse answers were to five expert prompts in the first run, and to two expert prompts and one
  hard one in the second.
- The cheaper ladder failed the test written before its run. The test allowed one clearly worse answer
  outside the expert tier. There were two with Opus as the judge, and one with Sonnet as a second judge.
- With the answer lengths measured in the first run, the default ladder is estimated to cost 45% more than
  everything on Opus 5.6, because it sends expert prompts to Fable 5.2. That assumes answers as long as
  Opus's; the ladder has not been run.
- An earlier version of this page gave 49%. That was an estimate, for the offline heuristic on an older
  ladder. The first ladder that was really run saved 6.2%.

The [detailed results](#results-in-detail) have the intervals, the results by difficulty and the limits.

## What it is for

- **Estimate a policy before spending anything.** `token-saver bench` prices any policy file on labelled
  prompts against a one-model baseline, with one answer length for every prompt or one per tier.
- **Check the estimate against a real run.** `bench/measure.py` gets the answers from Claude and has each
  one compared with the baseline's answer, blind and in both orders.
- **Keep the plain policies in the comparison.** "Everything on one model" is a policy like any other: it
  gets the same estimate, the same measured saving with a 95% interval, and the same count of worse
  answers, in the same table.

### Compare your own policy

```bash
git clone https://github.com/minBuild/token-saver.git && cd token-saver
pip install -e .

# 1. Estimate. No call to Claude.
token-saver bench --policy my-policy.yaml --classifier heuristic

# 2. Plan the run. The first plain policy is the baseline.
python bench/measure.py plan runs/mine \
  --plain opus=claude-opus-5-6@xhigh --plain sonnet=claude-sonnet-5-6@high \
  --ladder mine=my-policy.yaml --classifier heuristic

# 3. Measure. This calls Claude through the claude command line.
python bench/measure.py run runs/mine
python bench/measure.py judge runs/mine

# 4. Estimated and measured, side by side.
python bench/measure.py report runs/mine
```

`plan` prints how many calls the run needs. `run` and `judge` use whatever login Claude Code has: on a
subscription they use up its limits, and with an API key they cost money. They stop at the first failed
call, and starting them again continues where they stopped.

The numbers of the two runs above are in [`bench/results`](bench/results), without the text of the answers,
so the table can be recomputed without calling Claude:

```bash
python bench/measure.py report bench/results/measured-2026-12-29
python bench/measure.py report bench/results/measured-2026-12-29-new
```

Those runs were made with earlier scripts. `measure.py` is a cleaned-up rewrite, and its report reproduces
their figures from the recorded numbers. Its `run` and `judge` commands have been tested against a
stand-in for Claude, not yet with real calls.

## How a policy decides

A policy is the thing under test. It picks one of several model and effort pairs for a prompt. Effort is a
first-class API knob (`output_config.effort`, `low` to `max`) on every current model, so the choice has two
dimensions: which model, and how hard it should think.

The bundled policies start from a judgement of the prompt. Making it with an LLM classifier costs a full
model call per prompt. A System One decision model is built for this kind of decision: instead of
generating text it answers typed questions (a choice with a probability per option, a score on described
levels, a yes/no probability) in one request. Two of them can be used here:

- **Clef-flash**, an open-weight model from Cloudflare, runs on your own machine
  ([fully local](#fully-local)): no key, no cost per call, and nothing leaves the machine for the judging.
  The classifier results and the routed runs below were made with it.
- **[Jev](https://docs.typesafe.ai)**, TypeSafe's hosted model, needs an API key, and every prompt is sent
  to TypeSafe. It bills $0.042 per million input tokens, about $0.00003 for a prompt like the ones in the
  benchmark. It has not been measured here. In LiteLLM's auto-router benchmark it classified prompts 5x
  faster than Haiku 4.5 at 4% of the cost, with higher agreement with the labels
  ([vendor-run benchmark](https://docs.litellm.ai/blog/jev-auto-router-benchmark), 80 prompts, so read it
  as an indication rather than a result).

```mermaid
flowchart LR
    P[prompt] --> J["Clef-flash on your machine, or Jev<br/>4 typed questions, 1 call"]
    J --> S["Signals<br/>task type · difficulty 0-4<br/>deep reasoning · sensitive"]
    S --> R["Policy ladder<br/>default.yaml"]
    R --> D["Decision<br/>model + effort + reasons"]
    D -. optional .-> C["Claude<br/>output_config.effort"]
    J -. unreachable or not set up .-> H[offline heuristic]
    H --> S
```

**One call, four questions.** Questions in a System One request run in parallel, so asking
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

1. **Low confidence escalates.** If the confidence in the difficulty is below 0.35, go one tier
   up. The rule assumes that a wrong cheap answer costs more than a slightly dearer right one. On
   prompts typed inside a coding session it fires too often; see Limitations.
2. **Deep reasoning has a floor.** If the probability that the prompt needs several steps of
   thought is above 0.7, never go below `hard`.
3. **Task types have floors and ceilings**, applied only when the task-type confidence is at least
   0.5: coding never below `simple`, analysis never below `moderate`, agentic never below `hard`;
   chitchat never above `trivial`, factual never above `moderate`. Ceilings apply last, so they win.

Everything above lives in [`src/token_saver/policies/default.yaml`](src/token_saver/policies/default.yaml).
Copy it, edit it, pass it with `--policy` or `Policy.load()`. A typo in the file fails loudly.

**It fails open.** If the decision model is unreachable, rate limited or not set up, an offline heuristic
(word counts, code markers, English and Korean keyword lists) answers the same four questions and
the decision records that a fallback happened. `route` and `run` print the reason, and `bench`
counts the fallbacks and warns about them. `--strict` turns a fallback into an error instead.

## Try a policy on one prompt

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

```bash
pip install git+https://github.com/minBuild/token-saver.git

token-saver route "Summarize this paragraph in one sentence: ..."
token-saver route - < prompt.txt --json
token-saver policy
```

With no options and no key, the offline heuristic judges the prompt. To use a decision model, run
Clef-flash on your own machine ([fully local](#fully-local)), or set `TYPESAFE_API_KEY`
([TypeSafe console](https://console.typesafe.ai/keys)) to use Jev.

To let token-saver also *run* the prompt, install the optional Anthropic SDK extra. The answer
goes to stdout and the routing and usage notes to stderr, so it pipes cleanly.

```bash
pip install "token-saver[claude] @ git+https://github.com/minBuild/token-saver.git"
export ANTHROPIC_API_KEY=...

token-saver run "Explain the difference between optimistic and pessimistic locking" \
  --classifier system-one --base-url http://localhost:11434 --model clef-flash
# [token-saver] claude-sonnet-5-6 @ xhigh  (tier: moderate, classifier: clef-flash)
# ...the answer, streamed...
# [token-saver] answered by <model>  in <n> / out <n> tokens  cost $<n>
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
from token_saver.classifiers import SystemOneClassifier
from token_saver.executor import ClaudeExecutor

classifier = SystemOneClassifier(base_url="http://localhost:11434", model="clef-flash")
router = Router(classifier, Policy.load("my-policy.yaml"))
decision = router.route(prompt)

result = ClaudeExecutor(system="Answer briefly.").run(prompt, decision, on_text=print)
result.model, result.input_tokens, result.output_tokens, result.cost_usd
```

`ClaudeExecutor` sends `output_config.effort` from the decision, leaves thinking at the API
default (adaptive), and opts into server-side fallbacks on the models that support them so a
safety refusal is retried on a substitute model inside the same call. `result.model` tells you
who actually answered.

## Results in detail

[`bench/prompts.jsonl`](bench/prompts.jsonl) holds 50 labelled prompts, ten per tier: 32 in
English and 18 in Korean. The labels are the author's own judgement and nobody else has checked
them. `token-saver bench` routes all of them, compares the picked tier with the label, and prices
the outcome against a baseline of sending everything to one configuration.

```bash
token-saver bench --classifier heuristic --markdown --out bench/results/heuristic.md
token-saver bench --classifier system-one --base-url http://localhost:11434 --model clef-flash
token-saver bench --classifier jev --fixtures bench/fixtures/jev.json --record --markdown --out bench/results/jev.md
token-saver bench --classifier fixture --fixtures bench/fixtures/clef-flash.json   # replay, no network
token-saver bench --classifier heuristic --output-tokens measured-2026-12-29       # answer length per tier
```

### Measured: does it pick the labelled tier?

The heuristic is only the offline fallback. Clef-flash ran locally in Ollama on an RTX 4070 with 12 GB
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

Another 30 prompts, six per tier and 11 of them Korean, were classified the same way on 29 December
2026. Nothing had been tuned on them. A model (Claude Opus 5.6) wrote both the prompts and the labels and
no person has checked them, so the two sets are kept apart. The new prompts are not in this repository.

| exact tier match (95% interval) | heuristic | clef-flash, local |
|---|---|---|
| 50 prompts, labelled by the author | 48% (24/50), 35% to 61% | 82% (41/50), 69% to 90% |
| 30 new prompts, labelled by a model | 60% (18/30), 42% to 75% | 70% (21/30), 52% to 83% |

On the new set clef-flash is ahead by only 3 prompts and the intervals overlap widely. It matched all 12
trivial and simple prompts but only 1 of the 6 moderate ones, and rated 3 of the 6 expert ones too low.

### Measured: what did it save?

On 29 December 2026 the 50 prompts were answered for real, once each, in three ways. "Routed" follows
clef-flash's decisions on a ladder without Fable: trivial to Haiku 5.5 at high, simple to Sonnet 5.6 at
high, moderate to Sonnet 5.6 at xhigh, hard and expert to Opus 5.6 at xhigh. The calls went through
Claude Code on a subscription, so the costs are real token counts multiplied by list prices, not money
paid.

| | everything on Opus 5.6, xhigh | everything on Sonnet 5.6, high | routed |
|---|---|---|---|
| cost at list prices | $4.13 | $1.88 | $3.87 |
| saving vs Opus (95% interval) | | 54.4% (49% to 59%) | 6.2% (3% to 11%) |
| median time per answer | 18.1 s | 15.6 s | 19.2 s |
| answers not worse than Opus | | 41 of 50 | 28 of the 29 not sent to Opus |

Opus 5.6 at medium effort compared each cheaper answer with the Opus answer without knowing which model
wrote which, once in each order. "Not worse" means both orders called it a tie or preferred the cheaper
answer; "worse" means both preferred Opus; "split" means only one did.

| label | cost, all on Opus | saving, routed | saving, all on Sonnet | Sonnet vs Opus: not worse / split / worse | routed vs Opus |
|---|---|---|---|---|---|
| trivial | $0.08 | 87% | 54% | 10 / 0 / 0 | 10 not worse |
| simple | $0.11 | 55% | 55% | 10 / 0 / 0 | 10 not worse |
| moderate | $0.66 | 18% | 51% | 8 / 2 / 0 | 8 not worse, 2 sent to Opus |
| hard | $0.86 | 1% | 41% | 9 / 1 / 0 | 1 worse, 9 sent to Opus |
| expert | $2.43 | 0% | 60% | 4 / 1 / 5 | 10 sent to Opus |

- With this ladder, routing saved hardly anything. Hard and expert prompts made up 80% of the Opus bill,
  and 19 of those 20 still went to Opus. The easy prompts it moved were cheap to begin with.
- One middle model for everything saved far more. It clearly lost on 5 of the 10 expert prompts and on
  none of the other 40.
- So on one-shot requests the middle model is the policy to beat. A ladder that sends only the hardest
  requests up would have to show that it does; the one tried so far did not pass its test on new prompts
  ([below](#measured-a-cheaper-ladder-on-new-prompts)).

Limits: one run of answers that vary from run to run; a model as the judge, and Opus judging Opus; "worse"
often meant less complete, not wrong; the two orders disagreed on 8 of the 50 Sonnet pairs and on none of
the 18 routed pairs; prompts and labels written by the author; a one-line system prompt and no tools.
Claude Code adds about 680 input tokens to each call, about 7% of the Opus cost. The default ladder,
which sends expert prompts to Fable 5.2, was not run.

### Measured: a cheaper ladder on new prompts

The first run suggested a cheaper ladder: Haiku 5.5 at high for trivial prompts, Sonnet 5.6 at high for
simple, moderate and hard ones, and Opus 5.6 at xhigh only for expert ones. It was tested on the new
prompts against a rule written down before they were opened: recommend it only if the low end of its
saving interval is above 10% and at most one prompt outside the expert tier gets a worse answer than
Opus's in both orders. Two judges compared every pair, Opus 5.6 and Sonnet 5.6, both at medium effort.

| 29 prompts | everything on Sonnet 5.6, high | ladder of the first run | cheaper ladder |
|---|---|---|---|
| saving vs everything on Opus (95% interval) | 55.3% (47% to 60%) | 3.4% (1% to 9%) | 34.7% (14% to 55%) |
| sent to Opus, so the same answer | 0 | 16 | 5 |
| judged by Opus: not worse / split / worse | 23 / 3 / 3 | 12 / 0 / 1 | 18 / 3 / 3 |
| judged by Sonnet: not worse / split / worse | 26 / 2 / 1 | 13 / 0 / 0 | 21 / 2 / 1 |

**The cheaper ladder is not confirmed.** It met the cost condition and missed the quality one: with Opus as
the judge, two prompts outside the expert tier got worse answers, a trivial one on Haiku and a hard one on
Sonnet. With Sonnet as the judge it was one. Nor did it clearly beat Sonnet for everything: it cost 1.46
times as much (1.02 to 1.84) and had just as many worse answers under either judge.

- What held up: the first ladder saves little, and Sonnet for everything costs less than half as much as
  Opus.
- What did not: that Sonnet clearly loses only on expert prompts. Here both judges also preferred Opus on
  one hard prompt.
- The two judges reached the same conclusion on 31 of the 36 pairs.

Limits: Opus 5.6's safeguards refused one of the 30 prompts, so it was left out of every column. The costs
were known before the judging started, but not when the rule was written. Five expert prompts made up 69%
of the Opus bill, which is why the intervals are wide.

### Estimated: what would it save?

`bench` can price a ladder without calling Claude, but it has to assume how long the answers are. Its
default is 800 output tokens for every prompt. The measured averages on Opus ran from 111 tokens for
trivial prompts to 11,817 for expert ones, and `--output-tokens measured-2026-12-29` uses those instead.
Both are estimates of the saving against everything on `claude-opus-5-6`. Perfect routing means every
prompt goes to its labelled tier, and a negative saving means it costs more.

| ladder | routed by | 800 tokens each | measured lengths | really measured |
|---|---|---|---|---|
| the one measured above | clef-flash | 36.4% | 8.5% | 6.2% |
| the one measured above | perfect routing | 39.3% | 9.1% | |
| default | clef-flash | 16.3% | -45.0% | |
| default | perfect routing | 19.2% | -52.6% | |
| default | heuristic | 51.2% | 30.9% | |

- The flat 800 tokens made the saving look almost six times as large as it was, because it treats a
  one-line answer and a system design as equally long.
- With measured lengths the default ladder costs more than sending everything to Opus. It sends expert
  prompts, which get the longest answers, to Fable 5.2 at twice the price per token. That buys a stronger
  model for the hardest work; it does not save money on this set. The figure assumes that Fable's answers
  are as long as Opus's, which was not measured.
- The heuristic's figures are not savings to expect. It sent 24 of the 50 prompts to a cheaper tier than
  their label, and the estimate charges nothing for a worse answer. A figure above perfect routing means
  prompts were sent too low, and `bench` prints a warning when that happens.
- The measured lengths come from these same 50 prompts, so 8.5% landing close to 6.2% proves little. On
  the 29 new prompts they gave 2.9% for the first ladder and 29.8% for the cheaper one, against 3.4% and
  34.7% measured; 800 tokens each gave 32.1% and 51.1%.

An earlier version of this page gave 49% as the result. That was the heuristic on the previous ladder,
which is still available as `--policy claude-5-5`. It was an estimate and that ladder was never run; the
first ladder that was run saved 6.2%. For the old ladder, the estimates against everything on
`claude-opus-5-5` are 9.1% with perfect routing and 6.3% with clef-flash, both at 800 tokens each.

What the estimate does and does not cover: it multiplies list prices (dated in
[`pricing.py`](src/token_saver/pricing.py)) by a rough input token count and the assumed output
tokens. Cached tokens are priced as input. Every model and effort is priced for the same answer length,
so what a change of effort does to the bill is not estimated. The measured lengths include thinking.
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

- **Confidence is a second decision axis.** The decision model returns a probability distribution, and
  `confidence` summarises how peaked it is. The policy uses it twice: low difficulty confidence
  escalates, and low task-type confidence disables the task-type bounds. This follows TypeSafe's
  [confidence-gated routing](https://docs.typesafe.ai/patterns/confidence-routing) pattern.
- **Levels describe situations, not degrees.** A score question matches each level description
  on its own, so "Hard: careful multi-step reasoning, debugging across components, or real
  trade-offs" works where "somewhat hard" would not.
- **The policy is data.** Models, efforts, thresholds and bounds are YAML; the code only knows
  that tiers are ordered. `--policy` takes a file or the name of a built-in policy. Pin
  `jev-1.13.0` instead of `jev-latest` once thresholds are tuned, because aliases move.
- **Costing is honest or absent.** Unknown models have no price rather than a guessed one.
- **Nothing in the test suite touches the network.** Both decision-model classifiers are exercised
  through the real SDK client with an `httpx2.MockTransport`; Claude through a fake client.

## Limitations

- 18 of the 50 prompts are Korean, to check the judging outside English. Clef-flash matched 16 of the
  18. Jev has not been measured here, so record your own numbers before trusting its Korean routing.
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
  a retry is not cheap. Compare policies on your own prompts before trusting an estimate.
- Prices, model ids and effort semantics change. The price table is dated and the policy is yours
  to edit.

## Development

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
ruff check src tests bench && ruff format --check src tests bench
mypy && mypy bench/measure.py && pytest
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
bench/measure.py      run policies side by side: plan, run, judge, report
bench/policies/       the two ladders that were measured
bench/prompts.jsonl   50 labelled prompts
bench/fixtures/       recorded decision-model answers, for replay
bench/results/        bench reports, and the numbers of the measured runs
tests/                155 tests, all offline
```

## Roadmap

- Run the default ladder, and a real `measure.py` run from start to finish
- Record Jev results and tune the thresholds per decision model
- Check the low-confidence rule on session prompts typed after 29 December 2026
- Test a cheaper ladder on more prompts, with labels checked by a person
- Give the classifier the end of the conversation, not only the last prompt
- Async router and batch classification
- A Claude Code hook that suggests `/model` and `/effort` per prompt
- An OpenAI-compatible proxy mode that routes transparently

## License

MIT
