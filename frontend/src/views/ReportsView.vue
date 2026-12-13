<script setup lang="ts">
import { ref, watch, onMounted, computed } from "vue";
import { useRoute } from "vue-router";
import {
  Download,
  FileText,
  ArrowUpRight,
  List,
  FileSearch,
} from "lucide-vue-next";
import { ElMessage } from "element-plus";
import { api, download, notifyError } from "../lib/api";
import type { Task, ReportPayload, Source } from "../types";
import { headings } from "../lib/markdown";
import PageHeading from "../components/PageHeading.vue";
import ReportDocument from "../components/ReportDocument.vue";
import SourceList from "../components/SourceList.vue";
import EvidenceSelection from "../components/EvidenceSelection.vue";
const route = useRoute(),
  tasks = ref<Task[]>([]),
  task = ref<Task | null>(null),
  loading = ref(false),
  exporting = ref(false),
  drawer = ref(false),
  selected = ref(0);
let version = 0;
const payload = computed<ReportPayload>(() => ({
  markdown: task.value?.result?.report || "",
  title: task.value?.question,
  created_at: task.value?.created_at,
  sources: task.value?.state?.sources || [],
  task_id: task.value?.id,
}));
const toc = computed(() =>
  headings(payload.value.markdown.replace(/^# [^\n]+\n/, "")),
);
onMounted(async () => {
  try {
    tasks.value = (await api<Task[]>("/research/tasks")).filter(
      (t) => t.status === "completed",
    );
  } catch (e) {
    notifyError(e);
  }
});
watch(
  () => route.params.id,
  async (id) => {
    const current = ++version;
    task.value = null;
    if (!id) return;
    loading.value = true;
    try {
      const result = await api<Task>("/research/tasks/" + id);
      if (current === version) task.value = result;
    } catch (e) {
      notifyError(e);
    } finally {
      if (current === version) loading.value = false;
    }
  },
  { immediate: true },
);
async function exportReport(format: string) {
  if (exporting.value || !task.value) return;
  exporting.value = true;
  try {
    if (format === "pdf") ElMessage.info("正在使用报告排版生成 PDF，请稍候");
    await download(
      `/research/tasks/${task.value.id}/report?format=${format}`,
      `ResearchFlow-${task.value.id.slice(0, 8)}.${format === "pdf" ? "pdf" : "md"}`,
    );
    ElMessage.success("报告已导出");
  } catch (e) {
    notifyError(e);
  } finally {
    exporting.value = false;
  }
}
function jump(id: string) {
  document
    .getElementById(id)
    ?.scrollIntoView({ behavior: "smooth", block: "start" });
}
</script>
<template>
  <PageHeading
    eyebrow="EVIDENCE, ORGANIZED"
    title="报告中心"
    description="将分散的发现，组织成清晰、可核验的研究报告。"
    ><template v-if="task?.status === 'completed'"
      ><el-button :disabled="exporting" @click="exportReport('markdown')"
        >Markdown</el-button
      ><el-button
        type="primary"
        :loading="exporting"
        @click="exportReport('pdf')"
        ><Download :size="15" />导出 PDF</el-button
      ></template
    ></PageHeading
  ><el-skeleton v-if="loading" :rows="12" animated />
  <div v-else-if="task?.result?.report" class="report-layout">
    <aside class="report-toc">
      <span class="eyebrow"><List :size="14" />报告目录</span
      ><button
        v-for="heading in toc"
        :key="heading.id"
        :class="{ indent: heading.level === 3 }"
        @click="jump(heading.id)"
      >
        {{ heading.text }}
      </button>
      <div class="toc-divider" />
      <button class="text-button" @click="drawer = true">
        <FileSearch :size="15" />查看完整证据</button
      ><RouterLink :to="'/research/' + task.id" class="text-button"
        >查看执行过程 <ArrowUpRight :size="13"
      /></RouterLink>
    </aside>
    <div class="report-paper">
      <ReportDocument
        :report="payload"
        @citation="
          (number) => {
            selected = number;
            drawer = true;
          }
        "
      />
    </div>
  </div>
  <el-alert
    v-else-if="task"
    title="该任务尚未完成，报告会在工作流结束后出现。"
    type="info"
    :closable="false"
  />
  <div v-else-if="tasks.length" class="report-grid">
    <RouterLink
      v-for="report in tasks"
      :key="report.id"
      :to="'/reports/' + report.id"
      class="report-tile"
      ><div class="report-tile-preview">
        <div class="mini-document">
          <span>RESEARCHFLOW</span><i /><i /><i /><b /><i /><i />
        </div>
        <span class="report-stamp">研究报告</span>
      </div>
      <div class="report-tile-info">
        <span class="eyebrow">RESEARCH BRIEF</span>
        <h3>{{ report.question }}</h3>
        <div>
          <span class="status-pill completed">已完成</span
          ><ArrowUpRight :size="17" />
        </div></div
    ></RouterLink>
  </div>
  <section v-else class="panel friendly-empty tall">
    <FileText :size="45" />
    <h2>让发现，成为值得保存的报告。</h2>
    <p>
      完成研究任务后，报告将出现在这里。<br />支持阅读、核验引用和导出带排版的
      PDF。
    </p>
    <RouterLink to="/research" class="button primary">创建研究任务</RouterLink>
  </section>
  <el-drawer v-model="drawer" title="报告引用证据" size="min(570px, 100vw)">
    <EvidenceSelection
      v-if="task?.result?.evidence_selection"
      :selection="task.result.evidence_selection"
    />
    <SourceList :sources="payload.sources || []" :selected="selected" />
  </el-drawer>
</template>
