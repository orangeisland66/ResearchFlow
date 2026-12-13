import { defineStore } from "pinia";
import { ref, reactive } from "vue";
import { api, post } from "../lib/api";
import type { Conversation, Document, Mode } from "../types";
export const useWorkspace = defineStore("workspace", () => {
  const user = ref<{ id: string; email: string } | null>(null),
    documents = ref<Document[]>([]),
    conversations = ref<Conversation[]>([]);
  const selectedIds = ref<string[]>([]),
    provider = ref("");
  const options = reactive({
    mode: "hybrid" as Mode,
    top_k: 10,
    top_k_mode: "auto" as "auto" | "fixed",
    rerank: true,
    rerank_candidates: 20,
    expand_query: true,
  });
  async function loadDocuments() {
    const result: Document[] = [];
    for (let offset = 0; ; offset += 100) {
      const page = await api<Document[]>(
        `/documents?offset=${offset}&limit=100`,
      );
      result.push(...page);
      if (page.length < 100) break;
    }
    documents.value = result;
    selectedIds.value = selectedIds.value.filter((id) =>
      result.some((d) => d.id === id),
    );
  }
  async function loadConversations() {
    conversations.value = await api<Conversation[]>("/conversations");
  }
  async function init() {
    user.value = await api("/auth/me");
    await Promise.all([
      loadDocuments(),
      loadConversations(),
      fetch("/health")
        .then((r) => r.json())
        .then((data) => {
          provider.value = data.llm_provider;
        })
        .catch(() => {}),
    ]);
  }
  async function createConversation(title = "新的研究对话") {
    const c = await post<Conversation>("/conversations", { title });
    conversations.value.unshift(c);
    return c;
  }
  function payload(question: string) {
    return {
      question,
      ...options,
      document_ids: selectedIds.value.length
        ? [...selectedIds.value]
        : undefined,
    };
  }
  function clear() {
    user.value = null;
    documents.value = [];
    conversations.value = [];
    selectedIds.value = [];
  }
  return {
    provider,
    user,
    documents,
    conversations,
    selectedIds,
    options,
    init,
    loadDocuments,
    loadConversations,
    createConversation,
    payload,
    clear,
  };
});
