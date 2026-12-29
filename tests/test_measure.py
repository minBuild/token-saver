import importlib.util
import itertools
import json
import subprocess
import sys
from pathlib import Path

import pytest

BENCH = Path(__file__).resolve().parents[1] / "bench"
RESULTS = BENCH / "results"


def load_script():
    spec = importlib.util.spec_from_file_location("measure", BENCH / "measure.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["measure"] = module
    spec.loader.exec_module(module)
    return module


measure = load_script()

OPUS, SONNET, HAIKU = (
    "claude-opus-5-6@xhigh",
    "claude-sonnet-5-6@high",
    "claude-haiku-5-5@high",
)
KOREAN = "이 문장을 영어로 번역해줘: 회의는 목요일 오후 3시로 변경되었습니다."
COST = {"claude-opus-5-6": 0.04, "claude-sonnet-5-6": 0.02, "claude-haiku-5-5": 0.01}


class FakeClaude:
    """Stands in for ``subprocess.run`` and answers the way ``claude -p`` does."""

    def __init__(self, *, verdict="tie", refuse=(), **result):
        self.verdict, self.refuse, self.result = verdict, refuse, result
        self.calls = []

    def __call__(self, command, *, input, capture_output, timeout, cwd):
        option = dict(itertools.pairwise(command))
        model, prompt = option["--model"], input.decode()
        self.calls.append((f"{model}@{option['--effort']}", prompt, command))
        text = f"answer by {model}"
        if "<answer_A>" in prompt:
            verdict = self.verdict
            if verdict == "opus":
                first = prompt.split("<answer_A>")[1].split("</answer_A>")[0]
                verdict = "A" if "opus" in first else "B"
            text = f'Here it is: {{"verdict": "{verdict}", "reason": "because"}}'
        refused = prompt in self.refuse and "opus" in model
        event = {
            "type": "result",
            "is_error": refused,
            "stop_reason": "refusal" if refused else "end_turn",
            "result": text,
            "total_cost_usd": COST[model],
            "usage": {"input_tokens": 2, "cache_creation_input_tokens": 700, "output_tokens": 50},
            "modelUsage": {model: {}},
            **self.result,
        }
        limits = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}}
        out = "\n".join(["not json", json.dumps(limits), json.dumps(event)]).encode()
        return subprocess.CompletedProcess(command, int(event["is_error"]), out, b"")


@pytest.fixture
def folder(tmp_path):
    dataset = tmp_path / "prompts.jsonl"
    rows = [
        {"id": "a", "prompt": "hi", "expected": "trivial"},
        {"id": "b", "prompt": KOREAN, "expected": "simple"},
    ]
    dataset.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    out = tmp_path / "run"
    argv = ["plan", str(out), "--dataset", str(dataset), "--classifier", "heuristic"]
    argv += ["--plain", f"opus={OPUS}", "--plain", f"sonnet={SONNET}"]
    assert measure.main([*argv, "--ladder", "routed=default"]) == 0
    return out


def fake(monkeypatch, **options):
    claude = FakeClaude(**options)
    monkeypatch.setattr(measure.subprocess, "run", claude)
    return claude


def test_the_plan_holds_routes_and_no_prompt_text(folder):
    text = (folder / "plan.json").read_text(encoding="utf-8")
    plan = json.loads(text)
    assert plan["baseline"] == "opus"
    assert [p["configs"] for p in plan["prompts"]] == [
        {"opus": OPUS, "sonnet": SONNET, "routed": HAIKU},
        {"opus": OPUS, "sonnet": SONNET, "routed": SONNET},
    ]
    assert KOREAN[:5] not in text


def test_equal_configurations_share_one_answer_and_finished_calls_are_kept(folder, monkeypatch):
    claude = fake(monkeypatch)
    assert measure.main(["run", str(folder)]) == 0
    assert sorted(config for config, _, _ in claude.calls) == [HAIKU, OPUS, OPUS, SONNET, SONNET]
    assert (folder / "answers" / f"a__{HAIKU}.md").read_text() == "answer by claude-haiku-5-5"
    for _, _, command in claude.calls:
        assert "--safe-mode" in command and command[command.index("--tools") + 1] == ""
    assert measure.main(["run", str(folder)]) == 0
    assert len(claude.calls) == 5


def test_estimated_and_measured_saving_stand_side_by_side(folder, monkeypatch, capsys):
    claude = fake(monkeypatch, verdict="opus")
    assert measure.main(["run", str(folder)]) == 0
    claude.calls.clear()
    assert measure.main(["judge", str(folder)]) == 0
    # Three answers differ from the baseline's; each is compared in both orders.
    assert [config for config, _, _ in claude.calls] == ["claude-opus-5-6@medium"] * 6
    summary = measure.summarize(folder)
    assert summary["arms"]["sonnet"]["saving"] == pytest.approx(0.5)
    assert summary["arms"]["sonnet"]["estimated"]["flat"] == pytest.approx(0.5)
    assert summary["arms"]["routed"]["saving"] == pytest.approx(1 - 0.03 / 0.08)
    quality = summary["arms"]["routed"]["quality"]["claude-opus-5-6@medium"]
    assert quality == {"a": "worse", "b": "worse"}

    capsys.readouterr()
    assert measure.main(["report", str(folder)]) == 0
    out = capsys.readouterr().out
    assert "| sonnet | 50.0% | 50.0% | 50.0% (50% to 50%) | $0.04 |" in out
    assert (
        "- routed, worse in both orders for claude-opus-5-6@medium: a (trivial), b (simple)" in out
    )


