import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import { CheckCircle2, HelpCircle, PlayCircle, XCircle, Youtube } from "lucide-react";
import { checkVideo, listMyVideoChecks, type VideoCheckResult, type VideoClassification } from "../api/youtube";
import { getMySyllabus } from "../api/syllabus";

const CLASSIFICATION_STYLES: Record<
  VideoClassification,
  { label: string; badge: string; icon: typeof CheckCircle2 }
> = {
  relevant: { label: "Relevant", badge: "bg-green-50 text-green-700", icon: CheckCircle2 },
  possibly_relevant: { label: "Possibly relevant", badge: "bg-amber-50 text-amber-700", icon: HelpCircle },
  irrelevant: { label: "Irrelevant", badge: "bg-red-50 text-red-700", icon: XCircle },
};

export default function Videos() {
  const queryClient = useQueryClient();
  const [url, setUrl] = useState("");
  const [topicId, setTopicId] = useState<string>("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [result, setResult] = useState<VideoCheckResult | null>(null);

  const { data: syllabus } = useQuery({ queryKey: ["syllabus", "me"], queryFn: getMySyllabus });
  const { data: history } = useQuery({ queryKey: ["youtube", "checks", "me"], queryFn: listMyVideoChecks });

  const topics = syllabus?.subjects.flatMap((s) => s.topics.map((t) => ({ ...t, subjectName: s.name }))) ?? [];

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
    <div className="mx-auto max-w-3xl p-8">
      <div className="mb-6 flex items-center gap-2">
        <Youtube className="h-6 w-6 text-indigo-600" />
        <h1 className="text-2xl font-bold text-slate-900">Video Relevance Check</h1>
      </div>
      <p className="mb-6 text-sm text-slate-500">
        Paste a YouTube link before you watch it. The mentor checks it against your syllabus and tells you
        whether it's worth your study time.
      </p>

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
                src={`https://www.youtube.com/embed/${result.video_id}`}
                title={result.title}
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
  );
}
