# 知识库 Agent v2.3 — 项目概览

> ⚠️ **重要提醒**：每次修改项目代码（新增/删除模块、变更 API、调整架构等），必须同步更新本文件，确保 CLAUDE.md 始终准确反映项目当前状态。

基于 `hello_agents` 框架 + DeepSeek API 构建的智能知识管理与面试系统。支持文件/网页导入、自动层级分类（主类+子类）、摘要生成、混合检索（BM25+向量+精排）、SSE 流式输出、模拟面试、多轮对话等。

## 技术栈

- **LLM 框架**: `hello_agents` (HelloAgentsLLM, provider="deepseek")
- **模型**: DeepSeek v4 Flash
- **Web 框架**: FastAPI + uvicorn（SSE StreamingResponse 流式输出）
- **前端**: 原生 HTML/CSS/JS（SPA，侧边栏导航，6 个功能页面）
- **向量数据库**: ChromaDB（语义检索，自动分块索引）
- **混合检索**: BM25 + RRF 融合 + Cross-encoder 精排（sentence-transformers）
- **文档解析**: markitdown, pypdf
- **网页抓取**: requests + BeautifulSoup4 + Playwright（动态渲染回退 + GitHub 直读 fallback）
- **嵌入模型**: sentence-transformers (all-MiniLM-L6-v2, 由 ChromaDB 自动调用)
- **部署**: Docker + docker-compose 一键启动
- **测试**: pytest（285 个用例，70% 覆盖率）

## 项目结构

```
knowledge_agent/
├── main.py                         # FastAPI 服务入口（v2.3: SSE 流式 + 层级分类）
├── Dockerfile                      # Docker 镜像构建
├── docker-compose.yml              # 一键启动（含健康检查）
├── .dockerignore
├── requirements.txt                # 依赖清单（含 pytest）
├── .env                            # LLM 配置
├── CLAUDE.md                       # 本文件
├── templates/
│   └── index.html                  # SPA 入口 HTML（6 页导航）
├── static/
│   ├── css/style.css               # 全局样式
│   └── js/app.js                   # 前端 SPA
├── tests/                          # 单元测试
│   ├── conftest.py                 # 共享 fixtures
│   ├── test_config.py
│   ├── test_knowledge_base.py
│   ├── test_hybrid_search.py
│   ├── test_qa_records.py
│   ├── test_qa_generator.py
│   ├── test_cache.py
│   ├── test_memory.py
│   ├── test_observability.py
│   ├── test_interviewer.py
│   ├── test_web_loader.py
│   └── test_prompts.py
├── data/
│   ├── knowledge/                  # 知识库（主类/子类/doc.json + .md）
│   │   └── _vectors/               # ChromaDB 向量数据
│   ├── records/
│   │   └── qa_records.json
│   ├── sessions/                   # 对话记忆
│   ├── logs/
│   ├── temp/                       # 临时文件（项目拷打上传解包等）
│   └── metrics/                    # 系统指标日志
└── knowledge_agent/                # 核心模块包
    ├── __init__.py                 # __version__ = "2.3.0"
    ├── config.py                   # 层级分类（CATEGORY_HIERARCHY: 12 主类 × 3-6 子类）
    ├── knowledge_base.py           # CRUD + 层级分类/摘要 + ChromaDB + update_knowledge
    ├── hybrid_search.py            # BM25 + RRF + Cross-encoder
    ├── web_loader.py               # SPA crawler + GitHub raw fallback
    ├── project_analyzer.py         # 项目分析（目录扫描/GitHub clone/技术栈推断）
    ├── interviewer.py              # 结构化面试 + 多轮追踪 + format_question_card
    ├── qa_records.py               # 记录 CRUD
    ├── memory.py                   # ConversationMemory + InterviewMemory
    ├── tool_calling.py             # ToolCallingAgent + KnowledgeToolAgent
    ├── cache.py                    # CacheManager + CachedKnowledgeBase + QueryCache
    ├── observability.py            # AgentLogger + MetricsCollector + HealthChecker
    ├── agent_orchestrator.py       # Agent 编排（intent → knowledge/interview/chat）
    └── prompts/                    # Prompt 模板（12 个 YAML）
        ├── __init__.py             # PromptManager + PromptTemplate
        ├── classify.yaml           # 层级分类（v2.1: 主类|子类|理由）
        ├── summarize.yaml          # 技术摘要（v2.0）
        ├── interview_generate.yaml # 批量面试题（v2.0: 真实面试风格）
        ├── interview_generate_single.yaml # 单题流式生成（v2.3: 题型轮换策略）
        ├── interview_single.yaml   # 交互式面试单题（v2.2: 多轮追踪）
        ├── interview_followup.yaml # 追问生成（v2.0）
        ├── interview_evaluate.yaml # 多维度评估（v2.0）
        ├── orchestrate.yaml        # 意图识别（v2.0）
        ├── tool_decide.yaml        # 工具调用决策（v2.0）
        ├── tool_response.yaml      # 工具结果回复（v2.0）
        ├── project_resume.yaml     # 项目简历生成（v2.3）
        └── project_interview.yaml  # 项目面试提问（v2.3: 信息不对称设计）
```

