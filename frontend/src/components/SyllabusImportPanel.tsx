import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import { Upload, X, Trash2, Loader2, RotateCw } from "lucide-react";
import {
  previewSyllabusImport,
  confirmSyllabusImport,
  type ExtractedSyllabus,
} from "../api/syllabusImport";

interface SyllabusImportPanelProps {
  onClose: () => void;
}

export default function SyllabusImportPanel({ onClose }: SyllabusImportPanelProps) {
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [extracted, setExtracted] = useState<ExtractedSyllabus | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);

  const previewMutation = useMutation({
    mutationFn: previewSyllabusImport,
    onSuccess: (data) => {
      setExtracted(data);
      setErrorMessage(null);
    },
    onError: (error) => {
      if (axios.isAxiosError(error) && error.response?.data?.detail) {
        setErrorMessage(error.response.data.detail as string);
      } else {
        setErrorMessage("Could not extract the syllabus from this file.");
      }
    },
  });

  const confirmMutation = useMutation({
    mutationFn: confirmSyllabusImport,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["syllabus", "me"] });
      onClose();
    },
    onError: () => setErrorMessage("Could not save the syllabus. Please try again."),
  });

  const updateTopicField = (
    moduleIndex: number,
    topicIndex: number,
    field: "title" | "description",
    value: string,
  ) => {
    if (!extracted) return;
    const modules = [...extracted.modules];
    const topics = [...modules[moduleIndex].topics];
    topics[topicIndex] = { ...topics[topicIndex], [field]: value };
    modules[moduleIndex] = { ...modules[moduleIndex], topics };
    setExtracted({ ...extracted, modules });
  };

  const removeTopic = (moduleIndex: number, topicIndex: number) => {
    if (!extracted) return;
    const modules = [...extracted.modules];
    modules[moduleIndex] = {
      ...modules[moduleIndex],
      topics: modules[moduleIndex].topics.filter((_, i) => i !== topicIndex),
    };
    setExtracted({ ...extracted, modules });
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
      <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-6 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-bold text-slate-900">Import Syllabus</h2>
          <button onClick={onClose} aria-label="Close">
            <X className="h-5 w-5 text-slate-400 hover:text-slate-600" />
          </button>
        </div>

        {!extracted && (
          <div className="rounded-xl border-2 border-dashed border-slate-200 p-8 text-center">
            <Upload className="mx-auto h-8 w-8 text-slate-300" />
            <p className="mt-2 text-sm text-slate-600">Upload a syllabus PDF or image</p>
            <input
              ref={fileInputRef}
              id="syllabus-import-file"
              name="syllabus-import-file"
              type="file"
              accept=".pdf,image/png,image/jpeg,image/webp"
              className="mt-3 text-sm"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) {
                  setSelectedFile(file);
                  previewMutation.mutate(file);
                }
              }}
            />
            {previewMutation.isPending && (
              <p className="mt-3 flex items-center justify-center gap-2 text-sm text-indigo-600">
                <Loader2 className="h-4 w-4 animate-spin" />
                Extracting syllabus structure...
              </p>
            )}
          </div>
        )}

        {errorMessage && (
          <div className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">
            <p>{errorMessage}</p>
            {selectedFile && (
              <button
                onClick={() => previewMutation.mutate(selectedFile)}
                disabled={previewMutation.isPending}
                className="mt-2 flex items-center gap-1.5 rounded-lg bg-white px-3 py-1.5 text-xs font-semibold text-red-700 shadow-sm hover:bg-red-100 disabled:opacity-50"
              >
                <RotateCw className="h-3.5 w-3.5" />
                {previewMutation.isPending ? "Retrying..." : "Retry"}
              </button>
            )}
          </div>
        )}

        {extracted && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs font-medium text-slate-500" htmlFor="import-subject-name">
                  Subject name
                </label>
                <input
                  id="import-subject-name"
                  name="import-subject-name"
                  className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                  value={extracted.subject_name}
                  onChange={(e) => setExtracted({ ...extracted, subject_name: e.target.value })}
                />
              </div>
              <div>
                <label className="text-xs font-medium text-slate-500" htmlFor="import-subject-code">
                  Subject code
                </label>
                <input
                  id="import-subject-code"
                  name="import-subject-code"
                  className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                  value={extracted.subject_code}
                  onChange={(e) => setExtracted({ ...extracted, subject_code: e.target.value })}
                />
              </div>
            </div>

            {extracted.modules.map((module, moduleIndex) => (
              <div key={moduleIndex} className="rounded-xl border border-slate-100 p-3">
                <p className="mb-2 text-sm font-semibold text-slate-800">{module.module_name}</p>
                <div className="space-y-2">
                  {module.topics.map((topic, topicIndex) => (
                    <div key={topicIndex} className="flex gap-2 rounded-lg bg-slate-50 p-2">
                      <div className="flex-1 space-y-1">
                        <input
                          id={`topic-title-${moduleIndex}-${topicIndex}`}
                          name={`topic-title-${moduleIndex}-${topicIndex}`}
                          className="w-full rounded border border-slate-200 px-2 py-1 text-sm font-medium"
                          value={topic.title}
                          onChange={(e) =>
                            updateTopicField(moduleIndex, topicIndex, "title", e.target.value)
                          }
                        />
                        <textarea
                          id={`topic-description-${moduleIndex}-${topicIndex}`}
                          name={`topic-description-${moduleIndex}-${topicIndex}`}
                          className="w-full rounded border border-slate-200 px-2 py-1 text-xs text-slate-600"
                          rows={2}
                          value={topic.description}
                          onChange={(e) =>
                            updateTopicField(moduleIndex, topicIndex, "description", e.target.value)
                          }
                        />
                      </div>
                      <button
                        onClick={() => removeTopic(moduleIndex, topicIndex)}
                        aria-label={`Remove ${topic.title}`}
                        className="shrink-0 text-slate-400 hover:text-red-500"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            ))}

            <div className="flex justify-end gap-2 pt-2">
              <button
                onClick={() => setExtracted(null)}
                className="rounded-lg border border-slate-200 px-4 py-2 text-sm font-medium text-slate-600 hover:bg-slate-50"
              >
                Start over
              </button>
              <button
                onClick={() => confirmMutation.mutate(extracted)}
                disabled={confirmMutation.isPending}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                {confirmMutation.isPending ? "Saving..." : "Confirm & Add"}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
