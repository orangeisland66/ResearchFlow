import { authHeaders, checked } from "./api";
export interface ServerEvent {
  kind: string;
  data: any;
  id?: number;
}
// 解析器不假定 TCP 分包与事件边界一致，也支持 CRLF 和多行 data。
export class SSEParser {
  private buffer = "";
  constructor(private emit: (event: ServerEvent) => void) {}
  feed(text: string) {
    this.buffer += text;
    let match: RegExpExecArray | null;
    while ((match = /\r?\n\r?\n/.exec(this.buffer))) {
      const block = this.buffer.slice(0, match.index);
      this.buffer = this.buffer.slice(match.index + match[0].length);
      let kind = "message",
        id: number | undefined;
      const data: string[] = [];
      for (const line of block.split(/\r?\n/)) {
        if (line.startsWith("event:")) kind = line.slice(6).trim();
        if (line.startsWith("id:")) id = Number(line.slice(3).trim());
        if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
      }
      if (data.length)
        this.emit({ kind, data: JSON.parse(data.join("\n")), id });
    }
  }
}
export async function stream(
  path: string,
  body: unknown,
  onEvent: (event: ServerEvent) => void,
  signal?: AbortSignal,
) {
  const response = await checked(
    await fetch("/api/v1" + path, {
      method: body === undefined ? "GET" : "POST",
      headers: {
        ...authHeaders(),
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    }),
  );
  if (!response.body) throw Error("浏览器不支持流式响应");
  const reader = response.body.getReader(),
    decoder = new TextDecoder();
  let terminal = false;
  const parser = new SSEParser((event) => {
    if (event.kind === "done" || event.kind === "error") terminal = true;
    onEvent(event);
  });
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      parser.feed(decoder.decode(value, { stream: true }));
    }
    parser.feed(decoder.decode());
    if (!terminal) throw Error("连接已中断；当前内容可能不完整");
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
