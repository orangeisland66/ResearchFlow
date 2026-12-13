# ResearchFlow · 研究工作台

Vue 3 + Python 科研工作台：管理论文、观察检索过程、追踪研究任务，生成可核验的排版报告。前端采用 Vue 3 / TypeScript / Vite / Pinia / Element Plus，后端保持 API → Service → Repository 分层。

新版包含真实阶段进度、BM25 零命中诊断、可选中英查询扩展、三策略对比，以及共享排版组件的报告预览和 PDF 导出。

开源项目对照后的新增功能：证据前后文、可调重排候选预算与分批进度、分阶段分数、实验 JSON 导出、策略证据重合率和问答输入预算。设计依据及阅读路径见[开源项目对比与优化](docs/开源项目对比与优化.md)。

## 本地启动

需要 Python 3.11+、Node 24，以及 Chrome 或 Chromium（用于 PDF）。核心依赖版本记录在 `requirements.lock`，CPU 模型环境版本记录在 `requirements-models.lock`（本次 Python 3.13 实测环境）。在项目根目录运行以下命令。

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
# 本机已有 Chrome 可跳过；否则安装与 Python SDK 匹配的浏览器：
python -m playwright install --with-deps --only-shell chromium
test -f .env || cp .env.example .env
python -m scripts.init_db
# 如果本机已有项目内的 Node 24，优先把它加入当前终端的 PATH。
if [ -x .tools/node_modules/.bin/node ]; then
  export PATH="$PWD/.tools/node_modules/.bin:$PATH"
fi
node --version  # 应显示 v24.x
cd frontend
npm ci
npm run build
cd ..
uvicorn app.main:app --reload
```

打开 http://127.0.0.1:8000 操作界面，或 http://127.0.0.1:8000/docs 查看接口。先注册，再创建会话、上传 PDF、提问。Swagger 的 Authorize 输入登录返回的 access_token。

如果当前终端仍使用旧版 Node，可用 nvm 在项目根目录执行 `nvm install` 和 `nvm use`，读取项目的 `.nvmrc`。若 `curl -fsS http://127.0.0.1:8000/ready` 返回就绪，直接使用正在运行的服务。重新构建后刷新页面即可。

如果你使用用户级 `researchflow.service` 托管服务，可用以下命令管理。

```bash
systemctl --user status researchflow
systemctl --user restart researchflow
journalctl --user -u researchflow -n 50 --no-pager
systemctl --user stop researchflow
```

该托管使用 `systemd-run --user` 创建的临时单元，会独立于开发终端运行，但不会配置开机自启；系统重启后可使用上面的本地启动命令重新运行。

默认 SQLite + Hash Embedding + 摘录式 Demo LLM，无需密钥。这个模式仅验证工程流程，**不提供真实语义理解与研究推理**，不适合报告模型质量或简历效果指标。

若 `.env` 已存在，请保留，不要覆盖已有配置。当前机器的 Node 24 位于 `.tools/node_modules/.bin`，需要时先执行 `export PATH="$PWD/.tools/node_modules/.bin:$PATH"`。开发模式可在第二个终端执行 `cd frontend && npm run dev`，详见[前端学习指南](docs/前端学习指南.md)。

