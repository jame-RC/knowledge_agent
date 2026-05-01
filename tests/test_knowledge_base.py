import json
from unittest.mock import MagicMock

import pytest

from knowledge_agent.knowledge_base import KnowledgeBase


class TestNormalizePath:
    def test_normalize_gitbash_path_c_users(self):
        result = KnowledgeBase._normalize_path("/c/Users/Jame/file.txt")
        assert result == "C:/Users/Jame/file.txt"

    def test_normalize_gitbash_path_d_drive(self):
        result = KnowledgeBase._normalize_path("/d/projects/data.csv")
        assert result == "D:/projects/data.csv"

    def test_normalize_unchanged_windows_path(self):
        result = KnowledgeBase._normalize_path("C:/Users/file.txt")
        assert result == "C:/Users/file.txt"

    def test_normalize_unchanged_unix_path(self):
        result = KnowledgeBase._normalize_path("/home/user/file.txt")
        assert result == "/home/user/file.txt"

    def test_normalize_short_path(self):
        result = KnowledgeBase._normalize_path("/a")
        assert result == "/a"

    def test_normalize_root_slash(self):
        result = KnowledgeBase._normalize_path("/")
        assert result == "/"

    def test_normalize_non_gitbash_three_letter(self):
        result = KnowledgeBase._normalize_path("/usr/local/bin")
        assert result == "/usr/local/bin"


class TestChunkText:
    def test_chunk_text_empty(self, kb_with_mock_llm):
        chunks = kb_with_mock_llm._chunk_text("", "doc1")
        assert chunks == []

    def test_chunk_text_whitespace_only(self, kb_with_mock_llm):
        chunks = kb_with_mock_llm._chunk_text("   \n  \t  ", "doc1")
        assert chunks == []

    def test_chunk_text_shorter_than_chunk_size(self, kb_with_mock_llm):
        text = "短文本" * 10  # ~30 chars
        chunks = kb_with_mock_llm._chunk_text(text, "doc1")
        assert len(chunks) == 1
        assert chunks[0]["doc_id"] == "doc1"
        assert chunks[0]["chunk_index"] == 0

    def test_chunk_text_long_text(self, kb_with_mock_llm):
        text = "测试内容" * 500  # ~2000 chars
        chunks = kb_with_mock_llm._chunk_text(text, "doc1")
        assert len(chunks) > 1

    def test_chunk_text_chunk_ids_sequential(self, kb_with_mock_llm):
        text = "知识库" * 500
        chunks = kb_with_mock_llm._chunk_text(text, "test_doc")
        for i, c in enumerate(chunks):
            assert c["id"] == f"test_doc_chunk_{i:04d}"

    def test_chunk_text_overlap(self, kb_with_mock_llm):
        text = "Z" * 1000
        chunks = kb_with_mock_llm._chunk_text(text, "doc")
        if len(chunks) >= 2:
            # chunk 1 starts before chunk 0 ends
            assert chunks[1]["text"][:200] == chunks[0]["text"][-200:]

    def test_chunk_text_no_duplicate_chunks(self, kb_with_mock_llm):
        text = "短" * 100
        chunks = kb_with_mock_llm._chunk_text(text, "doc")
        ids = [c["id"] for c in chunks]
        assert len(ids) == len(set(ids))


