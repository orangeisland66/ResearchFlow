<script setup lang="ts">
import { pageRange } from "../lib/pages";
import { computed, nextTick, ref, watch } from "vue";
import MarkdownContent from "./MarkdownContent.vue";
import type { ReportPayload } from "../types";
const props = defineProps<{ report: ReportPayload; printing?: boolean }>();
const emit = defineEmits<{ citation: [number] }>();
const root = ref<HTMLElement>();
const body = computed(() => props.report.markdown.replace(/^# [^\n]+\n/, ""));
watch(
  () => props.report.markdown,
  async () => {
    await nextTick();
    root.value?.querySelectorAll("h1,h2,h3").forEach((el, index) => {
      el.id = `heading-${index}`;
    });
  },
  { immediate: true },
);
</script>
<template>
  <article ref="root" class="report-document">
    <header class="report-cover">
      <div class="report-brand">RESEARCHFLOW <span>RESEARCH BRIEF</span></div>
      <div class="report-type">循证研究报告</div>
      <h1>{{ report.title || "研究报告" }}</h1>
      <div class="report-meta">
        <span>{{
          report.created_at
            ? new Date(report.created_at).toLocaleDateString("zh-CN")
            : "研究工作台"
        }}</span><span
          >{{
            new Set(
              (report.sources || []).map((s) => s.document_id || s.filename),
            ).size
          }}
          篇来源文献</span
        ><span>基于检索证据生成</span>
      </div>
    </header>
    <MarkdownContent
      :text="body"
      :source-count="report.sources?.length || 0"
      @citation="(number) => emit('citation', number)"
    />
    <section v-if="report.sources?.length" class="report-source-index">
      <h2>证据索引</h2>
      <div
        v-for="(source, index) in report.sources"
        :key="source.chunk_id"
        class="report-reference"
      >
        <b>[{{ index + 1 }}]</b>
        <div>
          <strong>{{ source.filename }}</strong><span
            >{{
              source.page
                ? "第 " + pageRange(source.page, source.page_end) + " 页"
                : "外部摘要"
            }}
            · {{ source.content.slice(0, 180)
            }}{{ source.content.length > 180 ? "…" : "" }}</span
          >
        </div>
      </div>
    </section>
    <footer class="report-disclaimer">
      ResearchFlow ·
      此报告辅助文献研读。生成内容及引用需要结合论文原文核验，不构成实验验证。
    </footer>
  </article>
</template>
