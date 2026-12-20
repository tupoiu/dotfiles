// GitHub-flavoured markdown to HTML that's safe to put in the page. A PR's
// description is written by whoever opened it, so DOMPurify strips scripts,
// event handlers and javascript: links that marked would pass through.

import DOMPurify from "dompurify";
import { marked } from "marked";

// Links leave diffweb in a new tab, so the review page keeps its place.
DOMPurify.addHook("afterSanitizeAttributes", (node) => {
  if (node.tagName === "A" && node.getAttribute("href")) {
    node.setAttribute("target", "_blank");
    node.setAttribute("rel", "noopener noreferrer");
  }
});

export function markdownHtml(text: string): string {
  const html = marked.parse(text.replace(/\r\n/g, "\n").trim(), { gfm: true, breaks: true, async: false });
  return DOMPurify.sanitize(html);
}
