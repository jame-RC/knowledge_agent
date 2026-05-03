# Knowledge Agent v2.3

智能知识管理与 AI 面试系统 — 基于 DeepSeek V4 + FastAPI + ChromaDB 构建，支持文件/网页导入、自动层级分类、混合检索、SSE 流式面试、项目拷打等。

## 功能亮点

### 知识库管理
- **多格式导入** — 支持 Markdown、PDF、TXT、网页 URL 导入，文件拖拽/文本粘贴均可
- **SPA 深度抓取** — Playwright 渲染 + 侧边栏爬取 + GitHub raw fallback，自动处理 Docsify/Vue/React 站点
- **层级自动分类** — LLM 自动将内容归入 12 主类 × 3-6 子类的二级体系，支持动态创建新类
- **智能摘要** — 自动生成 500 字技术摘要，知识卡片悬停预览
- **混合检索** — BM25 + ChromaDB 向量检索 + RRF 融合 + Cross-encoder 精排

### 模拟面试
- **批量出题** — SSE 流式逐题生成，每道题独立卡片（题干 + 考察点 + 参考答案 + 知识来源）
- **交互模式** — 模拟真实面试多轮对话，评估回答后 3 秒自动出下一题，出题深度逐轮推进
- **题型偏好** — 可选概念辨析/原理深挖/工程实践/方案设计，LLM 按偏好轮换
- **项目拷打** — 上传项目文件夹或输入 GitHub 链接，AI 分析代码后生成简历描述和面试提问（信息不对称设计）

### 智能问答
- **多轮对话** — 会话侧边栏，支持新建/切换/删除会话，对话记忆持久化
- **SSE 流式回复** — 逐 token 实时输出，标注知识来源

### 其他
- **记录管理** — 面试题/对话一键保存，分类筛选，JSON 导出
- **SSE 进度条** — 文件/URL 导入实时显示 4 阶段进度
- **Docker 部署** — Dockerfile + docker-compose 一键启动

## 快速开始

### 环境要求
- Python 3.10+
- Node.js（Playwright 渲染可选）
- Chrome（SPA 深度抓取可选）

### 安装

```bash
git clone https://github.com/jame-RC/knowledge_agent.git
cd knowledge_agent

# 创建虚拟环境
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# 安装依赖
pip install -r requirements.txt

# 安装 Playwright 浏览器（可选，用于 SPA 抓取）
playwright install chromium

# 配置 API Key
echo 'HELLO_AGENTS_API_KEY=your-deepseek-api-key' > .env
echo 'HELLO_AGENTS_BASE_URL=https://api.deepseek.com/anthropic' >> .env
echo 'HELLO_AGENTS_MODEL=deepseek-v4-flash' >> .env
```

### 启动

```bash
python main.py
```

打开浏览器访问 **http://localhost:7860**

### Docker 部署

```bash
docker-compose up -d
```

## 项目结构

```
knowledge_agent/
├── main.py                         # FastAPI 入口（44 个端点）
├── Dockerfile / docker-compose.yml # 容器化部署
├── requirements.txt
├── .env                            # LLM 配置
├── README.md
├── templates/index.html            # SPA 入口
├── static/
│   ├── css/style.css
│   └── js/app.js                   # 前端 SPA（6 页面）
├── tests/                          # 300+ 单元测试
├── data/
│   ├── knowledge/                  # 知识库（二级目录 + ChromaDB 向量）
│   ├── records/qa_records.json     # 问答记录
│   └── sessions/                   # 对话记忆
└── knowledge_agent/                # 核心模块
    ├── config.py                   # 层级分类（12 主类 × 3-6 子类）
    ├── knowledge_base.py           # CRUD + 分类/摘要 + 向量索引
    ├── hybrid_search.py            # BM25 + RRF + Cross-encoder
    ├── web_loader.py               # SPA 深度抓取 + GitHub fallback
    ├── project_analyzer.py         # 项目分析（目录扫描/GitHub clone）
    ├── interviewer.py              # 结构化面试 + 多轮追踪
    ├── memory.py                   # 对话/面试记忆
    ├── cache.py                    # 缓存 + 查询缓存
    ├── agent_orchestrator.py       # Agent 编排路由
    ├── observability.py            # 日志/指标/健康检查
    └── prompts/                    # 12 个 YAML Prompt 模板
```

## API 概览

| 方法 | 路径 | 功能 |
|------|------|------|
| GET | `/api/stats` | 知识库统计 |
| GET | `/api/categories` | 层级分类 |
| GET | `/api/knowledge` | 列出知识（支持筛选/搜索） |
| GET | `/api/knowledge/hybrid-search` | 混合检索 |
| POST | `/api/knowledge/import-file` | SSE 流式导入文件 |
| POST | `/api/knowledge/import-url` | SSE 流式导入 URL |
| POST | `/api/interview/generate/stream` | SSE 流式批量出题 |
| POST | `/api/interview/interactive/stream` | SSE 流式交互面试 |
| POST | `/api/interview/evaluate/stream` | SSE 流式评估 |
| POST | `/api/project/analyze-github` | 分析 GitHub 仓库 |
| POST | `/api/project/analyze-folder` | 分析上传文件夹 |
| POST | `/api/project/generate-resume` | SSE 流式生成简历 |
| POST | `/api/project/generate-interview` | SSE 流式生成项目面试题 |
| POST | `/api/chat/stream` | SSE 流式智能问答 |

> 共 44 个端点，完整列表见 [CLAUDE.md](./CLAUDE.md)

## 技术栈

| 组件 | 方案 |
|------|------|
| LLM | DeepSeek V4（通过 hello_agents / Anthropic 兼容接口） |
| Web 框架 | FastAPI + uvicorn |
| 前端 | 原生 HTML/CSS/JS SPA |
| 向量数据库 | ChromaDB |
| 嵌入模型 | all-MiniLM-L6-v2 |
| 混合检索 | BM25 + RRF + Cross-encoder |
| 文档解析 | markitdown, pypdf |
| 网页抓取 | requests + BeautifulSoup4 + Playwright |
| 部署 | Docker + docker-compose |

## 截图

![仪表盘](./data/temp/01_dashboard.png)
![知识库](./data/temp/02_knowledge.png)
![模拟面试-批量出题](./data/temp/03_interview_batch.png)

## 测试

```bash
pytest tests/ -x -q
# 300+ 用例，覆盖 10 个核心模块
```

## License

MIT
