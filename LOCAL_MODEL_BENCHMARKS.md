# Local model benchmarks — measured, not estimated

All figures here were observed on the machine named below. Nothing is extrapolated or
assumed. Where a measurement could not be taken, that is stated instead of filled in.

## Test machine

| | |
|---|---|
| Hardware | Apple M4, 16 GB unified memory |
| OS | macOS (Darwin 25.6.0) |
| Runtime | Ollama 0.40.13 |
| Date | 2026-11-02 |

**Caveat that matters:** the target is a 9 GB, CPU-only, no-GPU machine. This Mac has
16 GB and an integrated GPU. CPU throughput and memory footprint below were taken with
GPU offload disabled and verified (`offloaded 0/37 layers to GPU`), so they are
representative of CPU execution — but x86 CPU results will differ from Apple silicon.

## Finding 1: Qwen3.5-2B cannot be forced onto the CPU via Ollama

Requesting `num_gpu: 0` on a fresh load still produces:

```
MLX engine initialized ... device=gpu
```

The `qwen3.5:2b` tag is quantized `mxfp8`, an MLX format, and MLX is GPU-only on Apple
silicon. The CPU directive is ignored rather than refused.

**Consequence:** this tag is not viable for a CPU-only, no-GPU deployment. Using
Qwen3.5-2B on CPU would require a GGUF build run through llama.cpp with zero offloaded
layers. **I have not verified that such a build exists and works**, so Qwen3.5-2B is not
currently a confirmed option.

### It is also far too slow, for a reason that will not go away

Measured on the **GPU** path (so CPU would be worse), with a 900-second timeout:

| Task | Wall time | Tokens | Valid JSON | Maths correct |
|---|---|---|---|---|
| Quiz generation | **timed out** (>900 s) | — | — | — |
| Short-answer grading | 113.5 s | 2,506 | yes | — |
| Maths accuracy | 47.0 s | 851 | — | **yes** |
| Mentor reply | **timed out** (>900 s) | — | — | — |

Half the task suite did not finish. Grading one short answer took **113.5 seconds and
2,506 tokens**; qwen2.5:3b-instruct did the same task in **1.8 seconds and 18 tokens** —
63× faster on 139× fewer tokens.

The cause is visible in the smallest possible prompt: asked only to "Say OK.", the model
emitted **476 tokens**. It produces reasoning traces regardless of how trivial the
request is, and on CPU every one of those tokens is paid for in latency.

### The one thing it does better

Qwen3.5-2B got the maths **right**, where qwen2.5:3b-instruct got it wrong. The reasoning
traces are evidently doing real work. But that single advantage is already covered
deterministically by SymPy (see Finding 3), at no latency cost — so it does not justify a
60× slowdown and a GPU requirement.

## Recommendation

**Use qwen2.5:3b-instruct as the primary local model.** It is the only candidate measured
to run CPU-only, it fits the memory budget at 3.1 GB, it adheres to JSON on every task,
and it answers in seconds rather than minutes.

Its one measured weakness — arithmetic — is handled by SymPy computing the result and
injecting it into the prompt, which gives Qwen3.5-2B's maths accuracy at Qwen2.5's speed.

Qwen3.5-2B is **not recommended**: it cannot be forced onto the CPU through Ollama, and
even with GPU help it failed to complete half the task suite inside 15 minutes. It stays
worth revisiting only if a GGUF build and a way to suppress its reasoning traces both
turn out to work.

## Finding 2: Qwen2.5-3B-Instruct runs CPU-only and fits the budget

Verified CPU execution (`load_tensors: offloaded 0/37 layers to GPU`).

| Task | Wall time | Tokens | tok/s | Valid JSON | Maths correct |
|---|---|---|---|---|---|
| Quiz generation (5 questions) | 9.6 s | 255 | 31.6 | yes | — |
| Short-answer grading | 1.8 s | 18 | 34.5 | yes | — |
| Maths accuracy | 1.4 s | 17 | 32.5 | — | **no** |
| Mentor reply | 3.1 s | 85 | 32.7 | — | — |
| Long explanation (400 words) | — | 889 | 22.2 | — | — |

