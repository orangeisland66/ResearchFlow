<script setup lang="ts">
import EvidenceSelection from "../components/EvidenceSelection.vue";
import { ref, computed, onUnmounted } from "vue";
import {
  Search,
  FlaskConical,
  ArrowRight,
  Square,
  Info,
} from "lucide-vue-next";
import { stream } from "../lib/sse";
import { notifyError } from "../lib/api";
import { useWorkspace } from "../stores/workspace";
import type { Progress, Source, Diagnostics } from "../types";
import PageHeading from "../components/PageHeading.vue";
import SearchControls from "../components/SearchControls.vue";
import ProgressTimeline from "../components/ProgressTimeline.vue";
import SourceList from "../components/SourceList.vue";
import {
  compareEvidence,
  createExperiment,
  downloadExperiment,
} from "../lib/experiments";
const experiment = ref<ReturnType<typeof createExperiment> | null>(null);
const ws = useWorkspace(),
  question = ref(""),
  events = ref<Progress[]>([]),
  sources = ref<Source[]>([]),
  diagnostics = ref<Diagnostics | null>(null),
  comparison = ref<Record<
    string,
    { sources: Source[]; diagnostics: Diagnostics }
  > | null>(null),
  busy = ref(false);
let controller: AbortController;
const overlaps = computed(() =>
  comparison.value ? compareEvidence(comparison.value) : [],
);
onUnmounted(() => controller?.abort());
const strategies = [
  {
    id: "dense",
    title: "Dense",
    sub: "理解语义与相关表达",
    text: "借助 BGE-M3 语义向量，适合自然语言和跨语言提问。",
  },
  {
    id: "bm25",
    title: "BM25",
    sub: "精确匹配研究术语",
    text: "根据词频、区分度和文本长度匹配，不自动理解同义词。",
  },
  {
    id: "hybrid",
    title: "Hybrid",
    sub: "让语义与术语互补",
    text: "融合两条召回路径的排名，再按配置进行重排序。",
  },
];
async function run(compare = false) {
  if (busy.value || !question.value.trim()) return;
  busy.value = true;
  events.value = [];
  sources.value = [];
  diagnostics.value = null;
  comparison.value = null;
  experiment.value = null;
  const request = ws.payload(question.value);
  const documentSnapshot = ws.documents
    .filter(
      (d) =>
        d.status === "completed" &&
        (!request.document_ids || request.document_ids.includes(d.id)),
    )
    .map((d) => ({
      id: d.id,
      filename: d.filename,
      chunk_count: d.chunk_count,
      embedding_model: d.embedding_model,
    }));
  const started = performance.now();
  controller = new AbortController();
  try {
    await stream(
      compare ? "/retrieval/compare/stream" : "/retrieval/search/stream",
      request,
      (event) => {
        if (event.kind === "progress") events.value.push(event.data);
        if (event.kind === "sources") sources.value = event.data;
        if (event.kind === "diagnostics") diagnostics.value = event.data;
        if (event.kind === "done" && event.data.comparison)
          comparison.value = event.data.comparison;
        if (event.kind === "done") {
          const results = event.data.comparison || {
            [request.mode]: {
              sources: sources.value,
              diagnostics: diagnostics.value,
            },
          };
          experiment.value = createExperiment(
            request,
            results,
            documentSnapshot,
            performance.now() - started,
          );
        }
        if (event.kind === "error") throw Error(event.data.message);
      },
      controller.signal,
    );
  } catch (e) {
    notifyError(e);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <PageHeading
    eyebrow="UNDERSTAND YOUR RETRIEVAL"
    title="检索实验室"
    description="看清证据是如何被找到的，再选择适合你的策略。"
    ><span class="tag"><FlaskConical :size="13" />可解释检索</span></PageHeading
  >
  <div class="strategy-grid">
    <button
      v-for="strategy in strategies"
      :key="strategy.id"
      class="strategy-card"
      :class="{ active: ws.options.mode === strategy.id }"
      @click="ws.options.mode = strategy.id as any"
    >
      <span class="strategy-title"
        >{{ strategy.title
        }}<span v-if="strategy.id === 'hybrid'" class="recommended">推荐</span
        ><span class="radio-indicator"
      /></span>
      <h3>{{ strategy.sub }}</h3>
      <p>{{ strategy.text }}</p>
    </button>
  </div>
  <section class="panel retrieval-form">
    <SearchControls /><label class="field-label">想检索什么？</label
    ><el-input
      v-model="question"
      type="textarea"
      :rows="3"
      placeholder="输入问题、方法名称或原文关键词，例如：Gaussian Splatting 在医学影像中的局限"
    />
    <div class="form-actions">
      <span class="muted">{{
        ws.options.expand_query
          ? "会增加一次可追踪的关键词扩展调用"
          : "中英查询扩展已关闭，将使用原问题"
      }}</span><el-button v-if="busy" @click="controller.abort()"
        ><Square :size="14" />停止查看</el-button
      ><el-button :disabled="busy || !question.trim()" @click="run(true)"
        ><FlaskConical :size="15" />对比三种策略</el-button
      ><el-button
        type="primary"
        :loading="busy"
        :disabled="!question.trim()"
        @click="run()"
        ><Search :size="15" />开始检索</el-button
      >
    </div>
  </section>
  <ProgressTimeline :events="events" :active="busy" />
  <section v-if="experiment" class="panel experiment-summary">
    <div class="section-title">
      <h2>实验记录</h2>
      <el-button @click="downloadExperiment(experiment)"
        >导出实验 JSON</el-button
      >
    </div>
    <p class="muted">
      记录本次实际参数、文档快照、查询、分阶段分数和耗时。端到端耗时
      {{ (experiment.wall_ms / 1000).toFixed(2) }}
      秒。模型冷启动会影响单次对比。
    </p>
    <div v-if="overlaps.length" class="experiment-overlaps">
      <div v-for="pair in overlaps" :key="pair.left + pair.right">
        <strong
          >{{ pair.left.toUpperCase() }} /
          {{ pair.right.toUpperCase() }}</strong
        ><span
          >共同片段 {{ pair.shared }} · Jaccard
          {{
            pair.jaccard === null
              ? "无可比较证据"
              : (pair.jaccard * 100).toFixed(0) + "%"
          }}</span
        >
      </div>
      <p class="muted">
        重合率衡量证据集合的一致程度，不能代替人工标注的 Recall、MRR
        或答案准确率。
      </p>
    </div>
  </section>
  <section v-if="diagnostics" class="panel">
    <EvidenceSelection
      v-if="diagnostics.selection"
      :selection="diagnostics.selection"
    />
    <div class="section-title">
      <h2>检索诊断</h2>
      <span class="tag">{{ diagnostics.mode.toUpperCase() }}</span>
    </div>
    <div class="query-chips">
      <span v-for="query in diagnostics.queries" :key="query">{{ query }}</span>
    </div>
    <div class="diagnostic-stats">
      <span v-for="(count, kind) in diagnostics.candidate_counts" :key="kind"
        >{{ kind }} 候选 <b>{{ count }}</b></span
      ><span
        >返回证据 <b>{{ sources.length }}</b></span
      ><span
        >扩展调用 <b>{{ diagnostics.expansion.model_calls }}</b></span
      ><span>{{
        diagnostics.reranker_applied ? "已重排序" : "未使用重排序"
      }}</span>
    </div>
    <el-alert
      v-if="diagnostics.message"
      :title="diagnostics.message"
      type="info"
      show-icon
      :closable="false"
    />
    <p
      v-for="warning in diagnostics.warnings"
      :key="warning"
      class="inline-warning"
    >
      {{ warning }}
    </p>
    <div
      v-if="diagnostics.no_results_reason === 'no_keyword_overlap'"
      class="empty-actions"
    >
      <el-button @click="ws.options.mode = 'hybrid'">切换到 Hybrid</el-button
      ><el-button @click="ws.options.expand_query = true"
        >启用中英扩展</el-button
      ><span class="muted">调整后点击“开始检索”重新执行。</span>
    </div>
  </section>
  <section v-if="sources.length" class="panel">
    <div class="section-title">
      <h2>召回证据</h2>
      <span class="muted">排序分数不等于事实置信度</span>
    </div>
    <SourceList :sources="sources" />
  </section>
  <div v-if="comparison" class="comparison-grid">
    <section v-for="(result, mode) in comparison" :key="mode" class="panel">
      <div class="section-title">
        <h2>{{ String(mode).toUpperCase() }}</h2>
        <span class="tag">{{ result.sources.length }} 条</span>
      </div>
      <p class="muted">
        覆盖
        {{
          new Set(result.sources.map((s) => s.document_id || s.filename)).size
        }}
        篇文献 · 阶段耗时合计
        {{
          Object.values(result.diagnostics.timings).reduce((a, b) => a + b, 0)
        }}
        ms
      </p>
      <EvidenceSelection
        v-if="result.diagnostics.selection"
        :selection="result.diagnostics.selection"
      />
      <p v-if="result.diagnostics.message" class="inline-warning">
        {{ result.diagnostics.message }}
      </p>
      <SourceList
        :sources="result.sources"
        empty-description="本策略未召回证据"
      />
    </section>
  </div>
  <div v-if="!diagnostics && !comparison && !busy" class="retrieval-hint">
    <Info :size="17" />
    <p>
      中文问题检索英文论文时，BM25
      可能没有词语重合。使用原文术语或主动开启扩展，并在这里查看实际查询。
    </p>
  </div>
</template>
