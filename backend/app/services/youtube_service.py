import html
import json
import re

import httpx

from app.core.config import get_settings
from app.services.llm_service import LLMService

VIDEO_ID_PATTERN = re.compile(
    r"(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/embed/|youtube\.com/shorts/)([A-Za-z0-9_-]{11})"
)


def extract_video_id(url_or_id: str) -> str:
    url_or_id = url_or_id.strip()
    match = VIDEO_ID_PATTERN.search(url_or_id)
    if match:
        return match.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", url_or_id):
        return url_or_id
    raise ValueError("Could not extract a YouTube video ID from that input.")


NO_KEY_MESSAGE = (
    "No YouTube key is set up yet. Add a YouTube Data API key in Settings \u2192 Keys "
    "(on the web version: YOUTUBE_API_KEY in backend/.env)."
)


def youtube_keys() -> list[str]:
    """Every configured YouTube key, in order, without duplicates."""
    settings = get_settings()
    keys: list[str] = []
    for raw in [settings.youtube_api_key, *settings.youtube_api_keys.split(",")]:
        key = raw.strip()
        if key and key not in keys:
            keys.append(key)
    return keys


def _youtube_get(path: str, params: dict) -> dict:
    """GET a YouTube Data API endpoint, moving to the next key when one is used up or
    refused, so one exhausted free key does not stop the Videos page."""
    keys = youtube_keys()
    if not keys:
        raise RuntimeError(NO_KEY_MESSAGE)
    last: httpx.HTTPStatusError | None = None
    for key in keys:
        response = httpx.get(f"https://www.googleapis.com/youtube/v3/{path}", params={**params, "key": key}, timeout=10.0)
        if response.status_code in (400, 403, 429):
            last = httpx.HTTPStatusError(f"YouTube refused the request ({response.status_code})", request=response.request, response=response)
            continue
        response.raise_for_status()
        return response.json()
    reason = ""
    try:
        reason = last.response.json()["error"]["errors"][0]["reason"]  # type: ignore[union-attr]
    except Exception:
        pass
    if reason in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"):
        raise RuntimeError("Every YouTube key has used up today's free limit. Try again tomorrow or add another key in Settings.")
    raise RuntimeError("YouTube refused the key. Check the YouTube key in Settings \u2192 Keys was copied in full and has the YouTube Data API v3 enabled.")


def fetch_video_metadata(video_id: str) -> dict:
    data = _youtube_get("videos", {"part": "snippet", "id": video_id})
    items = data.get("items", [])
    if not items:
        raise ValueError("No video found for that ID/URL. It may be private, deleted, or invalid.")

    snippet = items[0]["snippet"]
    return {
        "title": html.unescape(snippet.get("title", "")),
        "description": html.unescape(snippet.get("description", "")),
        "channel_title": html.unescape(snippet.get("channelTitle", "")),
    }


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if match:
        return match.group(1)
    return text


def classify_topic_query(llm: LLMService, student_context: str, query: str) -> dict:
    prompt = f"""The student wants to search YouTube for the topic below. Check ONLY against the SYLLABUS
PROGRESS section of the student context provided separately — the specific subjects and topics they have
actually added to their syllabus. Do not use your own general knowledge of what subjects usually accompany
their course; only what is explicitly listed there counts.

SEARCH QUERY: {query}

Rules:
- If the query clearly matches, or is a clear sub-topic of, one of the subjects/topics listed under
  SYLLABUS PROGRESS, mark it relevant and name that exact subject (as written there) in "matched_subject".
- If the query does not match anything currently listed under SYLLABUS PROGRESS — even if it is a
  legitimate academic topic in general — mark it NOT relevant, and say in "reasoning" that it isn't part
  of their currently added syllabus yet.
- If it's clearly unrelated entertainment (games, movies, sports, celebrities, etc.), mark it NOT relevant.

Return STRICT JSON only, no markdown fences, no commentary:
{{"relevant": true | false, "matched_subject": "<exact subject name from SYLLABUS PROGRESS>" | null, "reasoning": "one sentence"}}"""

    raw = llm.generate(prompt, student_context)
    cleaned = _strip_code_fences(raw)
    try:
        result = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Could not parse the relevance response: {exc}") from exc

    if not isinstance(result.get("relevant"), bool):
        raise ValueError(f"Unexpected relevant value: {result.get('relevant')!r}")

    return result


def search_videos(query: str, max_results: int = 12) -> list[dict]:
    data = _youtube_get(
        "search",
        # Embeddable only: a video that refuses to play inside StudySync is no use.
        {"part": "snippet", "type": "video", "videoEmbeddable": "true", "safeSearch": "strict",
         "q": query, "maxResults": max_results},
    )

    results = []
    for item in data.get("items", []):
        snippet = item.get("snippet", {})
        video_id = item.get("id", {}).get("videoId")
        if not video_id:
            continue
        thumbnails = snippet.get("thumbnails", {})
        thumbnail_url = (thumbnails.get("medium") or thumbnails.get("default") or {}).get("url", "")
        results.append(
            {
                "video_id": video_id,
                "title": html.unescape(snippet.get("title", "")),
                "channel_title": html.unescape(snippet.get("channelTitle", "")),
                "thumbnail_url": thumbnail_url,
            }
        )
    return results


