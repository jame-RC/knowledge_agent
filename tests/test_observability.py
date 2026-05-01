import json
import logging
import time
from pathlib import Path

import pytest

from knowledge_agent.observability import (
    AgentLogger,
    AgentMetrics,
    HealthChecker,
    MetricsCollector,
    ObservableAgent,
    monitor_performance,
)


class TestAgentLogger:
    def test_logger_creation(self):
        logger = AgentLogger("test_agent")
        assert logger.name == "test_agent"
        assert isinstance(logger.logger, logging.Logger)

    def test_logger_info_writes(self, caplog):
        logger = AgentLogger("test_info", level=logging.INFO)
        logger.info("test message")
        assert "test message" in caplog.text

    def test_logger_warning_writes(self, caplog):
        logger = AgentLogger("test_warn", level=logging.WARNING)
        logger.warning("warning message")
        assert "warning message" in caplog.text

    def test_logger_error_writes(self, caplog):
        logger = AgentLogger("test_err", level=logging.ERROR)
        logger.error("error message")
        assert "error message" in caplog.text

    def test_logger_debug_writes(self, caplog):
        logger = AgentLogger("test_debug", level=logging.DEBUG)
        logger.debug("debug message")
        assert "debug message" in caplog.text

    def test_logger_handler_count(self):
        logger1 = AgentLogger("test_hc")
        handler_count = len(logger1.logger.handlers)
        logger2 = AgentLogger("test_hc")
        assert len(logger2.logger.handlers) == handler_count

    def test_logger_file_handler(self, tmp_path):
        log_dir = tmp_path / "logs"
        logger = AgentLogger("file_agent", log_dir=log_dir)
        file_handlers = [h for h in logger.logger.handlers
                         if isinstance(h, logging.FileHandler)]
        assert len(file_handlers) == 1
        assert log_dir.exists()


class TestMetricsCollector:
    def test_record_single_metric(self):
        mc = MetricsCollector()
        metric = AgentMetrics(
            agent_name="TestAgent",
            operation="search",
            duration_ms=150.5,
            status="success",
            timestamp="2026-04-28T12:00:00"
        )
        mc.record(metric)
        assert len(mc.metrics) == 1

    def test_record_updates_counters(self):
        mc = MetricsCollector()
        metric = AgentMetrics(
            agent_name="KB", operation="classify", duration_ms=500,
            status="success", timestamp="2026-04-28T12:00:00"
        )
        mc.record(metric)
        assert mc._counters["KB.classify.success"] == 1

    def test_record_updates_durations(self):
        mc = MetricsCollector()
        mc.record(AgentMetrics("A", "op", 100, "success", "2026-04-28T12:00:00"))
        mc.record(AgentMetrics("A", "op", 200, "success", "2026-04-28T12:00:01"))
        assert len(mc._durations["A.op"]) == 2

    def test_get_summary_empty(self):
        mc = MetricsCollector()
        summary = mc.get_summary()
        assert summary["total_calls"] == 0
        assert summary["success_rate"] == 0
        assert summary["avg_duration_ms"] == 0

    def test_get_summary_with_data(self):
        mc = MetricsCollector()
        mc.record(AgentMetrics("KB", "search", 100, "success", "t1"))
        mc.record(AgentMetrics("KB", "search", 200, "success", "t2"))
        mc.record(AgentMetrics("KB", "search", 300, "error", "t3",
                               error_message="timeout"))
        summary = mc.get_summary()
        assert summary["total_calls"] == 3
        assert summary["success_calls"] == 2
        assert summary["error_calls"] == 1
        assert summary["avg_duration_ms"] == 200.0

    def test_get_summary_filtered_by_agent(self):
        mc = MetricsCollector()
        mc.record(AgentMetrics("A", "op", 100, "success", "t1"))
        mc.record(AgentMetrics("B", "op", 200, "success", "t2"))
        summary = mc.get_summary(agent_name="A")
        assert summary["total_calls"] == 1

    def test_get_agent_stats(self):
        mc = MetricsCollector()
        mc.record(AgentMetrics("KB", "search", 100, "success", "t1"))
        mc.record(AgentMetrics("KB", "classify", 300, "success", "t2"))
        mc.record(AgentMetrics("Interviewer", "generate", 5000, "error", "t3",
                               error_message="LLM timeout"))
        stats = mc.get_agent_stats()
        assert "KB" in stats
        assert "Interviewer" in stats
        assert stats["KB"]["calls"] == 2
        assert stats["KB"]["success_rate"] == 100.0
        assert stats["Interviewer"]["success_rate"] == 0.0

    def test_get_operation_stats(self):
        mc = MetricsCollector()
        mc.record(AgentMetrics("KB", "search", 100, "success", "t1"))
        mc.record(AgentMetrics("KB", "search", 300, "success", "t2"))
        mc.record(AgentMetrics("KB", "classify", 200, "success", "t3"))
        stats = mc.get_operation_stats("KB")
        assert "search" in stats
        assert "classify" in stats
        assert stats["search"]["calls"] == 2
        assert stats["search"]["min_duration_ms"] == 100.0
        assert stats["search"]["max_duration_ms"] == 300.0

    def test_get_operation_stats_unknown_agent(self):
        mc = MetricsCollector()
        stats = mc.get_operation_stats("unknown")
        assert stats == {}

    def test_metrics_persistence(self, tmp_path):
        storage = tmp_path / "metrics"
        mc = MetricsCollector(storage_dir=storage)
        mc.record(AgentMetrics("KB", "op", 100, "success", "t1"))
        files = list(storage.glob("*.jsonl"))
        assert len(files) == 1
        content = files[0].read_text(encoding="utf-8")
        data = json.loads(content.strip())
        assert data["agent_name"] == "KB"