Throughput falls from ~32 tok/s on short outputs to **22.2 tok/s** on a long one, as the
KV cache grows.

### Memory

| Measurement | Value |
|---|---|
| Weights on disk | 1.8 GB |
| Peak single-process footprint (`num_ctx` 4096) | **3.1 GB** |

Measured with macOS `footprint` (`phys_footprint`), not RSS: the weights are `mmap`-ed,
so RSS reported only ~60 MB and would have been badly misleading.

Summing footprints across the three Ollama processes gave 5.4 GB, but that double-counts
shared and mapped pages. **3.1 GB is the figure to budget against.**

### Against the 9 GB budget

| Component | Value | How |
|---|---|---|
| Model runtime | 3.1 GB | measured (`footprint`, `num_ctx` 4096) |
| PostgreSQL 16 (Docker) | 0.08 GB | measured (`docker stats`) |
| FastAPI backend | 0.03 GB | measured (`footprint`) |
| Vite dev server + esbuild | 0.23 GB | measured — **dev only**, a production build serves static files |
| Web shell | not measured | the desktop app was not running |
| OS | not measured | this machine's 8.0 GB wired+active includes the editor, browser and other dev tools, so it is not a clean baseline |
| **Application subtotal** | **~3.2 GB** | model + database + backend, all measured |

The application core is **3.2 GB measured**, which leaves roughly 5.8 GB for the OS and
the window shell within a 9 GB budget. That is comfortable, but the two unmeasured rows
are exactly the two that vary most by platform, so the budget is **probable, not proven**.

Two component estimates in an earlier draft of this file were wrong by an order of
magnitude: Postgres was guessed at 0.3 GB and measured 0.08 GB, and the backend was
guessed at 0.3 GB and measured 0.03 GB. Both are recorded here as measured values.

## Finding 3: the model gets maths wrong, which is why SymPy is wired in

Asked for the perimeter and area of a 12 cm × 7 cm rectangle (38 cm and 84 cm²), the
model's answer did not contain both correct values. This is a measured failure, and it is
the reason arithmetic is computed by SymPy and injected into the prompt rather than left
to the model.

## Finding 4: OCR is viable locally

Tesseract 5.5.4, reading a rendered 200-dpi page of printed text:

| | |
|---|---|
| Mean confidence | 89.2% |
| Result | usable; one `l` → `I\|` glyph confusion |

This is why printed text goes to OCR and only handwriting reaches the vision model.

## Finding 5: marking was non-deterministic, which made chapter completion a lottery

The same answer sheet, marked five times at the provider's default temperature of 0.2:

| Temperature | Totals across 5 runs | Spread |
|---|---|---|
| 0.2 | 5, 8, 5, 5, 7 out of 10 | **5–8** |
| 0.0 | 5, 5, 5, 5, 5 out of 10 | 5–5 |

A 3-mark swing on an unchanged sheet matters here because marks drive behaviour: at or
above 80% the paper's chapters are marked complete, and below 60% its topics are flagged
weak. At temperature 0.2 a borderline paper could complete chapters on one run and flag
them weak on another.

Marking now runs at **temperature 0.0** (`GRADING_TEMPERATURE`). Verified through the
real `mark_with_ai` path against the local model: three consecutive runs produced
identical marks (2/2, 2/3, 3/5 — 7 out of 10).

An optional `temperature` argument was added to `LLMService.generate` for this. Providers
that cannot set it accept the argument and ignore it.

## Finding 6: how a grading prompt is written matters more than which model runs it

`evaluate_answer`'s original prompt asked the model for a fraction between 0.0 and 1.0
and supplied **no reference answer**, so the model had to judge correctness from its own
knowledge. Measured on qwen2.5:3b-instruct, five runs per case:

