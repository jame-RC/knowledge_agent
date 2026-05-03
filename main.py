#!/usr/bin/env python3
"""知识库 Agent - FastAPI Server (v2.3)

v2.3 新特性：
- 项目拷打：上传项目/导入GitHub → AI 分析 → 生成简历描述 + 面试提问
- 面试流式逐题生成：一题一调用，SSE 逐题推送卡片
- 知识导入 SSE 进度条：文件/URL 导入实时显示进度

v2.2 已有：SSE 流式输出、混合检索（BM25+RRF+Cross-encoder）、SPA 深度抓取
v2.1 已有：Agent 编排、对话记忆、工具调用、缓存、可观测性
"""

import io, os, sys, json, hashlib, asyncio
from pathlib import Path
from datetime import datetime
from typing import Optional, AsyncIterator
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, UploadFile, File, Form, Query, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

import uvicorn

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

env_path = Path(__file__).parent / ".env"
load_dotenv(env_path, override=True)
if os.environ.get("SSL_CERT_FILE") and not os.path.exists(os.environ["SSL_CERT_FILE"]):
    del os.environ["SSL_CERT_FILE"]

from hello_agents import HelloAgentsLLM
from knowledge_agent import (
    Config, KnowledgeBase, WebLoader,
    Interviewer, QARecords,
    # 新增优化模块
    ConversationMemory, InterviewMemory,
    KnowledgeToolAgent,
    CachedKnowledgeBase, QueryCache,
    AgentLogger, MetricsCollector, HealthChecker,
    AgentOrchestrator,
    # 混合检索
    HybridSearchEngine,
    # 项目分析
    ProjectAnalyzer,
)

# 路径配置
BASE_DIR = Path(__file__).parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"
DATA_DIR = BASE_DIR / "data"

# ─── Globals ───

config = Config()
kb: KnowledgeBase = None
kb_cached = None  # 带缓存的知识库
web_loader: WebLoader = None
records: QARecords = None
interviewer: Interviewer = None
llm: HelloAgentsLLM = None

# 新增优化组件
memory: ConversationMemory = None
interview_memory: InterviewMemory = None
tool_agent: KnowledgeToolAgent = None
query_cache: QueryCache = None
logger: AgentLogger = None
metrics: MetricsCollector = None
orchestrator: AgentOrchestrator = None
health_checker: HealthChecker = None
hybrid_search: HybridSearchEngine = None
project_analyzer: ProjectAnalyzer = None
_project_sessions: dict[str, dict] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    global llm, kb, kb_cached, web_loader, records, interviewer
    global memory, interview_memory, tool_agent, query_cache
    global logger, metrics, orchestrator, health_checker, hybrid_search

    print("=" * 50)
    print("🚀 知识库 Agent v2.3 启动中...")
    print("=" * 50)

    # 1. 初始化 LLM
    print("\n[1/9] 初始化 LLM...")
    llm = HelloAgentsLLM(provider="deepseek")
    print(f"   ✓ LLM: {llm.model}")

    # 2. 初始化日志和监控
    print("\n[2/9] 初始化日志和监控...")
    logger = AgentLogger("main", log_dir=DATA_DIR / "logs")
    metrics = MetricsCollector(storage_dir=DATA_DIR / "metrics")
    health_checker = HealthChecker()
    print("   ✓ 日志和监控就绪")

    # 3. 初始化知识库（带缓存）
    print("\n[3/9] 初始化知识库...")
    kb = KnowledgeBase(llm, config)
    kb_cached = CachedKnowledgeBase(kb)
    print("   ✓ 知识库就绪")
    print(f"   ✓ 分类: {len(kb.list_categories())} 个")

    # 4. 初始化混合检索引擎
    print("\n[4/9] 初始化混合检索...")
    hybrid_search = HybridSearchEngine(kb)
    print("   ✓ 混合检索引擎就绪")

    # 5. 初始化记忆系统
    print("\n[5/9] 初始化记忆系统...")
    memory = ConversationMemory(
        max_turns=10,
        ttl_hours=24,
        storage_dir=DATA_DIR / "sessions"
    )
    interview_memory = InterviewMemory(
        max_turns=20,
        ttl_hours=48,
        storage_dir=DATA_DIR / "interviews"
    )
    print("   ✓ 对话记忆就绪")
    print("   ✓ 面试记忆就绪")

    # 6. 初始化缓存
    print("\n[6/9] 初始化缓存系统...")
    query_cache = QueryCache(max_size=1000)
    print("   ✓ 查询缓存就绪")

    # 7. 初始化工具 Agent
    print("\n[7/9] 初始化工具 Agent...")
    web_loader = WebLoader(llm, kb)
    records = QARecords(config)
    interviewer = Interviewer(llm, kb, records, config)
    tool_agent = KnowledgeToolAgent(llm, kb, interviewer)
    print("   ✓ 工具 Agent 就绪")

    # 8. 初始化编排器
    print("\n[8/9] 初始化 Agent 编排器...")
    orchestrator = AgentOrchestrator(
        llm=llm,
        kb=kb_cached,
        interviewer=interviewer,
        tool_agent=tool_agent,
        memory=memory
    )
    print("   ✓ 编排器就绪")

    # 9. 注册健康检查
    print("\n[9/9] 注册健康检查...")
    health_checker.register("llm", lambda: (True, "OK"))
    health_checker.register("knowledge_base", lambda: (
        kb.get_stats()["total"] >= 0,
        f"{kb.get_stats()['total']} 条知识"
    ))
    health_checker.register("hybrid_search", lambda: (
        hybrid_search is not None,
        "混合检索引擎已就绪"
    ))
    print("   ✓ 健康检查就绪")

    print("\n" + "=" * 50)
    print(f"🎉 启动完成！访问: http://localhost:{os.environ.get('PORT', '7860')}")
    print("=" * 50 + "\n")

    logger.info("系统启动完成", extra={"version": "2.1.0"})

    yield

    # 清理
    print("\n正在关闭服务...")
    logger.info("系统关闭")


