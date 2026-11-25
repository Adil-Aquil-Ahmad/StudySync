"""Render a question paper as a printable PDF.

Built on PyMuPDF, which is already a dependency, so nothing new is pulled in for an
offline build. `insert_htmlbox` handles the wrapping and inline styling that an exam
paper needs; laying text out by hand would break on long questions.
"""
import html
import io
from dataclasses import dataclass

import pymupdf

A4 = pymupdf.paper_rect("a4")
MARGIN = 50
# The marks column sits on the right of every question, as on a printed paper.
MARKS_COLUMN_WIDTH = 62
QUESTION_GAP = 10
CONTENT_WIDTH = A4.width - (2 * MARGIN)

# Minutes per mark, used only when a paper never recorded its own duration. Rounded to a
# quarter of an hour, which is how exam durations are actually written.
MINUTES_PER_MARK = 2.0
MIN_DERIVED_MINUTES = 30
MAX_DERIVED_MINUTES = 180


@dataclass
class HeaderInfo:
    subject_name: str
    title: str
    duration_minutes: int | None
    total_marks: float | None
    derived_duration: bool


def derive_duration_minutes(total_marks: float | None) -> int | None:
    """A sensible duration for a paper that never stated one."""
    if not total_marks or total_marks <= 0:
        return None
    raw = total_marks * MINUTES_PER_MARK
    rounded = int(round(raw / 15.0) * 15)
    return max(MIN_DERIVED_MINUTES, min(MAX_DERIVED_MINUTES, rounded))


def format_duration(minutes: int | None) -> str:
    if not minutes:
        return "Not specified"
    hours, rest = divmod(minutes, 60)
    if hours and rest:
        return f"{hours} hr {rest} min"
    if hours:
        return f"{hours} hour" if hours == 1 else f"{hours} hours"
    return f"{rest} min"


def _marks_label(marks: float | None) -> str:
    if marks is None:
        return ""
    # 1 rather than 1.0, and "1 mark" rather than "1 marks".
    value = f"{marks:g}"
    return f"[{value} mark]" if marks == 1 else f"[{value} marks]"


class _Writer:
    """Lays out blocks down the page, starting a new one when the space runs out."""

    def __init__(self, document: pymupdf.Document) -> None:
        self.document = document
        self.page = document.new_page(width=A4.width, height=A4.height)
        self.y = MARGIN

    def _space_left(self) -> float:
        return A4.height - MARGIN - self.y

    def new_page(self) -> None:
        self.page = self.document.new_page(width=A4.width, height=A4.height)
        self.y = MARGIN

    def write(self, markup: str, width: float, x: float | None = None, min_height: float = 14) -> float:
        """Write one HTML block, moving to a new page if it will not fit.

        Returns the height used. PyMuPDF reports a negative overflow when the text does
        not fit the rectangle given, so the block is measured first on a scratch page.
        """
        x = MARGIN if x is None else x
        needed = self._measure(markup, width)
        if needed > self._space_left() and self.y > MARGIN:
            self.new_page()
        height = max(min_height, min(needed, A4.height - (2 * MARGIN)))
        rect = pymupdf.Rect(x, self.y, x + width, self.y + height)
        self.page.insert_htmlbox(rect, markup)
        return height

    def _measure(self, markup: str, width: float) -> float:
        """How tall this block wants to be, measured on a throwaway page."""
        scratch = pymupdf.open()
        page = scratch.new_page(width=A4.width, height=A4.height * 4)
        rect = pymupdf.Rect(0, 0, width, A4.height * 4)
        # insert_htmlbox returns (spare_height, scale) - spare first, not the scale.
        spare, _scale = page.insert_htmlbox(rect, markup)
        scratch.close()
        if spare < 0:
            # Did not fit even in four pages' worth of height; cap it.
            return A4.height - (2 * MARGIN)
        return (A4.height * 4) - spare


def _title_markup(info: HeaderInfo) -> str:
    return (
        '<div style="font-family: sans-serif; text-align: center;">'
        f'<div style="font-size: 17pt; font-weight: bold;">{html.escape(info.subject_name)}</div>'
        f'<div style="font-size: 11.5pt; margin-top: 4px;">{html.escape(info.title)}</div>'
        "</div>"
    )


