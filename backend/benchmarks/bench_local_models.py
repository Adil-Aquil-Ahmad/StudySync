#!/usr/bin/env python
"""Benchmark candidate local models on real StudySync tasks.

Measures, never estimates. Every number printed is observed on this machine; if a
model cannot be reached, the run is reported as skipped rather than filled in.

Usage:
    python benchmarks/bench_local_models.py --base-url http://127.0.0.1:8080/v1 \
        --models qwen3.5-2b qwen2.5-3b-instruct

Requires a llama.cpp (`llama-server`) or Ollama instance serving each model.
"""
import argparse
import json
import re
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402

# ---------------------------------------------------------------------------
# Tasks taken from what the app actually does, not synthetic prompts.
# ---------------------------------------------------------------------------

QUIZ_PROMPT = """Write 5 questions for a student studying "Perimeter and Area" (Class 6 maths).
Mix mcq, numerical and short_answer across easy/medium/hard.
Return STRICT JSON only: {"questions":[{"text":"...","type":"mcq","options":["a","b","c","d"],
"correct_answer":"a","tolerance":null,"difficulty":"easy"}]}"""

GRADE_PROMPT = """Grade this answer, awarding partial credit.
QUESTION: Why does a sender need a timer in Stop-and-Wait ARQ?
MODEL ANSWER: So a lost frame or lost acknowledgement can be detected and retransmitted.
STUDENT ANSWER: because if the ack does not come back it has to send again
Return STRICT JSON only: {"awarded_fraction": <0.0-1.0>, "feedback": "one sentence"}"""

MATH_PROMPT = """A rectangle has length 12 cm and breadth 7 cm.
State its perimeter and its area, with units. Answer in one short sentence each."""

MENTOR_PROMPT = """Explain why the four conditions for deadlock must all hold at once.
Keep it to three sentences, for a student who scored 44% on this topic."""

JSON_TASKS = {"quiz_generation": QUIZ_PROMPT, "short_answer_grading": GRADE_PROMPT}
TEXT_TASKS = {"maths_accuracy": MATH_PROMPT, "mentor_reply": MENTOR_PROMPT}

# The arithmetic the maths task must get right. Checked exactly, not by eye.
EXPECTED_MATHS = {"38", "84"}  # perimeter 2(12+7)=38 cm, area 12*7=84 cm^2


@dataclass
class TaskResult:
    task: str
    ok: bool
    seconds: float = 0.0
    output_chars: int = 0
    tokens_per_second: float | None = None
    json_valid: bool | None = None
    maths_correct: bool | None = None
    error: str | None = None


@dataclass
class ModelResult:
    model: str
    reachable: bool
    load_seconds: float | None = None
    tasks: list[TaskResult] = field(default_factory=list)
    error: str | None = None


def _call(base_url: str, model: str, prompt: str, timeout: float) -> tuple[str, float, dict]:
    started = time.monotonic()
    response = httpx.post(
        f"{base_url.rstrip('/')}/chat/completions",
        json={
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
            "max_tokens": 1024,
            "stream": False,
        },
        timeout=timeout,
    )
    elapsed = time.monotonic() - started
    response.raise_for_status()
    data = response.json()
    return data["choices"][0]["message"]["content"], elapsed, data.get("usage", {})


def _json_valid(text: str) -> bool:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.DOTALL)
    try:
        json.loads(cleaned)
        return True
    except json.JSONDecodeError:
        return False


def benchmark_model(base_url: str, model: str, timeout: float, repeats: int) -> ModelResult:
    result = ModelResult(model=model, reachable=False)

    # Load time: the first call pays for loading the weights.
    try:
        started = time.monotonic()
        _call(base_url, model, "Say OK.", timeout)
        result.load_seconds = round(time.monotonic() - started, 1)
        result.reachable = True
    except Exception as exc:
        result.error = f"{type(exc).__name__}: {exc}"
        return result

    for name, prompt in {**JSON_TASKS, **TEXT_TASKS}.items():
        timings, outputs, usages = [], [], []
        try:
            for _ in range(repeats):
                text, elapsed, usage = _call(base_url, model, prompt, timeout)
                timings.append(elapsed)
                outputs.append(text)
                usages.append(usage)
        except Exception as exc:
            result.tasks.append(TaskResult(task=name, ok=False, error=f"{type(exc).__name__}: {exc}"))
            continue

        median = statistics.median(timings)
        text = outputs[-1]
        completion_tokens = usages[-1].get("completion_tokens")
        task = TaskResult(
            task=name,
            ok=True,
            seconds=round(median, 1),
            output_chars=len(text),
            tokens_per_second=round(completion_tokens / median, 1) if completion_tokens and median else None,
        )
        if name in JSON_TASKS:
            task.json_valid = _json_valid(text)
        if name == "maths_accuracy":
            task.maths_correct = all(value in text for value in EXPECTED_MATHS)
        result.tasks.append(task)

    return result


def print_report(results: list[ModelResult]) -> None:
    print("\n" + "=" * 78)
    print("MEASURED on this machine. Skipped models are reported, never estimated.")
    print("=" * 78)

    for result in results:
        print(f"\n### {result.model}")
        if not result.reachable:
            print(f"  SKIPPED - not reachable: {result.error}")
            continue
        print(f"  first call (includes load): {result.load_seconds}s")
        print(f"  {'task':<24}{'median s':>10}{'tok/s':>8}{'json':>7}{'maths':>7}")
        for task in result.tasks:
            if not task.ok:
                print(f"  {task.task:<24}{'FAILED':>10}  {task.error}")
                continue
            print(
                f"  {task.task:<24}{task.seconds:>10}"
                f"{(task.tokens_per_second or '-'):>8}"
                f"{('ok' if task.json_valid else 'BAD') if task.json_valid is not None else '-':>7}"
                f"{('ok' if task.maths_correct else 'WRONG') if task.maths_correct is not None else '-':>7}"
            )

    if not any(r.reachable for r in results):
        print("\nNo model server was reachable, so no measurements were taken.")
        print("Start one first, for example:")
        print("  ollama serve                 # then: ollama pull qwen3.5:2b")
        print("  llama-server -m model.gguf --port 8080 -c 8192")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8080/v1")
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--timeout", type=float, default=600.0)
    parser.add_argument("--repeats", type=int, default=3, help="median of N runs per task")
    parser.add_argument("--json-out", type=Path, help="write raw results for comparison")
    args = parser.parse_args()

    results = [benchmark_model(args.base_url, m, args.timeout, args.repeats) for m in args.models]
    print_report(results)

    if args.json_out:
        args.json_out.write_text(json.dumps(
            [{"model": r.model, "reachable": r.reachable, "load_seconds": r.load_seconds,
              "error": r.error, "tasks": [t.__dict__ for t in r.tasks]} for r in results],
            indent=2,
        ))
        print(f"\nraw results -> {args.json_out}")

    return 0 if any(r.reachable for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
