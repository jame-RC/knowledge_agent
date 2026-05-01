import json
from datetime import datetime, timedelta

import pytest

from knowledge_agent.memory import ConversationMemory, InterviewMemory


class FrozenDT(datetime):
    """A frozen datetime that advances when explicitly told to."""
    _frozen_now = datetime(2026, 4, 28, 12, 0, 0)

    @classmethod
    def now(cls, tz=None):
        return cls._frozen_now

    @classmethod
    def advance(cls, **kwargs):
        cls._frozen_now = cls._frozen_now + timedelta(**kwargs)

    @classmethod
    def fromisoformat(cls, date_string):
        return super().strptime(date_string, "%Y-%m-%dT%H:%M:%S")


@pytest.fixture
def frozen_memory_dt(monkeypatch):
    FrozenDT._frozen_now = datetime(2026, 4, 28, 12, 0, 0)
    monkeypatch.setattr("knowledge_agent.memory.datetime", FrozenDT)
    return FrozenDT


class TestConversationMemoryNoPersistence:
    def test_add_message_new_session(self, frozen_memory_dt):
        cm = ConversationMemory(max_turns=10, ttl_hours=24)
        cm.add("session1", "user", "什么是RAG?")
        assert "session1" in cm.sessions
        assert len(cm.sessions["session1"]) == 1
        assert cm.sessions["session1"][0]["role"] == "user"

    def test_add_message_metadata(self, frozen_memory_dt):
        cm = ConversationMemory()
        cm.add("s1", "user", "hello")
        assert "s1" in cm.session_meta
        assert "created_at" in cm.session_meta["s1"]
        assert "last_active" in cm.session_meta["s1"]

    def test_add_message_sets_timestamp(self, frozen_memory_dt):
        cm = ConversationMemory()
        cm.add("s1", "user", "hello")
        assert "timestamp" in cm.sessions["s1"][0]

    def test_add_message_with_metadata_field(self, frozen_memory_dt):
        cm = ConversationMemory()
        cm.add("s1", "assistant", "answer", metadata={"tool": "search"})
        assert cm.sessions["s1"][0]["metadata"]["tool"] == "search"

    def test_get_context_returns_messages(self, frozen_memory_dt):
        cm = ConversationMemory()
        cm.add("s1", "user", "hello")
        cm.add("s1", "assistant", "hi there")
        ctx = cm.get_context("s1")
        assert len(ctx) == 2
        assert ctx[0]["role"] == "user"
        assert ctx[1]["role"] == "assistant"

    def test_get_context_empty_session(self, frozen_memory_dt):
        cm = ConversationMemory()
        assert cm.get_context("unknown") == []

    def test_get_last_n_messages(self, frozen_memory_dt):
        cm = ConversationMemory()
        for i in range(5):
            cm.add("s1", "user", f"msg{i}")
        msgs = cm.get_last_n_messages("s1", n=3)
        assert len(msgs) == 3
        assert msgs[-1]["content"] == "msg4"

    def test_get_last_n_more_than_exist(self, frozen_memory_dt):
        cm = ConversationMemory()
        cm.add("s1", "user", "hello")
        msgs = cm.get_last_n_messages("s1", n=10)
        assert len(msgs) == 1

    def test_session_summary(self, frozen_memory_dt):
        cm = ConversationMemory()
        cm.add("s1", "user", "什么是RAG?")
        cm.add("s1", "assistant", "RAG是...")
        summary = cm.get_session_summary("s1")
        assert summary is not None
        assert len(summary) > 0

    def test_session_summary_empty_session(self, frozen_memory_dt):
        cm = ConversationMemory()
        cm.add("s1", "user", "")  # empty content
        summary = cm.get_session_summary("s1")
        assert summary is not None

    def test_max_turns_truncation(self, frozen_memory_dt):
        cm = ConversationMemory(max_turns=2)
        for i in range(10):
            cm.add("s1", "user", f"q{i}")
            cm.add("s1", "assistant", f"a{i}")
        assert len(cm.sessions["s1"]) <= 4  # max_turns*2

    def test_clear_session(self, frozen_memory_dt):
        cm = ConversationMemory()
        cm.add("s1", "user", "hello")
        cm.clear_session("s1")
        assert "s1" not in cm.sessions
        assert "s1" not in cm.session_meta

    def test_list_active_sessions(self, frozen_memory_dt):
        cm = ConversationMemory()
        cm.add("s1", "user", "q1")
        cm.add("s2", "user", "q2")
        sessions = cm.list_active_sessions()
        assert len(sessions) == 2
        ids = [s["session_id"] for s in sessions]
        assert "s1" in ids
        assert "s2" in ids

    def test_list_active_sessions_sorted(self, frozen_memory_dt):
        cm = ConversationMemory()
        cm.add("s1", "user", "first")
        FrozenDT.advance(hours=1)
        cm.add("s2", "user", "second")
        sessions = cm.list_active_sessions()
        assert sessions[0]["session_id"] == "s2"

    def test_cleanup_expired_sessions(self, frozen_memory_dt):
        cm = ConversationMemory(ttl_hours=1)
        cm.add("s1", "user", "old")
        FrozenDT.advance(hours=2)
        cm.add("s2", "user", "new")
        active = [s["session_id"] for s in cm.list_active_sessions()]
        assert "s1" not in active