def _duration_text(info: HeaderInfo) -> str:
    duration = format_duration(info.duration_minutes)
    if info.derived_duration and info.duration_minutes:
        duration += " (suggested)"
    return duration


def _fact_markup(label: str, value: str, align: str) -> str:
    return (
        f'<div style="font-family: sans-serif; font-size: 10.5pt; text-align: {align};">'
        f"<b>{html.escape(label)}</b> {html.escape(value)}</div>"
    )


def build_paper_pdf(paper, subject_name: str) -> bytes:
    """Render the paper and return the PDF bytes."""
    duration = paper.duration_minutes
    derived = False
    if not duration:
        duration = derive_duration_minutes(paper.total_marks)
        derived = duration is not None

    document = pymupdf.open()
    writer = _Writer(document)

    info = HeaderInfo(
        subject_name=subject_name,
        title=paper.title,
        duration_minutes=duration,
        total_marks=paper.total_marks,
        derived_duration=derived,
    )
    writer.y += writer.write(_title_markup(info), CONTENT_WIDTH)
    writer.y += 10

    # Time on the left margin, marks on the right, level with each other.
    half = CONTENT_WIDTH / 2
    marks_text = f"{paper.total_marks:g}" if paper.total_marks is not None else "Not specified"
    row_height = writer.write(_fact_markup("Time Allowed:", _duration_text(info), "left"), half)
    writer.page.insert_htmlbox(
        pymupdf.Rect(MARGIN + half, writer.y, MARGIN + CONTENT_WIDTH, writer.y + row_height),
        _fact_markup("Maximum Marks:", marks_text, "right"),
    )
    writer.y += row_height + 6

    # A rule under the header, as on a printed paper.
    writer.page.draw_line(
        pymupdf.Point(MARGIN, writer.y), pymupdf.Point(A4.width - MARGIN, writer.y),
        color=(0.4, 0.4, 0.4), width=0.8,
    )
    writer.y += 14

    questions = sorted(paper.questions, key=lambda q: (q.order, q.id))
    current_section = object()  # a sentinel that no section equals

    for question in questions:
        if question.section != current_section:
            current_section = question.section
            if current_section:
                writer.y += writer.write(
                    f'<div style="font-family: sans-serif; font-size: 11.5pt; font-weight: bold; '
                    f'text-align: center; margin-top: 6px;">{html.escape(str(current_section))}</div>',
                    CONTENT_WIDTH,
                )
                writer.y += 8

        text_width = CONTENT_WIDTH - MARKS_COLUMN_WIDTH
        body = (
            f'<div style="font-family: sans-serif; font-size: 10.5pt;">'
            f'<b>{html.escape(str(question.number))}.</b> {html.escape(question.text)}'
        )
        if getattr(question, "expects_diagram", False):
            body += (
                '<div style="font-size: 9pt; font-style: italic; margin-top: 3px;">'
                "(Draw the required figure in your answer sheet.)</div>"
            )
        body += "</div>"

        used = writer.write(body, text_width)
        # Level with the question's first line, right-aligned - write() has already
        # moved to a new page if one was needed, so writer.y is where the block began.
        marks = _marks_label(question.marks)
        if marks:
            rect = pymupdf.Rect(
                A4.width - MARGIN - MARKS_COLUMN_WIDTH, writer.y,
                A4.width - MARGIN, writer.y + 20,
            )
            writer.page.insert_htmlbox(
                rect,
                f'<div style="font-family: sans-serif; font-size: 10pt; text-align: right;">'
                f"{html.escape(marks)}</div>",
            )
        writer.y += used + QUESTION_GAP

    buffer = io.BytesIO()
    # Subset the fonts and compress: the full embedded font set makes a one-page paper
    # well over a megabyte, which is a slow download on a school connection.
    document.save(buffer, garbage=4, clean=True, deflate=True, deflate_fonts=True)
    document.close()
    return buffer.getvalue()