| Student answer | Scores | Should be |
|---|---|---|
| Correct, informally worded | 0.0, 0.0, 0.0, 0.0, 0.0 | high |
| Fully correct | 0.1, 0.2, 0.1, 0.2, 0.2 | 1.0 |
| Plainly wrong | 0.1, 0.1, 0.1, 0.0, 0.1 | 0.0 |

The bands for a fully correct and a plainly wrong answer **overlap**, so the grader had
essentially no discriminating power.

Supplying the reference answer and asking for one of three discrete verdicts
(`correct` / `partial` / `incorrect`) instead of a number fixed it:

| Student answer | Scores | Should be |
|---|---|---|
| Correct, informally worded | 1.0 ×5 | 1.0 |
| Fully correct | 1.0 ×5 | 1.0 |
| Partially correct | 1.0 ×5 | 0.5 |
| Plainly wrong | 0.0 ×5 | 0.0 |

Correct and incorrect are now separated perfectly and reproducibly. The remaining flaw is
that a partial answer is over-credited as fully correct.

`evaluate_answer` is currently **not called anywhere in production** — it is reserved —
so this was a latent defect rather than a live one. The lesson (reference answer plus
discrete bands) is what the live `mark_with_ai` prompt should adopt next.

## Finding 7: a small local vision model fabricated answers

`moondream` (1.7 GB, 1.8B parameters) was tested against Tesseract on the same rendered
answer sheet, which read:

```
1. Perimeter = 2(l + b)
2. Area = l x b = 12 x 7 = 84 cm2
```

| | Tesseract 5.5.4 | moondream |
|---|---|---|
| Wall time | **0.3 s** | 12.4 s |
| Recovered 12, 7 and 84 | **all three** | **none** |
| Invented values | none | `8`, `5`, `26` |
| Confidence signal | 87.1% | none offered |

moondream returned `1. Perimeter = 2 x (length + width) = 2 x (8 + 5) = 26 cm` — numbers
that appear nowhere on the page.

**Why this is worse than an obvious failure:** the output is fluent, well-formed and
confident. It passes every length and legibility check in `Transcription.is_reliable`.
A fabricated answer sheet would have been marked as though it were the student's work.

### What changed as a result

`Transcription.may_complete_chapters` is now true only for an **OCR-sourced** read. A
vision-sourced read is still marked and still recorded, but it cannot silently retire a
chapter at the 80% threshold. Manual marking, behind the parent code, remains the
accurate path.

**This makes Tesseract a dependency of the offline build, not an optional extra.**
Without it every read is vision-sourced, so no paper would ever auto-complete a chapter.

### The remaining hole

No CPU-viable vision model has been found that transcribes handwriting reliably:

- Qwen3.5-2B is vision-capable but cannot be forced onto the CPU, and timed out on half
  the task suite even on GPU (Finding 1).
- moondream runs fast on CPU but fabricates (above).

So handwritten answer sheets currently have **no trustworthy automatic path**. OCR covers
printed and neatly written work; anything else should be marked by hand. Candidates still
worth measuring include Qwen2-VL-2B and granite3.2-vision; neither has been tested here,
and neither should be assumed to work.

## Reproducing

```bash
ollama serve
cd backend/benchmarks
../.venv/bin/python bench_ollama_cpu.py --models qwen2.5:3b-instruct --num-gpu 0
```

`bench_local_models.py` targets any OpenAI-compatible server; `bench_ollama_cpu.py` uses
Ollama's native endpoint because only that one accepts `num_gpu: 0`.

## Still outstanding

- **Vision.** qwen2.5:3b-instruct is text-only, and Qwen3.5-2B was the vision-capable
  candidate. Transcribing handwritten answer sheets still needs a vision model that runs
  on CPU; none has been identified or measured yet. Until then OCR covers printed text
  and unreliable reads are refused rather than guessed (see Finding 7 in the code:
  `Transcription.is_reliable`).
- A GGUF CPU path for Qwen3.5-2B, if it is to be considered at all.
- Measuring Postgres, backend, shell and OS memory rather than estimating them.
- Handwriting accuracy, which needs real answer-sheet photographs.
