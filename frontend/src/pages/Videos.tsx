import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import { CheckCircle2, ChevronDown, HelpCircle, PlayCircle, Search, ShieldAlert, XCircle, Youtube } from "lucide-react";
import {
  checkVideo,
  listMyVideoChecks,
  searchVideos,
  type VideoCheckResult,
  type VideoClassification,
  type VideoSearchResponse,
} from "../api/youtube";
import { getMySyllabus } from "../api/syllabus";
import { flattenTopics, getRecommendedTopics, type FlatTopic } from "../utils/topics";
import { useStudySession } from "../contexts/StudySessionContext";

const CLASSIFICATION_STYLES: Record<
  VideoClassification,
  { label: string; badge: string; icon: typeof CheckCircle2 }
> = {
  relevant: { label: "Relevant", badge: "bg-green-50 text-green-700", icon: CheckCircle2 },
  possibly_relevant: { label: "Possibly relevant", badge: "bg-amber-50 text-amber-700", icon: HelpCircle },
  irrelevant: { label: "Irrelevant", badge: "bg-red-50 text-red-700", icon: XCircle },
};

function VideoSearch() {
  const [query, setQuery] = useState("");
  const [response, setResponse] = useState<VideoSearchResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [activeVideoId, setActiveVideoId] = useState<string | null>(null);
  const [showSuggestions, setShowSuggestions] = useState(false);
  const [matchedTopicId, setMatchedTopicId] = useState<number | undefined>(undefined);
  const { logActivity } = useStudySession();
  const activeVideoRef = useRef<{ videoId: string; title: string; startedAt: number; topicId?: number } | null>(null);

  const { data: syllabus } = useQuery({ queryKey: ["syllabus", "me"], queryFn: getMySyllabus });
  const topics = flattenTopics(syllabus);
  const recommended = getRecommendedTopics(topics);
  const trimmedQuery = query.trim();
  const suggestions = trimmedQuery
    ? topics
        .filter((t) => `${t.subjectName} ${t.title}`.toLowerCase().includes(trimmedQuery.toLowerCase()))
        .slice(0, 6)
    : recommended;
  const suggestionsLabel = trimmedQuery ? "Matching topics" : "Recommended";

  const mutation = useMutation({
    mutationFn: ({ searchQuery, topicId }: { searchQuery: string; topicId?: number }) =>
      searchVideos(searchQuery.trim(), topicId),
    onSuccess: (data) => {
      setResponse(data);
      setErrorMessage(null);
      setActiveVideoId(null);
    },
    onError: (error) => {
      setResponse(null);
      if (axios.isAxiosError(error) && error.response?.data?.detail) {
        setErrorMessage(error.response.data.detail as string);
      } else {
        setErrorMessage("Something went wrong searching for that topic.");
      }
    },
  });

  function selectSuggestion(topic: FlatTopic) {
    setQuery(topic.title);
    setMatchedTopicId(topic.id);
    setShowSuggestions(false);
    mutation.mutate({ searchQuery: topic.title, topicId: topic.id });
  }

  useEffect(() => {
    if (activeVideoId && response) {
      const video = response.results.find((v) => v.video_id === activeVideoId);
      if (video) {
        activeVideoRef.current = { videoId: activeVideoId, title: video.title, startedAt: Date.now(), topicId: matchedTopicId };
      }
    }
    return () => {
      if (activeVideoRef.current) {
        const { videoId, title, startedAt, topicId } = activeVideoRef.current;
        logActivity({
          type: "video",
          title,
          reference_id: videoId,
          // A video on a chapter counts as new study or revision of that chapter.
          topic_id: topicId ?? null,
          duration_seconds: Math.round((Date.now() - startedAt) / 1000),
        });
        activeVideoRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeVideoId]);

  return (
    <div>
      <div className="mb-6 flex items-center gap-2">
        <Youtube className="h-6 w-6 text-indigo-600" />
        <h1 className="text-2xl font-bold text-slate-900">Find Study Videos</h1>
      </div>
      <p className="mb-6 text-sm text-slate-500">
        Search for a topic you're studying — the mentor checks it against your syllabus first, and only
        shows you videos if it's actually relevant.
      </p>

      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (query.trim()) {
            setShowSuggestions(false);
            mutation.mutate({ searchQuery: query, topicId: matchedTopicId });
          }
        }}
      >
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            id="video-search-query"
            name="video-search-query"
            autoComplete="off"
            className="w-full rounded-lg border border-slate-200 py-2 pl-9 pr-3 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-200"
            placeholder="e.g. deadlocks in operating systems"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setMatchedTopicId(undefined);
            }}
            onFocus={() => setShowSuggestions(true)}
            onBlur={() => setTimeout(() => setShowSuggestions(false), 150)}
          />
          {showSuggestions && suggestions.length > 0 && (
            <div className="absolute z-10 mt-1 w-full rounded-lg border border-slate-200 bg-white py-1 shadow-lg">
              <p className="px-3 py-1 text-xs font-semibold uppercase tracking-wide text-slate-400">
                {suggestionsLabel}
              </p>
              {suggestions.map((topic) => (
                <button
                  key={topic.id}
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    selectSuggestion(topic);
                  }}
                  className="flex w-full flex-col px-3 py-1.5 text-left hover:bg-indigo-50"
                >
                  <span className="text-sm text-slate-800">{topic.title}</span>
                  <span className="text-xs text-slate-400">{topic.subjectName}</span>
                </button>
              ))}
            </div>
          )}
        </div>
        <button
          type="submit"
          className="shrink-0 rounded-lg bg-indigo-600 px-5 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          disabled={mutation.isPending || !query.trim()}
        >
          {mutation.isPending ? "Searching..." : "Search"}
        </button>
      </form>

      {errorMessage && (
        <div className="mt-4 rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">
          {errorMessage}
          <button
            type="button"
            onClick={() => mutation.mutate({ searchQuery: query, topicId: matchedTopicId })}
            className="ml-3 font-semibold underline hover:no-underline"
          >
            Retry
          </button>
        </div>
      )}

      {response && !response.allowed && (
        <div className="mt-6 flex items-start gap-3 rounded-2xl border border-amber-100 bg-amber-50 p-4">
          <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
          <div>
            <p className="font-semibold text-amber-800">Not part of your syllabus yet</p>
            <p className="mt-1 text-sm text-amber-700">{response.reasoning}</p>
          </div>
        </div>
      )}

      {response && response.allowed && (
        <div className="mt-6">
          {response.matched_subject && (
            <p className="mb-3 text-xs font-medium text-slate-400">
              Searching within <span className="text-indigo-600">{response.matched_subject}</span>
            </p>
          )}
          {activeVideoId && (
            <div className="mb-4 aspect-video w-full overflow-hidden rounded-2xl bg-slate-900">
              <iframe
                className="h-full w-full"
                src={`https://www.youtube-nocookie.com/embed/${activeVideoId}`}
                title="Selected video"
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                referrerPolicy="strict-origin-when-cross-origin"
                allowFullScreen
              />
            </div>
          )}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {response.results.map((video) => (
              <button
                key={video.video_id}
                type="button"
                onClick={() => setActiveVideoId(video.video_id)}
                className={`overflow-hidden rounded-2xl border bg-white text-left transition-colors hover:border-indigo-200 ${
                  activeVideoId === video.video_id ? "border-indigo-400 ring-2 ring-indigo-100" : "border-slate-100"
                }`}
              >
                <div className="aspect-video w-full overflow-hidden bg-slate-100">
                  {video.thumbnail_url ? (
                    <img src={video.thumbnail_url} alt={video.title} className="h-full w-full object-cover" />
                  ) : null}
                </div>
                <div className="p-3">
                  <p className="line-clamp-2 text-sm font-semibold text-slate-900">{video.title}</p>
                  <p className="mt-1 text-xs text-slate-500">{video.channel_title}</p>
                </div>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function VideoUrlCheck() {
  const queryClient = useQueryClient();
  const [url, setUrl] = useState("");
  const [topicId, setTopicId] = useState<string>("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [result, setResult] = useState<VideoCheckResult | null>(null);
  const [expanded, setExpanded] = useState(false);

  const { data: syllabus } = useQuery({ queryKey: ["syllabus", "me"], queryFn: getMySyllabus });
  const { data: history } = useQuery({ queryKey: ["youtube", "checks", "me"], queryFn: listMyVideoChecks });

  const topics = flattenTopics(syllabus);

  const mutation = useMutation({
    mutationFn: () => checkVideo(url.trim(), topicId ? Number(topicId) : undefined),
    onSuccess: (data) => {
      setResult(data);
      setErrorMessage(null);
      queryClient.invalidateQueries({ queryKey: ["youtube", "checks", "me"] });
    },
    onError: (error) => {
      setResult(null);
      if (axios.isAxiosError(error) && error.response?.data?.detail) {
        setErrorMessage(error.response.data.detail as string);
      } else {
        setErrorMessage("Something went wrong checking that video.");
      }
    },
  });

  return (
    <div className="mt-10 border-t border-slate-100 pt-6">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex items-center gap-2 text-sm font-semibold text-slate-600 hover:text-slate-900"
      >
        <ChevronDown className={`h-4 w-4 transition-transform ${expanded ? "rotate-180" : ""}`} />
        Check a specific link instead
      </button>

      {expanded && (
        <div className="mt-4">
          <form
            className="space-y-3 rounded-2xl border border-slate-100 bg-white p-4"
            onSubmit={(e) => {
              e.preventDefault();
              if (url.trim()) mutation.mutate();
            }}
          >
            <input
              id="video-url"
              name="video-url"
              autoComplete="off"
              className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-200"
              placeholder="https://www.youtube.com/watch?v=..."
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />

            <select
              id="video-topic"
              name="video-topic"
              className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-700 focus:outline-none focus:ring-2 focus:ring-indigo-200"
              value={topicId}
              onChange={(e) => setTopicId(e.target.value)}
            >
              <option value="">No specific topic (check against overall syllabus)</option>
              {topics.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.subjectName} — {t.title}
                </option>
              ))}
            </select>

            <button
              type="submit"
              className="w-full rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
              disabled={mutation.isPending || !url.trim()}
            >
              {mutation.isPending ? "Checking..." : "Check video"}
            </button>
          </form>

          {errorMessage && (
            <div className="mt-4 rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">
              {errorMessage}
              <button
                type="button"
                onClick={() => mutation.mutate()}
                className="ml-3 font-semibold underline hover:no-underline"
              >
                Retry
              </button>
            </div>
          )}

          {result && (
            <div className="mt-6 rounded-2xl border border-slate-100 bg-white p-4">
              <div className="flex items-start gap-4">
                <div className="aspect-video w-48 shrink-0 overflow-hidden rounded-lg bg-slate-900">
                  <iframe
                    className="h-full w-full"
                    src={`https://www.youtube-nocookie.com/embed/${result.video_id}`}
                    title={result.title}
                    allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                    referrerPolicy="strict-origin-when-cross-origin"
                    allowFullScreen
                  />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold text-slate-900">{result.title}</p>
                  <p className="text-sm text-slate-500">{result.channel_title}</p>
                  {(() => {
                    const style = CLASSIFICATION_STYLES[result.classification];
                    const Icon = style.icon;
                    return (
                      <span
                        className={`mt-2 inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${style.badge}`}
                      >
                        <Icon className="h-3.5 w-3.5" />
                        {style.label}
                      </span>
                    );
                  })()}
                  <p className="mt-2 text-sm text-slate-600">{result.reasoning}</p>
                </div>
              </div>
            </div>
          )}

          {history && history.length > 0 && (
            <div className="mt-8">
              <h2 className="mb-3 text-sm font-semibold text-slate-900">Recent checks</h2>
              <div className="space-y-2">
                {history.map((item) => {
                  const style = CLASSIFICATION_STYLES[item.classification];
                  const Icon = style.icon;
                  return (
                    <div
                      key={item.id}
                      className="flex items-center gap-3 rounded-xl border border-slate-100 bg-white px-4 py-3"
                    >
                      <PlayCircle className="h-5 w-5 shrink-0 text-slate-400" />
                      <p className="min-w-0 flex-1 truncate text-sm text-slate-700">{item.title}</p>
                      <span
                        className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${style.badge}`}
                      >
                        <Icon className="h-3 w-3" />
                        {style.label}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function Videos() {
  return (
    <div className="mx-auto max-w-4xl p-8">
      <VideoSearch />
      <VideoUrlCheck />
    </div>
  );
}
