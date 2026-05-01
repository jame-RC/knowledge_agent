from unittest.mock import MagicMock

import pytest

from knowledge_agent.hybrid_search import BM25Scorer, HybridSearchEngine, Reranker, RRF


class TestBM25Tokenize:
    def test_tokenize_chinese_chars(self):
        tokens = BM25Scorer._tokenize("机器学习")
        assert "机" in tokens
        assert "器" in tokens
        assert "学" in tokens
        assert "习" in tokens

    def test_tokenize_english_words(self):
        tokens = BM25Scorer._tokenize("hello world")
        assert "hello" in tokens
        assert "world" in tokens

    def test_tokenize_mixed_cn_en(self):
        tokens = BM25Scorer._tokenize("RAG检索增强")
        assert "rag" in tokens
        assert "检" in tokens

    def test_tokenize_numbers_skipped(self):
        tokens = BM25Scorer._tokenize("model 123 test")
        assert "123" not in tokens

    def test_tokenize_whitespace_handled(self):
        tokens = BM25Scorer._tokenize("  hello   world  ")
        assert tokens == ["hello", "world"]

    def test_tokenize_case_insensitive(self):
        tokens = BM25Scorer._tokenize("RAG")
        assert "rag" in tokens

    def test_tokenize_single_char_english_skipped(self):
        tokens = BM25Scorer._tokenize("a b c")
        assert "a" not in tokens
        assert "b" not in tokens

    def test_tokenize_long_english_token_kept(self):
        tokens = BM25Scorer._tokenize("Transformer")
        assert "transformer" in tokens


class TestBM25Scorer:
    def test_initial_state(self):
        bm25 = BM25Scorer()
        assert bm25._built is False
        assert len(bm25.documents) == 0

    def test_index_sets_built_flag(self, bm25_documents):
        bm25 = BM25Scorer()
        bm25.index(bm25_documents)
        assert bm25._built is True
        assert len(bm25.documents) == 5

    def test_search_before_index_returns_empty(self):
        bm25 = BM25Scorer()
        assert bm25.search("RAG") == []

    def test_search_exact_match(self, bm25_documents):
        bm25 = BM25Scorer()
        bm25.index(bm25_documents)
        results = bm25.search("RAG", top_k=10)
        assert len(results) > 0
        # doc_1 has "RAG 检索增强生成", doc_3 has "RAG 系统", doc_5 has "RAG"
        ids = [r[0] for r in results]
        assert "doc_1" in ids or "doc_3" in ids or "doc_5" in ids

    def test_search_empty_query(self, bm25_documents):
        bm25 = BM25Scorer()
        bm25.index(bm25_documents)
        assert bm25.search("") == []

    def test_search_no_match(self, bm25_documents):
        bm25 = BM25Scorer()
        bm25.index(bm25_documents)
        results = bm25.search("zzzznonexistentqqqq")
        assert results == []

    def test_search_top_k_limit(self, bm25_documents):
        bm25 = BM25Scorer()
        bm25.index(bm25_documents)
        results = bm25.search("RAG", top_k=2)
        assert len(results) <= 2

    def test_search_descending_score(self, bm25_documents):
        bm25 = BM25Scorer()
        bm25.index(bm25_documents)
        results = bm25.search("RAG", top_k=5)
        scores = [s for _, s in results]
        for i in range(len(scores) - 1):
            assert scores[i] >= scores[i + 1]

    def test_empty_doc_text_safe(self):
        bm25 = BM25Scorer()
        bm25.index([{"id": "empty_doc", "text": ""}])
        assert bm25._built is True

    def test_index_replaces_old_data(self, bm25_documents):
        bm25 = BM25Scorer()
        bm25.index(bm25_documents)
        bm25.index([{"id": "new_doc", "text": "新的文档内容"}])
        assert len(bm25.documents) == 1

    def test_default_params(self):
        bm25 = BM25Scorer()
        assert bm25.k1 == 1.5
        assert bm25.b == 0.75

    def test_custom_params(self):
        bm25 = BM25Scorer(k1=2.0, b=0.5)
        assert bm25.k1 == 2.0
        assert bm25.b == 0.5


