<script setup lang="ts">
import { ref, onMounted } from "vue";
import {
  ArrowUpRight,
  Plus,
  FileText,
  MessagesSquare,
  Workflow,
  Activity,
  ArrowRight,
  Library,
} from "lucide-vue-next";
import { useWorkspace } from "../stores/workspace";
import { api, notifyError } from "../lib/api";
import type { Task } from "../types";
import PageHeading from "../components/PageHeading.vue";
const ws = useWorkspace(),
  metrics = ref<any>(null),
  tasks = ref<Task[]>([]),
  busy = ref(true);
onMounted(async () => {
  try {
    [metrics.value, tasks.value] = await Promise.all([
      api("/metrics"),
      api("/research/tasks"),
    ]);
  } catch (e) {
    notifyError(e);
  } finally {
    busy.value = false;
  }
});
const labels: Record<string, string> = {
  completed: "已完成",
  running: "执行中",
  pending: "等待执行",
  interrupted: "等待确认",
  failed: "执行失败",
};
</script>
<template>
  <PageHeading
    eyebrow="YOUR RESEARCH AT A GLANCE"
    title="每一次阅读，都是新发现的开始。"
    description="整理你的文献、连接证据，把想法推进一步。"
    ><RouterLink to="/library" class="button primary"
      ><Plus :size="16" />上传论文</RouterLink
    ></PageHeading
  >
  <section class="overview-hero">
    <div>
      <span class="hero-tag">RESEARCH WORKSPACE</span>
      <h2>从文献出发，<br />抵达有依据的结论。</h2>
      <p>让 AI 帮你跨越信息的碎片，<br />将论文、问题与证据连接起来。</p>
      <RouterLink to="/chat" class="button light"
        >开始知识问答 <ArrowRight :size="16"
      /></RouterLink>
    </div>
    <div class="hero-visual" aria-hidden="true">
      <div class="orbit orbit-one" />
      <div class="orbit orbit-two" />
      <div class="visual-center">
        <Workflow :size="36" /><span>RESEARCHFLOW</span>
      </div>
      <div class="visual-node node-one">
        <FileText :size="18" /><span>论文文献</span><small>知识的起点</small>
      </div>
      <div class="visual-node node-two">
        <MessagesSquare :size="18" /><span>证据问答</span
        ><small>连接你的问题</small>
      </div>
      <div class="visual-node node-three">
        <Activity :size="18" /><span>研究洞见</span><small>每一步可追溯</small>
      </div>
    </div>
  </section>
  <section class="stat-grid">
    <div class="stat-card">
      <span>文献资料 <Library :size="17" /></span
      ><strong>{{ ws.documents.length }}<small>篇</small></strong>
      <p>
        {{ ws.documents.filter((d) => d.status === "completed").length }}
        篇已完成索引
      </p>
    </div>
    <div class="stat-card">
      <span>研究对话 <MessagesSquare :size="17" /></span
      ><strong>{{ ws.conversations.length }}<small>个</small></strong>
      <p>让问题与证据建立连接</p>
    </div>
    <div class="stat-card">
      <span>研究任务 <Workflow :size="17" /></span
      ><strong>{{ tasks.length }}<small>项</small></strong>
      <p>
        {{ tasks.filter((t) => t.status === "completed").length }} 项已完成 ·
        最近 50 项
      </p>
    </div>
    <div class="stat-card">
      <span>模型调用 <Activity :size="17" /></span
      ><strong>{{ metrics?.calls ?? "—" }}<small>次</small></strong>
      <p>
        {{
          (
            (metrics?.input_tokens || 0) + (metrics?.output_tokens || 0)
          ).toLocaleString()
        }}
        Tokens · 最近 1000 次
      </p>
    </div>
  </section>
  <div class="overview-columns">
    <section class="panel">
      <div class="section-title">
        <div>
          <h2>最近的研究</h2>
          <p>从上一次的思路继续。</p>
        </div>
        <RouterLink to="/research" class="text-button"
          >查看全部 <ArrowUpRight :size="14"
        /></RouterLink>
      </div>
      <div v-if="busy" class="skeleton-lines"><i /><i /><i /></div>
      <template v-else-if="tasks.length"
        ><RouterLink
          v-for="task in tasks.slice(0, 4)"
          :key="task.id"
          :to="'/research/' + task.id"
          class="research-row"
          ><span class="row-icon"><Workflow :size="18" /></span>
          <div>
            <strong>{{ task.question }}</strong><small>研究工作流</small>
          </div>
          <span class="status-pill" :class="task.status">{{
            labels[task.status]
          }}</span><ArrowUpRight :size="15" /></RouterLink
      ></template>
      <div v-else class="friendly-empty">
        <Workflow :size="30" />
        <h3>下一项研究，从一个好问题开始</h3>
        <p>上传相关论文，让工作流帮你规划、分析和核验。</p>
        <RouterLink to="/research" class="button secondary"
          >创建研究任务</RouterLink
        >
      </div>
    </section>
    <section class="panel getting-started">
      <span class="eyebrow">A SIMPLE START</span>
      <h2>三步，开始你的研究</h2>
      <div
        v-for="(step, index) in [
          '添加与你的课题有关的论文',
          '选择文献范围，提出一个问题',
          '查看来源，保存你的研究报告',
        ]"
        :key="step"
        class="onboarding-step"
      >
        <span>{{ String(index + 1).padStart(2, "0") }}</span>
        <p>{{ step }}</p>
      </div>
      <div class="subtle-note">
        研究报告是文献研读的辅助。<br />重要结论，请回到原始论文。
      </div>
    </section>
  </div>
  <section v-if="metrics" class="metrics-strip">
    <span
      ><b>{{ metrics.output_tokens.toLocaleString() }}</b> 输出 Tokens</span
    ><span
      ><b
        >{{
          metrics.calls
            ? (metrics.latency_ms / metrics.calls / 1000).toFixed(1)
            : "—"
        }}s</b
      >
      平均调用耗时</span
    ><span
      ><b>{{
        metrics.task_execution.success_rate === null
          ? "—"
          : (metrics.task_execution.success_rate * 100).toFixed(0) + "%"
      }}</b>
      任务执行成功率 · 非结论准确率</span
    >
  </section>
</template>
