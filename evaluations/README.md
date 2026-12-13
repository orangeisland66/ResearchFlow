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

## 章节切片对照

使用同一批 15 份 PDF 的前 3 页。旧索引使用 `4790bbb` 的逐页解析和切片，新索引使用 `sections-v1`。两套索引使用独立评估账户，不修改真实用户文献。两组都使用 BGE-M3、800 字符上限和 120 字符重叠，关闭重排序、查询扩展和向量缓存，预热模型后计时。

```bash
OMP_NUM_THREADS=4 QUERY_VECTOR_CACHE=false python -m scripts.compare_chunkers \
  evaluations/vln.jsonl --legacy-user <旧索引账户UUID> \
  --sections-user <新索引账户UUID> --output evaluations/chunker_comparison.json
```

旧标注片段的页码和正文作为共享证据锚点。对两套索引统一按文件名、页码范围及正文匹配，正文使用 Unicode 归一化后的字符五元组覆盖率，阈值为 55%。Recall@5 统计前五条覆盖的去重锚点比例。MRR@5 和 nDCG@5 给首次覆盖任一锚点的排名记分，同一锚点的重复召回不重复计分。跨论文覆盖率按命中锚点所覆盖的目标论文计算。映射失败的锚点留在召回分母中，并单独记录映射数量。该映射是可复现的近似方法，适合比较这批摘要与引言样本，也会受到 PDF 提取和标注粒度影响。

本轮新索引共 387 个片段，旧索引为 365 个。章节切片保留了页码与章节边界，但在该题集的三种策略上，Recall@5、MRR@5 和 nDCG@5 均低于旧版。Hybrid 的跨论文覆盖率从 20% 升至 30%。旧索引有 62 个锚点可映射，新索引有 57 个，因此分数包含边界变化带来的映射差异。原始数据见 `chunker_comparison.json`。

## 原文证据句与索引上下文消融

`vln_sentence_evidence.jsonl` 保留同样的 35 道题。证据改为按题选取的原文短句或从句，每一条记录文件名、PDF 页码和证据文本。标注先于检索运行完成。匹配忽略大小写、空白和标点，并要求同文件且片段页码范围覆盖标注页。前五条可以合并覆盖同一条证据，覆盖到归一化证据字符五元组位置的 95% 即记为命中。排名以首次达到阈值的位置计分，重复召回只计一次。该阈值是为了容忍 PDF 提取及切片边界的差异，结果仍限于这批问题与文献。

对比逐页切片、章节切片和章节切片加标题上下文。后两组使用完全相同的片段正文与元数据页码。新增标题和章节路径只参与向量编码和 BM25，评估使用原文计算匹配。所有组均使用相同模型和检索设置，关闭缓存、扩展和重排序。

```bash
OMP_NUM_THREADS=4 QUERY_VECTOR_CACHE=false python -m scripts.compare_chunkers \
  evaluations/vln_sentence_evidence.jsonl --legacy-user <旧索引账户UUID> \
  --sections-user <章节索引账户UUID> --context-user <带上下文章节索引账户UUID> \
  --output evaluations/sentence_comparison.json
```

构建对照组时，旧索引继续使用前文注明的逐页切片版本，章节索引用标题上下文变更前的版本建立。带上下文的索引使用当前版本。三组各自入库到独立账户。

三组的 51 条证据均可通过各自索引中的原文片段映射。Dense 的 Recall@5 为逐页 62.6%、章节 67.1%、章节加上下文 75.2%。加入上下文后，BM25 的 Recall@5 保持 45.7%，MRR@5 从 0.353 降至 0.314。Hybrid 的 Recall@5 从 61.9% 变为 62.4%，跨论文证据覆盖率从 40% 降至 20%。跨论文子集只有五题。完整结果见 `sentence_comparison.json`。

## BM25 中文分词对照

在带标题上下文的索引上，对 35 道 VLN 题仅替换 BM25 分词方式。对照组使用中文单字和双字，实验组使用 Jieba 词级切分、科研术语词表和中文停用词。固定已有向量、RRF 和检索参数，关闭查询扩展、重排序和向量缓存。