class TestConversationMemoryWithPersistence:
    def test_save_and_load_session(self, tmp_path):
        dir1 = tmp_path / "sessions"
        dir1.mkdir()
        cm1 = ConversationMemory(storage_dir=dir1)
        cm1.add("persist_s1", "user", "persistent question")
        cm1.add("persist_s1", "assistant", "persistent answer")

        cm2 = ConversationMemory(storage_dir=dir1)
        assert "persist_s1" in cm2.sessions
        assert len(cm2.sessions["persist_s1"]) == 2

    def test_clear_session_removes_file(self, tmp_path):
        dir1 = tmp_path / "sessions2"
        dir1.mkdir()
        cm = ConversationMemory(storage_dir=dir1)
        cm.add("s1", "user", "hello")
        file_path = dir1 / "s1.json"
        assert file_path.exists()
        cm.clear_session("s1")
        assert not file_path.exists()

    def test_load_corrupted_session_file(self, tmp_path):
        dir1 = tmp_path / "sessions3"
        dir1.mkdir()
        (dir1 / "bad.json").write_text("not valid json", encoding="utf-8")
        cm = ConversationMemory(storage_dir=dir1)
        assert "bad" not in cm.sessions or cm.sessions.get("bad") == []


class TestInterviewMemory:
    def test_start_interview_initializes_state(self, frozen_memory_dt):
        im = InterviewMemory()
        im.start_interview("int1", "深度学习", "中等")
        state = im.interview_states["int1"]
        assert state["status"] == "active"
        assert state["category"] == "深度学习"
        assert state["difficulty"] == "中等"
        assert state["current_question"] == 0
        assert state["total_questions"] == 0

    def test_add_question_increments_count(self, frozen_memory_dt):
        im = InterviewMemory()
        im.start_interview("int1", "CV", "简单")
        im.add_question("int1", {"question": "什么是CNN?"})
        im.add_question("int1", {"question": "什么是池化?"})
        state = im.interview_states["int1"]
        assert state["total_questions"] == 2
        assert len(state["questions"]) == 2

    def test_add_answer_records_response(self, frozen_memory_dt):
        im = InterviewMemory()
        im.start_interview("int1", "NLP", "中等")
        im.add_answer("int1", "CNN是一种卷积神经网络", {"score": 85})
        state = im.interview_states["int1"]
        assert state["current_question"] == 1
        assert len(state["answers"]) == 1
        assert state["scores"] == [85]

    def test_get_interview_summary(self, frozen_memory_dt):
        im = InterviewMemory()
        im.start_interview("int1", "ML", "困难")
        im.add_answer("int1", "answer1", {"score": 80})
        im.add_answer("int1", "answer2", {"score": 90})
        summary = im.get_interview_summary("int1")
        assert summary["category"] == "ML"
        assert summary["difficulty"] == "困难"
        assert summary["total_questions"] == 0
        assert summary["answered"] == 2
        assert summary["average_score"] == 85.0

    def test_get_interview_summary_no_interview(self, frozen_memory_dt):
        im = InterviewMemory()
        assert im.get_interview_summary("unknown") is None

    def test_get_interview_summary_zero_scores(self, frozen_memory_dt):
        im = InterviewMemory()
        im.start_interview("int1", "RL", "简单")
        summary = im.get_interview_summary("int1")
        assert summary["average_score"] == 0
