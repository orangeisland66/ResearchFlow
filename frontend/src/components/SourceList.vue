<script setup lang="ts">
import { pageRange } from "../lib/pages";
import { ExternalLink, FileText } from "lucide-vue-next";
import { reactive } from "vue";
import { openDocument, notifyError, api } from "../lib/api";
import type { Source, EvidenceContext } from "../types";
import { renderEvidence } from "../lib/markdown";
import EvidenceCrop from "./EvidenceCrop.vue";
defineProps<{
  sources: Source[];
  selected?: number;
  emptyDescription?: string;
}>();
const contexts = reactive<
  Record<
    string,
    { open: boolean; loading: boolean; error?: string; data?: EvidenceContext }
  >
>({});
const labels = {
  dense: "语义相似度",
  bm25: "BM25 分数",
  rrf: "RRF 融合分数",
  reranker: "重排分数",
};
async function toggleContext(source: Source) {
  if (!contexts[source.chunk_id])
    contexts[source.chunk_id] = { open: false, loading: false };
  // 从 reactive 容器再次读取代理，确保异步加载后的更新能触发视图刷新。
  const state = contexts[source.chunk_id];
  if (state.loading) return;
  state.open = !state.open;
  if (!state.open || state.data) return;
  state.loading = true;
  state.error = undefined;
  try {
    state.data = await api<EvidenceContext>(
      `/documents/${source.document_id}/chunks/${source.chunk_id}/context`,
    );
  } catch (e) {
    state.error = (e as Error).message;
  } finally {
    state.loading = false;
  }
}
</script>
<template>
  <div class="source-list">
    <article
      v-for="(source, index) in sources"
      :key="source.chunk_id"
      class="source-card"
      :class="{ selected: selected === index + 1 }"
      :id="'source-' + (index + 1)"
    >
      <div class="source-top">
        <span class="source-index">{{ index + 1 }}</span><FileText
          :size="16"
        /><strong>{{ source.filename }}</strong
        ><span class="tag">{{
          source.page ? "p. " + pageRange(source.page, source.page_end) : "摘要"
        }}</span>
        <span v-if="source.evidence_label" class="tag">{{
          source.evidence_label
        }}</span>
      </div>
      <p v-if="source.section_path?.length" class="extraction-note">
        {{ source.section_path.join(" › ") }}
      </p>
      <EvidenceCrop
        v-if="source.document_id && source.crop_id"
        :source="source"
      />
      <template v-if="source.table_rows?.length">
        <p v-if="source.caption">{{ source.caption }}</p>
        <div class="evidence-table">
          <table :aria-label="source.evidence_label || '表格证据'">
            <thead>
              <tr v-for="(row, index) in source.table_headers" :key="index">
                <th v-for="(cell, column) in row" :key="column">{{ cell }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, index) in source.table_rows" :key="index">
                <td v-for="(cell, column) in row" :key="column">{{ cell }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
      <div
        v-else
        class="evidence-text"
        v-html="renderEvidence(source.content)"
      ></div>
      <p v-if="source.visual_review?.observation" class="extraction-note">
        本题视觉复核 · {{ source.visual_review.observation.description }}
        {{ source.visual_review.observation.trends.join("；") }}
        <template v-if="source.visual_review.observation.limitations.length">
          · 不可确认
          {{ source.visual_review.observation.limitations.join("；") }}
        </template>
      </p>
      <p
        v-else-if="
          source.visual_review ||
          (source.vision_status && source.vision_status !== 'completed')
        "
        class="extraction-note"
      >
        {{
          source.visual_review ? "本题未获得视觉复核" : "视觉索引描述不可用"
        }}
        · 可查看原图核对
      </p>
      <p
        v-if="source.document_id && !source.crop_id && !source.parser_version"
        class="extraction-note"
      >
        旧版解析片段：如出现双栏交错或断行，请在文献库重建索引后重新检索。
      </p>
      <p
        v-for="warning in source.extraction_warnings || []"
        :key="warning"
        class="extraction-note"
      >
        {{ warning }}
      </p>
      <p
        v-if="
          /[\uE000-\uF8FF\uFFFD]/u.test(source.content) &&
          !source.extraction_warnings?.length
        "
        class="extraction-note"
      >
        部分数学字形无法可靠提取，请点击“查看原文”核对公式。
      </p>
      <div class="source-bottom">
        <span v-if="source.score !== undefined"
          >{{ labels[source.score_kind || "rrf"] }}
          {{ source.score.toFixed(4) }} · 非置信度</span
        ><button
          v-if="source.document_id"
          class="text-button"
          :disabled="contexts[source.chunk_id]?.loading"
          :aria-expanded="contexts[source.chunk_id]?.open || false"
          @click="toggleContext(source)"
        >
          {{
            contexts[source.chunk_id]?.loading
              ? "读取前后文…"
              : contexts[source.chunk_id]?.open
                ? "收起前后文"
                : "查看前后文"
          }}</button
        ><button
          v-if="source.document_id"
          class="text-button"
          @click="
            openDocument(source.document_id, source.page).catch(notifyError)
          "
        >
          查看原文 <ExternalLink :size="12" /></button
        ><a
          v-else-if="source.url?.startsWith('https://')"
          :href="source.url"
          target="_blank"
          rel="noopener noreferrer"
          >访问来源 ↗</a
        >
      </div>
      <details
        v-if="source.scores && Object.keys(source.scores).length > 1"
        class="score-details"
      >
        <summary>查看各阶段分数</summary>
        <span v-for="(value, kind) in source.scores" :key="kind"
          >{{ labels[kind as keyof typeof labels] || kind }}：{{
            value.toFixed(4)
          }}　</span
        >
        <p>各阶段量纲不同，不能直接横向比较，也不代表答案置信度。</p>
      </details>
      <section
        v-if="contexts[source.chunk_id]?.open"
        class="evidence-context"
        aria-label="证据前后文"
      >
        <p class="muted">
          相邻片段可能含重叠文本；此处按论文顺序展示，不改变本次模型引用。
        </p>
        <p v-if="contexts[source.chunk_id].loading">正在读取原文片段…</p>
        <p v-else-if="contexts[source.chunk_id].error" role="alert">
          {{ contexts[source.chunk_id].error
          }}<button
            class="text-button"
            @click="
              contexts[source.chunk_id].open = false;
              toggleContext(source);
            "
          >
            重试
          </button>
        </p>
        <article
          v-for="chunk in contexts[source.chunk_id].data?.chunks || []"
          :key="chunk.id"
          :class="{ 'context-match': chunk.is_match }"
        >
          <div class="context-heading">
            {{ chunk.is_match ? "当前命中" : "相邻片段" }} · 第
            {{ chunk.page ? pageRange(chunk.page, chunk.page_end) : "未知" }} 页
            · 片段 {{ chunk.chunk_index + 1 }}
          </div>
          <div
            class="evidence-text"
            v-html="renderEvidence(chunk.content)"
          ></div>
        </article>
      </section>
    </article>
    <el-empty
      v-if="!sources.length"
      :description="emptyDescription || '证据将在检索完成后显示'"
      :image-size="70"
    />
  </div>
</template>

<style scoped>
.evidence-table {
  overflow-x: auto;
  margin-block: 0.6rem;
}
.evidence-table table {
  width: 100%;
  border-collapse: collapse;
}
.evidence-table :is(th, td) {
  padding: 0.35rem 0.55rem;
  border-bottom: 1px solid currentColor;
  text-align: start;
  white-space: nowrap;
}
</style>