## 核心模块说明

### Config (`config.py`)
- `CATEGORY_HIERARCHY`：12 主类 × 3-6 子类的二级层级（如 大语言模型→RAG/Agent/Prompt工程/微调与RLHF/推理优化/上下文学习）
- `add_sub_category(main_cat, sub_cat)`：LLM 发现新子类时自动创建目录并加入层级
- `get_sub_categories(main_cat)`：返回某主类的子类列表
- `get_category_dir(main_cat, sub_cat)`：返回 `knowledge/主类/子类/` 路径
- `build_category_hierarchy_text()`：生成供 LLM 使用的分类文本

### KnowledgeBase (`knowledge_base.py`)
- **导入流程**: 文件/文本/URL → 提取 → `_classify` 返回 `(main_cat, sub_cat)` → `_summarize` → 存储到 `主类/子类/doc.json`
- **存储**: JSON + Markdown，按 `主类/子类/` 二级目录
- **向量索引**: 800 字分块 + 200 字重叠 → ChromaDB
- **CRUD**: `list_knowledge(category, sub_category)`, `get_knowledge(id)`, `delete_knowledge(id)`, `update_knowledge(id, updates)`
- **搜索**: `semantic_search()` 优先 ChromaDB，回退关键词；`search()` 为搜索入口

### WebLoader (`web_loader.py`)
- `load_url(url, depth)`：`depth="single"` 单页抓取，`depth="full"` 深度抓取
- `crawl_spa(url)`：Playwright 渲染 → 提取侧边栏链接 → 逐章抓取
- `_crawl_github_docsify(url)`：GitHub Pages 限流时的 fallback → 解析 raw `_sidebar.md` → 批量下载 .md 章节
- 自动检测 SPA 站点，`load→domcontentloaded→commit` 逐级回退加载策略

### ProjectAnalyzer (`project_analyzer.py`)
- `analyze_directory(path)`：扫描目录结构（跳过 .git/node_modules 等），读取配置文件推断技术栈
- `analyze_github(url)`：浅 clone GitHub 仓库 → 分析，git 不可用时回退到 GitHub API
- `format_for_prompt(analysis)`：将分析结果格式化为 LLM prompt 文本
- `reconstruct_from_upload(files, paths)`：将前端上传的文件按路径重建为本地目录

### Interviewer (`interviewer.py`)
- 三级难度体系（简单/中等/困难）
- `start_interview_structured(category, sub_category, num, difficulty)` → `(questions_list, source_titles)`
- `interactive_interview_structured(category, sub_category, difficulty)` → `(question_dict, source_titles)`
- `generate_single_question(...)` → 逐题生成（SSE 流式场景，支持题型偏好、多轮追踪）
- `format_question_card(q)` → 单题卡片 HTML（题干+考察点+追问+折叠答案+参考知识来源+加入记录按钮）
- 追问机制 + 多维度评估（准确性/完整性/深度/表达）
- SSE 端点在 LLM 调用前发送 `thinking` 事件，前端显示等待计时器