class TestKeywordSearch:
    def test_keyword_search_title_match(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        results = kb_with_mock_llm._keyword_search("机器学习入门指南", top_k=3)
        assert len(results) > 0

    def test_keyword_search_no_match(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        results = kb_with_mock_llm._keyword_search("zzzznonexistent", top_k=3)
        assert results == []

    def test_keyword_search_top_k_limit(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        results = kb_with_mock_llm._keyword_search("入门", top_k=2)
        assert len(results) <= 2

    def test_keyword_search_ranking(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        results = kb_with_mock_llm._keyword_search("机器学习入门指南", top_k=5)
        if len(results) >= 2:
            # First result should have higher relevance due to title match
            assert results[0]["title"] == "机器学习入门指南"


class TestListKnowledge:
    def test_list_categories_from_populated_dir(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        cats = kb_with_mock_llm.list_categories()
        assert len(cats) >= 3

    def test_list_knowledge_all_categories(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        items = kb_with_mock_llm.list_knowledge()
        assert len(items) == 5

    def test_list_knowledge_specific_category(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        items = kb_with_mock_llm.list_knowledge(category="机器学习")
        assert len(items) == 1
        assert items[0]["title"] == "机器学习入门指南"

    def test_list_knowledge_empty_category(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        items = kb_with_mock_llm.list_knowledge(category="不存在分类")
        assert items == []

    def test_list_knowledge_returns_summary_truncated(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        items = kb_with_mock_llm.list_knowledge()
        for item in items:
            assert "id" in item
            assert "title" in item
            assert "category" in item
            assert "summary" in item


class TestGetKnowledge:
    def test_get_knowledge_existing(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        doc = kb_with_mock_llm.get_knowledge("test_doc_0001")
        assert doc is not None
        assert doc["title"] == "机器学习入门指南"

    def test_get_knowledge_nonexistent(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        assert kb_with_mock_llm.get_knowledge("nonexistent_id") is None

    def test_get_knowledge_full_document(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        doc = kb_with_mock_llm.get_knowledge("test_doc_0001")
        assert "content" in doc
        assert "category" in doc
        assert "metadata" in doc


class TestDeleteKnowledge:
    def test_delete_knowledge_existing(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        assert kb_with_mock_llm.delete_knowledge("test_doc_0001") is True
        assert kb_with_mock_llm.get_knowledge("test_doc_0001") is None

    def test_delete_knowledge_nonexistent(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        assert kb_with_mock_llm.delete_knowledge("nonexistent") is False


class TestGetStats:
    def test_get_stats_empty(self, kb_with_mock_llm):
        stats = kb_with_mock_llm.get_stats()
        assert stats["total"] == 0

    def test_get_stats_populated(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        stats = kb_with_mock_llm.get_stats()
        assert stats["total"] == 5
        assert stats["main_categories"] >= 1


class TestInvokeLLM:
    def test_invoke_llm_returns_string(self, kb_with_mock_llm, mock_llm):
        mock_llm.invoke.return_value = "分类结果"
        result = kb_with_mock_llm._invoke_llm("测试prompt")
        assert result == "分类结果"

    def test_invoke_llm_returns_object_with_content(self, kb_with_mock_llm, mock_llm):
        mock_result = MagicMock()
        mock_result.content = "对象中的内容"
        mock_llm.invoke.return_value = mock_result
        result = kb_with_mock_llm._invoke_llm("测试prompt")
        assert result == "对象中的内容"

    def test_invoke_llm_returns_dict_with_content(self, kb_with_mock_llm, mock_llm):
        mock_llm.invoke.return_value = {"content": "从字典来"}
        result = kb_with_mock_llm._invoke_llm("测试prompt")
        assert result == "从字典来"

    def test_invoke_llm_returns_unexpected_type(self, kb_with_mock_llm, mock_llm):
        mock_llm.invoke.return_value = 12345
        result = kb_with_mock_llm._invoke_llm("测试prompt")
        assert result == "12345"

    def test_invoke_llm_raises_on_error(self, kb_with_mock_llm, mock_llm):
        mock_llm.invoke.side_effect = RuntimeError("LLM连接失败")
        with pytest.raises(RuntimeError):
            kb_with_mock_llm._invoke_llm("测试prompt")


class TestClassify:
    def test_classify_returns_category_from_llm(self, kb_with_mock_llm, mock_llm):
        mock_llm.invoke.return_value = "机器学习|监督学习|包含监督学习相关概念"
        result = kb_with_mock_llm._classify("监督学习是机器学习的一种方法")
        main_cat, sub_cat = result
        assert main_cat == "机器学习"
        assert sub_cat in kb_with_mock_llm.config.get_sub_categories("机器学习")

    def test_classify_with_partial_match(self, kb_with_mock_llm, mock_llm):
        mock_llm.invoke.return_value = "大语言模型|RAG|LLM相关"
        result = kb_with_mock_llm._classify("RAG是一种检索增强生成技术")
        main_cat, sub_cat = result
        assert main_cat == "大语言模型"
        assert sub_cat in kb_with_mock_llm.config.get_sub_categories("大语言模型")

    def test_classify_fallback_keyword(self, kb_with_mock_llm, mock_llm):
        mock_llm.invoke.side_effect = RuntimeError("LLM错误")
        result = kb_with_mock_llm._classify("transformer架构在自然语言处理中广泛应用于bert和预训练")
        main_cat, sub_cat = result
        assert main_cat in kb_with_mock_llm.config.main_categories

    def test_classify_default_to_other(self, kb_with_mock_llm, mock_llm):
        mock_llm.invoke.return_value = "完全不相关的回复格式"
        result = kb_with_mock_llm._classify("一些没有明确分类关键词的内容xyzabcdef")
        main_cat, sub_cat = result
        assert main_cat in kb_with_mock_llm.config.main_categories


class TestSummarize:
    def test_summarize_returns_parsed_summary(self, kb_with_mock_llm, mock_llm):
        mock_llm.invoke.return_value = (
            "主题：深度学习基础\n\n"
            "摘要：深度学习是机器学习的一个分支，使用多层神经网络进行特征学习。"
            "关键知识点包括CNN、RNN、Transformer等架构。\n\n"
            "关键词：深度学习、神经网络、CNN"
        )
        result = kb_with_mock_llm._summarize("深度学习是机器学习的一个重要分支...")
        assert len(result) > 0
        assert len(result) <= 300

    def test_summarize_unstructured_response(self, kb_with_mock_llm, mock_llm):
        mock_llm.invoke.return_value = "这是一段没有格式的摘要内容"
        result = kb_with_mock_llm._summarize("一些测试文本")
        assert len(result) <= 300

    def test_summarize_error_fallback(self, kb_with_mock_llm, mock_llm):
        mock_llm.invoke.side_effect = RuntimeError("LLM超时")
        result = kb_with_mock_llm._summarize("测试文本")
        assert "失败" in result


class TestImportText:
    def test_import_text_successful(self, kb_with_mock_llm, mock_llm, test_config):
        kb_with_mock_llm.config = test_config
        mock_llm.invoke.side_effect = [
            "机器学习|包含决策树相关概念",
            "主题：决策树基础\n\n摘要：决策树是一种监督学习算法。\n\n关键词：决策树、分类",
        ]
        result = kb_with_mock_llm.import_text(
            "决策树是一种常见的监督学习算法，用于分类和回归任务。"
            "它通过树形结构进行决策，每个节点代表一个特征判断。",
            title="决策树介绍"
        )
        assert "✅" in result
        items = kb_with_mock_llm.list_knowledge()
        assert len(items) == 1

    def test_import_text_saves_markdown(self, kb_with_mock_llm, mock_llm, test_config):
        kb_with_mock_llm.config = test_config
        mock_llm.invoke.side_effect = [
            "机器学习|决策树",
            "主题：决策树\n\n摘要：监督学习算法\n\n关键词：决策树",
        ]
        kb_with_mock_llm.import_text("决策树是监督学习算法", title="决策树")
        items = kb_with_mock_llm.list_knowledge()
        doc_id = items[0]["id"]
        # MD file now saved in main_cat/sub_cat/ directory
        md_files = list(test_config.KNOWLEDGE_DIR.rglob(f"{doc_id}.md"))
        assert len(md_files) > 0


class TestSemanticSearch:
    def test_semantic_search_fallback_to_keyword(self, kb_with_mock_llm, populated_knowledge_dir):
        kb_with_mock_llm.config = populated_knowledge_dir
        kb_with_mock_llm._vector_db = None
        results = kb_with_mock_llm.semantic_search("机器学习")
        assert isinstance(results, list)
