<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  LayoutDashboard,
  Library,
  MessagesSquare,
  Search,
  Workflow,
  FileText,
  LogOut,
  ArrowUpRight,
  Menu,
  Check,
  Command,
} from "lucide-vue-next";
import { useWorkspace } from "./stores/workspace";
import { post, notifyError, token } from "./lib/api";
const route = useRoute(),
  router = useRouter(),
  ws = useWorkspace(),
  mobile = ref(false);
const links = [
  { to: "/overview", label: "研究概览", icon: LayoutDashboard },
  { to: "/library", label: "文献库", icon: Library },
  { to: "/chat", label: "知识问答", icon: MessagesSquare },
  { to: "/retrieval", label: "检索实验室", icon: Search },
  { to: "/research", label: "研究任务", icon: Workflow },
  { to: "/reports", label: "报告中心", icon: FileText },
];
function unauthorized() {
  ws.clear();
  sessionStorage.removeItem("rf-token");
  sessionStorage.removeItem("token");
  router.replace("/login");
}
async function logout() {
  try {
    await post("/auth/logout");
  } catch {
  } finally {
    unauthorized();
  }
}
onMounted(() => {
  window.addEventListener("rf:unauthorized", unauthorized);
  if (token()) ws.init().catch(notifyError);
});
onUnmounted(() => window.removeEventListener("rf:unauthorized", unauthorized));
</script>
<template>
  <RouterView v-if="route.path === '/login'" />
  <div v-else class="app-shell">
    <div v-if="mobile" class="sidebar-mask" @click="mobile = false" />
    <aside class="sidebar" :class="{ open: mobile }">
      <RouterLink to="/overview" class="brand"
        ><span class="brand-mark"><Workflow :size="23" /></span>
        <div>ResearchFlow<small>让研究有据可循</small></div></RouterLink
      >
      <div class="workspace-label">我的研究空间 <span>PERSONAL</span></div>
      <nav>
        <RouterLink
          v-for="link in links"
          :key="link.to"
          :to="link.to"
          :class="{ selected: route.path.startsWith(link.to) }"
          @click="mobile = false"
          ><component :is="link.icon" :size="18" /><span>{{ link.label }}</span
          ><span v-if="link.to === '/library'" class="nav-count">{{
            ws.documents.length
          }}</span></RouterLink
        >
      </nav>
      <div class="sidebar-note">
        <span class="tiny-label">RESEARCH, WITH CONTEXT</span>
        <p>从一篇论文，<br />到有依据的发现。</p>
        <RouterLink to="/library"
          >添加你的第一份证据 <ArrowUpRight :size="14"
        /></RouterLink>
      </div>
      <div class="account">
        <div class="avatar">
          {{ ws.user?.email?.slice(0, 1).toUpperCase() || "R" }}
        </div>
        <div class="account-info">
          <strong>个人研究空间</strong
          ><small>{{ ws.user?.email || "正在连接…" }}</small>
        </div>
        <button class="icon-button" aria-label="退出登录" @click="logout">
          <LogOut :size="16" />
        </button>
      </div>
    </aside>
    <div class="main-shell">
      <header class="topbar">
        <div class="breadcrumbs">
          <button
            class="icon-button mobile-menu"
            aria-label="打开导航"
            @click="mobile = !mobile"
          >
            <Menu :size="20" /></button
          ><span>工作空间</span><span class="slash">/</span
          ><strong>{{ route.meta.title }}</strong>
        </div>
        <div class="topbar-right">
          <span class="connection"
            ><span class="live-dot active" />{{
              ws.provider === "demo" ? "离线演示模式" : "已连接工作台"
            }}</span
          ><a href="/docs" target="_blank" class="api-link"
            >API 文档 <ArrowUpRight :size="13"
          /></a>
        </div>
      </header>
      <main class="workspace-main"><RouterView /></main>
      <footer class="workspace-footer">
        <span>ResearchFlow · 每个结论，都应有迹可循。</span
        ><span>AI 辅助研究，请核验原始证据</span>
      </footer>
    </div>
  </div>
</template>
