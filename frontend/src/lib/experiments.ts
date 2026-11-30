import type { Source, Diagnostics } from "../types";

export interface SearchResult {
  sources: Source[];
  diagnostics: Diagnostics;
}
export interface ExperimentSnapshot {
  schema_version: number;
  created_at: string;
  request: Record<string, unknown>;
  documents: unknown[];
  results: Record<string, SearchResult>;
  comparison: ReturnType<typeof compareEvidence>;
  wall_ms: number;
  notes: string[];
}

// 重合率只描述两组证据的交集，不能当作检索准确率。
export function compareEvidence(results: Record<string, SearchResult>) {
  const modes = Object.keys(results);
  const pairs: {
    left: string;
    right: string;
    shared: number;
    jaccard: number | null;
  }[] = [];
  for (let i = 0; i < modes.length; i++) {
    for (let j = i + 1; j < modes.length; j++) {
      // 执行失败不能解释为成功执行后零命中。
      if (
        results[modes[i]].diagnostics.error_code ||
        results[modes[j]].diagnostics.error_code
      )
        continue;
      const left = new Set(results[modes[i]].sources.map((s) => s.chunk_id));
      const right = new Set(results[modes[j]].sources.map((s) => s.chunk_id));
      const union = new Set([...left, ...right]);
      const shared = [...left].filter((id) => right.has(id)).length;
      pairs.push({
        left: modes[i],
        right: modes[j],
        shared,
        jaccard: union.size ? shared / union.size : null,
      });
    }
  }
  return pairs;
}

export function createExperiment(
  request: Record<string, unknown>,
  results: Record<string, SearchResult>,
  documents: unknown[],
  wallMs: number,
): ExperimentSnapshot {
  // JSON 快照脱离响应式状态，后续改设置不会篡改已经完成的实验记录。
  return JSON.parse(
    JSON.stringify({
      schema_version: 1,
      created_at: new Date().toISOString(),
      request,
      documents,
      results,
      comparison: compareEvidence(results),
      wall_ms: Math.round(wallMs),
      notes: [
        "字符片段与模型配置已记录；并非质量评估或确定性复现实验。",
        "首次检索可能包含模型冷启动，对比按顺序执行。",
      ],
    }),
  );
}

export function downloadExperiment(
  experiment: ReturnType<typeof createExperiment>,
) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(experiment, null, 2)], {
      type: "application/json",
    }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = `researchflow-retrieval-${new Date().toISOString().replace(/[:.]/g, "-")}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
