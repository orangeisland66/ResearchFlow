<script setup lang="ts">
import { useWorkspace } from "../stores/workspace";
const ws = useWorkspace();
</script>
<template>
  <div class="search-controls">
    <div>
      <label>检索范围</label
      ><el-select
        v-model="ws.selectedIds"
        multiple
        collapse-tags
        clearable
        placeholder="全部已索引文档"
        style="width: 100%"
        ><el-option
          v-for="doc in ws.documents.filter((d) => d.status === 'completed')"
          :key="doc.id"
          :label="doc.filename"
          :value="doc.id"
      /></el-select>
    </div>
    <div>
      <label>检索策略</label
      ><el-select v-model="ws.options.mode" style="width: 100%"
        ><el-option label="Hybrid · 混合检索" value="hybrid" /><el-option
          label="Dense · 语义检索"
          value="dense" /><el-option label="BM25 · 关键词匹配" value="bm25"
      /></el-select>
    </div>
    <div>
      <label>证据选择</label>
      <el-select
        v-model="ws.options.top_k_mode"
        style="width: 100%"
        aria-label="证据选择"
      >
        <el-option label="动态 Top-K" value="auto" />
        <el-option label="固定 Top-K" value="fixed" />
      </el-select>
    </div>
    <div class="control-small">
      <label>{{
        ws.options.top_k_mode === "auto" ? "证据预算" : "召回条数"
      }}</label><el-input-number
        v-model="ws.options.top_k"
        :min="1"
        :max="20"
        controls-position="right"
      />
    </div>
    <div v-if="ws.options.rerank" class="control-small">
      <el-tooltip
        content="只精排融合排名靠前的这些候选；数值越大通常越慢。实际数量至少覆盖召回条数，并受服务端候选上限限制。"
      >
        <label>重排候选上限</label>
      </el-tooltip>
      <el-input-number
        v-model="ws.options.rerank_candidates"
        :min="5"
        :max="100"
        :step="5"
        controls-position="right"
      />
    </div>
    <div class="switches">
      <el-switch v-model="ws.options.rerank" size="small" /><span>重排序</span
      ><el-tooltip
        content="可选的一次模型调用，提取中英文关键词；原问题会保留，并显示实际改写结果。"
        ><div>
          <el-switch v-model="ws.options.expand_query" size="small" /><span
            >中英查询扩展</span
          >
        </div></el-tooltip
      >
    </div>
  </div>
</template>
