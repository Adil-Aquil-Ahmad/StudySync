import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import ReactMarkdown from "react-markdown";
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
                  <ReactMarkdown>{m.content}</ReactMarkdown>
                </div>
              ) : (
                m.content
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
