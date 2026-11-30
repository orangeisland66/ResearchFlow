<script setup lang="ts">
import { ref, computed, onMounted } from "vue";
import {
  Upload,
  Search,
  FileText,
  ExternalLink,
  Trash2,
  RefreshCw,
  ChevronRight,
} from "lucide-vue-next";
import { ElMessage, ElMessageBox } from "element-plus";
import { useWorkspace } from "../stores/workspace";
import { api, upload, post, openDocument, notifyError } from "../lib/api";
import PageHeading from "../components/PageHeading.vue";
import type { Document } from "../types";
const ws = useWorkspace(),
  query = ref(""),
  filter = ref("all"),
  uploading = ref(false),
  percent = ref(0),
  input = ref<HTMLInputElement>(),
  detail = ref<Document | null>(null),
  chunks = ref<any[]>([]),
  loading = ref(false),
  mutating = ref<string | null>(null);
const documents = computed(() =>
  ws.documents.filter(
    (d) =>
      d.filename.toLowerCase().includes(query.value.toLowerCase()) &&
      (filter.value === "all" || d.status === filter.value),
  ),
);
const status: Record<string, string> = {
  completed: "已索引",
  processing: "处理中",
  pending: "等待处理",
  failed: "处理失败",
};
onMounted(() => ws.loadDocuments().catch(notifyError));
async function add(file?: File) {
  if (!file || uploading.value) return;
  if (file.size > 20 * 1024 * 1024) {
    ElMessage.warning("文件不能超过 20 MB");
    return;
  }
  uploading.value = true;
  percent.value = 0;
  try {
    await upload(file, (v) => (percent.value = v));
    ElMessage.success("论文已加入文献库");
  } catch (e) {
    notifyError(e);
  } finally {
    await ws.loadDocuments().catch(notifyError);
    uploading.value = false;
    if (input.value) input.value.value = "";
  }
}
async function inspect(doc: Document) {
  detail.value = doc;
  chunks.value = [];
  loading.value = true;
  try {
    chunks.value = await api(`/documents/${doc.id}/chunks`);
  } catch (e) {
    notifyError(e);
  } finally {
    loading.value = false;
  }
}
async function remove(doc: Document) {
  try {
    await ElMessageBox.confirm(
      `确定删除「${doc.filename}」及其索引？`,
      "删除文献",
      { type: "warning", confirmButtonText: "删除", cancelButtonText: "保留" },
    );
    mutating.value = doc.id;
    await api("/documents/" + doc.id, { method: "DELETE" });
    await ws.loadDocuments();
    ElMessage.success("文献已删除");
  } catch (e) {
    if (e !== "cancel" && e !== "close") notifyError(e);
  } finally {
    mutating.value = null;
  }
}
async function reindex(doc: Document) {
  mutating.value = doc.id;
  try {
    await post(`/documents/${doc.id}/reindex`);
    await ws.loadDocuments();
    ElMessage.success("索引已更新");
  } catch (e) {
    notifyError(e);
  } finally {
    mutating.value = null;
  }
}
</script>
<template>
  <PageHeading
    eyebrow="YOUR KNOWLEDGE FOUNDATION"
    title="文献库"
    description="研究从可靠的资料开始。让每一篇论文成为可检索的证据。"
    ><span class="tag">{{ ws.documents.length }} 篇文献</span></PageHeading
  ><input
    ref="input"
    type="file"
    accept=".pdf,application/pdf"
    hidden
    @change="add(($event.target as HTMLInputElement).files?.[0])"
  />
  <section
    class="upload-zone"
    :class="{ uploading }"
    @dragover.prevent
    @drop.prevent="add($event.dataTransfer?.files[0])"
  >
    <div class="upload-icon"><Upload :size="23" /></div>
    <div>
      <h3>
        {{
          uploading
            ? percent < 100
              ? "正在上传论文"
              : "文件已发送，等待解析与索引完成"
            : "把下一篇发现，加入你的文献库"
        }}
      </h3>
      <p>
        {{
          uploading
            ? "请保持页面打开，解析和模型准备阶段可能需要一些时间。"
            : "拖拽 PDF 到这里，或点击上传。支持文本 PDF，单文件最大 20 MB。"
        }}
      </p>
      <el-progress
        v-if="uploading"
        :percentage="percent"
        :indeterminate="percent === 100"
        :show-text="percent < 100"
        :stroke-width="4"
      />
    </div>
    <el-button type="primary" :loading="uploading" @click="input?.click()"
      ><Upload :size="15" />选择论文</el-button
    >
  </section>
  <section class="panel document-panel">
    <div class="table-toolbar">
      <div class="filter-tabs">
        <button :class="{ active: filter === 'all' }" @click="filter = 'all'">
          全部文献</button
        ><button
          :class="{ active: filter === 'completed' }"
          @click="filter = 'completed'"
        >
          已索引</button
        ><button
          :class="{ active: filter === 'failed' }"
          @click="filter = 'failed'"
        >
          需关注
        </button>
      </div>
      <el-input
        v-model="query"
        placeholder="搜索文献名称"
        clearable
        class="table-search"
        ><template #prefix><Search :size="15" /></template
      ></el-input>
    </div>
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>文献名称</th>
            <th>索引状态</th>
            <th>片段</th>
            <th>添加时间</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="doc in documents" :key="doc.id">
            <td>
              <button class="document-title" @click="inspect(doc)">
                <span class="pdf-icon"
                  ><FileText :size="21" /><small>PDF</small></span
                ><span
                  >{{ doc.filename
                  }}<small>{{ doc.error || "私有文献 · PDF" }}</small></span
                >
              </button>
            </td>
            <td>
              <span class="status-pill" :class="doc.status">{{
                status[doc.status] || doc.status
              }}</span>
            </td>
            <td>{{ doc.chunk_count }}</td>
            <td class="muted">
              {{ new Date(doc.created_at).toLocaleDateString("zh-CN") }}
            </td>
            <td>
              <div class="row-actions">
                <button
                  class="icon-button"
                  title="查看原文"
                  aria-label="查看原文"
                  @click="openDocument(doc.id).catch(notifyError)"
                >
                  <ExternalLink :size="16" /></button
                ><button
                  class="icon-button"
                  title="重建索引"
                  aria-label="重建索引"
                  :disabled="mutating === doc.id"
                  @click="reindex(doc)"
                >
                  <RefreshCw
                    :size="16"
                    :class="{ spin: mutating === doc.id }"
                  /></button
                ><button
                  class="icon-button danger"
                  title="删除文献"
                  aria-label="删除文献"
                  :disabled="mutating === doc.id"
                  @click="remove(doc)"
                >
                  <Trash2 :size="16" />
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <el-empty
      v-if="!documents.length"
      :description="
        query ? '没有找到匹配的文献' : '添加第一篇论文，开始构建你的知识库'
      "
      :image-size="90"
    />
    <div class="table-footer">
      {{ documents.length }} 篇文献<span
        >扫描件请先 OCR · 表格和公式建议结合原文核验</span
      >
    </div>
  </section>
  <el-drawer
    :model-value="!!detail"
    @close="detail = null"
    title="文献片段"
    size="min(620px, 100vw)"
    ><template v-if="detail"
      ><h3>{{ detail.filename }}</h3>
      <p class="muted">共 {{ detail.chunk_count }} 个片段 · 展示前 50 个</p>
      <el-skeleton v-if="loading" :rows="5" animated />
      <article v-for="chunk in chunks" :key="chunk.id" class="chunk-card">
        <span class="tag"
          >片段 {{ chunk.chunk_index + 1 }} · 第
          {{ chunk.metadata.page }} 页</span
        >
        <p>{{ chunk.content }}</p>
      </article></template
    ></el-drawer
  >
</template>
