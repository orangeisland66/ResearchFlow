<script setup lang="ts">
import { computed } from "vue";
import { renderMarkdown } from "../lib/markdown";
const props = defineProps<{ text: string; sourceCount?: number }>();
const emit = defineEmits<{ citation: [number] }>();
const html = computed(() => renderMarkdown(props.text, props.sourceCount ?? 0));
function click(event: MouseEvent) {
  const el = (event.target as HTMLElement).closest(
    "[data-citation]",
  ) as HTMLElement | null;
  if (el) {
    event.preventDefault();
    event.stopPropagation();
    emit("citation", Number(el.dataset.citation));
  }
}
</script>
<template>
  <div class="markdown-body" v-html="html" @click="click"></div>
</template>