class TestRRF:
    def test_fuse_two_lists(self):
        rrf = RRF(k=60)
        result = rrf.fuse([["a", "b", "c"], ["b", "d", "a"]])
        ids = [doc_id for doc_id, _ in result]
        assert len(ids) >= 3

    def test_fuse_empty_lists(self):
        rrf = RRF(k=60)
        result = rrf.fuse([[], []])
        assert result == []

    def test_higher_rank_gets_higher_score(self):
        rrf = RRF(k=60)
        result = rrf.fuse([["a", "b"]])
        scores = dict(result)
        assert scores["a"] > scores["b"]

    def test_consensus_boosting(self):
        rrf = RRF(k=60)
        result = rrf.fuse([["a", "b"], ["a", "c"]])
        scores = dict(result)
        assert scores["a"] > scores["b"]
        assert scores["a"] > scores["c"]

    def test_k_parameter_effect(self):
        rrf_small_k = RRF(k=10)
        rrf_large_k = RRF(k=100)
        result_small = rrf_small_k.fuse([["a", "b"]])
        result_large = rrf_large_k.fuse([["a", "b"]])
        scores_small = dict(result_small)
        scores_large = dict(result_large)
        # larger k means smaller score differences
        diff_small = scores_small["a"] - scores_small["b"]
        diff_large = scores_large["a"] - scores_large["b"]
        assert diff_large < diff_small

    def test_single_list_fusion(self):
        rrf = RRF(k=60)
        result = rrf.fuse([["x", "y", "z"]])
        assert len(result) == 3
        assert result[0][0] == "x"

    def test_identical_lists(self):
        rrf = RRF(k=60)
        result = rrf.fuse([["a", "b"], ["a", "b"]])
        ids = [doc_id for doc_id, _ in result]
        assert ids[0] == "a"


class TestReranker:
    def test_reranker_no_model_fallback(self):
        reranker = Reranker()
        reranker._model = False  # Set to False first so property returns None
        candidates = [
            {"id": "1", "summary": "A", "content": "content A"},
            {"id": "2", "summary": "B", "content": "content B"},
            {"id": "3", "summary": "C", "content": "content C"},
        ]
        result = reranker.rerank("query", candidates, top_k=2)
        assert len(result) == 2
        assert result[0]["id"] == "1"

    def test_reranker_false_model_fallback(self):
        reranker = Reranker()
        reranker._model = False
        result = reranker.rerank("query", [{"id": "1", "summary": "A", "content": "A"}], top_k=1)
        assert len(result) == 1

    def test_reranker_with_mock_model(self):
        from knowledge_agent.hybrid_search import Reranker
        mock_model = MagicMock()
        mock_model.predict.return_value = [0.9, 0.3, 0.7]
        reranker = Reranker()
        reranker._model = mock_model
        candidates = [
            {"id": "1", "summary": "RAG相关", "content": "检索增强生成"},
            {"id": "2", "summary": "无关", "content": "天气"},
            {"id": "3", "summary": "部分相关", "content": "生成模型"},
        ]
        result = reranker.rerank("什么是RAG", candidates, top_k=2)
        assert len(result) == 2
        assert result[0]["id"] == "1"
        assert result[1]["id"] == "3"

    def test_reranker_empty_candidates(self):
        reranker = Reranker()
        reranker._model = None
        result = reranker.rerank("query", [], top_k=5)
        assert result == []

    def test_reranker_top_k_exact(self):
        mock_model = MagicMock()
        mock_model.predict.return_value = [0.5, 0.8, 0.3, 0.9, 0.1]
        reranker = Reranker()
        reranker._model = mock_model
        candidates = [
            {"id": str(i), "summary": f"doc{i}", "content": f"content{i}"}
            for i in range(5)
        ]
        result = reranker.rerank("query", candidates, top_k=3)
        assert len(result) == 3

    def test_reranker_error_fallback(self):
        mock_model = MagicMock()
        mock_model.predict.side_effect = RuntimeError("模型预测失败")
        reranker = Reranker()
        reranker._model = mock_model
        candidates = [
            {"id": "1", "summary": "A", "content": "A"},
            {"id": "2", "summary": "B", "content": "B"},
        ]
        result = reranker.rerank("query", candidates, top_k=1)
        assert len(result) == 1
        assert result[0]["id"] == "1"


class TestHybridSearchEngine:
    def test_get_stats(self, kb_with_mock_llm):
        engine = HybridSearchEngine(kb_with_mock_llm)
        stats = engine.get_stats()
        assert "bm25_docs" in stats
        assert "bm25_built" in stats
        assert "reranker_model" in stats
        assert stats["bm25_built"] is False

    def test_search_vector_only(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        engine = HybridSearchEngine(kb_with_mock_llm)
        results = engine.search("机器学习", top_k=2, enable_hybrid=False)
        assert isinstance(results, list)

    def test_empty_knowledge_base(self, kb_with_mock_llm):
        engine = HybridSearchEngine(kb_with_mock_llm)
        results = engine.search("anything", top_k=3)
        assert isinstance(results, list)
