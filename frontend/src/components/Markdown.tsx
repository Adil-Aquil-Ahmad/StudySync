import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";

interface Props {
  children: string;
}

/**
 * Markdown for AI answers, with maths rendered properly.
 *
 * Without remark-math + rehype-katex, a model's `$6 \times 6 = 36$` reaches the page
 * as literal dollar signs and backslashes. remark-gfm is here so tables, which models
 * reach for constantly when comparing things, actually render as tables.
 *
 * throwOnError is off on purpose: a single malformed formula should show as plain
 * text, not blank the whole answer.
 */
export default function Markdown({ children }: Props) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm, remarkMath]}
      rehypePlugins={[[rehypeKatex, { throwOnError: false, strict: false }]]}
    >
      {children}
    </ReactMarkdown>
  );
}
