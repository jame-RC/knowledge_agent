"""混合检索模块

实现 BM25 + 向量检索 + RRF 融合 + Cross-encoder 精排，
相比单一 ChromaDB 向量检索，显著提升召回率和准确率。
"""

import math
import re
from collections import defaultdict
from typing import Optional


class BM25Scorer:
    """BM25 关键词检索器

    在内存中对知识库文本做 BM25 评分，不依赖外部搜索引擎。
    """

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.documents: list[dict] = []          # [{"id": ..., "text": ...}]
        self._doc_freq: dict[str, int] = {}       # term -> 出现该词的文档数
        self._doc_lengths: list[int] = []
        self._avg_dl: float = 0
        self._built: bool = False

    def index(self, documents: list[dict]):
        """构建 BM25 索引

        Args:
            documents: [{"id": str, "text": str}, ...]
        """
        self.documents = documents
        self._doc_freq.clear()
        self._doc_lengths = []

        for doc in documents:
            tokens = self._tokenize(doc.get("text", ""))
            self._doc_lengths.append(len(tokens))
            seen = set()
            for t in tokens:
                if t not in seen:
                    self._doc_freq[t] = self._doc_freq.get(t, 0) + 1
                    seen.add(t)

        self._avg_dl = sum(self._doc_lengths) / max(len(self._doc_lengths), 1)
        self._built = True

    def search(self, query: str, top_k: int = 10) -> list[tuple[str, float]]:
        """搜索并返回 [(doc_id, score), ...]"""
        if not self._built:
            return []

        query_tokens = self._tokenize(query)
        if not query_tokens:
            return []

        N = len(self.documents)
        scores = []

        for i, doc in enumerate(self.documents):
            dl = self._doc_lengths[i]
            score = 0.0
            doc_tokens = self._tokenize(doc.get("text", ""))
            tf_map = defaultdict(int)
            for t in doc_tokens:
                tf_map[t] += 1

            for token in query_tokens:
                tf = tf_map.get(token, 0)
                if tf == 0:
                    continue
                df = self._doc_freq.get(token, 0)
                idf = math.log((N - df + 0.5) / (df + 0.5) + 1.0)
                numerator = tf * (self.k1 + 1)
                denominator = tf + self.k1 * (1 - self.b + self.b * dl / self._avg_dl)
                score += idf * numerator / denominator

            if score > 0:
                scores.append((doc["id"], score))

        scores.sort(key=lambda x: -x[1])
        return scores[:top_k]

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        """简单中文/英文分词：中文按字分词，英文按空格分词"""
        tokens = []
        # 分离中英文
        segments = re.split(r'([a-zA-Z]+)', text.lower())
        for seg in segments:
            if re.match(r'[a-zA-Z]+', seg):
                if len(seg) > 1:
                    tokens.append(seg)
            else:
                # 中文字符单独成词
                for ch in seg:
                    if ch.strip() and not ch.isdigit():
                        tokens.append(ch)
        return tokens


class RRF:
    """倒数排名融合 (Reciprocal Rank Fusion)"""

    def __init__(self, k: int = 60):
        self.k = k

    def fuse(
        self,
        ranked_lists: list[list[str]],
        scores: Optional[list[dict[str, float]]] = None
    ) -> list[tuple[str, float]]:
        """融合多个排序列表

        Args:
            ranked_lists: 多个排序结果，每个是 [doc_id, ...]
            scores: 每个列表对应的原始分数（可选，用于加权）

        Returns:
            [(doc_id, fused_score), ...] 按融合分数降序排列
        """
        rrf_scores: dict[str, float] = {}

        for list_idx, doc_ids in enumerate(ranked_lists):
            weight = 1.0
            for rank, doc_id in enumerate(doc_ids):
                rrf = 1.0 / (self.k + rank + 1)
                rrf_scores[doc_id] = rrf_scores.get(doc_id, 0) + rrf * weight

        result = sorted(rrf_scores.items(), key=lambda x: -x[1])
        return result


