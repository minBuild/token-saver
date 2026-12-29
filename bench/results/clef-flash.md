Prompts: 50 | Classifier: clef-flash (recorded) x50 | Baseline: everything on claude-opus-5-6 @ xhigh | Assumed output: 800 tokens per request

| Metric | Value |
|---|---|
| Exact tier match | 82% (41/50) |
| Within one tier | 98% (49/50) |
| Routed below the label | 3 |
| Routed above the label | 6 |
| Estimated Claude spend, routed | $0.6750 |
| Estimated Claude spend, perfect routing | $0.6521 |
| Estimated Claude spend, everything on claude-opus-5-6 @ xhigh | $0.8068 |
| Classifier spend | $0.000000 |
| Estimated saving, routed | 16.3% |
| Estimated saving, perfect routing | 19.2% |
| Mean classifier latency | 314.3 ms |
| Fallbacks to the heuristic | 0 |

> **Note:** every answer is assumed to be 800 tokens long, but measured averages ran from 111 to 11,817 by tier; --output-tokens measured-2026-12-29 uses those.

| expected \ routed | trivial | simple | moderate | hard | expert |
|---|---|---|---|---|---|
| trivial | 8 | 1 | 1 | 0 | 0 |
| simple | 0 | 10 | 0 | 0 | 0 |
| moderate | 0 | 0 | 8 | 2 | 0 |
| hard | 0 | 0 | 1 | 7 | 2 |
| expert | 0 | 0 | 0 | 2 | 8 |

| id | expected | routed | model | effort | task type | difficulty |
|---|---|---|---|---|---|---|
| trivial-01 | trivial | trivial | claude-haiku-5-5 | high | chitchat | 0.17 |
| trivial-02 | trivial | trivial | claude-haiku-5-5 | high | chitchat | 0.34 |
| trivial-03 | trivial | trivial | claude-haiku-5-5 | high | chitchat | 0.18 |
| trivial-04 | trivial | trivial | claude-haiku-5-5 | high | factual | 0.31 |
| trivial-05 | trivial | simple (+1) | claude-sonnet-5-6 | high | factual | 0.52 |
| trivial-06 | trivial | moderate (+2) | claude-sonnet-5-6 | xhigh | factual | 0.43 |
| trivial-07 | trivial | trivial | claude-haiku-5-5 | high | factual | 0.35 |
| trivial-08 | trivial | trivial | claude-haiku-5-5 | high | chitchat | 0.17 |
| trivial-09 | trivial | trivial | claude-haiku-5-5 | high | chitchat | 0.29 |
| trivial-10 | trivial | trivial | claude-haiku-5-5 | high | factual | 0.35 |
| simple-01 | simple | simple | claude-sonnet-5-6 | high | rewrite | 0.76 |
| simple-02 | simple | simple | claude-sonnet-5-6 | high | rewrite | 0.72 |
| simple-03 | simple | simple | claude-sonnet-5-6 | high | coding | 0.91 |
| simple-04 | simple | simple | claude-sonnet-5-6 | high | rewrite | 0.84 |
| simple-05 | simple | simple | claude-sonnet-5-6 | high | rewrite | 1.09 |
| simple-06 | simple | simple | claude-sonnet-5-6 | high | coding | 1.01 |
| simple-07 | simple | simple | claude-sonnet-5-6 | high | coding | 1.11 |
| simple-08 | simple | simple | claude-sonnet-5-6 | high | rewrite | 0.88 |
| simple-09 | simple | simple | claude-sonnet-5-6 | high | factual | 0.91 |
| simple-10 | simple | simple | claude-sonnet-5-6 | high | coding | 0.96 |
| moderate-01 | moderate | moderate | claude-sonnet-5-6 | xhigh | coding | 2.14 |
| moderate-02 | moderate | moderate | claude-sonnet-5-6 | xhigh | coding | 2.35 |
| moderate-03 | moderate | moderate | claude-sonnet-5-6 | xhigh | analysis | 2.25 |
| moderate-04 | moderate | moderate | claude-sonnet-5-6 | xhigh | coding | 1.95 |
| moderate-05 | moderate | hard (+1) | claude-opus-5-6 | xhigh | coding | 2.36 |
| moderate-06 | moderate | moderate | claude-sonnet-5-6 | xhigh | coding | 1.84 |
| moderate-07 | moderate | hard (+1) | claude-opus-5-6 | xhigh | analysis | 2.40 |
| moderate-08 | moderate | moderate | claude-sonnet-5-6 | xhigh | analysis | 2.01 |
| moderate-09 | moderate | moderate | claude-sonnet-5-6 | xhigh | coding | 2.08 |
| moderate-10 | moderate | moderate | claude-sonnet-5-6 | xhigh | coding | 2.06 |
| hard-01 | hard | hard | claude-opus-5-6 | xhigh | analysis | 3.15 |
| hard-02 | hard | hard | claude-opus-5-6 | xhigh | analysis | 3.11 |
| hard-03 | hard | expert (+1) | claude-fable-5-2 | xhigh | analysis | 3.56 |
| hard-04 | hard | moderate (-1) | claude-sonnet-5-6 | xhigh | analysis | 2.07 |
| hard-05 | hard | hard | claude-opus-5-6 | xhigh | analysis | 3.47 |
| hard-06 | hard | hard | claude-opus-5-6 | xhigh | analysis | 3.15 |
| hard-07 | hard | hard | claude-opus-5-6 | xhigh | coding | 3.24 |
| hard-08 | hard | hard | claude-opus-5-6 | xhigh | analysis | 3.10 |
| hard-09 | hard | hard | claude-opus-5-6 | xhigh | analysis | 3.39 |
| hard-10 | hard | expert (+1) | claude-fable-5-2 | xhigh | analysis | 3.54 |
| expert-01 | expert | expert | claude-fable-5-2 | xhigh | analysis | 3.74 |
| expert-02 | expert | expert | claude-fable-5-2 | xhigh | analysis | 3.80 |
| expert-03 | expert | hard (-1) | claude-opus-5-6 | xhigh | coding | 2.96 |
| expert-04 | expert | expert | claude-fable-5-2 | xhigh | analysis | 2.50 |
| expert-05 | expert | expert | claude-fable-5-2 | xhigh | agentic | 3.66 |
| expert-06 | expert | expert | claude-fable-5-2 | xhigh | coding | 2.89 |
| expert-07 | expert | expert | claude-fable-5-2 | xhigh | analysis | 3.67 |
| expert-08 | expert | expert | claude-fable-5-2 | xhigh | analysis | 3.74 |
| expert-09 | expert | hard (-1) | claude-opus-5-6 | xhigh | analysis | 3.35 |
| expert-10 | expert | expert | claude-fable-5-2 | xhigh | coding | 3.56 |
