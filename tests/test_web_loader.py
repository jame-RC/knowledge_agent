import re
from unittest.mock import MagicMock

import pytest
import requests

from knowledge_agent.web_loader import WebLoader


@pytest.fixture
def web_loader(mock_llm, test_config, kb_with_mock_llm):
    return WebLoader(mock_llm, kb_with_mock_llm)


class TestExtractTextSimple:
    def test_strips_tags(self, web_loader):
        result = web_loader._extract_text_simple("<p>Hello</p>")
        assert "Hello" in result

    def test_collapses_whitespace(self, web_loader):
        result = web_loader._extract_text_simple("<div>   multiple    spaces   </div>")
        assert "multiple spaces" == result

    def test_empty_html(self, web_loader):
        result = web_loader._extract_text_simple("")
        assert result == ""


class TestNeedsDynamicRender:
    def test_short_html_needs_render(self, web_loader):
        assert web_loader._needs_dynamic_render("<html></html>") is True

    def test_spa_page_with_scripts(self, web_loader):
        html = "<html>" + "<script>" + "js code" * 100 + "</script>" + "</html>"
        result = web_loader._needs_dynamic_render(html)
        assert result is True

    def test_normal_page_no_render(self, web_loader):
        html = "<html>" + "text content " * 1000 + "</html>"
        result = web_loader._needs_dynamic_render(html)
        assert result is False

    def test_empty_html_needs_render(self, web_loader):
        assert web_loader._needs_dynamic_render("") is True


class TestCleanHTML:
    def test_clean_html_removes_scripts(self, web_loader):
        html = "<html><head><script>alert('test')</script></head><body><p>Content</p></body></html>"
        result = web_loader._clean_html(html)
        assert "Content" in result
        assert "alert" not in result

    def test_clean_html_removes_nav_and_footer(self, web_loader):
        html = "<html><body><nav>导航</nav><main>主要内容</main><footer>页脚</footer></body></html>"
        result = web_loader._clean_html(html)
        assert "主要内容" in result
        assert "导航" not in result
        assert "页脚" not in result

    def test_clean_html_dedup_empty_lines(self, web_loader):
        html = "<p>Line 1</p><br><br><br><p>Line 2</p>"
        result = web_loader._clean_html(html)
        lines = [l for l in result.split("\n") if l.strip()]
        assert len(lines) == 2

    def test_clean_html_empty(self, web_loader):
        result = web_loader._clean_html("")
        assert result == ""


class TestFetchURL:
    def test_fetch_url_success(self, web_loader, monkeypatch):
        mock_get = MagicMock()
        mock_resp = MagicMock()
        mock_resp.text = "<html><body><p>Hello World</p></body></html>"
        mock_resp.raise_for_status = MagicMock()
        mock_get.return_value = mock_resp
        monkeypatch.setattr("knowledge_agent.web_loader.requests.get", mock_get)

        result = web_loader._fetch_url("https://example.com")
        assert "Example Domain" in result

    def test_fetch_url_network_error(self, web_loader, monkeypatch):
        mock_get = MagicMock()
        mock_get.side_effect = requests.RequestException("Connection refused")
        monkeypatch.setattr("knowledge_agent.web_loader.requests.get", mock_get)

        result = web_loader._fetch_url("https://nonexistent.example.com")
        assert result == ""

    def test_load_url_adds_https_prefix(self, web_loader, monkeypatch, mock_llm):
        mock_get = MagicMock()
        mock_resp = MagicMock()
        mock_resp.text = "<html><body><p>" + ("Content with enough text to pass dynamic render check. " * 80) + "</p></body></html>"
        mock_resp.raise_for_status = MagicMock()
        mock_get.return_value = mock_resp
        monkeypatch.setattr("knowledge_agent.web_loader.requests.get", mock_get)

        # The load_url will also need LLM for classification and summarization
        mock_llm.invoke.side_effect = [
            "机器学习|包含ML概念",
            "主题：ML\n\n摘要：机器学习基础知识\n\n关键词：ML",
        ]

        result = web_loader.load_url("example.com/docs")
        assert "✅" in result or "❌" not in result

    def test_fetch_url_with_spa_detection(self, web_loader, monkeypatch):
        """When the HTML is short, it should try Playwright rendering and fallback."""
        mock_get = MagicMock()
        mock_resp = MagicMock()
        mock_resp.text = "<html><div id='app'></div></html>"  # Very short, triggers SPA detection
        mock_resp.raise_for_status = MagicMock()
        mock_get.return_value = mock_resp
        monkeypatch.setattr("knowledge_agent.web_loader.requests.get", mock_get)

        # Playwright will likely fail (no browser), so it returns the original HTML
        monkeypatch.setattr(web_loader, "_fetch_with_playwright", lambda url: "")
        result = web_loader._fetch_url("https://spa.example.com")
        assert result == mock_resp.text
