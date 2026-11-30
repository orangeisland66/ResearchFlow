import { describe, it, expect } from "vitest";
import { SSEParser } from "../src/lib/sse";
describe("SSE framing", () => {
  it("handles arbitrary chunks, CRLF, heartbeat and ids", () => {
    const received: any[] = [];
    const parser = new SSEParser((value) => received.push(value));
    const text =
      ': heartbeat\r\n\r\nid: 12\r\nevent: progress\r\ndata: {"message":"正在检索"}\r\n\r\nevent: done\ndata: {}\n\n';
    for (const char of text) parser.feed(char);
    expect(received).toEqual([
      { id: 12, kind: "progress", data: { message: "正在检索" } },
      { id: undefined, kind: "done", data: {} },
    ]);
  });
});
