<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { Workflow, ArrowRight, Check } from "lucide-vue-next";
import { post, notifyError } from "../lib/api";
import { useWorkspace } from "../stores/workspace";
const email = ref(""),
  password = ref(""),
  register = ref(false),
  busy = ref(false),
  router = useRouter(),
  ws = useWorkspace();
async function submit() {
  if (busy.value) return;
  busy.value = true;
  try {
    const result = await post(
      "/auth/" + (register.value ? "register" : "login"),
      { email: email.value, password: password.value },
    );
    sessionStorage.setItem("rf-token", result.access_token);
    await ws.init();
    router.push("/overview");
  } catch (e) {
    notifyError(e);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <div class="login-page">
    <div class="login-story">
      <div class="brand">
        <span class="brand-mark"><Workflow /></span>ResearchFlow
      </div>
      <div>
        <span class="eyebrow">YOUR RESEARCH, CONNECTED</span>
        <h1>让阅读成为洞见，<br />让发现有据可循。</h1>
        <p>在同一个空间管理论文、追踪证据，<br />与 AI 一起组织下一次研究。</p>
        <div class="login-features">
          <span><Check :size="16" />私有文献知识库</span
          ><span><Check :size="16" />可追溯的引用问答</span
          ><span><Check :size="16" />结构化研究报告</span>
        </div>
      </div>
      <span class="tiny-label">BUILT FOR CURIOUS MINDS.</span>
    </div>
    <div class="login-panel">
      <form class="login-form" @submit.prevent="submit">
        <span class="eyebrow">WELCOME TO RESEARCHFLOW</span>
        <h2>{{ register ? "创建研究空间" : "欢迎回来" }}</h2>
        <p>
          {{
            register
              ? "从第一篇论文开始，连接你的研究。"
              : "登录，继续你的文献研究。"
          }}
        </p>
        <label>邮箱地址</label
        ><el-input
          v-model="email"
          type="email"
          placeholder="researcher@example.com"
          size="large"
          required
          autocomplete="email"
        /><label>密码</label
        ><el-input
          v-model="password"
          type="password"
          placeholder="至少 10 位字符"
          size="large"
          show-password
          required
          minlength="10"
          :autocomplete="register ? 'new-password' : 'current-password'"
        /><el-button
          type="primary"
          size="large"
          native-type="submit"
          :loading="busy"
          class="full-width"
          >{{ register ? "创建空间" : "登录工作台" }} <ArrowRight :size="16"
        /></el-button>
        <div class="login-switch">
          {{ register ? "已有账号？" : "还没有账号？"
          }}<button
            type="button"
            class="text-button"
            @click="register = !register"
          >
            {{ register ? "去登录" : "创建账号" }}
          </button>
        </div>
        <p class="login-footnote">
          文献与研究记录仅对当前账号可见。<br />AI 生成内容需要结合原文判断。
        </p>
      </form>
    </div>
  </div>
</template>
