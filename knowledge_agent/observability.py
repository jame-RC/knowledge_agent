"""可观测性模块

提供日志记录、性能监控、指标收集等功能。
"""

import time
import logging
import functools
from datetime import datetime
from typing import Optional, Callable, Any
from dataclasses import dataclass, asdict
from pathlib import Path
import json


@dataclass
class AgentMetrics:
    """Agent 性能指标"""
    agent_name: str
    operation: str
    duration_ms: float
    status: str  # success / error
    timestamp: str
    error_message: Optional[str] = None
    metadata: Optional[dict] = None


class AgentLogger:
    """Agent 专用日志记录器"""
    
    def __init__(self, name: str, log_dir: Optional[Path] = None, level: int = logging.INFO):
        self.name = name
        self.logger = logging.getLogger(f"agent.{name}")
        self.logger.setLevel(level)
        
        # 避免重复添加 handler
        if not self.logger.handlers:
            # 控制台输出
            console_handler = logging.StreamHandler()
            console_handler.setLevel(level)
            formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            )
            console_handler.setFormatter(formatter)
            self.logger.addHandler(console_handler)
            
            # 文件输出
            if log_dir:
                log_dir.mkdir(parents=True, exist_ok=True)
                file_handler = logging.FileHandler(
                    log_dir / f"{name}_{datetime.now().strftime('%Y%m%d')}.log",
                    encoding='utf-8'
                )
                file_handler.setLevel(level)
                file_handler.setFormatter(formatter)
                self.logger.addHandler(file_handler)
    
    def info(self, message: str, extra: Optional[dict] = None):
        """记录信息日志"""
        self.logger.info(message, extra=extra)
    
    def warning(self, message: str, extra: Optional[dict] = None):
        """记录警告日志"""
        self.logger.warning(message, extra=extra)
    
    def error(self, message: str, exc_info: bool = False, extra: Optional[dict] = None):
        """记录错误日志"""
        self.logger.error(message, exc_info=exc_info, extra=extra)
    
    def debug(self, message: str, extra: Optional[dict] = None):
        """记录调试日志"""
        self.logger.debug(message, extra=extra)


class MetricsCollector:
    """指标收集器"""
    
    def __init__(self, storage_dir: Optional[Path] = None):
        self.storage_dir = storage_dir
        self.metrics: list[AgentMetrics] = []
        self._counters: dict[str, int] = {}
        self._durations: dict[str, list[float]] = {}
    
    def record(self, metric: AgentMetrics):
        """记录一个指标"""
        self.metrics.append(metric)
        
        # 更新计数器
        key = f"{metric.agent_name}.{metric.operation}.{metric.status}"
        self._counters[key] = self._counters.get(key, 0) + 1
        
        # 记录耗时
        duration_key = f"{metric.agent_name}.{metric.operation}"
        if duration_key not in self._durations:
            self._durations[duration_key] = []
        self._durations[duration_key].append(metric.duration_ms)
        
        # 持久化
        if self.storage_dir:
            self._persist_metric(metric)
    
    def _persist_metric(self, metric: AgentMetrics):
        """持久化指标到文件"""
        if not self.storage_dir:
            return
        
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        
        date_str = datetime.now().strftime('%Y%m%d')
        file_path = self.storage_dir / f"metrics_{date_str}.jsonl"
        
        with open(file_path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(asdict(metric), ensure_ascii=False) + '\n')
    
    def get_summary(self, agent_name: Optional[str] = None) -> dict:
        """获取指标摘要"""
        filtered = self.metrics
        if agent_name:
            filtered = [m for m in filtered if m.agent_name == agent_name]
        
        if not filtered:
            return {"total_calls": 0, "success_rate": 0, "avg_duration_ms": 0}
        
        total = len(filtered)
        success = sum(1 for m in filtered if m.status == "success")
        avg_duration = sum(m.duration_ms for m in filtered) / total
        
        return {
            "total_calls": total,
            "success_calls": success,
            "error_calls": total - success,
            "success_rate": round(success / total * 100, 2),
            "avg_duration_ms": round(avg_duration, 2),
            "total_duration_ms": round(sum(m.duration_ms for m in filtered), 2)
        }
    
    def get_agent_stats(self) -> dict:
        """获取各 Agent 的统计信息"""
        stats = {}
        
        for metric in self.metrics:
            name = metric.agent_name
            if name not in stats:
                stats[name] = {"calls": 0, "errors": 0, "total_duration": 0}
            
            stats[name]["calls"] += 1
            if metric.status == "error":
                stats[name]["errors"] += 1
            stats[name]["total_duration"] += metric.duration_ms
        
        # 计算平均值和成功率
        for name, data in stats.items():
            data["success_rate"] = round(
                (data["calls"] - data["errors"]) / data["calls"] * 100, 2
            ) if data["calls"] > 0 else 0
            data["avg_duration_ms"] = round(
                data["total_duration"] / data["calls"], 2
            ) if data["calls"] > 0 else 0
        
        return stats
    
    def get_operation_stats(self, agent_name: str) -> dict:
        """获取某个 Agent 的操作统计"""
        stats = {}
        
        for metric in self.metrics:
            if metric.agent_name != agent_name:
                continue
            
            op = metric.operation
            if op not in stats:
                stats[op] = {"calls": 0, "errors": 0, "durations": []}
            
            stats[op]["calls"] += 1
            if metric.status == "error":
                stats[op]["errors"] += 1
            stats[op]["durations"].append(metric.duration_ms)
        
        # 计算统计数据
        for op, data in stats.items():
            durations = data["durations"]
            data["avg_duration_ms"] = round(sum(durations) / len(durations), 2) if durations else 0
            data["min_duration_ms"] = round(min(durations), 2) if durations else 0
            data["max_duration_ms"] = round(max(durations), 2) if durations else 0
            data["success_rate"] = round(
                (data["calls"] - data["errors"]) / data["calls"] * 100, 2
            ) if data["calls"] > 0 else 0
            del data["durations"]  # 删除原始列表
        
        return stats


