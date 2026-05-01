import json
from datetime import datetime
from pathlib import Path

import pytest

from knowledge_agent.qa_records import QARecords


class TestAddRecord:
    def test_add_record_generates_id(self, qa_records):
        record = {"type": "qa", "question": "测试?", "answer": "测试答案"}
        qa_records.add_record(record)
        assert "id" in record
        assert len(record["id"]) == 12

    def test_add_record_preserves_given_id(self, qa_records):
        record = {"id": "custom_id_123", "type": "qa", "question": "?", "answer": "!"}
        qa_records.add_record(record)
        assert record["id"] == "custom_id_123"

    def test_add_record_sets_created_at(self, qa_records):
        record = {"type": "qa", "question": "测试", "answer": "答案"}
        qa_records.add_record(record)
        assert "created_at" in record

    def test_add_record_appends_to_list(self, qa_records):
        for i in range(3):
            qa_records.add_record({"id": f"r{i}", "type": "qa", "question": f"q{i}", "answer": f"a{i}"})
        assert len(qa_records.list_records()) == 3


class TestAddNote:
    def test_add_note_creates_record_with_type_note(self, qa_records):
        note_id = qa_records.add_note("什么是RAG?", "RAG是检索增强生成", "大语言模型")
        assert len(note_id) == 12
        records = qa_records.list_records(type_filter="note")
        assert len(records) == 1
        assert records[0]["question"] == "什么是RAG?"

    def test_add_note_default_category(self, qa_records):
        qa_records.add_note("问题", "答案")
        record = qa_records.list_records(type_filter="note")[0]
        assert record["category"] == "未分类"


class TestListRecords:
    def test_list_records_all(self, qa_records):
        for i in range(5):
            qa_records.add_record({"id": f"r{i}", "type": "qa", "question": f"q{i}", "answer": f"a{i}"})
        results = qa_records.list_records()
        assert len(results) == 5

    def test_list_records_reverse_chronological(self, qa_records):
        qa_records.add_record({"id": "r1", "type": "qa", "question": "q1", "answer": "a1"})
        qa_records.add_record({"id": "r2", "type": "qa", "question": "q2", "answer": "a2"})
        results = qa_records.list_records()
        assert results[0]["id"] == "r2"

    def test_list_records_category_filter(self, qa_records):
        qa_records.add_record({"id": "r1", "type": "qa", "category": "机器学习", "question": "q1", "answer": "a1"})
        qa_records.add_record({"id": "r2", "type": "qa", "category": "深度学习", "question": "q2", "answer": "a2"})
        results = qa_records.list_records(category="机器学习")
        assert len(results) == 1
        assert results[0]["id"] == "r1"

    def test_list_records_type_filter(self, qa_records):
        qa_records.add_record({"id": "r1", "type": "qa", "question": "q1", "answer": "a1"})
        qa_records.add_record({"id": "r2", "type": "interview", "question": "q2", "answer": "a2"})
        results = qa_records.list_records(type_filter="interview")
        assert len(results) == 1
        assert results[0]["id"] == "r2"

    def test_list_records_limit(self, qa_records):
        for i in range(10):
            qa_records.add_record({"id": f"r{i}", "type": "qa", "question": f"q{i}", "answer": f"a{i}"})
        results = qa_records.list_records(limit=3)
        assert len(results) == 3


class TestGetRecord:
    def test_get_record_existing(self, qa_records):
        qa_records.add_record({"id": "test_id", "type": "qa", "question": "Q", "answer": "A"})
        record = qa_records.get_record("test_id")
        assert record is not None
        assert record["question"] == "Q"

    def test_get_record_nonexistent(self, qa_records):
        assert qa_records.get_record("nonexistent") is None


