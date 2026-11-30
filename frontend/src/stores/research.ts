import { defineStore } from "pinia";
import { ref, computed } from "vue";
import { ElNotification } from "element-plus";
import { api } from "../lib/api";
import { stream } from "../lib/sse";
import type { Task, TaskEvent, Progress } from "../types";
export const useResearch = defineStore("research", () => {
  const tasks = ref<Task[]>([]),
    current = ref<Task | null>(null),
    events = ref<TaskEvent[]>([]),
    connection = ref(""),
    watching = ref(false);
  let controller: AbortController | undefined;
  let version = 0;
  let activeId = "";
  const progress = computed(() =>
    events.value
      .filter((e) => e.kind === "progress")
      .map((e) => e.data as unknown as Progress),
  );
  async function refresh() {
    tasks.value = await api<Task[]>("/research/tasks");
  }
  async function inspect(id: string) {
    const value = await api<Task>("/research/tasks/" + id);
    if (activeId === id) current.value = value;
    return value;
  }
  function stop() {
    activeId = "";
    version++;
    controller?.abort();
    watching.value = false;
    connection.value = "";
  }
  async function watchTask(id: string) {
    stop();
    activeId = id;
    current.value = null;
    const generation = version;
    events.value = [];
    let cursor = 0;
    watching.value = true;
    controller = new AbortController();
    const signal = controller.signal;
    try {
      const loaded = await inspect(id);
      let page: TaskEvent[];
      do {
        page = await api<TaskEvent[]>(
          `/research/tasks/${id}/events?after=${cursor}`,
        );
        if (generation !== version) return;
        events.value.push(...page);
        cursor = page.at(-1)?.id || cursor;
      } while (page.length === 200);
      if (["completed", "failed", "interrupted"].includes(loaded.status)) {
        watching.value = false;
        return;
      }
      for (let attempt = 0; attempt <= 5 && !signal.aborted; attempt++) {
        try {
          connection.value = attempt ? "正在重新连接进度…" : "实时进度已连接";
          let ended = false;
          await stream(
            `/research/tasks/${id}/events/stream?after=${cursor}`,
            undefined,
            (event) => {
              if (generation !== version) return;
              if (event.id && event.id > cursor) {
                cursor = event.id;
                events.value.push({
                  id: event.id,
                  kind: event.kind,
                  data: event.data,
                });
              }
              if (
                event.kind === "progress" &&
                event.data.status === "running" &&
                current.value?.status === "pending"
              )
                current.value.status = "running";
              if (event.kind === "done") {
                ended = true;
                connection.value = "";
                void inspect(id).catch(() => {});
                void refresh().catch(() => {});
                const status = event.data.status;
                ElNotification({
                  title:
                    status === "completed"
                      ? "研究报告已完成"
                      : status === "interrupted"
                        ? "研究计划等待确认"
                        : "研究执行未完成",
                  message:
                    status === "completed"
                      ? "可前往报告中心查看证据与结论。"
                      : status === "interrupted"
                        ? "查看计划后确认，即可继续研究。"
                        : "请查看任务详情，必要时从检查点恢复。",
                  type:
                    status === "completed"
                      ? "success"
                      : status === "failed"
                        ? "error"
                        : "info",
                });
              }
            },
            signal,
          );
          if (ended) break;
        } catch (error) {
          if (signal.aborted) return;
          connection.value =
            "进度连接中断，后台任务仍会继续；正在尝试补读事件。";
          if (attempt === 5) {
            connection.value =
              "自动重连未成功，请点击“重新连接”。后台任务不会被取消。";
            break;
          }
          await new Promise((resolve) =>
            setTimeout(resolve, Math.min(1000 * 2 ** attempt, 15000)),
          );
        }
      }
    } finally {
      if (generation === version) watching.value = false;
    }
  }
  window.addEventListener("rf:unauthorized", () => {
    stop();
    tasks.value = [];
    current.value = null;
    events.value = [];
  });
  return {
    tasks,
    current,
    events,
    progress,
    connection,
    watching,
    refresh,
    inspect,
    watchTask,
    stop,
  };
});