@pytest.mark.parametrize(
    ("verdicts", "conclusion"),
    [
        (("tie", "tie"), "not_worse"),
        (("other", "tie"), "not_worse"),
        (("baseline", "other"), "split"),
        (("tie", None), "split"),
        (("baseline", "baseline"), "worse"),
        (("tie",), "not_judged"),
    ],
)
def test_two_orders_make_one_conclusion(verdicts, conclusion):
    assert measure.conclude([{"verdict": v, "refused": False} for v in verdicts]) == conclusion


def test_a_position_biased_judge_ends_as_split(folder, monkeypatch):
    fake(monkeypatch, verdict="A")
    assert measure.main(["run", str(folder)]) == measure.main(["judge", str(folder)]) == 0
    quality = measure.summarize(folder)["arms"]["sonnet"]["quality"]
    assert set(quality["claude-opus-5-6@medium"].values()) == {"split"}


def test_a_refused_prompt_is_left_out_of_every_arm(folder, monkeypatch, capsys):
    fake(monkeypatch, refuse=("hi",))
    assert measure.main(["run", str(folder)]) == 0
    summary = measure.summarize(folder)
    assert (summary["size"], summary["left_out"]) == (1, ["a"])
    assert "Prompts: 1 | Left out: a |" in measure.to_markdown(summary)


@pytest.mark.parametrize(
    ("result", "message"),
    [
        ({"modelUsage": {"claude-fable-5-2": {}}}, "but claude-fable-5-2 was used"),
        ({"is_error": True, "result": "limit reached"}, "failed: limit reached"),
    ],
)
def test_a_failed_call_stops_the_run(folder, monkeypatch, capsys, result, message):
    claude = fake(monkeypatch, **result)
    assert measure.main(["run", str(folder), "--workers", "1"]) == 1
    assert message in capsys.readouterr().err
    assert len(claude.calls) == 1
    assert not (folder / "answers.jsonl").exists()


def test_bad_input_fails_clearly(tmp_path, folder, capsys):
    assert measure.main(["report", str(tmp_path / "nowhere")]) == 1
    assert "run the plan command first" in capsys.readouterr().err
    assert measure.main(["report", str(folder)]) == 1
    assert "no prompt has an answer in every arm yet" in capsys.readouterr().err
    assert measure.main(["plan", str(tmp_path / "x"), "--plain", "opus=claude-opus-5-6"]) == 1
    assert "is not MODEL@EFFORT" in capsys.readouterr().err
    assert measure.main(["plan", str(tmp_path / "x"), "--ladder", "routed=default"]) == 1
    assert "at least one --plain arm" in capsys.readouterr().err


def test_the_recorded_runs_reproduce_the_readme_numbers():
    first = measure.summarize(RESULTS / "measured-2026-12-29")
    new = measure.summarize(RESULTS / "measured-2026-12-29-new")
    assert (first["size"], new["size"], new["left_out"]) == (50, 29, ["new-30"])

    def shown(summary, arm):
        data = summary["arms"][arm]
        low, high = data["interval"]
        return f"{data['saving']:.1%} ({low:.0%} to {high:.0%})", f"{data['cost_usd']:.2f}"

    assert shown(first, "sonnet") == ("54.4% (49% to 59%)", "1.88")
    assert shown(first, "first-ladder") == ("6.2% (3% to 11%)", "3.87")
    assert shown(new, "sonnet") == ("55.3% (47% to 60%)", "1.34")
    assert shown(new, "first-ladder") == ("3.4% (1% to 9%)", "2.90")
    assert shown(new, "cheaper-ladder") == ("34.7% (14% to 55%)", "1.96")

    def worse(summary, arm, judge):
        outcomes = summary["arms"][arm]["quality"][f"{judge}@medium"].values()
        return sum(outcome == "worse" for outcome in outcomes)

    opus, sonnet = "claude-opus-5-6", "claude-sonnet-5-6"
    assert (worse(first, "sonnet", opus), worse(first, "first-ladder", opus)) == (5, 1)
    assert [worse(new, arm, opus) for arm in ("sonnet", "first-ladder", "cheaper-ladder")] == [
        3,
        1,
        3,
    ]
    assert worse(new, "sonnet", sonnet) == worse(new, "cheaper-ladder", sonnet) == 1
