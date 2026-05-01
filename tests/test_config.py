import os
from pathlib import Path

from knowledge_agent.config import Config


class TestConfigBasics:
    def test_project_root_is_path(self):
        assert isinstance(Config.PROJECT_ROOT, Path)

    def test_project_root_exists(self):
        assert Config.PROJECT_ROOT.exists()

    def test_default_categories_count(self):
        assert len(Config.CATEGORY_HIERARCHY) == 12
        assert isinstance(Config.CATEGORY_HIERARCHY, dict)

    def test_default_categories_includes_ml(self):
        assert "机器学习" in Config.CATEGORY_HIERARCHY
        assert "大语言模型" in Config.CATEGORY_HIERARCHY
        assert "RAG" in Config.CATEGORY_HIERARCHY.get("大语言模型", [])

    def test_supported_file_extensions_has_pdf(self):
        assert ".pdf" in Config.SUPPORTED_FILE_EXTENSIONS
        assert Config.SUPPORTED_FILE_EXTENSIONS[".pdf"] == "PDF 文档"

    def test_supported_file_extensions_count(self):
        assert len(Config.SUPPORTED_FILE_EXTENSIONS) >= 20


class TestEnsureDirs:
    def test_ensure_dirs_creates_directories(self, test_config):
        assert test_config.DATA_DIR.exists()
        assert test_config.KNOWLEDGE_DIR.exists()
        assert test_config.RECORDS_DIR.exists()
        assert test_config.TEMP_DIR.exists()

    def test_data_dir_is_under_project_root(self, test_config):
        assert str(test_config.DATA_DIR).startswith(str(test_config.PROJECT_ROOT))


class TestCategories:
    def test_knowledge_categories_empty_returns_default(self, test_config):
        cats = test_config.knowledge_categories
        assert len(cats) >= 3
        assert "机器学习" in cats

    def test_knowledge_categories_scans_dirs(self, test_config):
        (test_config.KNOWLEDGE_DIR / "大语言模型").mkdir(exist_ok=True)
        (test_config.KNOWLEDGE_DIR / "机器学习").mkdir(exist_ok=True)
        cats = test_config.knowledge_categories
        for expected in ["大语言模型", "机器学习"]:
            assert expected in cats

    def test_knowledge_categories_ignores_underscore_dirs(self, test_config):
        (test_config.KNOWLEDGE_DIR / "大语言模型").mkdir(exist_ok=True)
        (test_config.KNOWLEDGE_DIR / "_vectors").mkdir(exist_ok=True)
        cats = test_config.knowledge_categories
        assert "_vectors" not in cats

    def test_get_category_dir_creates_and_returns(self, test_config):
        cat = "计算机视觉"
        path = test_config.get_category_dir(cat)
        assert isinstance(path, Path)
        assert path.exists()
        assert path.name == cat

    def test_get_category_dir_idempotent(self, test_config):
        p1 = test_config.get_category_dir("语音识别")
        p2 = test_config.get_category_dir("语音识别")
        assert p1 == p2
        assert p1.exists()


class TestLLMConfig:
    def test_llm_model_defaults_empty(self, test_config):
        assert test_config.LLM_MODEL == ""

    def test_llm_api_key_defaults_empty(self, test_config):
        assert test_config.LLM_API_KEY == ""

    def test_llm_base_url_defaults_empty(self, test_config):
        assert test_config.LLM_BASE_URL == ""

    def test_llm_timeout_default_120(self, test_config):
        assert test_config.LLM_TIMEOUT == 120

    def test_llm_config_can_be_set_on_instance(self, tmp_path):
        """LLM config is read from os.getenv at import time, but can be overridden on instances."""
        config = Config.__new__(Config)
        object.__setattr__(config, 'PROJECT_ROOT', tmp_path)
        object.__setattr__(config, 'DATA_DIR', tmp_path / "data")
        object.__setattr__(config, 'KNOWLEDGE_DIR', tmp_path / "data" / "knowledge")
        object.__setattr__(config, 'RECORDS_DIR', tmp_path / "data" / "records")
        object.__setattr__(config, 'TEMP_DIR', tmp_path / "data" / "temp")
        object.__setattr__(config, 'LLM_TIMEOUT', 300)
        object.__setattr__(config, 'LLM_MODEL', "deepseek-v4-flash")
        assert config.LLM_TIMEOUT == 300
        assert config.LLM_MODEL == "deepseek-v4-flash"
