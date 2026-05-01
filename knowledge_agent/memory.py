"""对话记忆管理模块

支持多会话的上下文记忆，用于实现连贯的多轮对话。
"""

import json
from datetime import datetime, timedelta
from typing import Optional
from pathlib import Path


class ConversationMemory:
    """对话记忆管理器
    
    支持：
    - 多会话隔离
    - 自动过期清理
    - 持久化存储
    """
    
    def __init__(self, max_turns: int = 10, ttl_hours: int = 24, storage_dir: Optional[Path] = None):
        """
        Args:
            max_turns: 保留的最大对话轮数
            ttl_hours: 会话过期时间（小时）
            storage_dir: 持久化存储目录（None 则不持久化）
        """
        self.max_turns = max_turns
        self.ttl_hours = ttl_hours
        self.storage_dir = storage_dir
        self.sessions: dict[str, list[dict]] = {}
        self.session_meta: dict[str, dict] = {}  # 会话元数据
        
        # 加载持久化的会话
        if storage_dir:
            self._load_sessions()
    
    def add(self, session_id: str, role: str, content: str, metadata: Optional[dict] = None):
        """添加一条消息到会话
        
        Args:
            session_id: 会话ID
            role: 角色（user/assistant/system）
            content: 消息内容
            metadata: 额外元数据（如使用的工具、耗时等）
        """
        if session_id not in self.sessions:
            self.sessions[session_id] = []
            self.session_meta[session_id] = {
                "created_at": datetime.now().isoformat(),
                "last_active": datetime.now().isoformat(),
            }
        
        message = {
            "role": role,
            "content": content,
            "timestamp": datetime.now().isoformat(),
            "metadata": metadata or {}
        }
        
        self.sessions[session_id].append(message)
        self.session_meta[session_id]["last_active"] = datetime.now().isoformat()
        
        # 保留最近 N 轮（每轮包含 user + assistant）
        max_messages = self.max_turns * 2
        if len(self.sessions[session_id]) > max_messages:
            self.sessions[session_id] = self.sessions[session_id][-max_messages:]
        
        # 持久化
        if self.storage_dir:
            self._save_session(session_id)
    
    def get_context(self, session_id: str, include_system: bool = True) -> list[dict]:
        """获取会话上下文
        
        Args:
            session_id: 会话ID
            include_system: 是否包含系统提示
            
        Returns:
            消息列表，格式为 [{"role": "user", "content": "..."}, ...]
        """
        self._cleanup_expired()
        
        if session_id not in self.sessions:
            return []
        
        messages = self.sessions[session_id]
        
        # 转换为 LLM 可用的格式
        context = []
        for msg in messages:
            context.append({
                "role": msg["role"],
                "content": msg["content"]
            })
        
        return context
    
    def get_last_n_messages(self, session_id: str, n: int = 3) -> list[dict]:
        """获取最近 N 条消息"""
        if session_id not in self.sessions:
            return []
        return self.sessions[session_id][-n:]
    
    def get_session_summary(self, session_id: str) -> Optional[str]:
        """获取会话摘要（基于最后几条消息）"""
        messages = self.get_last_n_messages(session_id, 5)
        if not messages:
            return None
        
        # 提取关键信息
        topics = []
        for msg in messages:
            if msg["role"] == "user":
                content = msg["content"][:50]  # 取前50字
                topics.append(content)
        
        return " | ".join(topics) if topics else "新会话"
    
    def clear_session(self, session_id: str):
        """清空指定会话"""
        if session_id in self.sessions:
            del self.sessions[session_id]
            del self.session_meta[session_id]
            
            # 删除持久化文件
            if self.storage_dir:
                file_path = self.storage_dir / f"{session_id}.json"
                if file_path.exists():
                    file_path.unlink()
    
    def list_active_sessions(self) -> list[dict]:
        """列出所有活跃会话"""
        self._cleanup_expired()
        
        sessions = []
        for sid, meta in self.session_meta.items():
            sessions.append({
                "session_id": sid,
                "created_at": meta["created_at"],
                "last_active": meta["last_active"],
                "message_count": len(self.sessions.get(sid, [])),
                "summary": self.get_session_summary(sid)
            })
        
        # 按最后活跃时间排序
        sessions.sort(key=lambda x: x["last_active"], reverse=True)
        return sessions
    
    def _cleanup_expired(self):
        """清理过期会话"""
        now = datetime.now()
        expired = []
        
        for sid, meta in self.session_meta.items():
            last_active = datetime.fromisoformat(meta["last_active"])
            if now - last_active > timedelta(hours=self.ttl_hours):
                expired.append(sid)
        
        for sid in expired:
            self.clear_session(sid)
    
    def _save_session(self, session_id: str):
        """持久化会话到文件"""
        if not self.storage_dir:
            return
        
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        
        data = {
            "messages": self.sessions.get(session_id, []),
            "meta": self.session_meta.get(session_id, {})
        }
        
        file_path = self.storage_dir / f"{session_id}.json"
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    
    def _load_sessions(self):
        """从文件加载会话"""
        if not self.storage_dir or not self.storage_dir.exists():
            return
        
        for file_path in self.storage_dir.glob("*.json"):
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                session_id = file_path.stem
                self.sessions[session_id] = data.get("messages", [])
                self.session_meta[session_id] = data.get("meta", {})
            except Exception:
                continue


class InterviewMemory(ConversationMemory):
    """面试专用记忆 - 记录面试状态和题目历史"""
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.interview_states: dict[str, dict] = {}  # session_id -> 面试状态
    
    def start_interview(self, session_id: str, category: str, difficulty: str):
        """开始一场新面试"""
        self.interview_states[session_id] = {
            "status": "active",
            "category": category,
            "difficulty": difficulty,
            "current_question": 0,
            "total_questions": 0,
            "questions": [],
            "answers": [],
            "scores": [],
            "started_at": datetime.now().isoformat()
        }
    
    def add_question(self, session_id: str, question: dict):
        """添加面试题目"""
        if session_id in self.interview_states:
            self.interview_states[session_id]["questions"].append(question)
            self.interview_states[session_id]["total_questions"] += 1
    
    def add_answer(self, session_id: str, answer: str, evaluation: Optional[dict] = None):
        """记录面试者的回答"""
        if session_id in self.interview_states:
            state = self.interview_states[session_id]
            state["answers"].append(answer)
            if evaluation:
                state["scores"].append(evaluation.get("score", 0))
            state["current_question"] += 1
    
    def get_interview_summary(self, session_id: str) -> Optional[dict]:
        """获取面试总结"""
        if session_id not in self.interview_states:
            return None
        
        state = self.interview_states[session_id]
        avg_score = sum(state["scores"]) / len(state["scores"]) if state["scores"] else 0
        
        return {
            "category": state["category"],
            "difficulty": state["difficulty"],
            "total_questions": state["total_questions"],
            "answered": len(state["answers"]),
            "average_score": round(avg_score, 1),
            "duration_minutes": self._calculate_duration(state["started_at"])
        }
    
    def _calculate_duration(self, started_at: str) -> int:
        """计算面试时长（分钟）"""
        try:
            start = datetime.fromisoformat(started_at)
            duration = datetime.now() - start
            return int(duration.total_seconds() / 60)
        except:
            return 0
