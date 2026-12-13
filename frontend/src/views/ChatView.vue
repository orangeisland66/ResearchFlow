<script setup lang="ts">
import EvidenceSelection from "../components/EvidenceSelection.vue";
import { ref, watch, onUnmounted, nextTick } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  Plus,
  ArrowUp,
  Square,
  MessagesSquare,
  FileSearch,
  SlidersHorizontal,
  Copy,
  PanelRightOpen,
} from "lucide-vue-next";
import { ElMessage, ElRadioButton, ElRadioGroup } from "element-plus";
import { useWorkspace } from "../stores/workspace";
import { api, notifyError } from "../lib/api";
import { stream } from "../lib/sse";
import type { Message, Progress, Source, Diagnostics } from "../types";
import PageHeading from "../components/PageHeading.vue";
import SearchControls from "../components/SearchControls.vue";
import ProgressTimeline from "../components/ProgressTimeline.vue";
import MarkdownContent from "../components/MarkdownContent.vue";
import SourceList from "../components/SourceList.vue";
const ws = useWorkspace(),
  route = useRoute(),
  router = useRouter(),
  messages = ref<Message[]>([]),
  question = ref(""),
  importing = ref(false),
  busy = ref(false),
  loading = ref(false),
  settings = ref(false),
  sources = ref<Source[]>([]),
  events = ref<Progress[]>([]),
  diagnostics = ref<Diagnostics | null>(null),
  drawer = ref(false),
  selected = ref(0),
  bottom = ref<HTMLElement>();
