<script setup lang="ts">
import EvidenceSelection from "../components/EvidenceSelection.vue";
import { ref, watch, onMounted, computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  Plus,
  Workflow,
  ArrowRight,
  RefreshCw,
  FileText,
  CheckCircle2,
} from "lucide-vue-next";
import { ElMessage } from "element-plus";
import { useResearch } from "../stores/research";
import { useWorkspace } from "../stores/workspace";
import { post, notifyError } from "../lib/api";
import PageHeading from "../components/PageHeading.vue";
import SearchControls from "../components/SearchControls.vue";
import ProgressTimeline from "../components/ProgressTimeline.vue";
const research = useResearch(),
  ws = useWorkspace(),
  route = useRoute(),
  router = useRouter(),
  question = ref(""),
  approval = ref(true),
  busy = ref(false),
  showCreate = ref(false);
const expansion = computed(
  () =>
    research.current?.state?.query_expansion ||
    ([...research.events]
      .reverse()
      .find((event) => event.kind === "progress" && event.data.expansion)?.data
      .expansion as
      | {
          queries: string[];
          warnings: string[];
          model_calls: number;
          elapsed_ms: number;
        }
      | undefined),
);
const labels: Record<string, string> = {
  completed: "已完成",
  running: "执行中",
  pending: "等待执行",
  interrupted: "等待确认",
  failed: "执行失败",
};
onMounted(() => research.refresh().catch(notifyError));
watch(
  () => route.params.id,
  (id) => {
    if (id) research.watchTask(String(id)).catch(notifyError);
  },
  { immediate: true },
);
async function create() {
  if (!question.value.trim() || busy.value) return;
  busy.value = true;
  try {
    const conversation = await ws.createConversation(
      question.value.slice(0, 50),
    );
    const result = await post("/research/tasks", {
      ...ws.payload(question.value),
      conversation_id: conversation.id,
      require_approval: approval.value,
    });
    showCreate.value = false;
    question.value = "";
    await research.refresh();
    await router.push("/research/" + result.task_id);
  } catch (e) {
    notifyError(e);
  } finally {
    busy.value = false;
  }
}
async function resume() {
  const id = research.current?.id;
  if (!id || busy.value) return;
  busy.value = true;
  try {
    await post(`/research/tasks/${id}/resume`);
    ElMessage.success("已提交恢复请求");
    research.watchTask(id).catch(notifyError);
    await research.refresh();
  } catch (e) {
    notifyError(e);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <PageHeading
    eyebrow="FROM QUESTION TO FINDINGS"
    title="研究任务"
    description="把复杂问题交给可追溯的工作流，关注计划、证据与结论。"
    ><el-button @click="research.refresh().catch(notifyError)"
      ><RefreshCw :size="15" />刷新</el-button
    ><el-button type="primary" @click="showCreate = true"
      ><Plus :size="15" />创建研究任务</el-button
    ></PageHeading
  >
  <div class="task-layout">
    <section class="panel task-list">
      <div class="section-title">
        <h2>任务记录</h2>
        <span class="tag">{{ research.tasks.length }}</span>
      </div>
      <RouterLink
        v-for="task in research.tasks"
        :key="task.id"
        :to="'/research/' + task.id"
        class="task-item"
        :class="{ active: route.params.id === task.id }"
        ><div>
          <Workflow :size="16" /><span
            class="status-pill"
            :class="task.status"
            >{{ labels[task.status] }}</span
          >
        </div>
        <strong>{{ task.question }}</strong><small
          >查看工作流 <ArrowRight :size="12" /></small></RouterLink
      ><el-empty
        v-if="!research.tasks.length"
        description="尚无研究任务"
        :image-size="70"
      />
    </section>
    <section class="panel task-detail">
      <template v-if="research.current && route.params.id"
        ><div class="section-title">
          <span class="eyebrow">RESEARCH WORKFLOW</span
          ><span class="status-pill" :class="research.current.status">{{
            labels[research.current.status]
          }}</span>
        </div>
        <h2 class="task-question">{{ research.current.question }}</h2>
        <div class="task-metadata">
          <span v-if="research.current.created_at"
            >创建于
            {{
              new Date(research.current.created_at).toLocaleString("zh-CN")
            }}</span
          ><span>已执行 {{ research.current.attempts ?? 0 }} 次</span>
        </div>
        <div v-if="research.current.state?.plan" class="plan-box">
          <h3>研究计划</h3>
          <ol>
            <li v-for="step in research.current.state.plan.steps" :key="step">
              {{ step }}
            </li>
          </ol>
        </div>
        <el-alert
          v-if="research.current.status === 'interrupted'"
          title="工作流已在检查点暂停。请确认上述计划后继续。"
          type="info"
          :closable="false"
          show-icon
        /><el-alert
          v-if="research.current.error"
          :title="research.current.error"
          type="error"
          :closable="false"
          show-icon
        />
        <div class="task-buttons">
          <el-button
            v-if="
              ['interrupted', 'failed', 'pending'].includes(
                research.current.status,
              )
            "
            type="primary"
            :loading="busy"
            @click="resume"
            ><CheckCircle2 :size="15" />{{
              research.current.status === "interrupted"
                ? "确认计划并继续"
                : "从检查点重试"
            }}</el-button
          ><RouterLink
            v-if="research.current.status === 'completed'"
            :to="'/reports/' + research.current.id"
            class="button primary"
            ><FileText :size="15" />阅读研究报告</RouterLink
          ><el-button
            v-if="
              ['running', 'pending'].includes(research.current.status) &&
              !research.watching
            "
            @click="research.watchTask(research.current!.id).catch(notifyError)"
            ><RefreshCw :size="14" />重新连接</el-button
          >
        </div>
        <div v-if="expansion" class="plan-box">
          <h3>实际检索查询</h3>
          <div class="query-chips">
            <span v-for="query in expansion.queries" :key="query">{{
              query
            }}</span>
          </div>
          <p class="muted">
            扩展调用 {{ expansion.model_calls }} 次 ·
            {{ expansion.elapsed_ms }} ms
          </p>
          <p
            v-for="warning in expansion.warnings"
            :key="warning"
            class="inline-warning"
          >
            {{ warning }}
          </p>
        </div>
        <EvidenceSelection
          v-if="research.current.state?.evidence_selection"
          :selection="research.current.state.evidence_selection"
        />
        <ProgressTimeline
          :events="research.progress"
          :active="research.watching"
        />
        <p v-if="research.connection" class="muted connection-message">
          {{ research.connection }}
        </p>
        <p class="subtle-note">
          切换页面不会取消后台研究。执行成功并不代表结论已经获得独立实验验证。
        </p></template
      >
      <div v-else class="friendly-empty tall">
        <Workflow :size="42" />
        <h2>让研究，有条理地发生。</h2>
        <p>
          创建一个任务，先审阅研究计划，<br />再跟踪检索、分析、核验和报告生成的每个阶段。
        </p>
        <el-button type="primary" @click="showCreate = true"
          >创建第一个研究任务 <ArrowRight :size="15"
        /></el-button>
      </div>
    </section>
  </div>
  <el-dialog v-model="showCreate" title="创建研究任务" width="min(720px, 94vw)"
    ><p class="muted">描述你的研究目标，工作流将基于所选论文组织证据。</p>
    <label class="field-label">研究问题</label
    ><el-input
      v-model="question"
      type="textarea"
      :rows="4"
      placeholder="例如：比较这些论文在医学影像重建中的方法、实验设置和局限"
    />
    <div class="dialog-controls"><SearchControls /></div>
    <label class="checkbox-label"
      ><el-checkbox v-model="approval" />计划完成后，等待我确认再继续</label
    ><template #footer
      ><el-button @click="showCreate = false">取消</el-button
      ><el-button
        type="primary"
        :loading="busy"
        :disabled="!question.trim()"
        @click="create"
        >开始规划</el-button
      ></template
    ></el-dialog
  >
</template>
