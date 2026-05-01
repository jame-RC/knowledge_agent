import json
from unittest.mock import MagicMock

import pytest

from knowledge_agent.qa_generator import QAGenerator


@pytest.fixture
def qa_generator(mock_llm, test_config, kb_with_mock_llm):
    from knowledge_agent.qa_records import QARecords
    records = QARecords(test_config)
    return QAGenerator(mock_llm, kb_with_mock_llm, records, test_config)


class TestQATypes:
    def test_qa_types_count(self, qa_generator):
        assert len(qa_generator.QA_TYPES) == 6

    def test_qa_types_keys(self, qa_generator):
        expected_keys = ["concept", "comparison", "application", "why", "how", "troubleshooting"]
        for key in expected_keys:
            assert key in qa_generator.QA_TYPES

    def test_qa_type_structure(self, qa_generator):
        for key, info in qa_generator.QA_TYPES.items():
            assert "name" in info
            assert "description" in info
            assert "example" in info


class TestBuildKnowledgeContext:
    def test_build_knowledge_context_from_texts(self, qa_generator):
        texts = [
            {"title": "RAG指南", "summary": "RAG入门", "content": "RAG是检索增强生成。"},
            {"title": "Agent设计", "summary": "Agent架构", "content": "Agent包含记忆和工具。"},
        ]
        context = qa_generator._build_knowledge_context(texts)
        assert "RAG指南" in context
        assert "Agent设计" in context
        assert "RAG入门" in context

    def test_build_knowledge_context_empty(self, qa_generator):
        context = qa_generator._build_knowledge_context([])
        assert context == ""


class TestBuildQATypesDescription:
    def test_returns_all_six_types(self, qa_generator):
        desc = qa_generator._build_qa_types_description()
        assert "概念理解" in desc
        assert "对比分析" in desc
        assert "实践应用" in desc
        assert "原因分析" in desc
        assert "实现方法" in desc
        assert "问题排查" in desc


class TestDifficultyDescription:
    def test_simple_difficulty(self, qa_generator):
        desc = qa_generator._get_difficulty_description("简单")
        assert "基础概念" in desc

    def test_medium_difficulty(self, qa_generator):
        desc = qa_generator._get_difficulty_description("中等")
        assert "理解" in desc

    def test_hard_difficulty(self, qa_generator):
        desc = qa_generator._get_difficulty_description("困难")
        assert "深入" in desc

    def test_unknown_difficulty_defaults(self, qa_generator):
        desc = qa_generator._get_difficulty_description("极难")
        assert desc == "中等难度"


class TestFormatQAOutput:
    def test_format_qa_output_basic(self, qa_generator):
        qa_pairs = [
            {
                "id": 1,
                "question": "什么是RAG?",
                "answer": "RAG是检索增强生成技术...",
                "type": "concept",
                "difficulty": "简单",
                "keywords": ["RAG", "检索"],
                "explanation": "考察基本概念",
                "source": "知识库文档",
            }
        ]
        output = qa_generator._format_qa_output(qa_pairs, "大语言模型")
        assert "什么是RAG?" in output
        assert "RAG是检索增强生成技术" in output
        assert "概念理解" in output

    def test_format_qa_output_shows_full_answer(self, qa_generator):
        qa_pairs = [{"id": 1, "question": "Q", "answer": "详细答案" * 20, "type": "concept"}]
        output = qa_generator._format_qa_output(qa_pairs, "测试")
        assert "详细答案" in output

    def test_format_qa_output_with_keywords(self, qa_generator):
        qa_pairs = [{"id": 1, "question": "Q", "answer": "A", "type": "concept", "keywords": ["K1", "K2"]}]
        output = qa_generator._format_qa_output(qa_pairs, "分类")
        assert "K1" in output
        assert "K2" in output


class TestFormatURLQAOutput:
    def test_format_url_qa_output(self, qa_generator):
        qa_pairs = [{"id": 1, "question": "Q", "answer": "A", "type": "how"}]
        output = qa_generator._format_url_qa_output(qa_pairs, "https://example.com")
        assert "Q" in output
        assert "A" in output
        assert "example.com" in output


class TestParseQAPairs:
    def test_parse_valid_json(self, qa_generator):
        json_str = '[{"id": 1, "question": "Q1", "answer": "A1"}, {"id": 2, "question": "Q2", "answer": "A2"}]'
        result = qa_generator._parse_qa_pairs(json_str)
        assert len(result) == 2

    def test_parse_with_code_fence(self, qa_generator):
        json_str = '```json\n[{"id": 1, "question": "Q1", "answer": "A1"}]\n```'
        result = qa_generator._parse_qa_pairs(json_str)
        assert len(result) == 1

    def test_parse_regex_extraction(self, qa_generator):
        json_str = 'text [{"id": 1, "question": "extracted", "answer": "A"}] more text'
        result = qa_generator._parse_qa_pairs(json_str)
        assert len(result) == 1

    def test_parse_malformed_json(self, qa_generator):
        result = qa_generator._parse_qa_pairs("invalid json {[[")
        assert result == []

    def test_parse_empty(self, qa_generator):
        result = qa_generator._parse_qa_pairs("")
        assert result == []
