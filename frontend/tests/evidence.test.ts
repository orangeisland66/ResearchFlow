import { it, expect, vi, afterEach } from "vitest";
import { mount, flushPromises } from "@vue/test-utils";
const mocks = vi.hoisted(() => ({
  api: vi.fn(),
  openDocument: vi.fn(),
  authenticatedBlob: vi.fn(),
}));
vi.mock("../src/lib/api", () => ({
  api: mocks.api,
  openDocument: mocks.openDocument,
  authenticatedBlob: mocks.authenticatedBlob,
  notifyError: vi.fn(),
}));
import SourceList from "../src/components/SourceList.vue";
const source = {
  chunk_id: "chunk-2",
  document_id: "paper-1",
  filename: "论文.pdf",
  page: 2,
  content: "当前证据",
  score: 0.8,
  score_kind: "reranker" as const,
};
afterEach(() => vi.clearAllMocks());
it("loads authorized context on demand, safely renders it and reuses the result", async () => {
  mocks.api.mockResolvedValue({
    anchor_id: "chunk-2",
    chunks: [
      {
        id: "chunk-1",
        chunk_index: 0,
        page: 1,
        content: "<script>alert(1)</script> Previous context",
        is_match: false,
      },
      {
        id: "chunk-2",
        chunk_index: 1,
        page: 2,
        content: "Evidence $E=mc^2$",
        is_match: true,
      },
    ],
  });
  const wrapper = mount(SourceList, {
    props: { sources: [source] },
    global: { stubs: { "el-empty": true } },
  });
  expect(mocks.api).not.toHaveBeenCalled();
  expect(wrapper.text()).toContain("重排分数 0.8000");
  await wrapper.get("button[aria-expanded]").trigger("click");
  await flushPromises();
  expect(mocks.api).toHaveBeenCalledWith(
    "/documents/paper-1/chunks/chunk-2/context",
  );
  expect(wrapper.find("script").exists()).toBe(false);
  expect(wrapper.find(".context-match .katex").exists()).toBe(true);
  expect(wrapper.text()).toContain("Previous context");
  await wrapper.get("button[aria-expanded]").trigger("click");
  await wrapper.get("button[aria-expanded]").trigger("click");
  expect(mocks.api).toHaveBeenCalledTimes(1);
});
it("shows stale evidence errors and allows a manual retry", async () => {
  mocks.api.mockRejectedValueOnce(Error("证据片段不存在，请重新检索"));
  const wrapper = mount(SourceList, {
    props: { sources: [source] },
    global: { stubs: { "el-empty": true } },
  });
  await wrapper.get("button[aria-expanded]").trigger("click");
  await flushPromises();
  expect(wrapper.get('[role="alert"]').text()).toContain("重新检索");
  mocks.api.mockResolvedValueOnce({ chunks: [] });
  await wrapper.get('[role="alert"] button').trigger("click");
  await flushPromises();
  expect(mocks.api).toHaveBeenCalledTimes(2);
});

it("shows a page range and opens the PDF at the starting page", async () => {
  mocks.openDocument.mockResolvedValue(undefined);
  const wrapper = mount(SourceList, {
    props: {
      sources: [{ ...source, page_end: 3, section_path: ["Methods", "Data"] }],
    },
    global: { stubs: { "el-empty": true } },
  });
  expect(wrapper.text()).toContain("p. 2–3");
  expect(wrapper.text()).toContain("Methods › Data");
  const open = wrapper
    .findAll("button")
    .find((button) => button.text().includes("查看原文"));
  expect(open).toBeDefined();
  await open!.trigger("click");
  expect(mocks.openDocument).toHaveBeenCalledWith("paper-1", 2);
});

it("loads the authenticated crop and renders table cells with their units", async () => {
  vi.stubGlobal("URL", {
    createObjectURL: vi.fn(() => "blob:crop"),
    revokeObjectURL: vi.fn(),
  });
  try {
    mocks.authenticatedBlob.mockResolvedValue(new Blob());
    const wrapper = mount(SourceList, {
      props: {
        sources: [
          {
            ...source,
            evidence_type: "table",
            evidence_label: "Table 2",
            crop_id: "chunk-2",
            table_headers: [["Method", "Success rate (%)"]],
            table_rows: [["Adaptive", "91.5"]],
          },
        ],
      },
      global: { stubs: { "el-empty": true, "el-dialog": true } },
    });
    await flushPromises();
    expect(mocks.authenticatedBlob).toHaveBeenCalledWith(
      "/documents/paper-1/chunks/chunk-2/crop",
      expect.any(AbortSignal),
    );
    expect(wrapper.get("img").attributes("src")).toBe("blob:crop");
    expect(wrapper.get("table").text()).toContain("Success rate (%)");
    expect(wrapper.findAll("td").map((cell) => cell.text())).toEqual([
      "Adaptive",
      "91.5",
    ]);
    await wrapper.get('button[aria-label="查看原图裁剪"]').trigger("click");
    expect(wrapper.find("el-dialog-stub").exists()).toBe(true);
    wrapper.unmount();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:crop");
  } finally {
    vi.unstubAllGlobals();
  }
});
