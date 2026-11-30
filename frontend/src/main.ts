import { createApp, type Component } from "vue";
import { createPinia } from "pinia";
import {
  ElButton,
  ElInput,
  ElSelect,
  ElOption,
  ElSwitch,
  ElTooltip,
  ElInputNumber,
  ElProgress,
  ElEmpty,
  ElDrawer,
  ElDialog,
  ElCheckbox,
  ElAlert,
  ElSkeleton,
} from "element-plus";
import "element-plus/dist/index.css";
import "katex/dist/katex.min.css";
import "./styles.css";
import "./report.css";
import App from "./App.vue";
import router from "./router";
// 显式注册使用到的组件，避免把整套组件库注册进应用。
const app = createApp(App).use(createPinia()).use(router);
const components = {
  ElButton,
  ElInput,
  ElSelect,
  ElOption,
  ElSwitch,
  ElTooltip,
  ElInputNumber,
  ElProgress,
  ElEmpty,
  ElDrawer,
  ElDialog,
  ElCheckbox,
  ElAlert,
  ElSkeleton,
};
for (const [name, component] of Object.entries(components))
  app.component(name, component as Component);
app.mount("#app");
