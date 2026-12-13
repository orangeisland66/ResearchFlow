<script setup lang="ts">
import type { Selection } from "../types";

defineProps<{ selection: Selection }>();
const reasons: Record<string, string> = {
  no_candidates: "无有效候选",
  candidates_exhausted: "已检查全部候选",
  budget: "达到预算",
  score_gap: "候选分数明显下降",
};
</script>

<template>
  <p class="extraction-note">
    {{ selection.mode === "auto" ? "动态" : "固定" }} Top-K ·
    {{ selection.actual_count }} / {{ selection.requested_limit }} 条 ·
    {{ reasons[selection.stop_reason] }} · 正文
    {{ selection.evidence_counts.text }} · 表格
    {{ selection.evidence_counts.table }} · 图片
    {{ selection.evidence_counts.figure }}
  </p>
</template>