两组的 Recall@5、MRR@5 和 nDCG@5 相同。18 道中文或中英混合题中，BM25 Recall@5 为 16.7%，Hybrid 为 54.6%，两组都有 4 道题没有 BM25 候选。该语料是英文论文，分词本身无法建立中文词和英文术语之间的对应关系。完整结果见 `chinese_tokenizer_comparison.json`。

## 中英查询扩展对照

复用带标题上下文的索引和 `vln_sentence_evidence.jsonl`。每题通过项目现有扩展服务调用一次 DeepSeek Flash，原问题与扩展词共同进入检索。BM25 和 Hybrid 共用同一份扩展结果，固定 Jieba 分词、RRF 参数和 BGE-M3 向量。重排序和向量缓存关闭。

```bash
OMP_NUM_THREADS=4 QUERY_VECTOR_CACHE=false python -m scripts.evaluate_query_expansion \
  evaluations/vln_sentence_evidence.jsonl --user-id <带上下文章节索引账户UUID> \
  --output evaluations/query_expansion_results.json
```

结果文件包含逐题查询及指标。延迟字段 `retrieval_ms` 只计检索，模型调用延迟单独记录。本轮 35 次调用有 34 次生成扩展，1 次遇到上游错误并按现有逻辑回退原问题，该题仍参与统计。全部 35 题中，BM25 Recall@5 从 45.7% 升至 55.2%，Hybrid 从 62.4% 升至 76.7%。18 道中文或混合题中，BM25 从 16.7% 升至 40.7%，Hybrid 从 54.6% 升至 76.9%。5 道跨论文题的 Hybrid 证据覆盖率仍是 20%。

## 图表证据与动态 Top-K

同一份合成 PDF 包含带两层表头的表 2、矢量曲线图 3、重复的栅格图 3、只有图注可提取的扫描表 4，以及只有图像的页面。四题覆盖表格百分比、表格时间单位、曲线变化时间和图文综合。三组都使用 BGE-M3、BGE Reranker v2 M3 和预算 10，关闭查询扩展和向量缓存。文本基线保留正常正文切片，图表组加入本地提取和视觉描述。运行使用独立的临时 SQLite 数据库。

```bash
OMP_NUM_THREADS=4 MODEL_LOCAL_ONLY=true python -m scripts.evaluate_figure_evidence \
  --output evaluations/results/figure_evidence.json --generate
```

`--generate` 使用配置的 DeepSeek 文本模型并按回答末行的 `VALUE` 判定数值和单位。视觉服务使用已配置的 `VISION_*`，也可显式加 `--deepseek-vision`，本次评估复用已配置的 DeepSeek 凭据。目标图表命中要求命中带正确类型和编号的结构化证据。证据覆盖率按题计算标注证据的命中比例。端到端耗时包含检索、视觉复核和回答生成。视觉调用计数包含失败尝试。

| 配置 | 目标图表命中 | 证据覆盖 | 平均实际 K | 数值及单位正确 | 平均视觉复核调用 | 平均复核耗时 | 平均总耗时 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 文本索引，固定 K | 0/4 | 12.5% | 2.0 | 2/4 | 0 | 0 s | 1.96 s |
| 图表索引，固定 K | 4/4 | 100% | 7.0 | 4/4 | 3 | 1.46 s | 6.75 s |
| 图表索引，动态 K | 4/4 | 100% | 3.5 | 4/4 | 2.25 | 1.39 s | 6.73 s |

索引发送了 5 个裁剪，5 个通过响应校验，整次重建耗时 5.75 秒。固定组有 1 次复核响应未通过校验，仍从表格单元格获得正确答案。带正确目标图表编号的引用在固定组为 3/4，在动态组为 4/4。样本只覆盖一份合成论文，耗时和正确率均为本次测量值。原始运行数据见 [figure_evidence_results.json](figure_evidence_results.json)。

35 道 VLN 题同时在已有的三个纯文本索引上重跑固定 Top-5。三种检索策略的 Recall@5、MRR@5、nDCG@5 及跨论文证据覆盖率均与 `sentence_comparison.json` 一致。
