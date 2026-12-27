"""Local OCR for printed scans, with an honest confidence signal.

Printed text is far better served by Tesseract than by a 2B vision model, and it costs
a fraction of the time. Handwriting is the opposite, so this reports how confident it
is and lets the caller decide whether to fall back to vision or stop and ask a human.

Tesseract is optional: without it every call reports unavailable rather than raising,
so the app keeps working and simply uses the vision path.
"""
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

# Below this, the text is too unreliable to grade from.
MIN_USABLE_CONFIDENCE = 60.0

# Tesseract page segmentation: 6 assumes a uniform block of text, which suits a
# photographed answer sheet better than full page analysis.
PSM_SINGLE_BLOCK = "6"


@dataclass
class OcrResult:
    available: bool
    text: str = ""
    confidence: float = 0.0
    error: str | None = None

    @property
    def is_reliable(self) -> bool:
        """Whether this is trustworthy enough to mark from."""
        return self.available and bool(self.text.strip()) and self.confidence >= MIN_USABLE_CONFIDENCE


def is_available() -> bool:
    return shutil.which("tesseract") is not None


def _mean_confidence(tsv_output: str) -> float:
    """Average Tesseract's per-word confidences, ignoring its -1 placeholders."""
    scores: list[float] = []
    for line in tsv_output.splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) < 12:
            continue
        try:
            confidence = float(parts[10])
        except ValueError:
            continue
        if confidence >= 0 and parts[11].strip():
            scores.append(confidence)
    return round(sum(scores) / len(scores), 1) if scores else 0.0


def read_image(image_bytes: bytes, suffix: str = ".png") -> OcrResult:
    """Read printed text from an image, reporting how confident the result is."""
    if not is_available():
        return OcrResult(available=False, error="Tesseract is not installed on this machine.")

    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / f"page{suffix}"
        source.write_bytes(image_bytes)
        try:
            text = subprocess.run(
                ["tesseract", str(source), "stdout", "--psm", PSM_SINGLE_BLOCK],
                capture_output=True, text=True, timeout=120, check=True,
            ).stdout
            tsv = subprocess.run(
                ["tesseract", str(source), "stdout", "--psm", PSM_SINGLE_BLOCK, "tsv"],
                capture_output=True, text=True, timeout=120, check=True,
            ).stdout
        except subprocess.TimeoutExpired:
            return OcrResult(available=True, error="OCR timed out on this image.")
        except subprocess.CalledProcessError as exc:
            return OcrResult(available=True, error=f"OCR failed: {exc.stderr[:200]}")
        except OSError as exc:
            return OcrResult(available=False, error=str(exc))

    return OcrResult(available=True, text=text.strip(), confidence=_mean_confidence(tsv))


# Full printed pages: let Tesseract find the columns and blocks itself.
PSM_AUTO_PAGE = "3"


def read_page_text(image_bytes: bytes, suffix: str = ".png", timeout: int = 180) -> str:
    """Plain text of one printed page, for scanned books. Empty when unreadable.

    One Tesseract run per page (no confidence pass), single-threaded so the caller can
    read several pages at once without the processes fighting over the cores."""
    if not is_available():
        return ""
    import os

    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / f"page{suffix}"
        source.write_bytes(image_bytes)
        try:
            return subprocess.run(
                ["tesseract", str(source), "stdout", "--psm", PSM_AUTO_PAGE],
                capture_output=True, text=True, timeout=timeout, check=True,
                env={**os.environ, "OMP_THREAD_LIMIT": "1"},
            ).stdout
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError, OSError):
            return ""
