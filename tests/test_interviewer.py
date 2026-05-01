import json
from unittest.mock import MagicMock

import pytest

from knowledge_agent.interviewer import Interviewer


@pytest.fixture
def interviewer(mock_llm, test_config, kb_with_mock_llm):
    from knowledge_agent.qa_records import QARecords
    records = QARecords(test_config)
    return Interviewer(mock_llm, kb_with_mock_llm, records, test_config)


class TestDifficultyLevels:
    def test_difficulty_levels_defined(self, interviewer):
        levels = interviewer.DIFFICULTY_LEVELS
        assert "简单" in levels
        assert "中等" in levels
        assert "困难" in levels

    def test_difficulty_levels_have_depth(self, interviewer):
        for level, config in interviewer.DIFFICULTY_LEVELS.items():
            assert "depth" in config
            assert "question_types" in config
            assert "expected_detail" in config


class TestBuildKnowledgeContext:
    def test_build_knowledge_context_from_knowledge_texts(self, interviewer):
        texts = [
            {"title": "ML基础", "summary": "机器学习入门", "content": "机器学习是AI的一个分支。"},
            {"title": "DL基础", "summary": "深度学习入门", "content": "深度学习使用神经网络。"},
        ]
        context = interviewer._build_knowledge_context(texts)
        assert "ML基础" in context
        assert "DL基础" in context
        assert "机器学习入门" in context

    def test_build_knowledge_context_max_5_items(self, interviewer):
        texts = [
            {"title": f"doc{i}", "summary": f"summary{i}", "content": f"content{i}" * 500}
            for i in range(10)
        ]
        context = interviewer._build_knowledge_context(texts)
        assert "doc0" in context
        assert "doc4" in context
        assert "doc5" not in context

    def test_build_knowledge_context_empty(self, interviewer):
        context = interviewer._build_knowledge_context([])
        assert context == ""


class TestFormatInterviewOutput:
    def test_format_interview_output_basic(self, interviewer):
        questions = [
            {
                "id": 1,
                "question": "什么是RAG?",
                "type": "概念解释",
                "examination_points": ["概念理解", "检索增强"],
                "follow_up": ["追问1", "追问2"],
                "reference_answer": {
                    "excellent": "优秀回答...",
                    "good": "良好回答...",
                    "pass": "合格回答...",
                },
                "scoring_criteria": {
                    "accuracy": {"weight": 0.3, "description": "准确性"},
                    "completeness": {"weight": 0.25, "description": "完整度"},
                    "depth": {"weight": 0.25, "description": "深度"},
                    "expression": {"weight": 0.2, "description": "表达"},
                },
            }
        ]
        output = interviewer._format_interview_output(questions, "大语言模型", "中等")
        assert "什么是RAG?" in output
        assert "考察点" in output
        assert "追问方向" in output
        assert "参考答案" in output
        assert "评分权重" in output


class TestFormatSingleQuestion:
    def test_format_single_question_basic(self, interviewer):
        q = {
            "question": "解释CNN的工作原理",
            "hints": ["考虑卷积操作"],
            "examination_points": ["CNN架构", "卷积核"],
            "reference_answer": {
                "key_points": ["卷积层", "池化层", "全连接层"],
            },
        }
        output = interviewer._format_single_question(q, "深度学习", "困难")
        assert "CNN" in output
        assert "卷积操作" in output
        assert "卷积层" in output

    def test_format_single_question_no_hints(self, interviewer):
        q = {"question": "什么是梯度下降?", "examination_points": ["优化算法"]}
        output = interviewer._format_single_question(q, "数学基础", "简单")
        assert "梯度下降" in output
        assert "优化算法" in output


class TestFormatFollowUp:
    def test_format_follow_up_basic(self, interviewer):
        result = {
            "evaluation": "回答质量良好",
            "quality": "good",
            "covered_points": ["概念理解"],
            "missing_points": ["深层原理"],
            "follow_up": {
                "question": "请解释为什么CNN需要池化层?",
                "purpose": "考察对网络设计的理解",
                "expected": "说明池化层的作用",
            },
        }
        output = interviewer._format_follow_up(result)
        assert "回答质量良好" in output
        assert "概念理解" in output
        assert "池化层" in output

    def test_format_follow_up_missing_fields(self, interviewer):
        result = {"evaluation": "ok", "quality": "good"}
        output = interviewer._format_follow_up(result)
        assert "ok" in output


class TestFormatEvaluation:
    def test_format_evaluation_from_json(self, interviewer):
        eval_json = json.dumps({
            "scores": {
                "accuracy": {"score": 85, "comment": "准确"},
                "completeness": {"score": 70, "comment": "缺部分"},
                "depth": {"score": 75, "comment": "较深"},
                "expression": {"score": 80, "comment": "清晰"},
            },
            "total_score": 77.5,
            "level": "良好",
            "passed": True,
            "strengths": ["概念准确"],
            "weaknesses": ["深度不足"],
            "suggestions": ["多实践"],
            "summary": "总体不错",
        })
        output = interviewer._format_evaluation(eval_json)
        assert "77.5" in output
        assert "良好" in output
        assert "概念准确" in output

    def test_format_evaluation_non_json(self, interviewer):
        output = interviewer._format_evaluation("这是纯文本评估")
        assert "面试评估" in output
        assert "纯文本评估" in output

    def test_format_evaluation_show_pass_status(self, interviewer):
        eval_json = json.dumps({
            "scores": {},
            "total_score": 50,
            "level": "需提升",
            "passed": False,
            "strengths": [],
            "weaknesses": [],
            "suggestions": [],
            "summary": "需要加强",
        })
        output = interviewer._format_evaluation(eval_json)
        assert "未通过" in output


class TestParseQuestions:
    def test_parse_questions_valid_json_array(self, interviewer):
        json_str = '[{"id": 1, "question": "Q1"}, {"id": 2, "question": "Q2"}]'
        result = interviewer._parse_questions(json_str)
        assert len(result) == 2

    def test_parse_questions_valid_json_object(self, interviewer):
        json_str = '{"question": "什么是RAG?"}'
        result = interviewer._parse_questions(json_str)
        assert len(result) == 1
        assert result[0]["question"] == "什么是RAG?"

    def test_parse_questions_with_code_fence(self, interviewer):
        json_str = '```json\n[{"id": 1, "question": "Q1"}]\n```'
        result = interviewer._parse_questions(json_str)
        assert len(result) == 1

    def test_parse_questions_regex_extraction(self, interviewer):
        json_str = 'some text [{"id": 1, "question": "extracted"}] more text'
        result = interviewer._parse_questions(json_str)
        assert len(result) == 1
        assert result[0]["question"] == "extracted"

    def test_parse_questions_malformed(self, interviewer):
        result = interviewer._parse_questions("这不是JSON")
        assert result == []

    def test_parse_questions_empty(self, interviewer):
        result = interviewer._parse_questions("")
        assert result == []

    def test_parse_questions_nested_object_regex(self, interviewer):
        json_str = 'prefix {"question": "nested object"} suffix'
        result = interviewer._parse_questions(json_str)
        assert len(result) == 1