### QARecords (`qa_records.py`)
- 单文件 `data/records/qa_records.json` 持久化
- 支持按类型/分类筛选、关键词搜索、导出 JSON、笔记功能

### ConversationMemory (`memory.py`)
- 多会话隔离，自动过期清理（24h TTL），持久化到 `data/sessions/`
- `add(session_id, role, content)`：添加消息并持久化
- `get_context(session_id)`：获取对话上下文（用于 LLM 多轮对话）
- `list_active_sessions()`：返回所有会话列表（含 summary、message_count）
- `InterviewMemory` 子类：管理面试状态

### KnowledgeToolAgent (`tool_calling.py`)
- 继承 `ToolCallingAgent`，注册工具：`search_knowledge`、`generate_interview`、`get_stats`

### CachedKnowledgeBase (`cache.py`)
- 包装 KnowledgeBase：`semantic_search`(30min)、`get_knowledge`(1h)、`list_knowledge`(10min)、`get_stats`(5min)
- `invalidate_cache(doc_id)` 同时清除文档缓存和 list:* 列表缓存
- `QueryCache`：问答结果缓存（LRU，最大 1000 条，24h TTL）

### AgentOrchestrator (`agent_orchestrator.py`)
- 意图识别 → 路由到 knowledge/interview/chat 三个 Agent
- LLM 意图识别 + 关键词匹配回退

### HybridSearchEngine (`hybrid_search.py`)
- BM25Scorer + RRF 融合 + Cross-encoder 精排

### Observability (`observability.py`)
- AgentLogger、MetricsCollector、HealthChecker、ObservableAgent 装饰器

### PromptManager (`prompts/__init__.py`)
- 12 个 YAML 模板文件（classify/summarize v2.0、interview_generate/single/followup/evaluate v2.0、interview_generate_single v2.3、orchestrate/tool_decide/response v2.0、project_resume/project_interview v2.3）
- 面试类 prompt 模拟一线互联网面试官风格，强调真实面试场景和工程实践
- 项目拷打 prompt 采用信息不对称设计：面试官仅见简历描述，参考答案基于完整项目分析
- `PromptTemplate` dataclass + `PromptManager.render(template_name, **kwargs)` + 内存缓存

## API 端点总览

