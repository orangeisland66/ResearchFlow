import MarkdownIt from "markdown-it";
import DOMPurify from "dompurify";
import katex from "katex";

const md = new MarkdownIt({ html: false, linkify: true, breaks: false });
function math(content: string, displayMode: boolean) {
  return katex.renderToString(content.slice(0, 10000), {
    displayMode,
    throwOnError: false,
    trust: false,
    strict: "ignore",
  });
}
// 在 Markdown 解析阶段处理公式，避免把代码块里的 $...$ 误认为数学表达式。
md.inline.ruler.before("escape", "rf_math", (state, silent) => {
  if (state.src[state.pos] !== "$" || state.src[state.pos + 1] === "$")
    return false;
  let end = state.pos + 1;
  while (end < state.posMax) {
    if (state.src[end] === "\n") return false;
    if (state.src[end] === "$" && state.src[end - 1] !== "\\") break;
    end++;
  }
  if (end >= state.posMax || end === state.pos + 1) return false;
  if (!silent)
    state.push("rf_math", "", 0).content = state.src.slice(state.pos + 1, end);
  state.pos = end + 1;
  return true;
});
md.renderer.rules.rf_math = (tokens, index) =>
  math(tokens[index].content, false);
md.block.ruler.before(
  "fence",
  "rf_math_block",
  (state, startLine, endLine, silent) => {
    const start = state.bMarks[startLine] + state.tShift[startLine];
    const first = state.src.slice(start, state.eMarks[startLine]).trim();
    if (!first.startsWith("$$")) return false;
    const parts: string[] = [];
    let nextLine = startLine + 1;
    if (first.length > 4 && first.endsWith("$$"))
      parts.push(first.slice(2, -2));
    else {
      parts.push(first.slice(2));
      let found = false;
      for (; nextLine < endLine; nextLine++) {
        const line = state.src.slice(
          state.bMarks[nextLine],
          state.eMarks[nextLine],
        );
        if (line.trimEnd().endsWith("$$")) {
          parts.push(line.trimEnd().slice(0, -2));
          nextLine++;
          found = true;
          break;
        }
        parts.push(line);
      }
      if (!found) return false;
    }
    if (silent) return true;
    const token = state.push("rf_math_block", "", 0);
    token.content = parts.join("\n");
    token.block = true;
    state.line = nextLine;
    return true;
  },
  { alt: ["paragraph", "blockquote", "list"] },
);
md.renderer.rules.rf_math_block = (tokens, index) =>
  math(tokens[index].content, true) + "\n";

const defaultText = md.renderer.rules.text!;
md.renderer.rules.text = (tokens, index, options, env, self) => {
  const escaped = defaultText
    ? defaultText(tokens, index, options, env, self)
    : md.utils.escapeHtml(tokens[index].content);
  return escaped.replace(/\[(\d+)\]/g, (match, number) =>
    Number(number) > 0 && Number(number) <= (env?.sourceCount ?? 0)
      ? `<button class="citation" data-citation="${number}">${number}</button>`
      : match,
  );
};
export function renderMarkdown(value: string, sourceCount = 0) {
  return DOMPurify.sanitize(md.render(value, { sourceCount }), {
    FORBID_TAGS: ["img", "iframe", "style", "script", "form"],
  });
}

// PDF 摘录以纯文本为主，只对明确的 LaTeX 分隔符启用公式渲染。
// 不把抽取出的 Unicode 公式或缺失字形自动改写成另一条公式。
export function renderEvidence(value: string) {
  const pattern =
    /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([^\n]+?)\\\)|\$([^$\n]+?)\$/g;
  let html = "";
  let end = 0;
  for (const match of value.matchAll(pattern)) {
    html += md.utils.escapeHtml(value.slice(end, match.index));
    html += math(
      match[1] ?? match[2] ?? match[3] ?? match[4],
      match[1] !== undefined || match[2] !== undefined,
    );
    end = match.index! + match[0].length;
  }
  html += md.utils.escapeHtml(value.slice(end));
  return DOMPurify.sanitize(html, {
    FORBID_TAGS: ["img", "iframe", "style", "script", "form"],
  });
}
export function headings(value: string) {
  return value
    .split("\n")
    .filter((line) => /^#{1,3} /.test(line))
    .map((line, index) => ({
      id: `heading-${index}`,
      text: line.replace(/^#+ /, ""),
      level: line.match(/^#+/)![0].length,
    }));
}
