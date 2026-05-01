import time
from unittest.mock import MagicMock, patch

import pytest

from knowledge_agent.cache import CacheManager, CachedKnowledgeBase, QueryCache


class TestCacheManager:
    def test_set_and_get(self):
        cm = CacheManager()
        cm.set("key1", "value1")
        assert cm.get("key1") == "value1"

    def test_get_missing(self):
        cm = CacheManager()
        assert cm.get("nonexistent") is None

    def test_ttl_expired(self):
        cm = CacheManager(default_ttl=0.05)
        cm.set("key", "value", ttl=0.05)
        assert cm.get("key") == "value"
        import time
        time.sleep(0.1)
        assert cm.get("key") is None

    def test_ttl_not_expired(self):
        cm = CacheManager(default_ttl=3600)
        cm.set("key", "value")
        assert cm.get("key") == "value"

    def test_default_ttl(self):
        cm = CacheManager(default_ttl=7200)
        cm.set("key", "value")
        _, expire_time = cm._memory_cache["key"]
        # expiry should be ~7200 seconds in the future
        from datetime import datetime, timedelta
        expected = datetime.now() + timedelta(seconds=7200)
        assert abs((expire_time - expected).total_seconds()) < 5

    def test_override_ttl(self):
        cm = CacheManager(default_ttl=3600)
        cm.set("key", "value", ttl=60)
        cm2 = CacheManager(default_ttl=3600)
        cm2.set("key2", "value2")
        _, exp1 = cm._memory_cache["key"]
        _, exp2 = cm2._memory_cache["key2"]
        # key2 with default TTL should expire later than key with short TTL
        assert exp2 > exp1

    def test_delete(self):
        cm = CacheManager()
        cm.set("key", "value")
        cm.delete("key")
        assert cm.get("key") is None

    def test_delete_missing_no_error(self):
        cm = CacheManager()
        cm.delete("nonexistent")

    def test_clear(self):
        cm = CacheManager()
        cm.set("a", 1)
        cm.set("b", 2)
        cm.clear()
        assert cm.get("a") is None
        assert cm.get("b") is None

    def test_make_key_deterministic(self):
        cm = CacheManager()
        k1 = cm._make_key("hello", 123, foo="bar")
        k2 = cm._make_key("hello", 123, foo="bar")
        assert k1 == k2

    def test_make_key_different_args(self):
        cm = CacheManager()
        k1 = cm._make_key("hello", 123)
        k2 = cm._make_key("hello", 456)
        assert k1 != k2

    def test_make_key_kwargs_order_independent(self):
        cm = CacheManager()
        k1 = cm._make_key(foo="bar", baz="qux")
        k2 = cm._make_key(baz="qux", foo="bar")
        assert k1 == k2

    def test_cached_decorator_caches(self):
        cm = CacheManager()
        call_count = 0

        @cm.cached(ttl=3600)
        def heavy_fn(x):
            nonlocal call_count
            call_count += 1
            return x * 2

        assert heavy_fn(5) == 10
        assert call_count == 1
        assert heavy_fn(5) == 10
        assert call_count == 1  # second call uses cache

    def test_cached_decorator_different_args(self):
        cm = CacheManager()
        call_count = 0

        @cm.cached(ttl=3600)
        def heavy_fn(x):
            nonlocal call_count
            call_count += 1
            return x * 2

        assert heavy_fn(5) == 10
        assert heavy_fn(10) == 20
        assert call_count == 2

    def test_cached_decorator_cache_clear(self):
        cm = CacheManager()
        call_count = 0

        @cm.cached(ttl=3600)
        def heavy_fn(x):
            nonlocal call_count
            call_count += 1
            return x * 2

        heavy_fn(5)
        heavy_fn.cache_clear()
        heavy_fn(5)
        assert call_count == 2

    def test_cached_decorator_key_prefix(self):
        cm = CacheManager()
        call_count = 0

        @cm.cached(ttl=3600, key_prefix="search")
        def search_fn(q):
            nonlocal call_count
            call_count += 1
            return f"result:{q}"

        assert search_fn("RAG") == "result:RAG"
        assert search_fn("RAG") == "result:RAG"
        assert call_count == 1