| 方法 | 路径 | 功能 |
|------|------|------|
| GET | `/` | 前端 SPA 页面 |
| GET | `/api/stats` | 知识库统计（含子类统计） |
| GET | `/api/recent` | 最近知识和记录 |
| GET | `/api/categories` | 层级分类（`{main_cat: [sub_cats]}`） |
| GET | `/api/knowledge` | 列出知识（支持 `category`、`sub_category`、`search` 参数） |
| GET | `/api/knowledge/hybrid-search` | 混合搜索（BM25+RRF+精排） |
| GET | `/api/knowledge/{id}` | 获取知识详情 |
| PUT | `/api/knowledge/{id}` | 更新知识（标题） |
| DELETE | `/api/knowledge/{id}` | 删除知识（含向量索引清理） |
| POST | `/api/knowledge/import-file` | **SSE 流式导入文件**（进度条：解析→分类→摘要→索引） |
| POST | `/api/knowledge/import-text` | 导入文本 |
| POST | `/api/knowledge/import-url` | **SSE 流式导入 URL**（进度条 + 支持 `depth=full` 深度抓取） |
| POST | `/api/interview/generate` | 批量生成面试题（一次性返回） |
| POST | `/api/interview/generate/stream` | **SSE 流式批量出题**（逐题推送卡片） |
| POST | `/api/interview/interactive` | 交互式出题（一次性返回） |
| POST | `/api/interview/interactive/stream` | **SSE 流式交互出题** |
| POST | `/api/interview/evaluate` | 评估回答（一次性返回） |
| POST | `/api/interview/evaluate/stream` | **SSE 流式评估** |
| POST | `/api/interview/start` | 开始结构化面试会话 |
| POST | `/api/interview/{session_id}/answer` | 提交面试回答 |
| GET | `/api/interview/{session_id}/summary` | 获取面试会话摘要 |
| POST | `/api/records` | 保存单条记录（面试题/对话加入记录） |
| GET | `/api/records` | 列出记录（支持 `type_filter`、`search` 参数） |
| DELETE | `/api/records` | 清空所有记录 |
| GET | `/api/records/export` | 导出记录为 JSON 文件 |
| POST | `/api/notes` | 创建笔记 |
| GET | `/api/notes` | 列出笔记 |
| GET | `/api/notes/{id}` | 获取笔记详情 |
| DELETE | `/api/notes/{id}` | 删除单条记录 |
| POST | `/api/chat` | 智能对话（编排器路由） |
| POST | `/api/chat/stream` | **SSE 流式对话**（多轮记忆 + source_titles + 逐 token 输出） |
| GET | `/api/sessions` | 列出所有会话 |
| GET | `/api/sessions/{id}` | 获取会话详情（含历史消息） |
| DELETE | `/api/sessions/{id}` | 删除会话 |
| PUT | `/api/sessions/{id}` | 重命名会话 |
| GET | `/api/health` | 健康检查 |
| GET | `/api/metrics` | 系统指标 |
| POST | `/api/project/analyze-folder` | 上传项目文件夹 → 分析结构 |
| POST | `/api/project/analyze-github` | 输入 GitHub URL → clone 并分析 |
| POST | `/api/project/generate-resume` | **SSE 流式生成项目简历描述**（支持 `requirements` 自定义要求） |
| POST | `/api/project/generate-interview` | **SSE 流式生成项目面试提问**（逐题推送卡片） |

## 前端架构

SPA 单页应用，6 个功能页面：

| 页面 | 路由 | 功能 |
|------|------|------|
| 仪表盘 | `dashboard` | 统计卡片 + 最近知识/记录 + 快捷操作 |
| 导入知识 | `import` | 文件上传 / 文本粘贴 / URL 导入（SSE 实时进度条 + 深度抓取） |
| 知识库 | `knowledge` | 主类→子类二级联动筛选 + 搜索 + 摘要预览 + 详情模态框 + 删除/重命名 |
| 模拟面试 | `interview` | 批量出题（SSE 流式卡片 + 题型偏好）/ 交互模式（多轮自动出题）/ 项目拷打（上传/GitHub → AI生成简历+面试题） |
| 智能问答 | `chat` | 会话侧边栏（新建/切换/删除）+ 多轮对话记忆 + SSE 流式问答 + 来源标注 + 加入记录 |
| 记录管理 | `records` | 记录列表 + 点击查看详情模态框 + 导出/清空 |

## 数据存储

- **知识条目**: `data/knowledge/<主类>/<子类>/<id>.json` + `.md`（二级目录）
- **向量索引**: `data/knowledge/_vectors/`（ChromaDB PersistentClient）
- **问答记录**: `data/records/qa_records.json`（单文件 JSON 数组）
- **对话记忆**: `data/sessions/<session_id>.json`
- **日志**: `data/logs/main_YYYYMMDD.log`
- **临时文件**: `data/temp/`（项目拷打上传解包、GitHub clone 副本）
- **指标**: `data/metrics/metrics_YYYYMMDD.jsonl`

## 优化路线图

### v2.1 — 已完成 ✅
| 优化项 | 内容 |
|--------|------|
| SSE 流式输出 | `/api/chat/stream`，逐 token 实时返回 |
| 混合检索 | BM25 + RRF + Cross-encoder (`hybrid_search.py`) |
| Docker 部署 | `Dockerfile` + `docker-compose.yml` |
| 参考答案修复 | 面试题 prompt 修改为完整回答 |

