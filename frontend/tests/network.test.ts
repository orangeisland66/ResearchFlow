import { describe, it, expect, vi, afterEach } from "vitest";
import { stream } from "../src/lib/sse";
import { api } from "../src/lib/api";
afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear();
});
describe("stream lifecycle", () => {
  it("decodes split UTF-8 without repeating a request", async () => {
    const bytes = new TextEncoder().encode(
      'event: token\ndata: {"text":"证据"}\n\nevent: done\ndata: {}\n\n',
    );
    const fetcher = vi.fn().mockResolvedValue(
      new Response(
        new ReadableStream({
          start(controller) {
            for (let i = 0; i < bytes.length; i++)
              controller.enqueue(bytes.slice(i, i + 1));
            controller.close();
          },
        }),
      ),
    );
    vi.stubGlobal("fetch", fetcher);
    const values: any[] = [];
    await stream("/chat/stream", {}, (e) => values.push(e));
    expect(values[0].data.text).toBe("证据");
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
  it("reports interrupted streams instead of silently retrying paid calls", async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValue(
        new Response('event: token\ndata: {"text":"partial"}\n\n'),
      );
    vi.stubGlobal("fetch", fetcher);
    await expect(stream("/chat/stream", {}, () => {})).rejects.toThrow(
      "连接已中断",
    );
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
  it("clears expired credentials and notifies the app", async () => {
    sessionStorage.setItem("rf-token", "expired");
    const expired = vi.fn();
    window.addEventListener("rf:unauthorized", expired);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ message: "登录已失效" }), {
          status: 401,
        }),
      ),
    );
    await expect(api("/auth/me")).rejects.toThrow("登录已失效");
    expect(sessionStorage.getItem("rf-token")).toBeNull();
    expect(expired).toHaveBeenCalledTimes(1);
    window.removeEventListener("rf:unauthorized", expired);
  });
});
