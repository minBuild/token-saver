"""The ``token-saver`` command line: estimate a policy, show it, and try it on a prompt."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

from token_saver import __version__
from token_saver.bench import (
    DEFAULT_BASELINE_EFFORT,
    DEFAULT_BASELINE_MODEL,
    DEFAULT_OUTPUT_TOKENS,
    OUTPUT_PROFILES,
    load_cases,
    run_bench,
)
from token_saver.classifiers import ClassifierError
from token_saver.executor import DEFAULT_MAX_TOKENS, ClaudeExecutor, ExecutorError, RunResult
from token_saver.policy import (
    BUILTIN_POLICIES,
    EFFORTS,
    Decision,
    Effort,
    Policy,
    PolicyError,
)
from token_saver.pricing import UnknownModelError
from token_saver.router import CLASSIFIER_CHOICES, Router

DEFAULT_DATASET = Path("bench/prompts.jsonl")
POLICY_HELP = f"routing policy YAML, or a built-in one: {', '.join(BUILTIN_POLICIES)}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="token-saver",
        description="Estimate what a Claude model-routing policy would save (bench), show it "
        "(policy) and try it on a prompt (route, run). A saving is an estimate until measured.",
    )
    parser.add_argument("--version", action="version", version=f"token-saver {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true", help="log classifier fallbacks")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--policy", metavar="FILE|NAME", help=POLICY_HELP)
    common.add_argument(
        "--classifier",
        choices=CLASSIFIER_CHOICES,
        default="auto",
        help="auto picks jev when TYPESAFE_API_KEY is set, else heuristic (default: auto); "
        "system-one asks the server at --base-url and needs no key",
    )
    common.add_argument("--fixtures", type=Path, metavar="FILE", help="recorded model responses")
    common.add_argument(
        "--record", action="store_true", help="record live model answers into --fixtures"
    )
    common.add_argument(
        "--model",
        help="decision model (default: TYPESAFE_DEFAULT_MODEL, then jev-latest for jev)",
    )
    common.add_argument(
        "--base-url",
        metavar="URL",
        help="System One server for --classifier system-one (default: TYPESAFE_BASE_URL)",
    )
    common.add_argument(
        "--timeout",
        type=float,
        help="seconds to wait for the classifier (default: 3 for jev, 120 for system-one)",
    )
    common.add_argument(
        "--strict", action="store_true", help="fail instead of falling back to the heuristic"
    )
    common.add_argument("--json", action="store_true", help="print JSON instead of text")

    subparsers = parser.add_subparsers(dest="command", required=True)

    route = subparsers.add_parser("route", parents=[common], help="decide model and effort")
    route.add_argument("prompt", help="the prompt, or - to read it from stdin")

    run = subparsers.add_parser(
        "run", parents=[common], help="route, then ask Claude with that model and effort"
    )
    run.add_argument("prompt", help="the prompt, or - to read it from stdin")
    run.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    run.add_argument("--system", help="system prompt for Claude")
    run.add_argument(
        "--no-stream", action="store_true", help="print the answer only once it is complete"
    )
    run.add_argument(
        "--no-fallbacks",
        action="store_true",
        help="do not let the API retry a refused request on a substitute model",
    )

    bench = subparsers.add_parser(
        "bench", parents=[common], help="estimate a policy on a labelled prompt set"
    )
    bench.add_argument("--dataset", type=Path, default=DEFAULT_DATASET, help="JSON Lines file")
    bench.add_argument("--baseline-model", default=DEFAULT_BASELINE_MODEL)
    bench.add_argument("--baseline-effort", choices=EFFORTS, default=DEFAULT_BASELINE_EFFORT)
    bench.add_argument(
        "--output-tokens",
        type=_output_tokens,
        default=DEFAULT_OUTPUT_TOKENS,
        metavar="N|TIER=N,...|NAME",
        help="assumed output tokens for the cost estimate: one number for every prompt, a number "
        f"per labelled tier, or a measured profile: {', '.join(OUTPUT_PROFILES)} "
        f"(default: {DEFAULT_OUTPUT_TOKENS})",
    )
    bench.add_argument(
        "--classifier-price",
        type=float,
        metavar="USD",
        help="classifier price per million input tokens (default: Jev's list price for Jev "
        "models, 0 for any other)",
    )
    bench.add_argument("--markdown", action="store_true", help="print a Markdown report")
    bench.add_argument("--out", type=Path, metavar="FILE", help="also write the report here")

    policy = subparsers.add_parser("policy", help="show the routing ladder")
    policy.add_argument("--policy", metavar="FILE|NAME", help=POLICY_HELP)
    policy.add_argument("--json", action="store_true", help="print JSON instead of text")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.WARNING if args.verbose else logging.ERROR, format="%(message)s"
    )
    _tolerate_console_encoding()
    try:
        if args.command == "route":
            return _route(args)
        if args.command == "run":
            return _run(args)
        if args.command == "bench":
            return _bench(args)
        return _policy(args)
    except (
        ClassifierError,
        ExecutorError,
        PolicyError,
        UnknownModelError,
        ValueError,
        OSError,
    ) as exc:
        print(f"token-saver: {exc}", file=sys.stderr)
        return 1


def _load_policy(source: str | None) -> Policy:
    if source is None:
        return Policy.default()
    if source in BUILTIN_POLICIES and not Path(source).exists():
        return Policy.builtin(source)
    return Policy.load(source)


def _build_router(args: argparse.Namespace) -> Router:
    return Router.from_env(
        _load_policy(args.policy),
        classifier=args.classifier,
        fixtures=args.fixtures,
        record=args.record,
        model=args.model,
        base_url=args.base_url,
        timeout=args.timeout,
        strict=args.strict,
    )


def _read_prompt(argument: str) -> str:
    prompt = sys.stdin.read() if argument == "-" else argument
    if not prompt.strip():
        raise ValueError("prompt is empty")
    return prompt


def _route(args: argparse.Namespace) -> int:
    prompt = _read_prompt(args.prompt)
    with _build_router(args) as router:
        decision = router.route(prompt)
    if args.json:
        print(json.dumps(decision.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(format_decision(decision))
    return 0


def _run(args: argparse.Namespace) -> int:
    prompt = _read_prompt(args.prompt)
    with _build_router(args) as router:
        decision = router.route(prompt)
    executor = ClaudeExecutor(
        max_tokens=args.max_tokens,
        system=args.system,
        server_fallbacks=not args.no_fallbacks,
    )
    if args.json:
        result = executor.run(prompt, decision)
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        return 1 if result.refused else 0

    # The answer goes to stdout; routing and usage notes go to stderr so the answer pipes cleanly.
    signals = decision.signals
    fallback = f", fallback: {signals.fallback_reason}" if signals.fallback_reason else ""
    print(
        f"[token-saver] {decision.model} @ {decision.effort}  "
        f"(tier: {decision.tier}, classifier: {signals.source}{fallback})",
        file=sys.stderr,
    )
    streaming = not args.no_stream
    result = executor.run(prompt, decision, on_text=_echo if streaming else None)
    print() if streaming else print(result.text)
    print(format_run_footer(result), file=sys.stderr)
    return 1 if result.refused else 0


def _output_tokens(text: str) -> int | dict[str, int]:
    if text in OUTPUT_PROFILES:
        return OUTPUT_PROFILES[text]
    try:
        if "=" not in text:
            return int(text)
        return {
            name.strip(): int(count)
            for name, count in (part.split("=", 1) for part in text.split(","))
        }
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a number, a TIER=N list or one of: {', '.join(OUTPUT_PROFILES)}"
        ) from None


def _echo(delta: str) -> None:
    print(delta, end="", flush=True)


def _bench(args: argparse.Namespace) -> int:
    policy = _load_policy(args.policy)
    if not args.dataset.exists():
        raise ValueError(f"dataset not found: {args.dataset}")
    cases = load_cases(args.dataset, policy)
    with _build_router(args) as router:
        report = run_bench(
            cases,
            router,
            baseline_model=args.baseline_model,
            baseline_effort=cast(Effort, args.baseline_effort),
            output_tokens=args.output_tokens,
            classifier_price=args.classifier_price,
        )
    if args.json:
        text = json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
    elif args.markdown:
        text = report.to_markdown()
    else:
        text = format_report_summary(report.to_dict())
    print(text, end="" if text.endswith("\n") else "\n")
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
    return 0


def _policy(args: argparse.Namespace) -> int:
    policy = _load_policy(args.policy)
    if args.json:
        print(json.dumps(policy.to_dict(), ensure_ascii=False, indent=2))
        return 0
    print(format_policy(policy))
    return 0


# -- formatting --------------------------------------------------------------------------


def format_decision(decision: Decision) -> str:
    s = decision.signals
    source = s.source
    if s.model:
        source += f" {s.model}"
    if s.latency_ms is not None:
        source += f"  {s.latency_ms:.0f} ms"
    if s.input_tokens:
        source += f"  {s.input_tokens} tokens"
    lines = [
        f"{decision.model} @ {decision.effort}  (tier: {decision.tier})",
        f"  task        {s.task_type}  (confidence {s.task_type_confidence:.2f})",
        f"  difficulty  {s.difficulty:.2f} -> level {s.difficulty_level}  "
        f"(confidence {s.difficulty_confidence:.2f})",
        f"  reasoning   {s.deep_reasoning:.2f}   sensitive {s.sensitive:.2f}",
        f"  source      {source}",
    ]
    for index, reason in enumerate(decision.reasons):
        lines.append(f"  {'why' if index == 0 else '   '}         {reason}")
    return "\n".join(lines)


def format_run_footer(result: RunResult) -> str:
    cost = f"${result.cost_usd:.4f}" if result.cost_usd is not None else "n/a"
    line = (
        f"[token-saver] answered by {result.model}  in {result.input_tokens} / "
        f"out {result.output_tokens} tokens  cost {cost}"
    )
    if result.model != result.decision.model:
        line += f"  (server-side fallback from {result.decision.model})"
    if result.refused:
        line += "  REFUSED"
    return line


def format_policy(policy: Policy) -> str:
    width = max(len(tier.name) for tier in policy.tiers)
    lines = [f"version {policy.version}", ""]
    for level, name in enumerate(policy.difficulty_levels):
        tier = policy.tiers[policy.tier_index(name)]
        note = f"  {tier.note}" if tier.note else ""
        lines.append(f"  level {level}  {name:<{width}}  {tier.model} @ {tier.effort}{note}")
    lines.append("")
    if policy.low_confidence:
        lines.append(
            f"  low confidence  < {policy.low_confidence.below}: escalate "
            f"{policy.low_confidence.escalate_by} tier(s)"
        )
    if policy.deep_reasoning:
        lines.append(
            f"  deep reasoning  > {policy.deep_reasoning.above}: at least "
            f"{policy.deep_reasoning.min_tier}"
        )
    if policy.floors:
        lines.append(
            "  floors          " + ", ".join(f"{k} >= {v}" for k, v in policy.floors.items())
        )
    if policy.ceilings:
        lines.append(
            "  ceilings        " + ", ".join(f"{k} <= {v}" for k, v in policy.ceilings.items())
        )
    lines.append(f"  bounds apply when task type confidence >= {policy.task_type_min_confidence}")
    return "\n".join(lines)


def format_report_summary(report: dict[str, Any]) -> str:
    latency = report["mean_latency_ms"]
    sources = ", ".join(f"{k} x{v}" for k, v in sorted(report["sources"].items()))
    lines = [
        f"prompts            {report['size']}  ({sources})",
        f"exact tier match   {report['exact_rate']:.0%}",
        f"within one tier    {report['within_one_rate']:.0%}",
        f"routed off label   {report['routed_below']} below, {report['routed_above']} above",
        f"baseline           everything on {report['baseline']['model']} @ "
        f"{report['baseline']['effort']}, ${report['baseline_cost']:.4f}",
        f"assumed output     {report['output_name']}",
        f"claude spend       ${report['routed_cost']:.4f} estimated, "
        f"${report['perfect_cost']:.4f} with perfect routing",
        f"classifier spend   ${report['classifier_cost']:.6f}",
        f"savings            {report['savings']:.1%} estimated, "
        f"{report['perfect_savings']:.1%} with perfect routing",
        f"classifier latency {latency:.1f} ms" if latency is not None else "classifier latency n/a",
        f"fallbacks          {report['fallbacks']}",
    ]
    lines += [f"warning: {note}" for note in report["warnings"]]
    lines += [f"note: {note}" for note in report["notes"]]
    return "\n".join(lines)


def _tolerate_console_encoding() -> None:
    """Keep Korean prompts from crashing a legacy Windows console: replace, don't raise."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(errors="replace")


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