## 接入真实模型

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -e '.[models]'
```

Docker 构建需额外设置 `INSTALL_MODELS=true`；本地安装可先安装 CPU 版 PyTorch，避免下载 CUDA 依赖。

在 `.env` 设置 `LLM_PROVIDER=deepseek`、`DEEPSEEK_API_KEY`、`EMBEDDING_PROVIDER=bge`、`RERANKER_PROVIDER=bge`。首次启动推理会下载模型，需要网络、磁盘和足够内存。CPU 可运行但较慢；GPU 使用 MODEL_DEVICE=cuda 并安装适配的 PyTorch。

可先运行 `python -m scripts.smoke_embedding`、`python -m scripts.smoke_reranker` 预下载并检查模型。预下载完成后设 `MODEL_LOCAL_ONLY=true`，禁止重新下载权重；严格离线启动可另在进程环境设置 `HF_HUB_OFFLINE=1`；容器缓存与本机独立，首次下载需设为 false。

DeepSeek 地址和模型名配置来自[官方文档](https://api-docs.deepseek.com/)，默认模型 deepseek-flash。BGE-M3 使用 [BAAI 模型](https://huggingface.co/BAAI/bge-m3)。不要将密钥提交到版本库。模型切换后调用文档 reindex 接口；维度变化还需要迁移与重建向量索引。

## Docker 部署

```bash
test -f .env || cp .env.example .env  # 保留已有配置
# 编辑 .env 中的模型配置；实际部署设置 APP_ENV=production
# 并设置 POSTGRES_PASSWORD 为自己的强密码。
docker compose up --build -d
```

Compose 启动 PostgreSQL/pgvector、Redis、一次性迁移、API、Celery Worker。API 绑定本机 8000 端口。外网部署应配置 HTTPS 反向代理；持久卷包含论文、模型、数据库和 Redis 数据。默认 Compose 可沿用演示 Provider；production 配置会强制真实模型与 Celery/PostgreSQL。

## 功能与阅读路径

- 注册、登录、撤销 token；资源按用户隔离。
- PDF 类型/大小/页数限制，按用户 SHA256 去重、安全文件名、解析失败记录、切片、向量化、文件下载和索引重建。
- Dense、BM25、RRF 混合检索，可选 BGE Reranker；保留页码和 chunk 来源。
- 数据库会话历史、DeepSeek 流式输出、SSE、无证据时拒绝编造。
- LangGraph Planner → 检索 → 分析 → 核验 → 报告，引用异常时最多补充检索一次；独立模型核验；计划确认、中断恢复、持久化事件和检查点。
- Markdown / 表格 / 公式 / 中英文本地字体排版 PDF 报告；用户级 Token/延迟统计；可选 Langfuse。
- 人工标注集检索消融评估、Docker 和 Alembic。

架构和表关系见 [架构图](docs/架构.md)。先读 `docs/学习指南.md`，从文档上传完整调用链开始。研究任务是有明确边界的多节点工作流，工具调用为受 Pydantic 校验的计划式调用；不是无限循环自主代理，也没有沙箱代码执行能力。

## 测试与评估

```bash
cd frontend
npm ci && npm run build && npm run test:unit
cd ..
pytest -q
cd frontend && npm run test:e2e
```

集成测试覆盖用户隔离、重复上传、失败记录、问答、流式输出、中断恢复和报告导出。测试使用真实 SQLite/PDF/Hash/LangGraph，不需要付费模型。设置 `RESEARCHFLOW_TEST_DATABASE_URL` 可运行 PostgreSQL 测试；该地址必须指向专用测试库，测试会清空并重建业务表。

检索标注 JSONL 每行格式：

```json
{"question":"论文的实验方法是什么？","relevant_chunk_ids":["替换为真实标注的chunk UUID"]}
```

```bash
python -m scripts.evaluate evaluations/dataset.jsonl --user-id 用户UUID
```

评估输出 Recall@5、MRR@5、nDCG@5、平均延迟，并记录模型与重排配置。更换 chunk size 后应重建索引并重新标注，不能沿用旧 chunk UUID。未提供真实标注和模型运行结果，不预填效果提升数字。

## 已知边界

文本抽取不包含 OCR，双栏、公式和表格仍需人工核验。BM25 在内存计算，上限默认 10000 个切片，超限要求缩小范围；适合个人规模知识库。上传和重建索引在请求线程执行，大文档部署可进一步迁移到文档任务队列。研究任务已进入 Celery，但 local 模式是进程内后台任务。

进程异常退出可能留下 processing 文档或 running 任务，需要运维确认无活跃 worker 后恢复状态；自动租约回收、事务发件箱、自动重试调度仍是后续增强，不能宣称 exactly-once。队列派发失败的 pending 任务可通过 resume 接口重新投递。运行超时由 Celery 硬限制，失败恢复使用数据库检查点。

核验节点的引用范围检查和模型审阅不能保证结论事实正确。SSE 任务流支持 after 游标重连；聊天中途断开不保存完整回答。报告 PDF 使用独立 Chromium 打印入口与 Vue 共享组件，单进程限制同时一个导出。Langfuse 通过可选 SDK 启用，不默认发送论文和提示词正文。Dense 和 Hybrid 在文档权限校验后可复用查询向量。Compose 默认使用独立的 64 MB Redis 缓存实例，使用 allkeys-lru 淘汰缓存，Celery 队列继续使用启用 AOF 的 Redis 实例。

新增接口见[接口与进度协议](docs/接口与进度协议.md)。中英查询扩展默认开启，会为普通检索或问答增加一次轻量模型调用。可在工作台关闭，API 可显式传入 `expand_query: false`。研究任务扩展一次并通过检查点复用；策略对比也复用同一次改写。扩展关闭思考模式并要求 JSON 输出，以降低延迟和避免把关键词列表误解析为多个查询；参数依据 [DeepSeek 官方接口](https://api-docs.deepseek.com/api/create-chat-completion/)。

工作台默认使用动态 Top-K，每次最多返回 10 条证据，可在检索设置切换为固定 Top-K。新上传或重建索引的 PDF 会提取表格和图表。证据卡显示页码、图表编号及裁剪，并可跳转到原 PDF。已有索引可在文献库按需重建。

图表视觉描述和问答复核可选配 OpenAI 兼容视觉服务。在 `.env` 中设置 `VISION_BASE_URL`、`VISION_MODEL`、`VISION_API_KEY`，例如使用 DeepSeek 的 `https://api.deepseek.com` 和 `deepseek-flash`。索引阶段仅发送裁剪与图注。问答和报告复核时也会传入本题。服务未配置或调用失败时，图注、表格原始单元格、页码及裁剪仍可检索。 [DeepSeek 视觉接口](https://api-docs.deepseek.com/guides/vision/)


