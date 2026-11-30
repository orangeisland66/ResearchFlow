import { createRouter, createWebHistory } from "vue-router";
import { token } from "./lib/api";
const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: "/login",
      component: () => import("./views/LoginView.vue"),
      meta: { title: "欢迎" },
    },
    { path: "/", redirect: "/overview" },
    {
      path: "/overview",
      component: () => import("./views/OverviewView.vue"),
      meta: { title: "研究概览" },
    },
    {
      path: "/library",
      component: () => import("./views/LibraryView.vue"),
      meta: { title: "文献库" },
    },
    {
      path: "/chat/:id?",
      component: () => import("./views/ChatView.vue"),
      meta: { title: "知识问答" },
    },
    {
      path: "/retrieval",
      component: () => import("./views/RetrievalView.vue"),
      meta: { title: "检索实验室" },
    },
    {
      path: "/research/:id?",
      component: () => import("./views/ResearchView.vue"),
      meta: { title: "研究任务" },
    },
    {
      path: "/reports/:id?",
      component: () => import("./views/ReportsView.vue"),
      meta: { title: "报告中心" },
    },
    { path: "/:pathMatch(.*)*", redirect: "/overview" },
  ],
});
router.beforeEach((to) => {
  if (to.path != "/login" && !token()) return "/login";
  if (to.path === "/login" && token()) return "/overview";
});
router.afterEach((to) => {
  document.title = `${to.meta.title || "工作台"} · ResearchFlow`;
});
export default router;
