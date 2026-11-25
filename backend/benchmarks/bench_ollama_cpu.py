#!/usr/bin/env python
"""Benchmark local models on StudySync tasks, forced onto the CPU.

Uses Ollama's native endpoint because it accepts num_gpu=0, which the
OpenAI-compatible route does not. Peak resident memory of the model runner is
sampled during generation, so the 9 GB budget is checked against an observation
rather than an estimate.

Every number printed here is measured on this machine.
"""
import argparse
import json
import re
import subprocess
import threading
import time

import httpx

from bench_local_models import EXPECTED_MATHS, JSON_TASKS, TEXT_TASKS

OLLAMA = "http://127.0.0.1:11434"


def runner_peak_rss_mb(stop: threading.Event, out: dict) -> None:
    """Sample the model runner's resident memory while a request is in flight."""
    peak = 0.0
    while not stop.is_set():
        try:
            ps = subprocess.run(
                ["ps", "-Ao", "rss,command"], capture_output=True, text=True, timeout=5
            ).stdout
            total = sum(
                int(line.split()[0])
                for line in ps.splitlines()
                if ("ollama" in line and "runner" in line) or "mlx" in line.lower()
            )
            peak = max(peak, total / 1024)
        except Exception:
            pass
        time.sleep(0.4)
    out["peak_rss_mb"] = round(peak, 1)


def generate(model: str, prompt: str, num_gpu: int, num_ctx: int, timeout: float) -> dict:
    stop = threading.Event()
    sampled: dict = {}
    sampler = threading.Thread(target=runner_peak_rss_mb, args=(stop, sampled), daemon=True)
    sampler.start()

    started = time.monotonic()
    try:
        response = httpx.post(
            f"{OLLAMA}/api/generate",
            json={
                "model": model, "prompt": prompt, "stream": False,
                "options": {"num_gpu": num_gpu, "num_ctx": num_ctx, "temperature": 0.2},
            },
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()
    finally:
        stop.set()
        sampler.join(timeout=3)

    wall = time.monotonic() - started
    eval_seconds = data.get("eval_duration", 0) / 1e9
    return {
        "text": data.get("response", ""),
        "wall_seconds": round(wall, 1),
        "tokens": data.get("eval_count", 0),
        "tokens_per_second": round(data["eval_count"] / eval_seconds, 1)
        if eval_seconds and data.get("eval_count") else None,
        "peak_rss_mb": sampled.get("peak_rss_mb", 0.0),
    }


def json_valid(text: str) -> bool:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.DOTALL)
    try:
        json.loads(cleaned)
        return True
    except json.JSONDecodeError:
        return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--num-gpu", type=int, default=0, help="0 forces CPU")
    parser.add_argument("--num-ctx", type=int, default=4096)
    parser.add_argument("--timeout", type=float, default=900.0)
    parser.add_argument("--json-out")
    args = parser.parse_args()

    tasks = {**JSON_TASKS, **TEXT_TASKS}
    all_results = {}

    for model in args.models:
        print(f"\n{'='*72}\n{model}  (num_gpu={args.num_gpu}, num_ctx={args.num_ctx})\n{'='*72}")
        print(f"  {'task':<22}{'wall s':>8}{'tok':>6}{'tok/s':>8}{'peak MB':>10}{'json':>7}{'maths':>7}")
        rows = []
        for name, prompt in tasks.items():
            try:
                result = generate(model, prompt, args.num_gpu, args.num_ctx, args.timeout)
            except Exception as exc:
                print(f"  {name:<22}{'FAILED':>8}  {type(exc).__name__}: {exc}")
                rows.append({"task": name, "ok": False, "error": str(exc)})
                continue

            jv = json_valid(result["text"]) if name in JSON_TASKS else None
            mc = all(v in result["text"] for v in EXPECTED_MATHS) if name == "maths_accuracy" else None
            print(
                f"  {name:<22}{result['wall_seconds']:>8}{result['tokens']:>6}"
                f"{(result['tokens_per_second'] or '-'):>8}{result['peak_rss_mb']:>10}"
                f"{('ok' if jv else 'BAD') if jv is not None else '-':>7}"
                f"{('ok' if mc else 'WRONG') if mc is not None else '-':>7}"
            )
            rows.append({"task": name, "ok": True, **{k: v for k, v in result.items() if k != "text"},
                         "json_valid": jv, "maths_correct": mc, "sample": result["text"][:400]})
        all_results[model] = rows

    if args.json_out:
        with open(args.json_out, "w") as handle:
            json.dump(all_results, handle, indent=2)
        print(f"\nraw -> {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
