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
        "title": snippet.get("title", ""),
        "description": snippet.get("description", ""),
        "channel_title": snippet.get("channelTitle", ""),
    }


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if match:
        return match.group(1)
    return text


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