def classify_video(llm: LLMService, student_context: str, metadata: dict, topic_hint: str = "") -> dict:
    prompt = f"""Classify this YouTube video's relevance to the student's current studies (context provided
separately). Base your judgement only on the title, channel, and description below.

VIDEO:
Title: {metadata['title']}
Channel: {metadata['channel_title']}
Description: {metadata['description'][:1000]}
{topic_hint}

Classify as exactly one of: "relevant", "possibly_relevant", "irrelevant".

Return STRICT JSON only, no markdown fences, no commentary:
{{"classification": "relevant" | "possibly_relevant" | "irrelevant", "reasoning": "one sentence"}}"""

    raw = llm.generate(prompt, student_context)
    cleaned = _strip_code_fences(raw)
    try:
        result = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Could not parse the classification response: {exc}") from exc

    if result.get("classification") not in {"relevant", "possibly_relevant", "irrelevant"}:
        raise ValueError(f"Unexpected classification value: {result.get('classification')!r}")

    return result


def build_search_query(
    raw_query: str,
    subject_name: str | None = None,
    education_level: str | None = None,
    grade: int | None = None,
    course: str | None = None,
) -> str:
    """Widen a bare topic into a query YouTube can actually answer.

    A chapter title alone ("Bela's Building of Fun") means nothing outside its book, so
    searching it returns unrelated videos. Attaching the subject and the class pins the
    search to the right syllabus and level. This enriched query is only sent to YouTube -
    the student still sees the words they typed.
    """
    parts = [raw_query.strip()]
    seen = raw_query.lower()

    def add(value: str | None) -> None:
        nonlocal seen
        if not value:
            return
        value = value.strip()
        # Skip anything already implied by what the student typed, so a query never
        # turns into "Fractions Maths Maths Class 6 Class 6".
        if not value or value.lower() in seen:
            return
        parts.append(value)
        seen = f"{seen} {value.lower()}"

    add(subject_name)
    if education_level == "school" and grade:
        add(f"Class {grade}")
    elif course:
        add(course)

    return " ".join(parts)


# ---------------------------------------------------------------------------
# Deterministic prefilters
#
# Classifying every result with the model costs one call per video - twelve per
# search. Most results can be judged on words alone, so the model is reserved for
# the handful that are genuinely ambiguous.
# ---------------------------------------------------------------------------

# Words too common to carry any signal about a topic.
_STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "in", "on", "to", "for", "with", "class",
    "chapter", "part", "full", "video", "lecture", "maths", "math", "science",
    "introduction", "basics", "explained", "tutorial", "complete", "best", "easy",
}

# How many ambiguous videos are worth a model call. Beyond this the list is long
# enough that the student will scroll past them anyway.
MAX_VIDEOS_TO_CLASSIFY = 3


def _terms(text: str) -> set[str]:
    import re as _re

    return {w for w in _re.findall(r"[a-z]+", (text or "").lower()) if w not in _STOPWORDS and len(w) > 2}


def query_matches_syllabus(query: str, syllabus_terms: list[str]) -> bool:
    """True when the query plainly names something in the student's syllabus.

    A clear match needs no model call; anything less falls through to the model,
    which is the only thing that can judge a near-miss.
    """
    wanted = _terms(query)
    if not wanted:
        return False
    for entry in syllabus_terms:
        entry_terms = _terms(entry)
        if entry_terms and entry_terms <= wanted:
            return True  # the query contains a whole syllabus entry
        if entry_terms and len(wanted & entry_terms) >= 2:
            return True  # two or more distinctive words in common
    return False


def rank_videos_by_relevance(videos: list[dict], query: str, syllabus_terms: list[str]) -> list[dict]:
    """Order results by word overlap with the query and the student's syllabus."""
    wanted = _terms(query) | {t for entry in syllabus_terms for t in _terms(entry)}

    def score(video: dict) -> int:
        haystack = _terms(f"{video.get('title', '')} {video.get('channel_title', '')}")
        return len(haystack & wanted)

    return sorted(videos, key=score, reverse=True)


def split_for_classification(videos: list[dict], query: str, syllabus_terms: list[str]) -> tuple[list[dict], list[dict]]:
    """Split results into the few worth a model call and the rest.

    Returns (to_classify, rest). The rest keep their ranking and are shown without a
    model verdict rather than being dropped - a low word overlap is weak evidence of
    irrelevance, not proof of it.
    """
    ranked = rank_videos_by_relevance(videos, query, syllabus_terms)
    return ranked[:MAX_VIDEOS_TO_CLASSIFY], ranked[MAX_VIDEOS_TO_CLASSIFY:]
