import { it, expect } from "vitest";
import {
  compareEvidence,
  createExperiment,
  type SearchResult,
} from "../src/lib/experiments";
const result = (ids: string[]) =>
  ({
    sources: ids.map((chunk_id) => ({ chunk_id })),
    diagnostics: { queries: ["问题"] },
  }) as SearchResult;
it("measures evidence set overlap with duplicates and empty results correctly", () => {
  const pairs = compareEvidence({
    dense: result(["a", "a", "b"]),
    bm25: result(["b", "c"]),
  });
  expect(pairs[0].shared).toBe(1);
  expect(pairs[0].jaccard).toBeCloseTo(1 / 3);
  expect(
    compareEvidence({ dense: result([]), bm25: result([]) })[0].jaccard,
  ).toBeNull();
});
it("freezes actual request and result data even when controls change later", () => {
  const request = {
    question: "U2Net",
    document_ids: ["paper-a"],
    rerank_candidates: 20,
  };
  const results = { hybrid: result(["a"]) };
  const saved = createExperiment(request, results, [], 120.6);
  request.document_ids.push("paper-b");
  request.rerank_candidates = 50;
  results.hybrid.sources.length = 0;
  expect(saved.request.document_ids).toEqual(["paper-a"]);
  expect(saved.request.rerank_candidates).toBe(20);
  expect(saved.results.hybrid.sources).toHaveLength(1);
  expect(saved.wall_ms).toBe(121);
});
it("excludes failed strategies from overlap comparisons", () => {
  const failed = result([]);
  failed.diagnostics.error_code = 409;
  expect(
    compareEvidence({
      dense: failed,
      bm25: result(["a"]),
      hybrid: result(["a"]),
    }),
  ).toEqual([{ left: "bm25", right: "hybrid", shared: 1, jaccard: 1 }]);
});