class TestSearchRecords:
    def test_search_records_match_question(self, qa_records):
        qa_records.add_record({"id": "r1", "type": "qa", "question": "什么是RAG?", "answer": "..."})
        results = qa_records.search_records("RAG")
        assert len(results) == 1

    def test_search_records_match_answer(self, qa_records):
        qa_records.add_record({"id": "r1", "type": "qa", "question": "?", "answer": "RAG是检索增强生成"})
        results = qa_records.search_records("检索增强")
        assert len(results) == 1

    def test_search_records_case_insensitive(self, qa_records):
        qa_records.add_record({"id": "r1", "type": "qa", "question": "What is RAG?", "answer": "..."})
        results = qa_records.search_records("rag")
        assert len(results) == 1

    def test_search_records_no_match(self, qa_records):
        qa_records.add_record({"id": "r1", "type": "qa", "question": "Q", "answer": "A"})
        results = qa_records.search_records("XYZ不存在")
        assert results == []


class TestDeleteRecord:
    def test_delete_record_existing(self, qa_records):
        qa_records.add_record({"id": "r1", "type": "qa", "question": "Q", "answer": "A"})
        assert qa_records.delete_record("r1") is True
        assert qa_records.get_record("r1") is None

    def test_delete_record_nonexistent(self, qa_records):
        assert qa_records.delete_record("nonexistent") is False


class TestUpdateRecord:
    def test_update_record_existing(self, qa_records):
        qa_records.add_record({"id": "r1", "type": "qa", "question": "旧问题", "answer": "旧答案"})
        assert qa_records.update_record("r1", {"question": "新问题"}) is True
        assert qa_records.get_record("r1")["question"] == "新问题"

    def test_update_record_nonexistent(self, qa_records):
        assert qa_records.update_record("nonexistent", {"key": "val"}) is False


class TestExportRecords:
    def test_export_records_to_specified_path(self, qa_records, tmp_path):
        qa_records.add_record({"id": "r1", "type": "qa", "question": "Q", "answer": "A"})
        export_path = tmp_path / "export.json"
        result_path = qa_records.export_records(str(export_path))
        assert export_path.exists()
        assert str(export_path) == result_path

    def test_export_records_default_path(self, qa_records):
        qa_records.add_record({"id": "r1", "type": "qa", "question": "Q", "answer": "A"})
        result_path = qa_records.export_records()
        assert Path(result_path).exists()


class TestGetStats:
    def test_get_stats_empty(self, qa_records):
        stats = qa_records.get_stats()
        assert stats["total"] == 0

    def test_get_stats_by_type(self, qa_records):
        qa_records.add_record({"id": "r1", "type": "qa", "question": "q1", "answer": "a1"})
        qa_records.add_record({"id": "r2", "type": "interview", "question": "q2", "answer": "a2"})
        stats = qa_records.get_stats()
        assert stats["total"] == 2
        assert stats["by_type"]["qa"] == 1
        assert stats["by_type"]["interview"] == 1

    def test_get_stats_by_category(self, qa_records):
        qa_records.add_record({"id": "r1", "type": "qa", "category": "机器学习", "question": "q1", "answer": "a1"})
        qa_records.add_record({"id": "r2", "type": "qa", "category": "深度学习", "question": "q2", "answer": "a2"})
        stats = qa_records.get_stats()
        assert stats["by_category"]["机器学习"] == 1
        assert stats["by_category"]["深度学习"] == 1


class TestClear:
    def test_clear_returns_count(self, qa_records):
        for i in range(3):
            qa_records.add_record({"id": f"r{i}", "type": "qa", "question": f"q{i}", "answer": f"a{i}"})
        assert qa_records.clear() == 3

    def test_clear_empties_records(self, qa_records):
        qa_records.add_record({"id": "r1", "type": "qa", "question": "Q", "answer": "A"})
        qa_records.clear()
        assert qa_records.list_records() == []


class TestPersistence:
    def test_persistence_survives_reload(self, test_config):
        records1 = QARecords(test_config)
        records1.add_record({"id": "persist_1", "type": "qa", "question": "Q", "answer": "A"})

        records2 = QARecords(test_config)
        assert records2.get_record("persist_1") is not None

    def test_corrupted_file_handled(self, test_config):
        records_file = test_config.RECORDS_DIR / "qa_records.json"
        records_file.write_text("这不是合法的 JSON [[[", encoding="utf-8")
        records = QARecords(test_config)
        assert records.list_records() == []