### v2.2 — 已完成 ✅
| 优化项 | 内容 |
|--------|------|
| 单元测试 | 285 个 pytest 用例，覆盖 10 个核心模块，70% 覆盖率 |
| Prompt 模板管理 | 9 个 YAML 模板 + `PromptManager` |
| SPA 深度抓取 | `crawl_spa()` + GitHub 直读 fallback |
| 知识库浏览/删除/重命名 | 详情模态框 + 🗑️ + ✏️ |
| 分类层级化 | 主类+子类二级结构，自动创建新类 |
| 前端流式体验 | 面试 SSE 流式卡片 + 聊天 SSE 流式对话框 |

### v2.3 — 已完成 ✅
| 优化项 | 内容 |
|--------|------|
| 提示词全面优化 | 9 个 YAML 模板升级 v2.0/v2.1，面试类改为一线面试官风格 |
| 记录管理详情 | 表格行可点击弹出详情模态框，面试记录解析结构化元数据 |
| 面试交互反馈 | thinking SSE 事件 + 前端计时器 + 错误处理 |
| 智能问答会话记忆 | 会话侧边栏 + 多轮对话持久化 + 新建/切换/删除会话 |

### v2.4 — 后续规划
| 优化项 | 内容 | 预估 |
|--------|------|------|
| LangFuse 集成 | LLM 调用追踪（token、延迟、成功率） | 0.5 天 |
| 用户反馈闭环 | thumbs-up/down 按钮 | 1 天 |
| 结构化输出 | Pydantic + LLM JSON mode | 1 天 |
| 内容安全护栏 | 输入过滤 + 输出审核 | 0.5 天 |

### 已修复的问题
- 面试题"参考答案"只显示评分标准 → 修改 prompt
- GBK 编码 emoji → 替换为纯文本标记
- 删除后列表仍显示 → `invalidate_cache` 同步清除 list 缓存
- `/api/categories` 返回 dict 导致其他页面 `categories.map is not a function` → 统一改为 `Object.keys()`
- Docsify 深度抓取超时 → `load` 回退 + GitHub raw 直读
- `/api/chat/stream` 只存 user 消息不存 assistant 回复 → 重构 generate() 存双方消息
- `intDifficulty`/`batchDifficulty` 未声明变量 → 改用 `document.getElementById()`
- `.chat-msg`/`.chat-bubble` 样式被困在 `@media (max-width: 768px)` 内 → 移到顶层
- 面试交互/批量/评估模式无等待反馈 → 添加 thinking SSE 事件 + 前端计时器 + `.catch()`

---

## 更新记录

> 每次更新项目代码（新增功能、修复 bug、架构调整等）必须在此追加一条记录。