class TestCachedKnowledgeBase:
    def test_cached_semantic_search(self, kb_with_mock_llm, test_config, sample_knowledge_doc):
        cat_dir = test_config.get_category_dir(sample_knowledge_doc["category"])
        (cat_dir / f"{sample_knowledge_doc['id']}.json").write_text(
            '{{"id": "a1b2c3d4e5f6", "title": "test"}}'.replace("{{", "{").replace("}}", "}")
        )
        import json
        with open(cat_dir / f"{sample_knowledge_doc['id']}.json", "w", encoding="utf-8") as f:
            json.dump(sample_knowledge_doc, f, ensure_ascii=False)

        cached = CachedKnowledgeBase(kb_with_mock_llm)
        result1 = cached.semantic_search("RAG")
        result2 = cached.semantic_search("RAG")
        assert isinstance(result1, list)
        assert result1 == result2

    def test_cached_get_knowledge(self, kb_with_mock_llm, test_config, sample_knowledge_doc):
        import json
        cat_dir = test_config.get_category_dir(sample_knowledge_doc["category"])
        with open(cat_dir / f"{sample_knowledge_doc['id']}.json", "w", encoding="utf-8") as f:
            json.dump(sample_knowledge_doc, f, ensure_ascii=False)

        cached = CachedKnowledgeBase(kb_with_mock_llm)
        doc1 = cached.get_knowledge("a1b2c3d4e5f6")
        doc2 = cached.get_knowledge("a1b2c3d4e5f6")
        assert doc1 is not None
        assert doc1 == doc2

    def test_cached_list_knowledge(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        cached = CachedKnowledgeBase(kb_with_mock_llm)
        result = cached.list_knowledge()
        assert len(result) == 5

    def test_cached_get_stats(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        cached = CachedKnowledgeBase(kb_with_mock_llm)
        stats = cached.get_stats()
        assert stats["total"] == 5

    def test_invalidate_cache_doc_id(self, kb_with_mock_llm, test_config, sample_knowledge_doc):
        import json
        cat_dir = test_config.get_category_dir(sample_knowledge_doc["category"])
        with open(cat_dir / f"{sample_knowledge_doc['id']}.json", "w", encoding="utf-8") as f:
            json.dump(sample_knowledge_doc, f, ensure_ascii=False)

        cached = CachedKnowledgeBase(kb_with_mock_llm)
        cached.get_knowledge("a1b2c3d4e5f6")
        cached.invalidate_cache("a1b2c3d4e5f6")
        assert cached.cache.get("doc:a1b2c3d4e5f6") is None

    def test_invalidate_cache_all(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        cached = CachedKnowledgeBase(kb_with_mock_llm)
        cached.get_stats()
        cached.invalidate_cache()
        assert cached.cache.get("stats") is None

    def test_getattr_passthrough(self, kb_with_mock_llm):
        cached = CachedKnowledgeBase(kb_with_mock_llm)
        assert callable(cached.list_categories)


class TestQueryCache:
    def test_set_and_get(self):
        qc = QueryCache()
        qc.set("什么是RAG?", "RAG是检索增强生成")
        result = qc.get("什么是RAG?")
        assert result == "RAG是检索增强生成"

    def test_different_queries_different_keys(self):
        qc = QueryCache()
        qc.set("RAG?", "answer1")
        qc.set("Transformer?", "answer2")
        assert qc.get("RAG?") == "answer1"
        assert qc.get("Transformer?") == "answer2"

    def test_category_isolation(self):
        qc = QueryCache()
        qc.set("测试", "answer_ml", category="机器学习")
        qc.set("测试", "answer_dl", category="深度学习")
        assert qc.get("测试", "机器学习") == "answer_ml"
        assert qc.get("测试", "深度学习") == "answer_dl"

    def test_ttl_expired(self):
        from datetime import datetime, timedelta
        qc = QueryCache()
        qc.set("query", "answer")
        # Force expire by setting timestamp to 25 hours ago
        expired_time = datetime.now() - timedelta(hours=25)
        qc.cache[qc._make_key("query")] = (qc.cache[qc._make_key("query")][0], expired_time)
        assert qc.get("query") is None

    def test_max_size_eviction(self):
        qc = QueryCache(max_size=5)
        for i in range(10):
            qc.set(f"query{i}", f"answer{i}")
        assert len(qc.cache) <= 5

    def test_access_count_increments(self):
        qc = QueryCache()
        qc.set("query", "answer")
        qc.get("query")
        qc.get("query")
        key = qc._make_key("query")
        assert qc.access_count[key] >= 2

    def test_clear(self):
        qc = QueryCache()
        qc.set("q1", "a1")
        qc.set("q2", "a2")
        qc.clear()
        assert len(qc.cache) == 0
        assert len(qc.access_count) == 0

    def test_get_stats(self):
        qc = QueryCache(max_size=100)
        qc.set("q1", "a1")
        stats = qc.get_stats()
        assert stats["total_cached"] == 1
        assert stats["max_size"] == 100
        assert "hit_rate" in stats

    def test_eviction_chooses_least_accessed(self):
        qc = QueryCache(max_size=3)
        qc.set("q1", "a1")
        qc.set("q2", "a2")
        qc.set("q3", "a3")
        qc.get("q1")
        qc.get("q1")
        qc.get("q2")
        # q3 has lowest access count, should be evicted next
        qc.set("q4", "a4")  # triggers eviction
        assert qc.get("q1") == "a1"  # still there (most accessed)
        assert qc.get("q3") is None  # evicted (least accessed)
