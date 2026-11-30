import { createApp, ref, nextTick, h } from "vue";
import ReportDocument from "./components/ReportDocument.vue";
import "katex/dist/katex.min.css";
import "./report.css";
import type { ReportPayload } from "./types";
const report = ref<ReportPayload>({ markdown: "" });
createApp({
  setup: () => () =>
    h(ReportDocument, { report: report.value, printing: true }),
}).mount("#app");
declare global {
  interface Window {
    renderReport: (value: ReportPayload) => Promise<void>;
    reportReady: boolean;
  }
}
window.renderReport = async (value) => {
  report.value = value;
  await nextTick();
  await document.fonts.ready;
  window.reportReady = true;
};
