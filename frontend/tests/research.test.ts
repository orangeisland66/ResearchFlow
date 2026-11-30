import { it, expect, vi, afterEach } from "vitest";
import { createPinia, setActivePinia } from "pinia";
const mocks = vi.hoisted(() => ({
  api: vi.fn(),
  stream: vi.fn(),
  notification: vi.fn(),
}));
vi.mock("../src/lib/api", () => ({ api: mocks.api }));
vi.mock("../src/lib/sse", () => ({ stream: mocks.stream }));
vi.mock("element-plus", () => ({ ElNotification: mocks.notification }));
import { useResearch } from "../src/stores/research";
afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});
it("reconnects with cursor and avoids duplicate persisted events", async () => {
  vi.useFakeTimers();
  setActivePinia(createPinia());
  const store = useResearch();
  mocks.api.mockImplementation((path: string) =>
    Promise.resolve(
      path.includes("/events")
        ? []
        : path === "/research/tasks"
          ? []
          : { id: "run", status: "running" },
    ),
  );
  mocks.stream.mockImplementationOnce(async (path, body, emit) => {
    emit({
      id: 1,
      kind: "progress",
      data: { stage: "retrieval", status: "running" },
    });
    throw Error("network disconnected");
  });
  mocks.stream.mockImplementationOnce(async (path, body, emit) => {
    expect(path).toContain("after=1");
    emit({
      id: 1,
      kind: "progress",
      data: { stage: "retrieval", status: "running" },
    });
    emit({
      id: 2,
      kind: "progress",
      data: { stage: "retrieval", status: "completed" },
    });
    emit({ kind: "done", data: { status: "completed" } });
  });
  const watching = store.watchTask("run");
  await vi.advanceTimersByTimeAsync(1000);
  await watching;
  expect(store.events.map((event) => event.id)).toEqual([1, 2]);
  expect(store.watching).toBe(false);
  expect(mocks.notification).toHaveBeenCalledTimes(1);
  store.stop();
});
