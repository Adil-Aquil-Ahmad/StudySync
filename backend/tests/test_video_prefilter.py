"""Deterministic prefilters. Each model call saved here is ~4s of CPU inference."""
from app.services.youtube_service import (
    MAX_VIDEOS_TO_CLASSIFY,
    query_matches_syllabus,
    rank_videos_by_relevance,
    split_for_classification,
)

SYLLABUS = ["Perimeter and Area", "Lines and Angles", "Ganita Prakash"]


def _video(title: str, channel: str = "Some Channel") -> dict:
    return {"video_id": title[:11], "title": title, "channel_title": channel, "thumbnail_url": ""}


def test_a_query_naming_a_chapter_needs_no_model_call():
    assert query_matches_syllabus("perimeter and area class 6", SYLLABUS) is True
    assert query_matches_syllabus("lines and angles", SYLLABUS) is True


def test_an_unrelated_query_falls_through_to_the_model():
    """Returning False means 'undecided', not 'irrelevant' - the model decides."""
    assert query_matches_syllabus("minecraft speedrun", SYLLABUS) is False


def test_an_empty_query_is_never_treated_as_a_match():
    assert query_matches_syllabus("", SYLLABUS) is False
    assert query_matches_syllabus("the and of", SYLLABUS) is False


def test_results_are_ranked_by_overlap_with_the_syllabus():
    videos = [
        _video("Funny cat compilation"),
        _video("Perimeter and Area explained for Class 6"),
        _video("Lines and Angles basics"),
    ]
    ranked = rank_videos_by_relevance(videos, "perimeter", SYLLABUS)
    assert "Perimeter" in ranked[0]["title"], "the best match must come first"
    assert "cat" in ranked[-1]["title"], "the unrelated one must sink"


def test_only_a_few_videos_are_sent_to_the_model():
    videos = [_video(f"Maths video number {i}") for i in range(12)]
    to_classify, rest = split_for_classification(videos, "perimeter", SYLLABUS)

    assert len(to_classify) == MAX_VIDEOS_TO_CLASSIFY
    assert len(rest) == 12 - MAX_VIDEOS_TO_CLASSIFY
    assert len(to_classify) + len(rest) == len(videos), "no result may be silently dropped"


def test_a_short_result_list_is_handled_without_error():
    to_classify, rest = split_for_classification([_video("Only one")], "perimeter", SYLLABUS)
    assert len(to_classify) == 1 and rest == []