浏览器验收使用独立 SQLite/Demo/Hash 环境，截图不代表真实科研成果。验收文件默认写入 `artifacts/acceptance`，该目录不进入版本库。

## 当前环境验证

见 `docs/验证记录.md`。GitHub 仓库未创建：当前目录的 `.git` 是环境提供的只读占位目录，交付的是本地源代码；请在自己的 Git 仓库中提交和发布。

### 验证 Redis + Celery 研究任务队列

本机默认 `TASK_BACKEND=local`，Docker Compose 显式启用 `celery`。可在 `/health` 查看实际模式。在 Celery 模式下，`/ready` 检查数据库和 Redis 连通性。worker 消费 `researchflow.research` 队列，任务状态、SSE 事件和报告从业务数据库读取。升级原有部署时先让旧队列中的任务执行完成，再一起更新 API 和 worker。

以下验收使用独立 Redis 实例、临时 SQLite 数据库与离线模型。脚本先验证 worker 启动前 Redis 中确有一条消息，再启动独立 worker，经过人工确认接口恢复任务，检查完成事件和报告。

```bash
docker run --rm -d --name rf-queue-test -p 127.0.0.1:16379:6379 redis:7-alpine
.venv/bin/python -m scripts.smoke_redis_queue --redis-url redis://127.0.0.1:16379/0
docker stop rf-queue-test
```

### Redis 如何为数据库分担读取压力

运行概览 `GET /api/v1/metrics` 每次回源需要分别读取最近的模型调用和研究任务。Compose 默认开启 `METRICS_CACHE`，按已认证用户和模型服务缓存统计快照。默认有效期为 10 秒，加上 0–2 秒随机抖动。新任务或调用可能在下一个刷新周期才计入统计。认证仍逐次查库，任务详情和执行事件仍能即时读取。

冷缓存下，第一个取得 Redis 锁的请求二次检查缓存，查询数据库并写回。其他请求最多等待约 0.6 秒再检查缓存。Redis 故障或等待超时时，请求直接回源，因此慢查询或缓存故障期间仍可能有多个请求查询数据库。查询向量也复用这套机制，分别用开关和 TTL 控制。可在概览响应头 `X-ResearchFlow-Cache` 查看命中、回源或降级状态。

本地直接启动时两个缓存默认关闭。要单独启用统计缓存，设置 `METRICS_CACHE=true` 和 `QUERY_CACHE_URL` 并重启 API。该地址同时供统计缓存和查询向量缓存使用。建议为每个部署分配独立缓存实例。运行并发回归时，将 `RF_TEST_CACHE_URL` 指向专用测试 Redis，执行 `.venv/bin/pytest -q tests/test_metrics_cache.py tests/test_query_vector_cache.py`。

### 从聊天或 MCP 导入在线论文

