import { useEffect, useState } from "react";
import { useActivityCredit } from "../hooks/useActivityCredit";
import { useRecentAction } from "../hooks/useRecentAction";
import { useSearchParams } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import Markdown from "../components/Markdown";
import { MessageCircle } from "lucide-react";
import { getMyConversation, sendMentorMessage } from "../api/mentor";

export default function Mentor() {
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const [input, setInput] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const { data, isLoading } = useQuery({ queryKey: ["mentor", "me"], queryFn: getMyConversation });

  useEffect(() => {
    const topic = searchParams.get("topic");
    if (topic) {
      setInput(`Why am I struggling with ${topic}? Can you help me understand it better?`);
    }
  }, [searchParams]);

  const mutation = useMutation({
    mutationFn: sendMentorMessage,
    onSuccess: (result) => {
      queryClient.setQueryData(["mentor", "me"], result);
      setInput("");
      setErrorMessage(null);
    },
    onError: (error) => {
      if (axios.isAxiosError(error) && error.response?.data?.detail) {
        setErrorMessage(error.response.data.detail as string);
      } else {
        setErrorMessage("Something went wrong sending your message.");
      }
    },
  });

  // Working through a problem with the mentor counts as studying, but only for a few
  // minutes after each message sent: an open chat window earns nothing by itself.
  const chatting = useRecentAction(mutation.submittedAt, false);
  useActivityCredit({ active: chatting && mutation.submittedAt > 0, type: "mentor", title: "AI Mentor session" });

  if (isLoading) return <div className="p-8 text-slate-500">Loading mentor chat...</div>;

  return (
    <div className="mx-auto flex h-[calc(100vh-2rem)] max-w-2xl flex-col p-8">
      <div className="mb-4 flex items-center gap-2">
        <MessageCircle className="h-6 w-6 text-indigo-600" />
        <h1 className="text-2xl font-bold text-slate-900">AI Mentor</h1>
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto rounded-2xl border border-slate-100 bg-white p-4">
        {(!data || data.messages.length === 0) && (
          <p className="text-sm text-slate-500">
            Ask me anything about your syllabus, or about a topic you're struggling with.
          </p>
        )}
        {data?.messages.map((m) => (
          <div key={m.id} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
            <div
              className={`max-w-[80%] rounded-2xl px-3 py-2 text-sm ${
                m.role === "user" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-900"
              }`}
            >
              {m.role === "assistant" ? (
                <div className="prose prose-sm prose-slate max-w-none prose-p:my-2 prose-headings:mt-3 prose-headings:mb-1 prose-hr:my-3">
                  <Markdown>{m.content}</Markdown>
                </div>
              ) : (
                m.content
              )}
              {m.role === "assistant" && m.sources && m.sources.length > 0 && (
                <details className="mt-2 border-t border-slate-200 pt-2 text-xs text-slate-600">
                  <summary className="cursor-pointer select-none font-medium text-slate-700">
                    From your material ({m.sources.length})
                  </summary>
                  <ul className="mt-1 space-y-1.5">
                    {m.sources.map((s) => (
                      <li key={s.label}>
                        <span className="mr-1 rounded bg-indigo-100 px-1 font-semibold text-indigo-700">
                          {s.label}
                        </span>
                        <span className="font-medium">{s.title}</span>
                        {s.page != null && <span className="text-slate-500"> · page {s.page}</span>}
                        <p className="mt-0.5 text-slate-500">{s.snippet}</p>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
          </div>
        ))}
      </div>

      {errorMessage && (
        <p className="mt-2 rounded bg-red-50 px-3 py-2 text-sm text-red-700">{errorMessage}</p>
      )}

      <form
        className="mt-3 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (input.trim()) mutation.mutate(input.trim());
        }}
      >
        <input
          id="mentor-input"
          name="mentor-input"
          className="flex-1 rounded-lg border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-200"
          placeholder="Ask the mentor..."
          value={input}
          onChange={(e) => setInput(e.target.value)}
        />
        <button
          type="submit"
          className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          disabled={mutation.isPending || !input.trim()}
        >
          {mutation.isPending ? "Sending..." : "Send"}
        </button>
      </form>
    </div>
  );
}
