## VLN 检索评估

`vln.jsonl` 包含 35 个问题，覆盖 15 篇 arXiv 论文，其中 5 个问题要求跨论文找证据。每题的 `evidence` 将文件名映射到从 0 开始的片段编号。题目与证据在执行检索前依据原文设定，属于轻量标注集。

复现时，从 arXiv 下载文件名所对应的论文，在独立评估账户中将每个 PDF 的前 3 页按原文件名入库。切片使用 800 字符和 120 字符重叠，配置 BGE-M3 与 BGE Reranker v2 M3。论文版本和原始 PDF 的 SHA-256 记录在 `vln_sources.tsv`。

```bash
OMP_NUM_THREADS=4 QUERY_VECTOR_CACHE=false python -m scripts.evaluate \
  evaluations/vln.jsonl --user-id <评估账户UUID> \
  --output evaluations/results/vln.json
```

四种配置共用一个文献库，关闭查询扩展。计时前预热模型。论文命中率统计前五位中是否出现至少一篇目标论文，跨论文证据覆盖率统计返回标注片段所覆盖的目标论文比例。跨论文全覆盖率要求每篇目标论文都返回至少一个标注片段。

语料保留摘要、引言和部分方法页。指标适合比较相近论文干扰下的检索策略，全文后部的实验表格和结论没有纳入本轮测试。
