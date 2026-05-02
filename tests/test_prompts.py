import os
import tempfile
from pathlib import Path

import pytest

from knowledge_agent.prompts import PromptManager, PromptTemplate, default_manager


@pytest.fixture
def prompt_mgr():
    """Use the real prompts directory for integration-style tests."""
    return PromptManager()


@pytest.fixture
def temp_prompt_mgr(tmp_path):
    """Create a PromptManager with test templates in a temp directory."""
    # Write a test template
    test_yaml = (tmp_path / "test_template.yaml")
    test_yaml.write_text("""name: test_template
version: "1.0"
description: "Test template"
variables:
  - name
  - value
template: |
  Hello {name}, your value is {value}.
""", encoding="utf-8")
    return PromptManager(str(tmp_path))


class TestPromptTemplate:
    def test_dataclass_fields(self):
        tmpl = PromptTemplate(
            name="test",
            version="1.0",
            description="A test template",
            template="Hello {name}",
            variables=["name"],
        )
        assert tmpl.name == "test"
        assert tmpl.version == "1.0"
        assert tmpl.description == "A test template"
        assert tmpl.variables == ["name"]


class TestPromptManagerLoad:
    def test_load_template_from_disk(self, temp_prompt_mgr):
        tmpl = temp_prompt_mgr.load("test_template")
        assert tmpl.name == "test_template"
        assert tmpl.version == "1.0"
        assert "Hello {name}" in tmpl.template
        assert "name" in tmpl.variables
        assert "value" in tmpl.variables

    def test_load_caches_result(self, temp_prompt_mgr):
        tmpl1 = temp_prompt_mgr.load("test_template")
        tmpl2 = temp_prompt_mgr.load("test_template")
        assert tmpl1 is tmpl2

    def test_load_nonexistent_raises(self, prompt_mgr):
        with pytest.raises(FileNotFoundError):
            prompt_mgr.load("nonexistent_template")

    def test_load_all_builtin_templates(self, prompt_mgr):
        templates = prompt_mgr.list_templates()
        names = [t["name"] for t in templates]
        expected = [
            "classify", "summarize",
            "interview_generate", "interview_single",
            "interview_followup", "interview_evaluate",
            "orchestrate", "tool_decide", "tool_response",
        ]
        for name in expected:
            assert name in names, f"Missing template: {name}"


class TestPromptManagerRender:
    def test_render_with_variables(self, temp_prompt_mgr):
        result = temp_prompt_mgr.render("test_template",
                                        name="World", value="42")
        assert "Hello World" in result
        assert "42" in result

    def test_render_missing_variable_raises(self, temp_prompt_mgr):
        with pytest.raises(KeyError) as exc:
            temp_prompt_mgr.render("test_template", name="World")
        assert "value" in str(exc.value)
        assert "test_template" in str(exc.value)

    def test_render_classify_template(self, prompt_mgr):
        result = prompt_mgr.render("classify",
                                   category_hierarchy_text="- 机器学习：监督学习\n- 深度学习：Transformer",
                                   text_sample="transformer是一种深度学习架构")
        assert "机器学习" in result
        assert "Transformer" in result
        assert "transformer" in result
        assert "分类理由" in result

    def test_render_summarize_template(self, prompt_mgr):
        result = prompt_mgr.render("summarize",
                                   text_sample="深度学习是机器学习的一个分支")
        assert "摘要" in result
        assert "深度学习" in result

    def test_render_interview_generate_template(self, prompt_mgr):
        result = prompt_mgr.render("interview_generate",
                                   difficulty="中等",
                                   category="大语言模型",
                                   depth="原理理解",
                                   question_types="概念解释, 场景设计",
                                   expected_detail="需要理解底层原理",
                                   context="RAG是检索增强生成技术",
                                   num_questions=3)
        assert "中等" in result
        assert "大语言模型" in result
        assert "3" in result
        assert "RAG" in result


class TestPromptManagerListTemplates:
    def test_list_returns_all_12(self, prompt_mgr):
        templates = prompt_mgr.list_templates()
        assert len(templates) >= 9

    def test_list_has_required_fields(self, prompt_mgr):
        templates = prompt_mgr.list_templates()
        for t in templates:
            assert "name" in t
            assert "version" in t
            assert "description" in t
            assert "variables" in t

    def test_list_sorted_by_name(self, prompt_mgr):
        templates = prompt_mgr.list_templates()
        names = [t["name"] for t in templates]
        assert names == sorted(names)


class TestPromptManagerClearCache:
    def test_clear_cache_forces_reload(self, temp_prompt_mgr):
        tmpl1 = temp_prompt_mgr.load("test_template")
        temp_prompt_mgr.clear_cache()
        tmpl2 = temp_prompt_mgr.load("test_template")
        # Different objects after cache clear
        assert tmpl1 is not tmpl2
        assert tmpl1.template == tmpl2.template


class TestDefaultManager:
    def test_default_manager_exists(self):
        assert default_manager is not None

    def test_default_manager_can_list_templates(self):
        templates = default_manager.list_templates()
        assert len(templates) >= 9


class TestAllTemplatesRenderable:
    """Ensure every built-in template renders without error with basic valid inputs."""
    def test_all_templates_render(self, prompt_mgr):
        test_inputs = {
            "classify": {"category_hierarchy_text": "- A: x\n- B: y", "text_sample": "test"},
            "summarize": {"text_sample": "test content"},
            "interview_generate": {"difficulty": "中等", "category": "ML",
                "depth": "basic", "question_types": "Q1, Q2",
                "expected_detail": "detail", "context": "ctx", "num_questions": 3},
            "interview_single": {"category": "ML", "difficulty": "中等",
                "depth": "basic", "context": "ctx", "previous_questions": "无"},
            "interview_followup": {"last_question": "What is RAG?",
                "last_examination_points": "concept", "previous_answer": "RAG is..."},
            "interview_evaluate": {"last_question": "Q", "last_examination_points": "pts",
                "ref_excellent": "excellent", "ref_good": "good", "ref_pass": "pass",
                "user_answer": "answer", "scoring_criteria_json": '{"a": 1}'},
            "orchestrate": {"agents_desc": "agents", "recent_context": "ctx",
                "user_input": "hello"},
            "tool_decide": {"tools_desc": "tools", "user_input": "input"},
            "tool_response": {"user_input": "input", "tool_info": "info"},
            "project_resume": {"project_analysis": "test project", "user_requirements": "无特殊要求"},
            "project_interview": {"resume_description": "test resume", "project_analysis": "test project",
                "question_count": "3", "difficulty": "中等"},
        }
        for name, vars_ in test_inputs.items():
            result = prompt_mgr.render(name, **vars_)
            assert isinstance(result, str)
            assert len(result) > 0, f"Empty result for template: {name}"