class Reranker:
    """Cross-encoder 精排器

    使用 sentence-transformers 的 cross-encoder 模型对候选文档重排序。
    """

    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"):
        self.model_name = model_name
        self._model = None

    @property
    def model(self):
        if self._model is None:
            try:
                from sentence_transformers import CrossEncoder
                self._model = CrossEncoder(self.model_name)
            except Exception as e:
                print(f"  [WARN] Cross-encoder 加载失败: {e}")
                self._model = False
        return self._model if self._model is not False else None

    def rerank(
        self,
        query: str,
        candidates: list[dict],
        top_k: int = 5
    ) -> list[dict]:
        """对候选文档精排

        Args:
            query: 查询文本
            candidates: 候选文档列表 [{"id": ..., "summary": ..., "content": ..., ...}]
            top_k: 返回前 K 个

        Returns:
            重新排序后的文档列表
        """
        model = self.model
        if model is None:
            return candidates[:top_k]

        pairs = []
        for doc in candidates:
            doc_text = doc.get("summary", "") + " " + doc.get("content", "")[:500]
            pairs.append([query, doc_text])

        try:
            scores = model.predict(pairs)
            scored = list(zip(candidates, scores))
            scored.sort(key=lambda x: -x[1])
            return [doc for doc, _ in scored[:top_k]]
        except Exception as e:
            print(f"  [WARN] Rerank 失败，使用原始顺序: {e}")
            return candidates[:top_k]


class HybridSearchEngine:
    """混合检索引擎

    使用方式：
        engine = HybridSearchEngine(knowledge_base)
        results = engine.search("什么是RAG")
    """

    def __init__(self, knowledge_base):
        self.kb = knowledge_base
        self.bm25 = BM25Scorer()
        self.rrf = RRF(k=60)
        self.reranker = Reranker()
        self._bm25_built = False

    def _build_bm25_index(self):
        """从知识库构建 BM25 索引"""
        all_items = self.kb.list_knowledge()
        documents = []
        for item in all_items:
            doc = self.kb.get_knowledge(item["id"])
            if doc:
                documents.append({
                    "id": doc["id"],
                    "text": doc.get("title", "") + " " + doc.get("content", "")[:2000]
                })
        self.bm25.index(documents)
        self._bm25_built = True

    def search(
        self,
        query: str,
        top_k: int = 5,
        enable_rerank: bool = True,
        enable_hybrid: bool = True
    ) -> list[dict]:
        """混合搜索

        Args:
            query: 查询文本
            top_k: 返回数量
            enable_rerank: 是否启用 cross-encoder 精排
            enable_hybrid: 是否启用混合检索（关闭则仅用向量检索）

        Returns:
            排序后的知识条目列表
        """
        # 1. 向量检索
        vector_results = self.kb.semantic_search(query, top_k=top_k * 2)

        if not enable_hybrid:
            return vector_results[:top_k]

        # 2. BM25 关键词检索
        if not self._bm25_built:
            self._build_bm25_index()

        bm25_scores = self.bm25.search(query, top_k=top_k * 2)
        bm25_ids = [doc_id for doc_id, _ in bm25_scores]

        # 3. RRF 融合
        vector_ids = [doc.get("id") for doc in vector_results]
        fused = self.rrf.fuse([vector_ids, bm25_ids])

        # 收集候选文档（至少 top_k*2 个给 reranker）
        candidate_ids = [doc_id for doc_id, _ in fused[:top_k * 2]]
        candidates = []
        for doc_id in candidate_ids:
            doc = self.kb.get_knowledge(doc_id)
            if doc:
                candidates.append(doc)

        # 4. Cross-encoder 精排
        if enable_rerank and len(candidates) > top_k:
            candidates = self.reranker.rerank(query, candidates, top_k)

        return candidates[:top_k]

    def get_stats(self) -> dict:
        """获取搜索引擎统计"""
        return {
            "bm25_docs": len(self.bm25.documents),
            "bm25_built": self._bm25_built,
            "reranker_model": self.reranker.model_name,
        }
