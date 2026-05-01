import json
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from knowledge_agent.config import Config
from knowledge_agent.knowledge_base import KnowledgeBase

FROZEN_TIME = datetime(2026, 4, 28, 12, 0, 0)


class FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return FROZEN_TIME

    @classmethod
    def fromisoformat(cls, date_string):
        return super().strptime(date_string, "%Y-%m-%dT%H:%M:%S")


# ── Env isolation ──

@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for var in ["LLM_MODEL_ID", "LLM_API_KEY", "LLM_BASE_URL", "LLM_TIMEOUT"]:
        monkeypatch.delenv(var, raising=False)


# ── Temp directory fixtures ──

@pytest.fixture
def test_config(tmp_path):
    data_dir = tmp_path / "data"
    knowledge_dir = data_dir / "knowledge"
    records_dir = data_dir / "records"
    temp_dir = data_dir / "temp"
    config = Config.__new__(Config)
    object.__setattr__(config, 'PROJECT_ROOT', tmp_path)
    object.__setattr__(config, 'DATA_DIR', data_dir)
    object.__setattr__(config, 'KNOWLEDGE_DIR', knowledge_dir)
    object.__setattr__(config, 'RECORDS_DIR', records_dir)
    object.__setattr__(config, 'TEMP_DIR', temp_dir)
    config._ensure_dirs()
    return config


# ── Mock LLM ──

@pytest.fixture
def mock_llm():
    llm = MagicMock(name="HelloAgentsLLM")
    llm.invoke.return_value = "机器学习|包含监督学习相关概念"
    llm.model = "deepseek-v4-flash"
    return llm


# ── KnowledgeBase with mock LLM ──

@pytest.fixture
def kb_with_mock_llm(test_config, mock_llm):
    kb = KnowledgeBase(mock_llm, test_config)
    kb._vector_db = None  # disable ChromaDB for fast testing
    return kb


# ── Sample data ──

@pytest.fixture
def sample_knowledge_doc():
    return {
        "id": "a1b2c3d4e5f6",
        "title": "RAG系统设计指南",
        "category": "大语言模型",
        "summary": "本文介绍了检索增强生成(RAG)系统的核心设计原则和实现方法。",
        "content": (
            "RAG（Retrieval-Augmented Generation）是一种将信息检索与大语言模型结合的技术。"
            "它通过先从外部知识库检索相关文档，再将检索结果作为上下文提供给LLM，"
            "从而显著减少幻觉问题，提高答案的准确性和可溯源性。"
            "RAG系统由三个核心组件构成：检索器(Retriever)、生成器(Generator)和知识库(Knowledge Base)。"
        ),
        "metadata": {"source": "test_rag.md", "type": "file", "file_ext": ".md"},
        "created_at": "2026-04-28T10:00:00",
        "updated_at": "2026-04-28T10:00:00",
    }


@pytest.fixture
def sample_knowledge_items():
    items = []
    categories = ["机器学习", "深度学习", "自然语言处理", "大语言模型", "计算机视觉"]
    for i, cat in enumerate(categories, 1):
        items.append({
            "id": f"test_doc_{i:04d}",
            "title": f"{cat}入门指南",
            "category": cat,
            "summary": f"这是一份关于{cat}的入门指南。",
            "content": f"这是{cat}的核心知识点。包含基本概念、常用算法和实践应用。",
            "metadata": {"source": f"test_{i}.md", "type": "file"},
            "created_at": "2026-04-28T10:00:00",
            "updated_at": "2026-04-28T10:00:00",
        })
    return items


@pytest.fixture
def populated_knowledge_dir(test_config, sample_knowledge_items):
    for item in sample_knowledge_items:
        cat_dir = test_config.get_category_dir(item["category"], "通用")
        doc_file = cat_dir / f"{item['id']}.json"
        item["sub_category"] = "通用"
        with open(doc_file, "w", encoding="utf-8") as f:
            json.dump(item, f, ensure_ascii=False, indent=2)
    return test_config


# ── Mock ChromaDB ──

@pytest.fixture
def mock_chromadb_collection():
    col = MagicMock(name="ChromaDBCollection")
    col.query.return_value = {
        "documents": [["RAG的核心概念包括检索和生成。"]],
        "metadatas": [[{"doc_id": "test_doc_0004", "chunk_index": 0}]],
        "ids": [["test_doc_0004_chunk_0000"]],
    }
    col.get.return_value = {
        "ids": ["test_doc_0004_chunk_0000", "test_doc_0004_chunk_0001"],
    }
    return col


# ── BM25 test documents ──

@pytest.fixture
def bm25_documents():
    return [
        {"id": "doc_1", "text": "RAG 检索增强生成是一种将信息检索与大语言模型结合的技术"},
        {"id": "doc_2", "text": "Transformer 是一种基于自注意力机制的神经网络架构"},
        {"id": "doc_3", "text": "RAG 系统由检索器和生成器两部分组成"},
        {"id": "doc_4", "text": "深度学习中的反向传播算法用于计算梯度"},
        {"id": "doc_5", "text": "RAG 可以减少大语言模型的幻觉问题"},
    ]


# ── QARecords ──

@pytest.fixture
def qa_records(test_config):
    from knowledge_agent.qa_records import QARecords
    return QARecords(test_config)


# ── Freeze time across modules ──

@pytest.fixture
def freeze_time(monkeypatch):
    for mod_name in [
        "knowledge_agent.cache",
        "knowledge_agent.memory",
        "knowledge_agent.qa_records",
        "knowledge_agent.knowledge_base",
    ]:
        try:
            monkeypatch.setattr(f"{mod_name}.datetime", FrozenDatetime)
        except Exception:
            pass
    return FROZEN_TIME
