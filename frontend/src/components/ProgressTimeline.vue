<script setup lang="ts">
import { computed, ref, watch, onMounted, onUnmounted } from "vue";
import { Check, Loader2, AlertCircle, Clock } from "lucide-vue-next";
import type { Progress } from "../types";
const props = defineProps<{ events: Progress[]; active?: boolean }>();
const ticks = ref(0);
let timer: ReturnType<typeof setInterval>;
watch(
  () => props.active,
  (value) => {
    if (value) ticks.value = 0;
  },
);
onMounted(() => {
  timer = setInterval(() => {
    if (props.active) ticks.value++;
  }, 1000);
});
onUnmounted(() => clearInterval(timer));
const stages = computed(() => {
  const map = new Map<string, Progress>();
  for (const event of props.events)
    map.set((event.mode || "") + ":" + event.stage, event);
  return [...map.values()];
});
</script>
<template>
  <div v-if="stages.length" class="progress-panel" aria-live="polite">
    <div class="progress-title">
      <span class="live-dot" :class="{ active }" />{{
        active ? "工作流正在运行" : "运行记录"
      }}<span class="muted">{{ stages.length }} 个阶段</span>
    </div>
    <div class="progress-steps">
      <div
        v-for="(stage, index) in stages"
        :key="index"
        class="progress-step"
        :class="stage.status"
      >
        <Check v-if="stage.status === 'completed'" :size="14" /><AlertCircle
          v-else-if="stage.status === 'failed'"
          :size="14"
        /><Loader2
          v-else-if="active && stage.status !== 'waiting'"
          :size="14"
          class="spin"
        /><Clock v-else :size="14" /><span
          >{{ stage.mode ? stage.mode.toUpperCase() + " · " : ""
          }}{{ stage.message }}</span
        ><small v-if="stage.completed !== undefined" class="progress-count"
          >数量 {{ stage.completed
          }}{{ stage.total !== undefined ? " / " + stage.total : "" }}</small
        ><small v-if="stage.duration_ms !== undefined"
          >耗时 {{ (stage.duration_ms / 1000).toFixed(1) }} 秒</small
        >
      </div>
    </div>
    <div v-if="active" class="progress-foot">
      正在处理，请稍候 · 已等待 {{ ticks }}s<span class="loading-dots">…</span>
      阶段进度不等同于完成百分比。
    </div>
  </div>
</template>