let controller: AbortController | undefined;
let navigation = 0;
let skipHistory = false;
watch(
  () => route.params.id,
  async (id) => {
    const version = ++navigation;
    controller?.abort();
    busy.value = false;
    sources.value = [];
    events.value = [];
    diagnostics.value = null;
    messages.value = [];
    if (!id) return;
    if (skipHistory) {
      skipHistory = false;
      loading.value = false;
      return;
    }
    loading.value = true;
    try {
      const result = await api<Message[]>(`/conversations/${id}/messages`);
      if (version === navigation) messages.value = result;
    } catch (e) {
      notifyError(e);
    } finally {
      if (version === navigation) loading.value = false;
    }
  },
  { immediate: true },
);
onUnmounted(() => controller?.abort());
async function newChat() {
  controller?.abort();
  const c = await ws.createConversation();
  await router.push("/chat/" + c.id);
}
function citation(number: number, items?: Source[]) {
  if (items) sources.value = items;
  selected.value = number;
  drawer.value = true;
}
async function submit(text?: string) {
  if (busy.value) return;
  let generation = navigation;
  const q = (text || question.value).trim();
  if (!q) return;
  try {
    if (!route.params.id) {
      const c = await ws.createConversation(q.slice(0, 50));
      skipHistory = true;
      await router.replace("/chat/" + c.id);
      await nextTick();
    }
    generation = navigation;
    busy.value = true;
    events.value = [];
    sources.value = [];
    diagnostics.value = null;
    question.value = "";
    const assistant: Message = {
      role: "assistant",
      content: "",
      metadata: { sources: [] },
    };
    messages.value.push({ role: "user", content: q }, assistant);
    const index = messages.value.length - 1;
    controller = new AbortController();
    let completed = false;
    let importedIds: string[] = [];
    await stream(
      "/chat/stream",
      {
        ...ws.payload(q),
        conversation_id: route.params.id,
        action: importing.value ? "import_paper" : "ask",
      },
      (event) => {
        if (generation !== navigation) return;
        if (event.kind === "progress") events.value.push(event.data);
        if (event.kind === "paper_imported") {
          importedIds = event.data.papers
            ? event.data.papers.map(
                (paper: { document: { id: string } }) => paper.document.id,
              )
            : [event.data.document.id];
        }
        if (event.kind === "sources") {
          sources.value = event.data;
          messages.value[index].metadata = {
            ...messages.value[index].metadata,
            sources: event.data,
          };
        }
        if (event.kind === "diagnostics") {
          diagnostics.value = event.data;
          messages.value[index].metadata = {
            ...messages.value[index].metadata,
            diagnostics: event.data,
          };
        }
        if (event.kind === "token")
          messages.value[index].content += event.data.text;
        if (event.kind === "done") completed = true;
        if (event.kind === "error") throw Error(event.data.message);
      },
      controller.signal,
    );
    if (!completed) messages.value[index].interrupted = true;
    if (completed && importedIds.length) {
      importing.value = false;
      await ws.loadDocuments();
      if (generation === navigation) {
        ws.selectedIds = [...new Set(importedIds)];
        ElMessage.success("已选择导入的论文，可继续提问");
      }
    }
    await nextTick();
    bottom.value?.scrollIntoView({ behavior: "smooth" });
  } catch (e) {
    if (generation !== navigation) return;
    const last = messages.value[messages.value.length - 1];
    if (last?.role === "assistant") {
      if (e instanceof Error && e.name !== "AbortError") last.error = e.message;
      else last.interrupted = true;
    }
    notifyError(e);
  } finally {
    if (generation === navigation) busy.value = false;
  }
}
async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    ElMessage.success("内容已复制");
  } catch {
    ElMessage.warning("浏览器未允许访问剪贴板");
  }
}
</script>
<template>
  <PageHeading
    eyebrow="ASK WITH EVIDENCE"
    title="知识问答"
    description="围绕你的论文提问，每个回答都能回到来源。"
    ><el-button @click="settings = !settings"
      ><SlidersHorizontal :size="15" />检索设置</el-button
    ><el-button @click="newChat().catch(notifyError)"
      ><Plus :size="15" />新对话</el-button
    ></PageHeading
  >
  <div v-if="settings" class="panel settings-panel"><SearchControls /></div>
  <div class="chat-layout">
    <aside class="conversation-panel">
      <div class="section-title">
        <strong>研究对话</strong
        ><span class="tag">{{ ws.conversations.length }}</span>
      </div>
      <RouterLink
        v-for="c in ws.conversations"
        :key="c.id"
        :to="'/chat/' + c.id"
        :class="{ active: route.params.id === c.id }"
        ><MessagesSquare :size="15" /><span>{{ c.title }}</span></RouterLink
      >
      <p v-if="!ws.conversations.length" class="muted">
        你的研究对话会保存在这里。
      </p>
    </aside>
    <section class="chat-panel">
      <div class="chat-topline">
        <span><span class="live-dot active" />基于你的文献知识库</span
        ><button class="text-button" @click="drawer = true">
          <FileSearch :size="15" />查看证据
          {{ sources.length ? `(${sources.length})` : "" }}
        </button>
      </div>
      <div class="message-scroll">
        <el-skeleton v-if="loading" :rows="6" animated />
        <div v-else-if="!messages.length" class="chat-welcome">
          <span class="welcome-icon"><MessagesSquare :size="28" /></span>
          <h2>今天，你想探索什么？</h2>
          <p>从一个研究问题开始，<br />把回答建立在你上传的论文之上。</p>
          <div class="prompt-grid">
            <button
              v-for="prompt in [
                '这篇论文的核心创新是什么？',
                '研究方法有哪些局限？',
                '对比这些论文的方法与实验结果',
                '/search 视觉语言导航',
              ]"
              :key="prompt"
              @click="question = prompt"
            >
              {{ prompt }} <ArrowUp :size="14" />
            </button>
          </div>
        </div>
        <article
          v-for="(message, index) in messages"
          :key="index"
          class="message"
          :class="message.role"
        >
          <div class="message-avatar">
            {{ message.role === "user" ? "我" : "R" }}
          </div>
          <div class="message-content">
            <div class="message-label">
              {{ message.role === "user" ? "你" : "ResearchFlow"
              }}<span v-if="message.role === 'assistant'">基于文献证据</span>
            </div>
            <MarkdownContent
              :source-count="message.metadata?.sources?.length || 0"
              :text="message.content || (busy ? '正在处理请求…' : '回答未完成')"
              @citation="
                (number) => citation(number, message.metadata?.sources)
              "
            />
            <p v-if="message.error" class="inline-warning" role="alert">
              {{ message.error }}
            </p>
            <p v-else-if="message.interrupted" class="inline-warning">
              回答已停止或连接中断；未完成的回答不会写入历史，不会自动重新调用模型。
            </p>
            <div
              v-if="message.role === 'assistant' && message.content"
              class="message-actions"
            >
              <button class="text-button" @click="copy(message.content)">
                <Copy :size="13" />复制</button
              ><button
                v-if="message.metadata?.sources?.length"
                class="text-button"
                @click="
                  sources = message.metadata.sources;
                  drawer = true;
                "
              >
                {{ message.metadata.sources.length }} 条引用证据
              </button>
            </div>
          </div>
        </article>
        <ProgressTimeline :events="events" :active="busy" />
        <div ref="bottom" />
      </div>
      <div class="composer">
        <ElRadioGroup
          v-model="importing"
          class="composer-mode"
          size="small"
          :disabled="busy"
          aria-label="聊天操作"
        >
          <ElRadioButton :value="false">知识问答</ElRadioButton>
          <ElRadioButton :value="true">导入论文</ElRadioButton>
        </ElRadioGroup>
        <el-input
          v-model="question"
          type="textarea"
          :autosize="{ minRows: 2, maxRows: 6 }"
          :placeholder="
            importing ? '输入论文标题、arXiv 编号或链接…' : '提出你的研究问题…'
          "
          :disabled="busy"
          @keydown.ctrl.enter.prevent="submit()"
        />
        <div class="composer-footer">
          <span v-if="importing"
            >arXiv · 每次导入一篇 <small>Ctrl + Enter 发送</small></span
          >
          <span v-else
            >{{ ws.options.mode.toUpperCase() }} ·
            {{
              ws.selectedIds.length
                ? ws.selectedIds.length + " 篇文献"
                : "全部已索引文献"
            }}
            <small>Ctrl + Enter 发送</small></span
          ><button
            v-if="busy"
            class="send-button stop"
            aria-label="停止回答"
            @click="controller?.abort()"
          >
            <Square :size="15" /></button
          ><button
            v-else
            class="send-button"
            :aria-label="importing ? '导入论文' : '发送问题'"
            :disabled="!question.trim()"
            @click="submit()"
          >
            <ArrowUp :size="20" />
          </button>
        </div>
      </div>
      <p class="composer-note">AI 可能出错。重要结论请通过引用核验原文。</p>
    </section>
  </div>
  <el-drawer v-model="drawer" title="证据与检索过程" size="min(570px, 100vw)"
    ><div v-if="diagnostics" class="diagnostics-summary">
      <EvidenceSelection
        v-if="diagnostics.selection"
        :selection="diagnostics.selection"
      />
      <p v-if="diagnostics.context">
        模型输入 {{ diagnostics.context.input_characters }} /
        {{ diagnostics.context.limit }} 字符 · 使用
        {{ diagnostics.context.history_messages }} 条历史消息（字符数不等于
        Token 数）
      </p>
      <span class="eyebrow">ACTUAL QUERIES</span>
      <p v-for="query in diagnostics.queries" :key="query">{{ query }}</p>
      <el-alert
        v-if="diagnostics.message"
        :title="diagnostics.message"
        type="info"
        :closable="false"
      />
      <p
        v-for="warning in diagnostics.warnings"
        :key="warning"
        class="inline-warning"
      >
        {{ warning }}
      </p>
    </div>
    <SourceList :sources="sources" :selected="selected"
  /></el-drawer>
</template>