class ObservableAgent:
    """可观测的 Agent 包装器
    
    用法：
        @ObservableAgent("KnowledgeBase", metrics_collector, logger)
        class KnowledgeBase:
            ...
    """
    
    def __init__(self, agent_name: str, metrics: MetricsCollector, logger: AgentLogger):
        self.agent_name = agent_name
        self.metrics = metrics
        self.logger = logger
    
    def __call__(self, cls):
        """类装饰器"""
        original_init = cls.__init__
        
        @functools.wraps(original_init)
        def new_init(instance, *args, **kwargs):
            instance._agent_name = self.agent_name
            instance._metrics = self.metrics
            instance._logger = self.logger
            original_init(instance, *args, **kwargs)
        
        cls.__init__ = new_init
        
        # 包装所有公共方法
        for name in dir(cls):
            if not name.startswith('_') and callable(getattr(cls, name)):
                original_method = getattr(cls, name)
                setattr(cls, name, self._wrap_method(original_method, name))
        
        return cls
    
    def _wrap_method(self, method: Callable, operation: str) -> Callable:
        """包装方法以收集指标"""
        @functools.wraps(method)
        def wrapper(*args, **kwargs):
            start_time = time.time()
            status = "success"
            error_msg = None
            
            try:
                result = method(*args, **kwargs)
                return result
            except Exception as e:
                status = "error"
                error_msg = str(e)
                raise
            finally:
                duration_ms = (time.time() - start_time) * 1000
                
                metric = AgentMetrics(
                    agent_name=self.agent_name,
                    operation=operation,
                    duration_ms=duration_ms,
                    status=status,
                    timestamp=datetime.now().isoformat(),
                    error_message=error_msg
                )
                self.metrics.record(metric)
                
                # 记录慢操作
                if duration_ms > 5000:  # 超过 5 秒
                    self.logger.warning(
                        f"Slow operation: {operation} took {duration_ms:.2f}ms",
                        extra={"duration_ms": duration_ms, "operation": operation}
                    )
        
        return wrapper


def monitor_performance(agent_name: str, operation: str = None):
    """函数装饰器：监控性能
    
    用法：
        @monitor_performance("KnowledgeBase", "search")
        def search(query: str):
            ...
    """
    def decorator(func: Callable) -> Callable:
        op_name = operation or func.__name__
        
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            start_time = time.time()
            
            try:
                result = func(*args, **kwargs)
                status = "success"
                return result
            except Exception as e:
                status = "error"
                raise
            finally:
                duration_ms = (time.time() - start_time) * 1000
                # 这里可以发送到 metrics collector
                print(f"[{agent_name}.{op_name}] {status} in {duration_ms:.2f}ms")
        
        return wrapper
    return decorator


class HealthChecker:
    """健康检查器"""
    
    def __init__(self):
        self.checks: dict[str, Callable] = {}
    
    def register(self, name: str, check_func: Callable[[], tuple[bool, str]]):
        """注册健康检查
        
        Args:
            name: 检查项名称
            check_func: 返回 (是否健康, 状态信息)
        """
        self.checks[name] = check_func
    
    def check_all(self) -> dict:
        """执行所有健康检查"""
        results = {}
        overall_healthy = True
        
        for name, check_func in self.checks.items():
            try:
                healthy, message = check_func()
                results[name] = {
                    "healthy": healthy,
                    "message": message
                }
                if not healthy:
                    overall_healthy = False
            except Exception as e:
                results[name] = {
                    "healthy": False,
                    "message": f"检查失败: {e}"
                }
                overall_healthy = False
        
        return {
            "overall_healthy": overall_healthy,
            "checks": results,
            "timestamp": datetime.now().isoformat()
        }