app = FastAPI(lifespan=lifespan, title="知识库 Agent v2.3")

# 挂载静态文件
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ─── Helpers ───

def _cats():
    """返回层级分类结构 {main_cat: [sub_cats]}"""
    return kb.list_categories()


def _ok(data=None, msg="ok"):
    return JSONResponse({"status": "ok", "data": data, "msg": msg})


def _err(msg: str, code=400):
    return JSONResponse({"status": "error", "msg": msg}, status_code=code)


# ─── Streaming Helpers ───

def _sse_event(event: str, data: dict) -> str:
    """构建 SSE 事件字符串"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _stream_llm_response(
    messages: list,
    event_prefix: str = "chunk",
    extra_start: Optional[dict] = None,
    extra_done: Optional[dict] = None
) -> AsyncIterator[str]:
    """通用的 LLM 流式响应生成器"""
    # 发送开始事件
    if extra_start:
        yield _sse_event(f"{event_prefix}_start", extra_start)
    else:
        yield _sse_event(f"{event_prefix}_start", {"status": "started"})

    # 流式输出 token
    full_text = ""
    try:
        async for chunk in llm.astream_invoke(messages):
            full_text += chunk
            yield _sse_event(event_prefix, {"token": chunk})
    except Exception as e:
        yield _sse_event("error", {"message": str(e)})
        return

    # 发送完成事件
    done_data = {"content": full_text, "status": "done"}
    if extra_done:
        done_data.update(extra_done)
    yield _sse_event(f"{event_prefix}_done", done_data)


# ─── 智能路由 API ───

@app.post("/api/chat")
def chat(message: str = Form(""), session_id: str = Form("")):
    """智能对话入口 - 自动路由到合适的 Agent"""
    if not message.strip():
        return _err("请输入消息")

    if not session_id:
        session_id = hashlib.md5(f"{datetime.now()}".encode()).hexdigest()[:16]

    try:
        result = orchestrator.process(message, session_id)

        return _ok({
            "session_id": session_id,
            "intent": {
                "agent": result["intent"].primary_agent,
                "confidence": result["intent"].confidence,
                "task_type": result["intent"].task_type
            },
            "response": result["result"].get("response", ""),
            "suggestions": result["result"].get("suggestions", []),
            "tool_calls": result["result"].get("tool_calls", [])
        })
    except Exception as e:
        logger.error(f"Chat error: {e}", exc_info=True)
        return _err(f"处理失败: {str(e)}")


@app.post("/api/chat/stream")
async def chat_stream(
    message: str = Form(""),
    session_id: str = Form(""),
    stream_mode: str = Form("qa")
):
    """SSE 流式对话 - 逐 token 实时返回

    stream_mode:
        - "qa": 基于知识库的问答流式输出
        - "chat": 自由对话流式输出
    """
    if not message.strip():
        return _err("请输入消息")

    if not session_id:
        session_id = hashlib.md5(f"{datetime.now()}".encode()).hexdigest()[:16]

    # 获取上下文
    context = memory.get_context(session_id) if memory else []

    source_titles = []

    if stream_mode == "chat":
        system_prompt = "你是知识库 Agent 助手，帮助用户管理知识、模拟面试。请友好地回答用户问题。"
        messages = [{"role": "system", "content": system_prompt}]
        messages.extend(context[-5:])
        messages.append({"role": "user", "content": message})
    else:
        # QA 模式：知识库参考 + LLM 自身知识
        knowledge_texts = kb.semantic_search(message, top_k=3)
        if knowledge_texts:
            source_titles = [k.get('title', '') for k in knowledge_texts if k.get('title')]
            ctx = "\n\n".join([
                f"【{k.get('title', '')}】\n{k.get('summary', '')}\n{k.get('content', '')[:2000]}"
                for k in knowledge_texts
            ])
            system_prompt = (
                f"你是一位专业的技术顾问，擅长回答技术面试和工程实践相关的问题。\n\n"
                f"## 回答策略\n"
                f"1. **优先参考知识库**：以下知识内容是参考资料，引用时标注【原文】\n"
                f"2. **补充自身知识**：知识库不够完整时，基于你的知识补充回答，标注【补充】\n"
                f"3. **面试导向**：如果问题和面试相关，结合真实面试场景回答\n"
                f"4. **实用优先**：给出对用户有实际帮助的回答，不要只罗列概念\n\n"
                f"## 参考知识\n{ctx}\n\n"
                f"回答末尾请注明 '📄 参考来源：' 后接引用的知识标题（如有）。"
            )
        else:
            system_prompt = (
                f"你是一位专业的技术顾问，擅长回答技术面试和工程实践相关的问题。\n"
                f"知识库中没有找到直接相关内容，请基于你的知识回答。"
                f"如果问题和面试相关，结合真实面试场景给出建议。"
            )

        messages = [{"role": "system", "content": system_prompt}]
        messages.extend(context[-3:])
        messages.append({"role": "user", "content": message})

    async def generate():
        # 先存 user 消息（为后续轮次提供上下文）
        if memory and session_id:
            memory.add(session_id, "user", message)

        full_response = ""
        try:
            yield _sse_event("chat_start", {"session_id": session_id, "source_titles": source_titles})
            async for chunk in llm.astream_invoke(messages):
                full_response += chunk
                yield _sse_event("chunk", {"token": chunk})
            yield _sse_event("chat_done", {"session_id": session_id, "status": "done"})
        except Exception as e:
            yield _sse_event("error", {"message": str(e)})

        # 存 assistant 回复
        if memory and session_id and full_response:
            memory.add(session_id, "assistant", full_response)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )


@app.get("/api/sessions")
def list_sessions():
    sessions = memory.list_active_sessions()
    return _ok({"sessions": sessions})


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str):
    context = memory.get_context(session_id)
    summary = memory.get_session_summary(session_id)
    return _ok({
        "session_id": session_id,
        "summary": summary,
        "messages": context
    })


@app.delete("/api/sessions/{session_id}")
def clear_session(session_id: str):
    memory.clear_session(session_id)
    return _ok({"cleared": True})


@app.put("/api/sessions/{session_id}")
def rename_session(session_id: str, title: str = Form("")):
    """重命名会话"""
    if not title.strip():
        return _err("标题不能为空")
    if session_id not in memory.sessions:
        return _err("会话不存在", code=404)
    memory.session_meta[session_id]["title"] = title.strip()
    memory._save_session(session_id)
    return _ok({"renamed": True})


# ─── 面试记忆 API ───

@app.post("/api/interview/start")
def interview_start(category: str = Form(""), difficulty: str = Form("中等")):
    if not category:
        return _err("请选择面试领域")

    session_id = hashlib.md5(f"interview_{datetime.now()}".encode()).hexdigest()[:16]
    interview_memory.start_interview(session_id, category, difficulty)

    result = interviewer.interactive_interview(category, difficulty)

    if result and "题目:" in result:
        question_text = result.split("题目:")[1].split("\n")[0].strip()
        interview_memory.add_question(session_id, {
            "question": question_text,
            "difficulty": difficulty
        })

    return _ok({
        "session_id": session_id,
        "result": result
    })


@app.post("/api/interview/{session_id}/answer")
def interview_answer(session_id: str, answer: str = Form("")):
    if not answer.strip():
        return _err("请输入回答")

    result = interviewer.evaluate_answer(answer)
    interview_memory.add_answer(session_id, answer)

    return _ok({
        "session_id": session_id,
        "evaluation": result
    })


@app.get("/api/interview/{session_id}/summary")
def interview_summary(session_id: str):
    summary = interview_memory.get_interview_summary(session_id)
    if not summary:
        return _err("面试会话不存在")

    return _ok(summary)


# ─── 健康检查 & 指标 ───

@app.get("/api/health")
def health_check():
    result = health_checker.check_all()
    status_code = 200 if result["overall_healthy"] else 503
    return JSONResponse(result, status_code=status_code)


@app.get("/api/metrics")
def get_metrics():
    return _ok({
        "agents": metrics.get_agent_stats(),
        "query_cache": query_cache.get_stats(),
        "hybrid_search": hybrid_search.get_stats() if hybrid_search else {},
    })


# ────────────────── Dashboard ──────────────────

@app.get("/api/stats")
def get_stats():
    k = kb_cached.get_stats()
    r = records.get_stats()
    daily = sum(
        1 for _ in records.list_records("", 9999)
        if _.get("created_at", "").startswith(datetime.now().strftime("%Y-%m-%d"))
    )
    return _ok({
        "knowledge_total": k["total"],
        "categories": k["main_categories"],
        "category_counts": k["category_counts"],
        "records_total": r["total"],
        "records_by_type": r["by_type"],
        "daily_new": daily,
    })


@app.get("/api/recent")
def get_recent():
    recent_k = kb_cached.list_knowledge()[-5:][::-1] if kb_cached.list_knowledge() else []
    recent_r = records.list_records("", 5)
    return _ok({
        "knowledge": [
            {"id": it.get("id"), "title": it.get("title"), "category": it.get("category")}
            for it in recent_k
        ],
        "records": [
            {"id": it.get("id"), "question": it.get("question", "")[:80],
             "category": it.get("category"), "type": it.get("type", "qa"),
             "created_at": it.get("created_at", "")}
            for it in recent_r
        ],
    })


# ────────────────── Knowledge Base ──────────────────

@app.get("/api/categories")
def list_categories():
    return _ok(_cats())


@app.get("/api/knowledge")
def list_knowledge(
    category: str = Query(""),
    sub_category: str = Query(""),
    search: str = Query(""),
    search_mode: str = Query("semantic")
):
    """列出知识 / 搜索

    search_mode:
        - "semantic": 纯向量语义检索（默认）
        - "hybrid": BM25 + 向量混合检索 + Cross-encoder 精排
    """
    if search:
        if search_mode == "hybrid" and hybrid_search:
            results = hybrid_search.search(search, top_k=10)
        else:
            results = kb_cached.semantic_search(search)
        return _ok(results)
    items = kb_cached.list_knowledge(category, sub_category=sub_category) if category else kb_cached.list_knowledge()
    return _ok(items)


@app.get("/api/knowledge/hybrid-search")
def hybrid_knowledge_search(
    q: str = Query(""),
    top_k: int = Query(5),
    hybrid: bool = Query(True),
    rerank: bool = Query(True)
):
    """混合搜索专用端点

    支持 BM25 + 向量 RRF 融合 + Cross-encoder 精排

    Args:
        q: 查询文本
        top_k: 返回数量
        hybrid: 是否启用混合检索（关闭则仅向量检索）
        rerank: 是否启用 Cross-encoder 精排
    """
    if not q.strip():
        return _err("请输入查询关键词")

    if not hybrid_search:
        return _err("混合检索引擎未初始化")

    results = hybrid_search.search(
        q.strip(),
        top_k=top_k,
        enable_hybrid=hybrid,
        enable_rerank=rerank
    )
    return _ok({
        "results": results,
        "search_mode": "hybrid" if hybrid else "semantic",
        "rerank": rerank,
        "engine_stats": hybrid_search.get_stats()
    })


@app.get("/api/knowledge/{doc_id}")
def get_knowledge(doc_id: str):
    doc = kb_cached.get_knowledge(doc_id)
    if not doc:
        raise HTTPException(404, "未找到该知识")
    return _ok(doc)


@app.post("/api/knowledge/import-file")
async def import_file(file: UploadFile = File(...)):
    suffix = Path(file.filename).suffix.lower()
    if suffix not in config.SUPPORTED_FILE_EXTENSIONS:
        return _err(f"不支持的文件格式: {suffix}")
    tmp = config.TEMP_DIR / f"upload_{hashlib.md5(file.filename.encode()).hexdigest()[:8]}{suffix}"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    content = await file.read()
    tmp.write_bytes(content)

    async def generate():
        try:
            # Phase 1: 提取文本
            yield _sse_event("progress", {"phase": "extract", "message": "正在解析文件...", "progress": 10})
            await asyncio.sleep(0)

            fp = Path(str(tmp))
            text = await asyncio.to_thread(kb._extract_text, fp)
            if not text.strip():
                yield _sse_event("error", {"message": "未能从文件提取到文本内容"})
                return

            # Phase 2: 分类
            yield _sse_event("progress", {"phase": "classify", "message": "正在自动分类...", "progress": 30})
            await asyncio.sleep(0)
            main_cat, sub_cat = await asyncio.to_thread(kb._classify, text)

            # Phase 3: 摘要
            yield _sse_event("progress", {"phase": "summarize", "message": "正在生成摘要...", "progress": 60})
            await asyncio.sleep(0)
            summary = await asyncio.to_thread(kb._summarize, text)

            # Phase 4: 构建文档 + 索引
            yield _sse_event("progress", {"phase": "index", "message": "正在构建向量索引...", "progress": 85})
            await asyncio.sleep(0)

            doc_id = hashlib.md5(text[:500].encode()).hexdigest()[:12]
            title = fp.stem or f"knowledge_{doc_id}"
            source_info = {"source": str(fp), "type": "file", "file_ext": suffix}

            def store():
                cat_dir = config.get_category_dir(main_cat, sub_cat)
                doc = {
                    "id": doc_id, "title": title,
                    "category": main_cat, "sub_category": sub_cat,
                    "summary": summary, "content": text, "metadata": source_info,
                    "created_at": datetime.now().isoformat(),
                }
                cat_dir.mkdir(parents=True, exist_ok=True)
                with open(cat_dir / f"{doc_id}.json", "w", encoding="utf-8") as f:
                    json.dump(doc, f, ensure_ascii=False, indent=2)
                with open(cat_dir / f"{doc_id}.md", "w", encoding="utf-8") as f:
                    f.write(f"# {title}\n\n- **分类**: {main_cat} > {sub_cat}\n- **来源**: {source_info['source']}\n\n## 摘要\n\n{summary}\n\n## 正文\n\n{text}\n")
                chunks = kb._chunk_text(text, doc_id)
                kb._index_chunks(chunks)

            await asyncio.to_thread(store)

            yield _sse_event("progress", {"phase": "done", "message": "导入完成", "progress": 100})
            yield _sse_event("done", {
                "doc_id": doc_id,
                "title": title,
                "category": f"{main_cat} > {sub_cat}",
                "message": f"✅ 已导入「{title}」→ {main_cat} > {sub_cat}"
            })
        except Exception as e:
            yield _sse_event("error", {"message": str(e)})
        finally:
            if tmp.exists():
                tmp.unlink()

    kb_cached.invalidate_cache()
    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}
    )


@app.post("/api/knowledge/import-text")
def import_text(text: str = Form(""), title: str = Form("")):
    if not text.strip():
        return _err("请输入内容")
    result = kb.import_text(text, title or None)
    kb_cached.invalidate_cache()
    return _ok({"result": result})


@app.post("/api/knowledge/import-url")
async def import_url_stream(url: str = Form(""), depth: str = Form("single")):
    """SSE 流式导入 URL，支持进度反馈"""
    if not url.strip():
        return _err("请输入网址")

    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    async def generate():
        try:
            # Phase 1: 获取网页
            yield _sse_event("progress", {"phase": "fetch", "message": "正在获取网页内容...", "progress": 5})
            await asyncio.sleep(0)

            if depth == "full":
                text = await asyncio.to_thread(web_loader._load_deep, url, "", None)
                page_title = url
            else:
                text = await asyncio.to_thread(web_loader._fetch_url, url)
                if not text.strip():
                    yield _sse_event("error", {"message": f"无法获取网页内容: {url}"})
                    return

                # SPA 检测
                if web_loader._needs_dynamic_render(text):
                    yield _sse_event("progress", {"phase": "render", "message": "检测到动态页面，正在渲染...", "progress": 15})
                    await asyncio.sleep(0)
                    rendered = await asyncio.to_thread(web_loader._fetch_with_playwright, url)
                    if rendered and len(web_loader._clean_html(rendered).strip()) > 500:
                        text = rendered
                    else:
                        yield _sse_event("progress", {"phase": "crawl", "message": "正在深度抓取...", "progress": 15})
                        await asyncio.sleep(0)
                        text = await asyncio.to_thread(web_loader._load_deep, url, "", None)

                # 清理 HTML
                yield _sse_event("progress", {"phase": "clean", "message": "正在提取文本...", "progress": 25})
                await asyncio.sleep(0)
                text = await asyncio.to_thread(web_loader._clean_html, text)
                if len(text) > 100000:
                    text = text[:100000]
                page_title = url

            if not text.strip():
                yield _sse_event("error", {"message": "未能从网页提取到文本内容"})
                return

            # Phase 2: 分类
            yield _sse_event("progress", {"phase": "classify", "message": "正在自动分类...", "progress": 45})
            await asyncio.sleep(0)
            main_cat, sub_cat = await asyncio.to_thread(kb._classify, text)

            # Phase 3: 摘要
            yield _sse_event("progress", {"phase": "summarize", "message": "正在生成摘要...", "progress": 65})
            await asyncio.sleep(0)
            summary = await asyncio.to_thread(kb._summarize, text)

            # Phase 4: 存储 + 索引
            yield _sse_event("progress", {"phase": "index", "message": "正在构建向量索引...", "progress": 85})
            await asyncio.sleep(0)

            doc_id = hashlib.md5(text[:500].encode()).hexdigest()[:12]
            title = page_title.split("/")[-1] or f"url_{doc_id}"
            source_info = {"source": url, "type": "url"}

            def store():
                cat_dir = config.get_category_dir(main_cat, sub_cat)
                doc = {
                    "id": doc_id, "title": title,
                    "category": main_cat, "sub_category": sub_cat,
                    "summary": summary, "content": text, "metadata": source_info,
                    "created_at": datetime.now().isoformat(),
                }
                cat_dir.mkdir(parents=True, exist_ok=True)
                with open(cat_dir / f"{doc_id}.json", "w", encoding="utf-8") as f:
                    json.dump(doc, f, ensure_ascii=False, indent=2)
                with open(cat_dir / f"{doc_id}.md", "w", encoding="utf-8") as f:
                    f.write(f"# {title}\n\n- **分类**: {main_cat} > {sub_cat}\n- **来源**: {url}\n\n## 摘要\n\n{summary}\n\n## 正文\n\n{text}\n")
                chunks = kb._chunk_text(text, doc_id)
                kb._index_chunks(chunks)

            await asyncio.to_thread(store)

            yield _sse_event("progress", {"phase": "done", "message": "导入完成", "progress": 100})
            yield _sse_event("done", {
                "doc_id": doc_id, "title": title,
                "category": f"{main_cat} > {sub_cat}",
                "message": f"✅ 已导入「{title}」→ {main_cat} > {sub_cat}"
            })
        except Exception as e:
            yield _sse_event("error", {"message": str(e)})

    kb_cached.invalidate_cache()
    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}
    )


@app.put("/api/knowledge/{doc_id}")
def update_knowledge(doc_id: str, title: str = Form("")):
    if not title.strip():
        return _err("标题不能为空")
    ok_ = kb.update_knowledge(doc_id, {"title": title.strip()})
    if not ok_:
        raise HTTPException(404, "未找到该知识")
    kb_cached.invalidate_cache(doc_id)
    return _ok({"updated": True})

@app.delete("/api/knowledge/{doc_id}")
def delete_knowledge(doc_id: str):
    ok_ = kb.delete_knowledge(doc_id)
    kb_cached.invalidate_cache(doc_id)
    return _ok({"deleted": ok_})


# ────────────────── Interview ──────────────────

@app.post("/api/interview/generate")
def interview_generate(category: str = Form(""), num: int = Form(5), difficulty: str = Form("中等")):
    if not category:
        return _err("请选择面试领域")
    result = interviewer.start_interview(category, num, difficulty)
    return _ok({"result": result})


@app.post("/api/interview/generate/stream")
async def interview_generate_stream(
    category: str = Form(""),
    sub_category: str = Form(""),
    num: int = Form(5),
    difficulty: str = Form("中等"),
    question_types: str = Form("")
):
    """SSE 流式面试题生成 — 逐题推送"""
    if not category:
        return _err("请选择面试领域")

    async def generate():
        try:
            yield _sse_event("thinking", {"message": "正在准备知识内容..."})

            # 预先检索知识（避免每道题重复检索）
            knowledge_texts, source_titles = interviewer._get_knowledge_with_sources(
                category, sub_category)
            if not knowledge_texts:
                yield f"event: error\ndata: {json.dumps({'message': f'分类「{category}」下没有知识内容，请先导入知识。'}, ensure_ascii=False)}\n\n"
                return

            interviewer.history = []
            previous_questions = []

            for i in range(num):
                yield _sse_event("thinking", {
                    "message": f"正在生成第 {i+1}/{num} 道题...",
                    "current": i + 1,
                    "total": num
                })
                # 让出事件循环，确保 thinking 事件先刷到客户端
                await asyncio.sleep(0)

                q = await asyncio.to_thread(
                    interviewer.generate_single_question,
                    category, sub_category, difficulty,
                    knowledge_texts=knowledge_texts,
                    source_titles=source_titles,
                    previous_questions=previous_questions,
                    question_types=question_types)

                if not q:
                    yield f"event: error\ndata: {json.dumps({'message': f'第 {i+1} 道题生成失败，请重试'}, ensure_ascii=False)}\n\n"
                    continue

                q["index"] = i + 1
                q["total"] = num
                q["source_titles"] = source_titles
                previous_questions.append(q)

                html = interviewer.format_question_card(q)
                yield f"event: question\ndata: {json.dumps({'html': html, 'index': i+1, 'total': num, 'question': q}, ensure_ascii=False)}\n\n"

            yield f"event: done\ndata: {json.dumps({'total': num})}\n\n"
        except Exception as e:
            yield f"event: error\ndata: {json.dumps({'message': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}
    )


@app.post("/api/interview/interactive")
def interview_interactive(category: str = Form(""), difficulty: str = Form("中等")):
    if not category:
        return _err("请选择面试领域")
    result = interviewer.interactive_interview(category, difficulty)
    return _ok({"result": result})


@app.post("/api/interview/interactive/stream")
async def interview_interactive_stream(
    category: str = Form(""),
    sub_category: str = Form(""),
    difficulty: str = Form("中等")
):
    """SSE 流式交互面试"""
    if not category:
        return _err("请选择面试领域")

    async def gen():
        try:
            yield _sse_event("thinking", {"message": "正在生成面试题，请稍候..."})
            question, source_titles = interviewer.interactive_interview_structured(
                category, sub_category, difficulty)
            q_html = interviewer.format_question_card({
                "index": 1, "total": 1,
                "question": question.get("question", ""),
                "type": question.get("type", ""),
                "difficulty": difficulty,
                "examination_points": question.get("examination_points", []),
                "hints": question.get("hints", []),
                "reference_answer": question.get("reference_answer", {}),
                "source_titles": source_titles,
            })
            yield f"event: question\ndata: {json.dumps({'html': q_html, 'question': question}, ensure_ascii=False)}\n\n"
            yield f"event: done\ndata: {json.dumps({})}\n\n"
        except Exception as e:
            yield f"event: error\ndata: {json.dumps({'message': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}
    )


@app.post("/api/interview/evaluate")
def interview_evaluate(answer: str = Form("")):
    if not answer.strip():
        return _err("请输入回答")
    result = interviewer.evaluate_answer(answer)
    return _ok({"result": result})


@app.post("/api/interview/evaluate/stream")
async def interview_evaluate_stream(answer: str = Form("")):
    """SSE 流式评估"""
    if not answer.strip():
        return _err("请输入回答")

    async def gen():
        try:
            yield _sse_event("thinking", {"message": "正在评估回答，请稍候..."})
            result = interviewer.evaluate_answer(answer)
            yield f"event: evaluation\ndata: {json.dumps({'html': result}, ensure_ascii=False)}\n\n"
            yield f"event: done\ndata: {json.dumps({})}\n\n"
        except Exception as e:
            yield f"event: error\ndata: {json.dumps({'message': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}
    )


@app.post("/api/records")
def add_interview_record(
    question: str = Form(""),
    answer: str = Form(""),
    category: str = Form(""),
    sub_category: str = Form(""),
    q_type: str = Form(""),
    difficulty: str = Form(""),
    source: str = Form("")
):
    """保存单条面试题到记录"""
    if not question.strip():
        return _err("题目不能为空")
    note_id = records.add_note(
        question=question.strip(),
        answer=f"【类型】{q_type}\n【难度】{difficulty}\n【分类】{category} > {sub_category}\n【来源】{source}\n\n{answer.strip()}",
        category=f"{category} > {sub_category}" if sub_category else category
    )
    return _ok({"id": note_id})


# ────────────────── Project Grilling ──────────────────

def _parse_json_response(text: str):
    """解析 LLM 返回的 JSON，处理 markdown 代码块包裹"""
    try:
        data = json.loads(text)
        return [data] if isinstance(data, dict) else data
    except json.JSONDecodeError:
        pass
    cleaned = __import__("re").sub(r'```(?:json)?\s*|\s*```', '', str(text)).strip()
    if cleaned:
        try:
            data = json.loads(cleaned)
            return [data] if isinstance(data, dict) else data
        except json.JSONDecodeError:
            pass
    m = __import__("re").search(r'\[[\s\S]*\]', str(text))
    if m:
        try:
            return json.loads(m.group())
        except json.JSONDecodeError:
            pass
    return []


def _format_project_question_card(q: dict) -> str:
    """生成项目面试题的 HTML 卡片"""
    idx = q.get("index", 1)
    q_type = q.get("question_type", "")
    difficulty = q.get("difficulty", "")
    question_text = q.get("question", "")
    exam_points = q.get("examination_points", [])
    follow_ups = q.get("follow_up_questions", [])
    ref = q.get("reference_answer", {})
    tags = q.get("tags", [])

    diff_colors = {"简单": "#4caf50", "中等": "#ff9800", "困难": "#f44336"}
    diff_color = diff_colors.get(difficulty, "#999")

    parts = [
        f'<div class="interview-card" style="background:var(--surface);border-radius:12px;padding:20px;margin-bottom:16px;box-shadow:var(--shadow-sm)">',
        f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">',
        f'<span style="font-weight:700;font-size:1.1em">第{idx}题</span>',
        f'<div style="display:flex;gap:8px">',
        f'<span style="background:{diff_color};color:#fff;padding:2px 10px;border-radius:12px;font-size:0.85em">{difficulty}</span>',
    ]
    if q_type:
        parts.append(f'<span style="background:var(--bg);padding:2px 10px;border-radius:12px;font-size:0.85em">{q_type}</span>')
    parts.append('</div></div>')

    # 题干
    parts.append(f'<div style="font-size:1.05em;line-height:1.7;margin-bottom:16px">{question_text}</div>')

    # 标签
    if tags:
        parts.append('<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px">')
        for t in tags:
            parts.append(f'<span style="background:var(--primary-light);color:var(--primary);padding:2px 8px;border-radius:8px;font-size:0.8em">{t}</span>')
        parts.append('</div>')

    # 考察点
    if exam_points:
        parts.append('<details style="margin-bottom:12px"><summary style="cursor:pointer;font-weight:600">🔍 考察点</summary>')
        parts.append('<ul style="margin-top:8px">')
        for p in exam_points:
            parts.append(f'<li>{p}</li>')
        parts.append('</ul></details>')

    # 追问
    if follow_ups:
        parts.append('<details style="margin-bottom:12px"><summary style="cursor:pointer;font-weight:600">💡 追问问题</summary>')
        parts.append('<ul style="margin-top:8px">')
        for f in follow_ups:
            parts.append(f'<li>{f}</li>')
        parts.append('</ul></details>')

    # 参考答案
    parts.append('<details style="margin-bottom:12px"><summary style="cursor:pointer;font-weight:600;color:var(--primary)">✅ 参考答案（点击展开）</summary>')
    for level, label in [("excellent", "优秀"), ("good", "良好"), ("pass", "合格")]:
        if ref.get(level):
            parts.append(f'<div style="margin-top:12px"><strong>【{label}】</strong></div>')
            parts.append(f'<div style="white-space:pre-wrap;line-height:1.7;margin-top:4px">{ref[level]}</div>')
    parts.append('</details>')

    # 加入记录按钮
    safe_q = question_text.replace("'", "\\'").replace("\n", "\\n")[:200]
    best_ans = ref.get("excellent") or ref.get("good") or ref.get("pass") or ""
    safe_ans = best_ans.replace("'", "\\'").replace("\n", "\\n")[:500]
    parts.append(f'''<div style="margin-top:16px;text-align:right">
        <button class="btn btn-sm" onclick="window._saveRecord('{safe_q}','{safe_ans}','{q.get("category","")}','','{q_type}','{difficulty}','{",".join(tags[:3])}')">📋 加入记录</button>
    </div>''')

    parts.append('</div>')
    return "\n".join(parts)


@app.post("/api/project/analyze-folder")
async def project_analyze_folder(
    files: list[UploadFile] = File(...),
    paths: str = Form("")
):
    """接收文件夹上传，分析项目结构"""
    global project_analyzer
    if project_analyzer is None:
        project_analyzer = ProjectAnalyzer(config)

    if not files:
        return _err("请选择文件夹")

    try:
        path_list = json.loads(paths or "[]")
    except json.JSONDecodeError:
        path_list = [{"name": f.filename, "path": f.filename} for f in files]

    if not path_list:
        return _err("无法解析文件路径")

    try:
        project_dir = project_analyzer.reconstruct_from_upload(files, path_list)
        analysis = project_analyzer.analyze_directory(project_dir)
        prompt_text = project_analyzer.format_for_prompt(analysis)
        project_id = hashlib.md5(str(project_dir).encode()).hexdigest()[:12]
        _project_sessions[project_id] = {
            "analysis": analysis,
            "prompt_text": prompt_text,
            "project_name": analysis.get("project_name", ""),
        }
        return _ok({
            "project_id": project_id,
            "analysis": analysis,
            "prompt_text": prompt_text,
            "project_name": analysis.get("project_name", ""),
            "tech_stack": analysis.get("tech_stack", []),
            "total_files": analysis.get("total_files", 0),
        })
    except Exception as e:
        logger.error(f"Project folder analysis error: {e}", exc_info=True)
        return _err(f"分析项目失败: {str(e)}")


@app.post("/api/project/analyze-github")
async def project_analyze_github(github_url: str = Form("")):
    """输入 GitHub URL，clone 并分析项目"""
    global project_analyzer
    if project_analyzer is None:
        project_analyzer = ProjectAnalyzer(config)

    if not github_url.strip():
        return _err("请输入 GitHub 仓库地址")

    if "github.com" not in github_url:
        return _err("目前仅支持 GitHub 仓库")

    try:
        analysis = project_analyzer.analyze_github(github_url.strip())
        prompt_text = project_analyzer.format_for_prompt(analysis)
        project_id = hashlib.md5(github_url.strip().encode()).hexdigest()[:12]
        _project_sessions[project_id] = {
            "analysis": analysis,
            "prompt_text": prompt_text,
            "project_name": analysis.get("project_name", ""),
        }
        return _ok({
            "project_id": project_id,
            "analysis": analysis,
            "prompt_text": prompt_text,
            "project_name": analysis.get("project_name", ""),
            "tech_stack": analysis.get("tech_stack", []),
            "total_files": analysis.get("total_files", 0),
        })
    except Exception as e:
        logger.error(f"GitHub analysis error: {e}", exc_info=True)
        return _err(f"分析 GitHub 仓库失败: {str(e)}")


@app.post("/api/project/generate-resume")
async def project_generate_resume(
    project_id: str = Form(""),
    requirements: str = Form("")
):
    """SSE 流式生成简历风格的项目描述

    requirements: 用户自定义的生成偏好（如"突出性能优化""面向金融行业"）
    """
    if project_id not in _project_sessions:
        return _err("项目会话不存在，请先分析项目")

    session = _project_sessions[project_id]

    user_req = requirements.strip()
    if not user_req:
        user_req = "无特殊要求，按通用标准生成即可。"

    async def generate():
        try:
            yield _sse_event("thinking", {"message": "正在生成简历描述..."})
            await asyncio.sleep(0)

            from knowledge_agent.prompts import default_manager as pm
            prompt = pm.render("project_resume",
                project_analysis=session["prompt_text"],
                user_requirements=user_req)

            messages = [{"role": "user", "content": prompt}]

            full_text = ""
            yield _sse_event("resume_start", {"status": "started"})
            async for chunk in llm.astream_invoke(messages):
                full_text += chunk
                yield _sse_event("resume_chunk", {"token": chunk})

            # 尝试解析结构化 JSON
            structured = None
            try:
                parsed = _parse_json_response(full_text)
                if parsed:
                    structured = parsed[0] if isinstance(parsed, list) else parsed
            except Exception:
                pass

            yield _sse_event("resume_done", {
                "content": full_text,
                "structured": structured,
                "status": "done"
            })
        except Exception as e:
            yield _sse_event("error", {"message": str(e)})

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive",
                 "X-Accel-Buffering": "no"}
    )


@app.post("/api/project/generate-interview")
async def project_generate_interview(
    project_id: str = Form(""),
    resume_text: str = Form(""),
    num: int = Form(5),
    difficulty: str = Form("中等")
):
    """SSE 流式生成项目面试提问 — 逐题推送卡片

    面试官视角只看简历描述(resume_text)，参考答案基于完整项目信息。
    """
    if project_id not in _project_sessions:
        return _err("项目会话不存在，请先分析项目")

    if not resume_text.strip():
        return _err("请先生成简历描述")

    session = _project_sessions[project_id]

    async def generate():
        try:
            yield _sse_event("thinking", {"message": "正在准备项目面试题..."})
            await asyncio.sleep(0)

            from knowledge_agent.prompts import default_manager as pm
            prompt = pm.render("project_interview",
                resume_description=resume_text.strip(),
                project_analysis=session["prompt_text"],
                question_count=str(num),
                difficulty=difficulty)

            messages = [{"role": "user", "content": prompt}]

            # 一次性调用 LLM 生成所有题目
            resp = await asyncio.to_thread(llm.invoke, messages)
            content = resp if isinstance(resp, str) else (
                resp.content if hasattr(resp, 'content') else str(resp)
            )

            questions = _parse_json_response(content)
            if not questions:
                yield _sse_event("error", {"message": "未能生成有效的面试题，请重试"})
                return

            total = len(questions)
            for i, q in enumerate(questions):
                q["index"] = i + 1
                q["total"] = total
                q["difficulty"] = difficulty
                q["category"] = session.get("project_name", "")

                yield _sse_event("thinking", {
                    "message": f"正在生成第 {i+1}/{total} 道面试题...",
                    "current": i + 1,
                    "total": total
                })
                await asyncio.sleep(0)

                card_html = _format_project_question_card(q)
                yield f"event: question\ndata: {json.dumps({'html': card_html, 'index': i+1, 'total': total, 'question': q}, ensure_ascii=False)}\n\n"

            yield f"event: done\ndata: {json.dumps({'total': total})}\n\n"
        except Exception as e:
            yield f"event: error\ndata: {json.dumps({'message': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive",
                 "X-Accel-Buffering": "no"}
    )


# ────────────────── Records / Notes ──────────────────

@app.get("/api/records")
def get_records(type_filter: str = Query(""), search: str = Query(""), limit: int = Query(200)):
    items = records.list_records("", limit)
    if type_filter:
        items = [r for r in items if r.get("type") == type_filter]
    if search:
        items = [r for r in items if search.lower() in (r.get("question") or "").lower()
                 or search.lower() in (r.get("answer") or "").lower()]
    return _ok(items[:limit])


@app.get("/api/records/export")
def export_records():
    path = records.export_records()
    return _ok({"path": path})


@app.delete("/api/records")
def clear_records():
    count = records.clear()
    return _ok({"cleared": count})


@app.post("/api/notes")
def create_note(question: str = Form(""), answer: str = Form(""), category: str = Form("")):
    if not question:
        return _err("缺少问题")
    note_id = records.add_note(question, answer, category)
    return _ok({"id": note_id})


@app.get("/api/notes")
def list_notes():
    items = records.list_records(limit=100, type_filter="note")
    return _ok(items)


@app.get("/api/notes/{note_id}")
def get_note(note_id: str):
    note = records.get_record(note_id)
    if not note:
        raise HTTPException(404, "未找到该笔记")
    return _ok(note)


@app.delete("/api/notes/{note_id}")
def delete_note(note_id: str):
    ok_ = records.delete_record(note_id)
    return _ok({"deleted": ok_})


# ────────────────── Frontend ──────────────────

@app.get("/", response_class=HTMLResponse)
def index():
    index_path = TEMPLATES_DIR / "index.html"
    return HTMLResponse(content=index_path.read_text(encoding="utf-8"))


# ─── Main ───

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "7860"))
    uvicorn.run(app, host="0.0.0.0", port=port)
