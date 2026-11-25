import client from "./client";

export interface KnowledgeGraphStats {
  subjects: number;
  chapters: number;
  chapters_with_text: number;
  chapters_analysed: number;
  concepts: number;
  prerequisite_links: number;
}

export interface KnowledgeGraph {
  nodes: { id: string; kind: "subject" | "chapter" | "concept"; label: string }[];
  edges: { from: string; to: string; kind: "contains" | "teaches" | "builds_on" }[];
  stats: KnowledgeGraphStats;
}

export interface KnowledgeBuildResult {
  built: { topic_id: number; title: string; concepts: string[] }[];
  failures: string[];
  remaining: number;
}

export async function getKnowledgeGraph(): Promise<KnowledgeGraph> {
  const { data } = await client.get<KnowledgeGraph>("/knowledge/graph");
  return data;
}

/** Analyse a few more chapters. Each is one model call; repeat while `remaining` > 0. */
export async function buildKnowledge(limit = 3): Promise<KnowledgeBuildResult> {
  const { data } = await client.post<KnowledgeBuildResult>("/knowledge/build", { limit });
  return data;
}

/** Download the graph as an Open Knowledge Format bundle. Fetched through the client
 *  because the endpoint needs the auth header, which a plain link cannot send. */
export async function downloadOkfBundle(): Promise<void> {
  const response = await client.get("/knowledge/export", { responseType: "blob" });
  const url = URL.createObjectURL(response.data as Blob);
  try {
    const link = document.createElement("a");
    link.href = url;
    link.download = "studysync-okf.zip";
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    URL.revokeObjectURL(url);
  }
}