在知识问答中发送 `请帮我导入 arXiv:1706.03762v7` 或 `/import 1706.03762v7`。也可以选择输入框上方的“导入论文”，粘贴论文标题、arXiv 摘要页、PDF 链接或编号。按主题也可以批量导入，编号支持新版数字格式及版本号。完成后，聊天自动将检索范围切到这篇文献，可直接追问“这篇论文提出了什么方法？”。

DeepSeek 模式下，指定单篇论文的导入会触发原生 Function Calling，传入工具定义并校验返回的工具名、参数及论文编号。下载地址由服务端根据编号构建。SSE 推送工具调用、下载、索引阶段，导入回执和来源链接保存在对话记录中。离线 Demo 直接解析编号，仍然需要网络下载论文。文件大小、解析限制、用户隔离和 SHA256 去重沿用本地上传流程。关闭页面时，已进入入库阶段的任务可能仍会完成，可在文献库查看。

MCP 使用 stdio，由客户端启动独立进程，并通过已登录用户的 API 导入。先启动 ResearchFlow，通过 `POST /api/v1/auth/login` 获取该用户的 `data.access_token`。在 MCP 客户端中添加下列配置，将路径、API 地址和令牌替换为实际值。令牌到期后重新登录并更新客户端配置。

```json
{
  "mcpServers": {
    "researchflow": {
      "command": "/absolute/path/to/researchflow/.venv/bin/python",
      "args": ["-m", "app.paper_mcp"],
      "env": {
        "RESEARCHFLOW_API_URL": "http://127.0.0.1:8000",
        "RESEARCHFLOW_TOKEN": "<用户登录令牌>"
      }
    }
  }
}
```

在该虚拟环境执行 `pip install -e .`，这样客户端从其他目录启动也能找到模块。客户端可通过 `tools/list` 发现 `import_paper`，通过 `tools/call` 传入 `{"arxiv_id":"1706.03762v7"}`。这个工具调用认证接口 `POST /api/v1/documents/import`，返回文献 ID、片段数及来源地址。调用方可直接使用该回执，导入过程无需额外的文本生成。

联调记录：在临时 SQLite 库和 Hash Embedding 环境中，MCP SDK 客户端通过 stdio 导入真实论文 `1706.03762v7` 并生成 69 个片段。随后通过真实 DeepSeek function call 导入同一版本，两个入口返回相同的文献 ID，文献库记录数为 1。

### 对话搜索与报告生成

在知识问答输入「帮我找五篇视觉语言导航方向的在线论文」可查看 arXiv 候选，也可以使用 `/search vision language navigation`。要求「查找并导入」时，对话会从候选中选择论文并执行入库。按完整标题导入也使用相同的搜索链路。

DeepSeek 模式下，模型通过 Function Calling 生成 `paper_search` 参数，后端使用 Pydantic 校验，再由 MCP Client 启动 stdio 子进程并调用 FastMCP Server。该子进程调用共享论文搜索工具查询公开 arXiv。Demo 模式支持 `/search`，由代码构造参数并通过 MCP 执行。聊天的下载与索引由认证后的应用服务处理。

研究报告的 LangGraph 计划仅提供 `knowledge_search`，基于当前账户下已索引的论文检索证据。如果需要新论文，可以先从聊天搜索并导入，再选择文献生成报告。

### 章节感知切片

新上传和文献库的「重建索引」默认使用 `sections-v1`。解析先按 PDF 阅读顺序识别标题、章节和段落，再在同一章节内按长度组块。超长段落在句末或词边界优先截断。默认每段证据最多 800 字符，窗口重叠最多 120 字符，同一片段最多覆盖相邻两页。证据卡与报告显示页码范围，点击原文定位到起始页。

已有文献可以逐篇重建。重建失败会保留原索引。旧报告中的证据正文和起始页保存在原报告中，仍可据此打开论文。对照评估的口径与复现命令见 `evaluations/README.md`。

向量和 BM25 索引会纳入识别出的论文标题与章节路径。证据仍保存并展示原文正文。新上传与重建索引会启用这项改进，已有索引在重建前沿用建立时的检索文本。检索质量消融见 `evaluations/README.md`。

BM25 在检索时对查询和候选正文使用同一套 Jieba 中文词级分词，内置少量科研术语和中文停用词。已有文献无需重建索引即可使用新版 BM25 分词。
