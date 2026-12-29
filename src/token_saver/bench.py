"""Run the router over a labelled prompt set and report agreement, latency and estimated cost.

The prompt set is a JSON Lines file; each line has ``id``, ``prompt``, ``expected`` (a tier
name from the policy) and optionally ``lang``. The report compares what the router picked with
what a human labelled, and prices the picks against a fixed baseline such as "everything goes to
Opus". Next to that saving it always prints the saving of perfect routing, where every prompt
goes to its labelled tier: a classifier can only beat that figure by sending prompts too low.

Costs need an assumed answer length. One number for every prompt is simple and wrong: hard prompts
get far longer answers, so ``output_tokens`` also takes a number per labelled tier.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from token_saver.policy import Decision, Effort, Policy
from token_saver.pricing import classifier_cost, estimate_cost, estimate_tokens
from token_saver.router import Router
from token_saver.signals import Signals

DEFAULT_BASELINE_MODEL = "claude-opus-5-6"
DEFAULT_BASELINE_EFFORT: Effort = "xhigh"
DEFAULT_OUTPUT_TOKENS = 800

MEASURED_PROFILE = "measured-2026-12-29"
# Average output tokens per labelled tier, thinking included, when claude-opus-5-6 @ xhigh answered
# the 50 prompts of bench/prompts.jsonl once each (ten per tier) on 2026-12-29. Other models and
# other prompts will differ.
OUTPUT_PROFILES: dict[str, dict[str, int]] = {
    MEASURED_PROFILE: {
        "trivial": 111,
        "simple": 255,
        "moderate": 2_996,
        "hard": 3_979,
        "expert": 11_817,
    },
}


@dataclass(frozen=True)
class BenchCase:
    id: str
    prompt: str
    expected: str
    lang: str = ""


def load_cases(path: Path, policy: Policy | None = None) -> list[BenchCase]:
    """Read a JSON Lines prompt set, checking ids are unique and expected tiers exist."""
    tier_names = {tier.name for tier in (policy or Policy.default()).tiers}
    cases: list[BenchCase] = []
    seen: set[str] = set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{number}: not valid JSON ({exc.msg})") from None
        missing = {"id", "prompt", "expected"} - set(data)
        if missing:
            raise ValueError(f"{path}:{number}: missing {', '.join(sorted(missing))}")
        if data["expected"] not in tier_names:
            raise ValueError(
                f"{path}:{number}: expected tier {data['expected']!r} is not in the policy"
            )
        if data["id"] in seen:
            raise ValueError(f"{path}:{number}: duplicate id {data['id']!r}")
        seen.add(data["id"])
        cases.append(
            BenchCase(
                id=str(data["id"]),
                prompt=str(data["prompt"]),
                expected=str(data["expected"]),
                lang=str(data.get("lang", "")),
            )
        )
    if not cases:
        raise ValueError(f"{path}: no prompts found")
    return cases


@dataclass(frozen=True)
class BenchRow:
    case: BenchCase
    decision: Decision
    expected_index: int
    input_tokens: int
    routed_cost: float
    perfect_cost: float
    """What the labelled tier would have cost."""
    baseline_cost: float
    classifier_cost: float

    @property
    def exact(self) -> bool:
        return self.decision.tier == self.case.expected

    @property
    def offset(self) -> int:
        """Tiers above the label; negative when the prompt was routed below it."""
        return self.decision.tier_index - self.expected_index

    @property
    def distance(self) -> int:
        return abs(self.offset)


@dataclass(frozen=True)
class BenchReport:
    rows: tuple[BenchRow, ...]
    policy: Policy
    baseline_model: str
    baseline_effort: Effort
    output_tokens: int | dict[str, int]
    """Assumed output tokens for every prompt, or one number per labelled tier."""

    @property
    def size(self) -> int:
        return len(self.rows)

    @property
    def exact_rate(self) -> float:
        return sum(row.exact for row in self.rows) / self.size

    @property
    def within_one_rate(self) -> float:
        return sum(row.distance <= 1 for row in self.rows) / self.size

    @property
    def routed_below(self) -> int:
        """Prompts sent to a cheaper tier than their label."""
        return sum(row.offset < 0 for row in self.rows)

    @property
    def routed_above(self) -> int:
        return sum(row.offset > 0 for row in self.rows)

    @property
    def routed_cost(self) -> float:
        return sum(row.routed_cost for row in self.rows)

    @property
    def perfect_cost(self) -> float:
        return sum(row.perfect_cost for row in self.rows)

    @property
    def baseline_cost(self) -> float:
        return sum(row.baseline_cost for row in self.rows)

    @property
    def classifier_cost(self) -> float:
        return sum(row.classifier_cost for row in self.rows)

    @property
    def savings(self) -> float:
        """Share of the baseline bill saved, after paying for the classifier."""
        if self.baseline_cost == 0:
            return 0.0
        return 1 - (self.routed_cost + self.classifier_cost) / self.baseline_cost

    @property
    def perfect_savings(self) -> float:
        """Share of the baseline bill saved if every prompt went to its labelled tier."""
        return 1 - self.perfect_cost / self.baseline_cost if self.baseline_cost else 0.0

    @property
    def baseline_name(self) -> str:
        return f"everything on {self.baseline_model} @ {self.baseline_effort}"

    @property
    def warnings(self) -> tuple[str, ...]:
        """What a reader has to know before quoting the numbers."""
        notes: list[str] = []
        if self.fallbacks:
            notes.append(
                f"{self.fallbacks} of {self.size} prompts fell back to the heuristic, so these "
                f"scores mix two classifiers"
            )
        if self.savings > self.perfect_savings + 1e-9:
            notes.append(
                f"the {self.savings:.1%} saving is above the {self.perfect_savings:.1%} of perfect "
                f"routing: {self.routed_below} prompts went below their label, and the estimate "
                f"charges nothing for a worse answer"
            )
        return tuple(notes)

    @property
    def notes(self) -> tuple[str, ...]:
        """What the estimate assumes that the reader should know."""
        if isinstance(self.output_tokens, dict):
            return ()
        measured = OUTPUT_PROFILES[MEASURED_PROFILE].values()
        return (
            f"every answer is assumed to be {self.output_tokens:,} tokens long, but measured "
            f"averages ran from {min(measured):,} to {max(measured):,} by tier; "
            f"--output-tokens {MEASURED_PROFILE} uses those",
        )

    @property
    def output_name(self) -> str:
        """The assumed answer length, as shown in reports."""
        if isinstance(self.output_tokens, int):
            return f"{self.output_tokens} tokens per request"
        per_tier = ", ".join(f"{name} {count}" for name, count in self.output_tokens.items())
        names = [name for name, p in OUTPUT_PROFILES.items() if p == self.output_tokens]
        return f"{names[0]} ({per_tier})" if names else f"per tier ({per_tier})"

    @property
    def mean_latency_ms(self) -> float | None:
        latencies = [
            row.decision.signals.latency_ms
            for row in self.rows
            if row.decision.signals.latency_ms is not None
        ]
        return statistics.fmean(latencies) if latencies else None

    @property
    def sources(self) -> Counter[str]:
        """How many prompts each classifier answered. Replayed answers name the recorded model."""
        return Counter(_source_name(row.decision.signals) for row in self.rows)

    @property
    def fallbacks(self) -> int:
        return sum(row.decision.signals.fallback_reason is not None for row in self.rows)

    def confusion(self) -> dict[str, Counter[str]]:
        """Routed-tier counts for each expected tier, in policy order."""
        names = [tier.name for tier in self.policy.tiers]
        table: dict[str, Counter[str]] = {name: Counter() for name in names}
        for row in self.rows:
            table[row.case.expected][row.decision.tier] += 1
        return table

    def to_dict(self) -> dict[str, Any]:
        return {
            "size": self.size,
            "exact_rate": self.exact_rate,
            "within_one_rate": self.within_one_rate,
            "routed_below": self.routed_below,
            "routed_above": self.routed_above,
            "routed_cost": self.routed_cost,
            "perfect_cost": self.perfect_cost,
            "baseline_cost": self.baseline_cost,
            "classifier_cost": self.classifier_cost,
            "savings": self.savings,
            "perfect_savings": self.perfect_savings,
            "warnings": list(self.warnings),
            "notes": list(self.notes),
            "mean_latency_ms": self.mean_latency_ms,
            "sources": dict(self.sources),
            "fallbacks": self.fallbacks,
            "baseline": {"model": self.baseline_model, "effort": self.baseline_effort},
            "output_tokens": self.output_tokens,
            "output_name": self.output_name,
            "rows": [
                {
                    "id": row.case.id,
                    "lang": row.case.lang,
                    "expected": row.case.expected,
                    "routed": row.decision.tier,
                    "model": row.decision.model,
                    "effort": row.decision.effort,
                    "source": row.decision.signals.source,
                    "difficulty": row.decision.signals.difficulty,
                    "task_type": row.decision.signals.task_type,
                    "routed_cost": row.routed_cost,
                    "baseline_cost": row.baseline_cost,
                }
                for row in self.rows
            ],
        }

    def to_markdown(self) -> str:
        sources = ", ".join(f"{name} x{count}" for name, count in sorted(self.sources.items()))
        latency = f"{self.mean_latency_ms:.1f} ms" if self.mean_latency_ms is not None else "n/a"
        exact = sum(row.exact for row in self.rows)
        within = sum(row.distance <= 1 for row in self.rows)
        lines = [
            f"Prompts: {self.size} | Classifier: {sources} | "
            f"Baseline: {self.baseline_name} | "
            f"Assumed output: {self.output_name}",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| Exact tier match | {self.exact_rate:.0%} ({exact}/{self.size}) |",
            f"| Within one tier | {self.within_one_rate:.0%} ({within}/{self.size}) |",
            f"| Routed below the label | {self.routed_below} |",
            f"| Routed above the label | {self.routed_above} |",
            f"| Estimated Claude spend, routed | ${self.routed_cost:.4f} |",
            f"| Estimated Claude spend, perfect routing | ${self.perfect_cost:.4f} |",
            f"| Estimated Claude spend, {self.baseline_name} | ${self.baseline_cost:.4f} |",
            f"| Classifier spend | ${self.classifier_cost:.6f} |",
            f"| Estimated saving, routed | {self.savings:.1%} |",
            f"| Estimated saving, perfect routing | {self.perfect_savings:.1%} |",
            f"| Mean classifier latency | {latency} |",
            f"| Fallbacks to the heuristic | {self.fallbacks} |",
            "",
        ]
        for note in self.warnings:
            lines += [f"> **Warning:** {note}.", ""]
        for note in self.notes:
            lines += [f"> **Note:** {note}.", ""]
        names = [tier.name for tier in self.policy.tiers]
        lines.append("| expected \\ routed | " + " | ".join(names) + " |")
        lines.append("|---|" + "---|" * len(names))
        for expected, counts in self.confusion().items():
            lines.append(
                f"| {expected} | " + " | ".join(str(counts.get(name, 0)) for name in names) + " |"
            )
        lines.append("")
        lines.append("| id | expected | routed | model | effort | task type | difficulty |")
        lines.append("|---|---|---|---|---|---|---|")
        for row in self.rows:
            mark = "" if row.exact else f" ({row.offset:+d})"
            lines.append(
                f"| {row.case.id} | {row.case.expected} | {row.decision.tier}{mark} | "
                f"{row.decision.model} | {row.decision.effort} | "
                f"{row.decision.signals.task_type} | {row.decision.signals.difficulty:.2f} |"
            )
        return "\n".join(lines) + "\n"


def _source_name(signals: Signals) -> str:
    if signals.source == "fixture" and signals.model:
        return f"{signals.model} (recorded)"
    return signals.source


def run_bench(
    cases: Iterable[BenchCase],
    router: Router,
    *,
    baseline_model: str = DEFAULT_BASELINE_MODEL,
    baseline_effort: Effort = DEFAULT_BASELINE_EFFORT,
    output_tokens: int | Mapping[str, int] = DEFAULT_OUTPUT_TOKENS,
    classifier_price: float | None = None,
) -> BenchReport:
    """Route every case and price the outcome against sending everything to the baseline.

    ``output_tokens`` is one number for every prompt or a mapping from tier name to a number. The
    prompt's label picks the number, so every configuration is priced for the same answer length.

    ``classifier_price`` is USD per million input tokens for the classifier; by default Jev costs
    its list price and any other model costs nothing.
    """
    policy = router.policy
    labelled = {tier.name: tier.model for tier in policy.tiers}
    lengths = output_tokens_by_tier(output_tokens, policy)
    rows: list[BenchRow] = []
    for case in cases:
        decision = router.route(case.prompt)
        out = lengths[case.expected]
        input_tokens = estimate_tokens(case.prompt)
        signals = decision.signals
        rows.append(
            BenchRow(
                case=case,
                decision=decision,
                expected_index=policy.tier_index(case.expected),
                input_tokens=input_tokens,
                routed_cost=estimate_cost(decision.model, input_tokens, out),
                perfect_cost=estimate_cost(labelled[case.expected], input_tokens, out),
                baseline_cost=estimate_cost(baseline_model, input_tokens, out),
                classifier_cost=classifier_cost(
                    signals.model, signals.input_tokens, price=classifier_price
                ),
            )
        )
    return BenchReport(
        rows=tuple(rows),
        policy=policy,
        baseline_model=baseline_model,
        baseline_effort=baseline_effort,
        output_tokens=output_tokens if isinstance(output_tokens, int) else lengths,
    )


def output_tokens_by_tier(output_tokens: int | Mapping[str, int], policy: Policy) -> dict[str, int]:
    """Assumed output tokens for each tier of the policy."""
    names = [tier.name for tier in policy.tiers]
    if isinstance(output_tokens, int):
        return dict.fromkeys(names, output_tokens)
    if missing := [name for name in names if name not in output_tokens]:
        raise ValueError(f"no output tokens given for tier {', '.join(missing)}")
    return {name: output_tokens[name] for name in names}


def summarize(cases: Sequence[BenchCase]) -> Counter[str]:
    """How many prompts the set holds per expected tier."""
    return Counter(case.expected for case in cases)