class TestHealthChecker:
    def test_register_check(self):
        hc = HealthChecker()
        hc.register("db", lambda: (True, "OK"))
        assert "db" in hc.checks

    def test_check_all_healthy(self):
        hc = HealthChecker()
        hc.register("db", lambda: (True, "connected"))
        hc.register("cache", lambda: (True, "hit"))
        result = hc.check_all()
        assert result["overall_healthy"] is True
        assert result["checks"]["db"]["healthy"] is True

    def test_check_all_unhealthy(self):
        hc = HealthChecker()
        hc.register("db", lambda: (True, "connected"))
        hc.register("api", lambda: (False, "timeout"))
        result = hc.check_all()
        assert result["overall_healthy"] is False

    def test_check_all_exception(self):
        hc = HealthChecker()
        def failing_check():
            raise RuntimeError("boom")
        hc.register("bad", failing_check)
        result = hc.check_all()
        assert result["overall_healthy"] is False
        assert "失败" in result["checks"]["bad"]["message"]

    def test_check_all_empty(self):
        hc = HealthChecker()
        result = hc.check_all()
        assert result["overall_healthy"] is True
        assert result["checks"] == {}

    def test_check_all_timestamp(self):
        hc = HealthChecker()
        result = hc.check_all()
        assert "timestamp" in result


class TestObservableAgent:
    def test_decorator_injects_attrs(self):
        mc = MetricsCollector()
        logger = AgentLogger("test_obs")

        @ObservableAgent("TestAgent", mc, logger)
        class SimpleAgent:
            def __init__(self):
                self.value = 42

        agent = SimpleAgent()
        assert hasattr(agent, "_agent_name")
        assert agent._agent_name == "TestAgent"
        assert hasattr(agent, "_metrics")
        assert hasattr(agent, "_logger")

    def test_wrapped_method_records_metric(self):
        mc = MetricsCollector()
        logger = AgentLogger("test_obs2")

        @ObservableAgent("CalcAgent", mc, logger)
        class CalcAgent:
            def __init__(self):
                pass

            def add(self, a, b):
                return a + b

        agent = CalcAgent()
        result = agent.add(1, 2)
        assert result == 3
        assert len(mc.metrics) >= 1
        assert mc.metrics[-1].operation == "add"

    def test_wrapped_method_error_status(self):
        mc = MetricsCollector()
        logger = AgentLogger("test_err")

        @ObservableAgent("FailingAgent", mc, logger)
        class FailingAgent:
            def __init__(self):
                pass

            def fail(self):
                raise ValueError("intentional")

        agent = FailingAgent()
        with pytest.raises(ValueError):
            agent.fail()
        assert len(mc.metrics) >= 1
        assert mc.metrics[-1].status == "error"


class TestMonitorPerformance:
    def test_decorated_function_runs(self, capsys):
        @monitor_performance("Test", "compute")
        def compute(x, y):
            return x * y

        result = compute(3, 4)
        assert result == 12

    def test_decorated_function_error_propagates(self, capsys):
        @monitor_performance("Test", "fail_op")
        def fail_fn():
            raise RuntimeError("oops")

        with pytest.raises(RuntimeError):
            fail_fn()
