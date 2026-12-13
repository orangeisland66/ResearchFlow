<script setup lang="ts">
import { ref, watchEffect } from "vue";
import { authenticatedBlob } from "../lib/api";
import type { Source } from "../types";

const props = defineProps<{ source: Source }>();
const url = ref("");
const open = ref(false);
const error = ref(false);
watchEffect((cleanup) => {
  const { document_id, crop_id } = props.source;
  const controller = new AbortController();
  let objectUrl = "";
  url.value = "";
  error.value = false;
  if (!document_id || !crop_id) return;
  cleanup(() => {
    controller.abort();
    if (objectUrl) URL.revokeObjectURL(objectUrl);
  });
  authenticatedBlob(
    `/documents/${document_id}/chunks/${crop_id}/crop`,
    controller.signal,
  )
    .then((blob) => {
      if (!controller.signal.aborted) {
        objectUrl = URL.createObjectURL(blob);
        url.value = objectUrl;
      }
    })
    .catch(() => {
      if (!controller.signal.aborted) error.value = true;
    });
});
</script>

<template>
  <button
    v-if="url"
    type="button"
    class="crop-thumbnail"
    aria-label="查看原图裁剪"
    @click="open = true"
  >
    <img :src="url" :alt="source.evidence_label || '图表裁剪'" />
  </button>
  <p v-else-if="error" class="extraction-note">裁剪图不可用，可查看原 PDF。</p>
  <el-dialog
    v-if="open"
    v-model="open"
    :title="source.evidence_label || '图表裁剪'"
    width="min(90vw, 880px)"
    append-to-body
  >
    <img
      class="crop-full"
      :src="url"
      :alt="source.caption || source.evidence_label || '图表裁剪'"
    />
  </el-dialog>
</template>

<style scoped>
.crop-thumbnail {
  display: block;
  padding: 0;
  margin-block: 0.65rem;
  background: white;
  border: 1px solid #cbd5e1;
  border-radius: 0.4rem;
  cursor: zoom-in;
}
.crop-thumbnail img {
  display: block;
  max-width: min(100%, 24rem);
  max-height: 9rem;
  object-fit: contain;
}
.crop-full {
  display: block;
  max-width: 100%;
  margin: auto;
}
</style>
