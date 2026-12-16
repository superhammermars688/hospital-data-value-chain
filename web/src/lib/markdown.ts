// Markdown from the project's own documents, rendered to HTML at build time.
// The input is the repository's text (docs/), not user input.
import { marked } from "marked";
import { curly } from "./format";

marked.use({ gfm: true });

/** Typographic apostrophes and quotation marks in the text of rendered HTML, never in tags or code. */
function typographic(html: string): string {
  return html.split(/(<pre[\s\S]*?<\/pre>|<code[\s\S]*?<\/code>|<[^>]+>)/).map((part, i) => (i % 2 ? part
    : curly(part.replace(/&#39;/g, "'")).replace(/&quot;([^"&]+?)&quot;/g, "“$1”"))).join("");
}

/** A Markdown fragment without a paragraph wrapper (summaries, references, table cells). */
export function mdInline(text: string): string {
  return typographic(marked.parseInline(text, { async: false }) as string);
}

/** A whole Markdown document or section. */
export function mdBlock(text: string): string {
  return typographic(marked.parse(text, { async: false }) as string);
}
