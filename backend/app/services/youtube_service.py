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


def fetch_video_metadata(video_id: str) -> dict:
    settings = get_settings()
    if not settings.youtube_api_key:
        raise RuntimeError(
            "YOUTUBE_API_KEY is not configured. Set it in backend/.env to enable video checks."
        )

    response = httpx.get(
        "https://www.googleapis.com/youtube/v3/videos",
        params={"part": "snippet", "id": video_id, "key": settings.youtube_api_key},
        timeout=10.0,
    )
    response.raise_for_status()
    data = response.json()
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
    settings = get_settings()
    if not settings.youtube_api_key:
        raise RuntimeError(
            "YOUTUBE_API_KEY is not configured. Set it in backend/.env to enable video search."
        )

    response = httpx.get(
        "https://www.googleapis.com/youtube/v3/search",
        params={
            "part": "snippet",
            "type": "video",
            "q": query,
            "maxResults": max_results,
            "key": settings.youtube_api_key,
        },
        timeout=10.0,
    )
    response.raise_for_status()
    data = response.json()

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
