from .config import Config
from .knowledge_base import KnowledgeBase
from .web_loader import WebLoader
from .interviewer import Interviewer
from .qa_records import QARecords

# 新增优化模块
from .memory import ConversationMemory, InterviewMemory
from .tool_calling import ToolCallingAgent, KnowledgeToolAgent
from .cache import CacheManager, CachedKnowledgeBase, QueryCache
from .observability import AgentLogger, MetricsCollector, ObservableAgent, HealthChecker
from .agent_orchestrator import AgentOrchestrator, MultiAgentCollaboration
from .hybrid_search import HybridSearchEngine, BM25Scorer, RRF, Reranker
from .prompts import PromptManager, PromptTemplate, default_manager
from .project_analyzer import ProjectAnalyzer

__version__ = "2.3.0"

__all__ = [
    # 核心模块
    "Config",
    "KnowledgeBase",
    "WebLoader",
    "Interviewer",
    "QARecords",
    # 优化模块
    "ConversationMemory",
    "InterviewMemory",
    "ToolCallingAgent",
    "KnowledgeToolAgent",
    "CacheManager",
    "CachedKnowledgeBase",
    "QueryCache",
    "AgentLogger",
    "MetricsCollector",
    "ObservableAgent",
    "HealthChecker",
    "AgentOrchestrator",
    "MultiAgentCollaboration",
    # 混合检索
    "HybridSearchEngine",
    "BM25Scorer",
    "RRF",
    "Reranker",
    "PromptManager",
    "PromptTemplate",
    "ProjectAnalyzer",
]
