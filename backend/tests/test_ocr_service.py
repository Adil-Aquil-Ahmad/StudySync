"""OCR. Runs with or without Tesseract installed - absence is a reported state."""
from app.services.ocr_service import MIN_USABLE_CONFIDENCE, OcrResult, is_available, read_image


def test_a_missing_tesseract_is_reported_not_raised():
    """The app must keep working on a machine without OCR installed."""
    result = read_image(b"not really an image")
    assert isinstance(result, OcrResult)
    if not is_available():
        assert result.available is False
        assert result.is_reliable is False
        assert "not installed" in (result.error or "")


def test_low_confidence_text_is_not_treated_as_reliable():
    """The whole point: never mark from text the OCR itself doubts."""
    assert OcrResult(available=True, text="smudged", confidence=MIN_USABLE_CONFIDENCE - 1).is_reliable is False
    assert OcrResult(available=True, text="clear", confidence=MIN_USABLE_CONFIDENCE + 10).is_reliable is True


def test_empty_text_is_never_reliable_however_confident():
    assert OcrResult(available=True, text="   ", confidence=99.0).is_reliable is False


def test_unavailable_is_never_reliable():
    assert OcrResult(available=False, text="x", confidence=99.0).is_reliable is False


def test_confidence_averaging_ignores_placeholder_rows():
    from app.services.ocr_service import _mean_confidence

    tsv = (
        "level\tpage\tblock\tpar\tline\tword\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t0\t0\t0\t0\t-1\t\n"      # placeholder, ignored
        "5\t1\t1\t1\t1\t2\t0\t0\t0\t0\t90\thello\n"
        "5\t1\t1\t1\t1\t3\t0\t0\t0\t0\t70\tworld\n"
    )
    assert _mean_confidence(tsv) == 80.0


def test_no_words_gives_zero_confidence_not_a_crash():
    from app.services.ocr_service import _mean_confidence

    assert _mean_confidence("level\tpage\tconf\ttext\n") == 0.0
