"""知识库管理模块

支持导入 PDF、Word、图片等文件以及网站链接，
自动分类总结知识。

存储方式：
1. JSON 文件 — 完整文档持久化（原有方式）
2. ChromaDB — 文本块向量索引，用于语义检索
3. Markdown — 可读性备份
"""

import os
import json
import shutil
import hashlib
from pathlib import Path
from datetime import datetime
from typing import Optional

from hello_agents import HelloAgentsLLM

from .config import Config
from .prompts import PromptManager, default_manager


class KnowledgeBase:
    """知识库管理器"""

    # 分块参数
    CHUNK_SIZE = 800
    CHUNK_OVERLAP = 200

    def __init__(self, llm: HelloAgentsLLM, config: Config, prompt_mgr: PromptManager = None):
        self.llm = llm
        self.config = config
        self._vector_db = None
        self.prompt_mgr = prompt_mgr or default_manager

    @property
    def vector_db(self):
        """延迟初始化 ChromaDB"""
        if self._vector_db is None:
            self._init_vector_db()
        return self._vector_db

    def _init_vector_db(self):
        """初始化 ChromaDB 向量数据库"""
        try:
            import chromadb
            persist_dir = str(self.config.KNOWLEDGE_DIR / "_vectors")
            client = chromadb.PersistentClient(path=persist_dir)
            self._vector_db = client.get_or_create_collection(
                name="knowledge_chunks",
                metadata={"hnsw:space": "cosine"}
            )
        except Exception as e:
            print(f"  [WARN] ChromaDB 初始化失败（将使用关键词搜索）: {e}")
            self._vector_db = None

    @staticmethod
    def _normalize_path(path: str) -> str:
        """把 Git Bash 风格路径 /c/Users/... 转为 Windows 路径 C:/Users/..."""
        if len(path) > 2 and path[0] == '/' and path[2] == '/':
            return path[1].upper() + ':' + path[2:]
        return path

    # ==================== 文本分块 ====================

    def _chunk_text(self, text: str, doc_id: str) -> list[dict]:
        """将长文本分割为重叠的文本块"""
        chunks = []
        start = 0
        idx = 0
        while start < len(text):
            end = start + self.CHUNK_SIZE
            chunk_text = text[start:end]
            if not chunk_text.strip():
                break
            chunks.append({
                "id": f"{doc_id}_chunk_{idx:04d}",
                "doc_id": doc_id,
                "chunk_index": idx,
                "text": chunk_text,
            })
            idx += 1
            start = end - self.CHUNK_OVERLAP
            if start >= len(text):
                break
        return chunks

    def _index_chunks(self, chunks: list[dict]):
        """将文本块索引到 ChromaDB"""
        db = self.vector_db
        if db is None:
            return
        try:
            ids = [c["id"] for c in chunks]
            texts = [c["text"] for c in chunks]
            metadatas = [
                {"doc_id": c["doc_id"], "chunk_index": c["chunk_index"]}
                for c in chunks
            ]
            # ChromaDB 会自动用 all-MiniLM-L6-v2 生成嵌入
            db.add(ids=ids, documents=texts, metadatas=metadatas)
        except Exception as e:
            print(f"  [WARN] ChromaDB 索引失败: {e}")

    def _remove_doc_vectors(self, doc_id: str):
        """删除某个文档的所有向量索引"""
        db = self.vector_db
        if db is None:
            return
        try:
            chunks = db.get(where={"doc_id": doc_id})
            if chunks and chunks.get("ids"):
                db.delete(ids=chunks["ids"])
        except Exception:
            pass

    # ==================== 导入 ====================

    def import_file(self, file_path: str, progress_callback=None) -> str:
        """导入单个文件到知识库"""
        fp = Path(self._normalize_path(file_path))
        if not fp.exists():
            return f"❌ 文件不存在: {file_path}"

        ext = fp.suffix.lower()
        if ext not in self.config.SUPPORTED_FILE_EXTENSIONS:
            return f"❌ 不支持的文件格式: {ext}"

        print(f"📄 正在解析文件: {fp.name}")
        if progress_callback:
            progress_callback(0, 2, "正在解析文件")
        text = self._extract_text(fp)
        if not text.strip():
            return f"[WARN] 未能从文件 {fp.name} 提取到文本内容"

        return self._process_content(text, {"source": str(fp), "type": "file", "file_ext": ext}, progress_callback)

    def import_text(self, text: str, title: str = "", progress_callback=None) -> str:
        """直接导入文本"""
        source = title or f"text_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        return self._process_content(text, {"source": source, "type": "text"}, progress_callback)

    def _extract_text(self, fp: Path) -> str:
        """使用 markitdown 提取文档文本"""
        ext = fp.suffix.lower()

        if ext in (".txt", ".md", ".csv", ".json", ".xml", ".html", ".htm", ".log", ".yaml", ".yml", ".toml"):
            try:
                with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                    return f.read()
            except Exception:
                return ""

        try:
            from markitdown import MarkItDown
            md = MarkItDown()
            result = md.convert(str(fp))
            text = getattr(result, "text_content", None)
            if text and text.strip():
                return text
        except Exception:
            pass

        if ext == ".pdf":
            try:
                from pypdf import PdfReader
                reader = PdfReader(str(fp))
                text = "\n".join(page.extract_text() or "" for page in reader.pages)
                if text.strip():
                    return text
            except Exception:
                pass

        if ext in (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff", ".webp"):
            try:
                import base64
                with open(fp, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("utf-8")
                mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                        "gif": "image/gif", "bmp": "image/bmp", "tiff": "image/tiff", "webp": "image/webp"}
                resp_obj = self.llm.invoke([{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "请详细描述这张图片的内容"},
                        {"type": "image_url", "image_url": {"url": f"data:{mime.get(ext.lstrip('.'), 'image/png')};base64,{b64}"}},
                    ]
                }])
                return resp_obj.content or ""
            except Exception as e:
                return f"[图片描述失败: {e}]"

        return ""

    def _invoke_llm(self, prompt: str) -> str:
        """调用 LLM 并处理返回结果（兼容字符串和对象返回）"""
        try:
            result = self.llm.invoke([{"role": "user", "content": prompt}])
            # 处理不同返回类型
            if isinstance(result, str):
                return result
            elif hasattr(result, 'content'):
                return result.content
            elif isinstance(result, dict):
                return result.get('content', str(result))
            else:
                return str(result)
        except Exception as e:
            raise e

    def _classify(self, text: str) -> tuple:
        """用 LLM 自动分类到主类+子类 - v2.0 层级版

        Returns:
            (main_category, sub_category)
        """
        hierarchy_text = self.config.build_category_hierarchy_text()
        text_sample = text[:3000]

        prompt = self.prompt_mgr.render("classify",
            category_hierarchy_text=hierarchy_text,
            text_sample=text_sample)

        try:
            resp = self._invoke_llm(prompt)
            parts = resp.strip().split("|")
            if len(parts) >= 2:
                main_cat = parts[0].strip().rstrip(".。！!")
                sub_cat = parts[1].strip().rstrip(".。！!")
            else:
                main_cat = resp.strip().split("\n")[0].rstrip(".。！!")
                sub_cat = "通用概念"

            # 匹配主类
            valid_main = None
            for cat in self.config.main_categories:
                if cat == main_cat or main_cat in cat or cat in main_cat:
                    valid_main = cat
                    break
            main_cat = valid_main or main_cat

            # 匹配子类
            if valid_main:
                valid_sub = None
                for sub in self.config.get_sub_categories(valid_main):
                    if sub == sub_cat or sub in sub_cat or sub_cat in sub:
                        valid_sub = sub
                        break
                sub_cat = valid_sub or sub_cat

            # 自动创建新的子类/主类
            if valid_main and not valid_sub:
                self.config.add_sub_category(valid_main, sub_cat)
            elif not valid_main:
                self.config.add_sub_category(main_cat, sub_cat)

            return (main_cat, sub_cat)

        except Exception as e:
            print(f"  [WARN] 分类失败: {e}")
            # 关键词匹配回退
            text_lower = text_sample.lower()
            keyword_map = {
                ("大语言模型", "RAG"): ["rag", "检索增强"],
                ("大语言模型", "Agent"): ["agent", "智能体"],
                ("大语言模型", "Prompt工程"): ["prompt", "提示词"],
                ("大语言模型", "微调与RLHF"): ["微调", "rlhf", "fine-tun"],
                ("深度学习", "Transformer"): ["transformer", "attention"],
                ("深度学习", "CNN"): ["cnn", "卷积"],
                ("自然语言处理", "预训练模型"): ["bert", "gpt", "预训练"],
                ("机器学习", "监督学习"): ["监督学习", "决策树", "svm"],
                ("机器学习", "无监督学习"): ["聚类", "降维", "无监督"],
                ("强化学习", "Q-Learning"): ["q-learning", "dqn"],
                ("推荐系统", "协同过滤"): ["协同过滤", "推荐"],
                ("计算机视觉", "目标检测"): ["目标检测", "yolo"],
                ("模型工程", "模型部署"): ["部署", "tensorrt", "onnx"],
                ("知识图谱", "实体抽取"): ["知识图谱", "neo4j", "实体"],
                ("数学与理论", "优化理论"): ["优化", "梯度", "概率"],
            }
            for (mc, sc), kws in keyword_map.items():
                if any(kw in text_lower for kw in kws):
                    return (mc, sc)
            return ("其他", "通用概念")

    def _classify_old_for_ref(self, text: str) -> str:
        """OLD: flat classify - kept for reference, not used"""
        categories_str = ", ".join(self.config.main_categories)
    def _summarize(self, text: str) -> str:
        """用 LLM 生成摘要 - 优化版"""
        text_sample = text[:4000]
        
        prompt = self.prompt_mgr.render("summarize",
            text_sample=text_sample)
        
        try:
            resp = self._invoke_llm(prompt)
            # 提取摘要部分
            if "摘要：" in resp:
                summary = resp.split("摘要：", 1)[1].strip()
                # 去掉后续部分
                for sep in ["\n关键词：", "\n\n", "关键词："]:
                    if sep in summary:
                        summary = summary.split(sep)[0].strip()
                return summary[:300]
            else:
                # 直接返回，但限制长度
                return resp.strip()[:300]
        except Exception as e:
            print(f"  [WARN] 摘要生成失败: {e}")
            return "（摘要生成失败）"

    def _process_content(self, text: str, metadata: dict, progress_callback=None) -> str:
        """处理内容：分类 → 摘要 → 分块 → 存储（JSON + ChromaDB）"""
        if progress_callback:
            progress_callback(0, 3, "正在自动分类")
        else:
            print("  🏷️  正在自动分类...")
        main_cat, sub_cat = self._classify(text)

        if progress_callback:
            progress_callback(1, 3, "正在生成摘要")
        else:
            print("  📝 正在生成摘要...")
        summary = self._summarize(text)

        doc_id = hashlib.md5(text[:500].encode()).hexdigest()[:12]
        title = Path(str(metadata.get("source", ""))).stem or f"knowledge_{doc_id}"

        # 构建知识文档
        doc = {
            "id": doc_id,
            "title": title,
            "category": main_cat,
            "sub_category": sub_cat,
            "summary": summary,
            "content": text,
            "metadata": metadata,
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
        }

        # 1. 保存到分类目录 (JSON)
        cat_dir = self.config.get_category_dir(main_cat, sub_cat)
        doc_file = cat_dir / f"{doc_id}.json"
        with open(doc_file, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)

        # 2. 保存可读的 markdown
        md_file = cat_dir / f"{doc_id}.md"
        with open(md_file, "w", encoding="utf-8") as f:
            f.write(f"# {title}\n\n")
            f.write(f"- **分类**: {main_cat} > {sub_cat}\n")
            f.write(f"- **来源**: {metadata.get('source', '未知')}\n")
            f.write(f"- **导入时间**: {doc['created_at']}\n\n")
            f.write(f"## 摘要\n\n{summary}\n\n")
            f.write(f"## 正文\n\n{text}\n")

        # 3. 分块并索引到 ChromaDB
        if progress_callback:
            progress_callback(2, 3, "正在构建向量索引")
        else:
            print("  🔗 正在构建向量索引...")
        chunks = self._chunk_text(text, doc_id)
        self._index_chunks(chunks)

        return (
            f"✅ 知识导入成功\n"
            f"  📂 分类: {main_cat} > {sub_cat}\n"
            f"  📄 标题: {title}\n"
            f"  📝 摘要: {summary[:100]}...\n"
            f"  🆔 编号: {doc_id}\n"
            f"  🔗 向量索引: {len(chunks)} 个文本块"
        )

    # ==================== 语义检索 ====================

    def semantic_search(self, query: str, top_k: int = 5) -> list[dict]:
        """语义搜索 — 基于 ChromaDB 向量检索"""
        db = self.vector_db
        if db is None:
            return self._keyword_search(query, top_k)

        try:
            results = db.query(query_texts=[query], n_results=top_k)
            if not results or not results.get("documents"):
                return self._keyword_search(query, top_k)

            items = []
            seen_docs = set()
            for i, text in enumerate(results["documents"][0]):
                meta = results["metadatas"][0][i] if results.get("metadatas") else {}
                doc_id = meta.get("doc_id", "")
                if doc_id and doc_id not in seen_docs:
                    doc = self.get_knowledge(doc_id)
                    if doc:
                        items.append(doc)
                        seen_docs.add(doc_id)
            return items
        except Exception:
            return self._keyword_search(query, top_k)

    def _keyword_search(self, query: str, top_k: int = 5) -> list[dict]:
        """关键词搜索（回退方案）"""
        results = []
        query_lower = query.lower()
        for item in self.list_knowledge():
            score = 0
            if query_lower in item["title"].lower():
                score += 3
            if query_lower in (item.get("summary") or "").lower():
                score += 2
            if query_lower in (item.get("content") or "").lower():
                score += 1
            if score > 0:
                results.append((score, item))
        results.sort(key=lambda x: -x[0])
        return [item for _, item in results[:top_k]]

    # ==================== 查询 ====================

    def list_categories(self) -> dict:
        """返回层级分类结构 {main_cat: [sub_cats]}"""
        result = {}
        for main_cat in self.config.main_categories:
            subs = self.config.get_sub_categories(main_cat)
            result[main_cat] = subs
        return result

    def list_knowledge(self, category: str = "", sub_category: str = "") -> list:
        """列出知识条目"""
        if category:
            cat_dir = self.config.KNOWLEDGE_DIR / category
            if not cat_dir.exists():
                return []
            items = self._list_dir(cat_dir)
            if sub_category:
                items = [it for it in items if it.get("sub_category") == sub_category]
            return items

        all_items = []
        for d in self.config.KNOWLEDGE_DIR.iterdir():
            if d.is_dir() and not d.name.startswith("_"):
                all_items.extend(self._list_dir(d))
        return all_items

    def _list_dir(self, d: Path) -> list:
        items = []
        # Support two-level directory hierarchy
        for json_f in sorted(d.rglob("*.json")):
            rel = json_f.relative_to(self.config.KNOWLEDGE_DIR)
            parts = rel.parts
            try:
                with open(json_f, "r", encoding="utf-8") as fp:
                    doc = json.load(fp)
                items.append({
                    "id": doc.get("id", ""),
                    "title": doc.get("title", ""),
                    "category": doc.get("category", parts[0] if len(parts) > 0 else ""),
                    "sub_category": doc.get("sub_category", parts[1] if len(parts) > 1 else ""),
                    "summary": doc.get("summary", "")[:80],
                    "created_at": doc.get("created_at", ""),
                })
            except Exception:
                pass
        return items

    def get_knowledge(self, doc_id: str) -> Optional[dict]:
        """根据 ID 获取知识详情（搜索两级目录）"""
        for main_d in self.config.KNOWLEDGE_DIR.iterdir():
            if main_d.is_dir() and not main_d.name.startswith("_"):
                for f in main_d.rglob(f"{doc_id}.json"):
                    with open(f, "r", encoding="utf-8") as fp:
                        return json.load(fp)
        return None

    def search(self, query: str) -> list:
        """搜索入口：优先语义搜索，回退到关键词搜索"""
        return self.semantic_search(query)

    def get_knowledge_texts(self, category: str = "", query: str = "") -> list[dict]:
        """获取知识文本 — 支持语义检索

        Args:
            category: 分类筛选
            query: 语义查询（支持基于内容的智能检索）
        """
        if query:
            return self.semantic_search(query)

        items = self.list_knowledge(category)
        texts = []
        for item in items:
            doc = self.get_knowledge(item["id"])
            if doc and doc.get("content", "").strip():
                texts.append(doc)
        return texts

    def delete_knowledge(self, doc_id: str) -> bool:
        """删除知识条目（同时清理向量索引）"""
        self._remove_doc_vectors(doc_id)
        for main_d in self.config.KNOWLEDGE_DIR.iterdir():
            if main_d.is_dir() and not main_d.name.startswith("_"):
                for json_f in main_d.rglob(f"{doc_id}.json"):
                    json_f.unlink()
                    md_f = json_f.with_suffix(".md")
                    if md_f.exists():
                        md_f.unlink()
                    # Clean up empty sub-directories
                    sub_d = json_f.parent
                    if sub_d != main_d and not any(sub_d.iterdir()):
                        sub_d.rmdir()
                    return True
        return False

    def update_knowledge(self, doc_id: str, updates: dict) -> bool:
        """更新知识条目"""
        for main_d in self.config.KNOWLEDGE_DIR.iterdir():
            if main_d.is_dir() and not main_d.name.startswith("_"):
                for json_file in main_d.rglob(f"{doc_id}.json"):
                    json_file = json_file  # keep reference
                    md_file = json_file.with_suffix(".md")
                    if not json_file.exists():
                        continue
                    with open(json_file, "r", encoding="utf-8") as f:
                        doc = json.load(f)
                    doc.update(updates)
                    doc["updated_at"] = datetime.now().isoformat()
                    with open(json_file, "w", encoding="utf-8") as f:
                        json.dump(doc, f, ensure_ascii=False, indent=2)
                    # 同步更新 markdown
                    if md_file.exists():
                        with open(md_file, "w", encoding="utf-8") as f:
                            f.write(f"# {doc['title']}\n\n")
                            f.write(f"- **分类**: {doc.get('category', '')}\n")
                            f.write(f"- **来源**: {doc.get('metadata', {}).get('source', '未知')}\n")
                            f.write(f"- **更新时间**: {doc['updated_at']}\n\n")
                            f.write(f"## 摘要\n\n{doc.get('summary', '')}\n\n")
                            f.write(f"## 正文\n\n{doc.get('content', '')}\n")
                    return True
        return False

    def get_stats(self) -> dict:
        """获取知识库统计（含子类）"""
        main_counts = {}
        sub_counts = {}
        total = 0
        for main_cat in self.config.main_categories:
            items = self.list_knowledge(main_cat)
            count = len(items)
            if count > 0:
                main_counts[main_cat] = count
                total += count
            # Sub-category counts
            for sub_cat in self.config.get_sub_categories(main_cat):
                sub_items = self.list_knowledge(main_cat, sub_category=sub_cat)
                if len(sub_items) > 0:
                    sub_counts[f"{main_cat} > {sub_cat}"] = len(sub_items)
        return {
            "total": total,
            "main_categories": len(main_counts),
            "category_counts": main_counts,
            "sub_category_counts": sub_counts,
        }