| 时间 | 更新内容 |
|------|----------|
| 2026-05-03 00:40 | **知识导入 SSE 进度条 + 面试多轮追踪 + 交互自动出题 + 题型偏好**：文件/URL 导入改为 SSE 流式实时进度条；交互面试支持连续多轮（提交→评估→3 秒倒计时自动出下一题）；批量出题新增题型偏好复选框；知识来源移出折叠区始终可见；分类/摘要文本采样 3000→8000；网页导入截断 50000→100000；修复 interview_single.yaml 答案格式（`{excellent/good/pass}` 替代旧的 `{key_points/detailed}`）。 |
| 2026-05-02 15:00 | **面试题流式逐题生成**：新增 `interview_generate_single.yaml` 模板 + `generate_single_question()` 方法；SSE 逐题推送卡片（prepend + 跨页面保留）；`window._batchCards` 全局状态。 |
| 2026-05-02 14:00 | **项目拷打功能**：新增 `project_analyzer.py`（目录扫描/GitHub clone/技术栈推断）；新增 `project_resume.yaml` + `project_interview.yaml`（信息不对称设计）；5 个 API 端点；前端拖拽上传 + GitHub URL 输入 + SSE 流式简历/面试生成 + `window._projectCards` 跨页面保留。 |
| 2026-04-28 14:40 | **单元测试**：新增 pytest 测试用例（`tests/`），覆盖 10 个核心模块，285 个用例，覆盖率 70%。 |
| 2026-04-28 14:42 | **Prompt 模板管理**：将 12 个散落在代码中的 prompt 抽取到 `prompts/*.yaml`，新增 `PromptManager` 类（`render(template_name, **kwargs)` + 内存缓存 + `default_manager` 单例）。 |
| 2026-04-28 15:10 | **SPA 深度抓取**：`WebLoader` 新增 `crawl_spa(url)` 方法，`load_url` 增加 `depth` 参数。 |
| 2026-04-28 15:35 | **知识库浏览/删除/重命名**：`KnowledgeBase` 新增 `update_knowledge(doc_id, updates)`，新增 `PUT /api/knowledge/{doc_id}`。前端加详情模态框、删除、重命名。 |
| 2026-04-28 16:15 | **分类层级化（主类+子类）**：`config.py` 重构为 `CATEGORY_HIERARCHY` 二层 dict，新增 `add_sub_category()` 动态创建。存储改为 `knowledge/主类/子类/doc.json`。已有数据自动迁移。 |
| 2026-04-28 17:00 | **仪表盘/其他页面修复**：`/api/categories` 返回 dict 导致 `categories.map is not a function` → 统一改为 `Object.keys()`；`/api/stats` 字段适配。 |
| 2026-04-28 17:30 | **缓存一致性修复**：删除知识后 `invalidate_cache` 增加清除 `list:*` 前缀缓存，解决删除后列表仍显示的问题。 |
| 2026-04-28 18:30 | **SPA 深度抓取修复 + GitHub 直读 fallback**：修复 Playwright 超时和 hash 链接过滤问题，新增 `_crawl_github_docsify()` GitHub raw 直读。 |
| 2026-04-28 19:30 | **模拟面试全面重构**：① 分类改为二级联动；② 新增 3 个 SSE 流式端点逐题推送卡片；③ 每道题独立卡片（答案折叠+来源标注+加入记录）；④ `Interviewer` 新增 `start_interview_structured` 等 3 个方法；⑤ 新增 `POST /api/records`。 |
| 2026-04-28 19:45 | **删除问答对功能**：移除前端导航、4 个 `/api/qa/*` 端点、`QAGenerator` 导出、3 个 QA prompt 模板，`qa_gen` 改为可选参数。 |
| 2026-04-28 20:00 | **智能问答页重建**：重写对话框式 UI + SSE 流式输出，`/api/chat/stream` 增加 `source_titles`，检索到知识时标注来源，可加入记录。 |
| 2026-04-28 20:15 | **CLAUDE.md 全面同步**：项目结构、模块说明、API 表、前端架构、数据存储、路线图与代码实际状态全面对齐。 |
| 2026-04-30 15:50 | **提示词全面优化**：9 个 YAML prompt 模板升级到 v2.0/v2.1，面试类 prompt 改为一线互联网面试官风格，强调真实面试场景、高频真题、工程实践，禁止纯定义题和八股文。智能问答改为"知识库参考 + LLM 自身知识"模式。 |
| 2026-04-30 16:00 | **记录管理详情模态框**：记录管理页表格行可点击，弹出详情模态框显示完整问答内容；面试记录自动解析结构化元数据（类型/难度/分类/来源）。 |
| 2026-04-30 16:35 | **面试交互反馈 + 智能问答会话记忆**：① 面试交互/批量/评估模式添加 thinking SSE 事件和前端计时器（显示等待秒数）+ 错误处理；② 修复 `intDifficulty`/`batchDifficulty` 未声明变量；③ 修复 `/api/chat/stream` memory bug（只存 user 不存 assistant）；④ 智能问答页重构为会话侧边栏布局，支持新建/切换/删除会话，多轮对话记忆持久化；⑤ 新增 `PUT /api/sessions/{id}` 重命名端点；⑥ 修复 CSS `.chat-msg`/`.chat-bubble` 被困在 media query 内的 bug。 |
