"""Agent 编排层模块

实现智能路由和任务调度，根据用户意图自动选择合适的 Agent 处理。
支持多 Agent 协作和任务分解。
"""

import json
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
from datetime import datetime

from hello_agents import HelloAgentsLLM

from .memory import ConversationMemory
from .tool_calling import KnowledgeToolAgent
from .prompts import PromptManager, default_manager


@dataclass
class TaskIntent:
    """任务意图识别结果"""
    primary_agent: str  # 主要 Agent
    secondary_agents: List[str]  # 辅助 Agents
    task_type: str  # 任务类型
    confidence: float  # 置信度 (0-1)
    parameters: Dict[str, Any]  # 提取的参数
    needs_clarification: bool  # 是否需要澄清


class AgentOrchestrator:
    """Agent 编排器
    
    职责：
    1. 意图识别 - 分析用户需求
    2. Agent 路由 - 选择最合适的 Agent
    3. 任务分解 - 复杂任务拆分为子任务
    4. 结果整合 - 合并多个 Agent 的结果
    """
    
    def __init__(
        self,
        llm: HelloAgentsLLM,
        kb,
        interviewer,
        tool_agent: Optional[KnowledgeToolAgent] = None,
        memory: Optional[ConversationMemory] = None,
        prompt_mgr: PromptManager = None
    ):
        self.llm = llm
        self.kb = kb
        self.interviewer = interviewer
        self.tool_agent = tool_agent
        self.memory = memory
        self.prompt_mgr = prompt_mgr or default_manager
        
        # Agent 注册表
        self.agents = {
            "knowledge": {
                "name": "知识管理",
                "description": "导入、搜索、管理知识内容",
                "keywords": ["导入", "搜索", "知识", "文件", "网页", "添加"],
                "handler": self._handle_knowledge_task
            },
            "interview": {
                "name": "模拟面试",
                "description": "生成面试题、模拟面试场景",
                "keywords": ["面试", "出题", "题目", "考察", "评估"],
                "handler": self._handle_interview_task
            },
            "qa": {
                "name": "问答生成",
                "description": "生成问答对、智能问答",
                "keywords": ["问答", "问题", "回答", "QA", "提问"],
                "handler": self._handle_qa_task
            },
            "chat": {
                "name": "自由对话",
                "description": "一般性对话和咨询",
                "keywords": ["聊天", "对话", "咨询", "帮助"],
                "handler": self._handle_chat_task
            }
        }
    
    def process(self, user_input: str, session_id: Optional[str] = None) -> dict:
        """处理用户输入
        
        Args:
            user_input: 用户输入
            session_id: 会话ID（用于上下文记忆）
            
        Returns:
            {
                "intent": 识别的意图,
                "agent": 使用的 Agent,
                "result": 处理结果,
                "suggestions": 后续建议
            }
        """
        # 1. 获取上下文
        context = []
        if self.memory and session_id:
            context = self.memory.get_context(session_id)
        
        # 2. 意图识别
        intent = self._recognize_intent(user_input, context)
        
        # 3. 如果需要澄清，直接返回
        if intent.needs_clarification:
            return {
                "intent": intent,
                "agent": None,
                "result": "我不太确定您的需求，您可以尝试：\n" + 
                         "- 导入知识：上传文件或网页链接\n" +
                         "- 模拟面试：选择领域生成面试题\n" +
                         "- 生成问答：基于知识生成问答对\n" +
                         "- 智能问答：直接提问",
                "suggestions": ["导入知识", "模拟面试", "生成问答", "智能问答"]
            }
        
        # 4. 路由到对应 Agent
        agent_info = self.agents.get(intent.primary_agent)
        if not agent_info:
            return {
                "intent": intent,
                "agent": None,
                "result": "暂不支持该功能",
                "suggestions": list(self.agents.keys())
            }
        
        # 5. 执行任务
        try:
            result = agent_info["handler"](user_input, intent, context)
            
            # 6. 记录到记忆
            if self.memory and session_id:
                self.memory.add(session_id, "user", user_input)
                self.memory.add(session_id, "assistant", result.get("response", ""), {
                    "agent": intent.primary_agent,
                    "task_type": intent.task_type
                })
            
            return {
                "intent": intent,
                "agent": intent.primary_agent,
                "result": result,
                "suggestions": result.get("suggestions", [])
            }
            
        except Exception as e:
            return {
                "intent": intent,
                "agent": intent.primary_agent,
                "result": f"处理失败: {str(e)}",
                "suggestions": ["重试", "换种方式描述"]
            }
    
    def _recognize_intent(self, user_input: str, context: List[dict]) -> TaskIntent:
        """识别用户意图 - 优化版"""
        # 构建详细的 Agent 描述
        agents_detail = []
        for key, info in self.agents.items():
            agents_detail.append(f"""### {key} ({info['name']})
- 功能：{info['description']}
- 触发词：{', '.join(info['keywords'][:5])}
- 典型输入：
  - "{info['keywords'][0]}..."
  - "我想{info['keywords'][0]}..."
""")
        agents_desc = "\n".join(agents_detail)
        
        # 提取历史对话上下文（最近3轮）
        recent_context = ""
        if context:
            recent = context[-6:]  # 最近3轮（user + assistant）
            recent_context = "\n".join([
                f"{msg['role']}: {msg['content'][:50]}..."
                for msg in recent
            ])
        
        prompt = self.prompt_mgr.render("orchestrate",
            agents_desc=agents_desc,
            recent_context=recent_context if recent_context else "（新对话）",
            user_input=user_input)
        
        try:
            result = self.llm.invoke([{"role": "user", "content": prompt}])
            content = result.content if hasattr(result, 'content') else str(result)
            
            parsed = self._parse_json(content)
            if parsed:
                return TaskIntent(
                    primary_agent=parsed.get("primary_agent", "chat"),
                    secondary_agents=parsed.get("secondary_agents", []),
                    task_type=parsed.get("task_type", "general"),
                    confidence=parsed.get("confidence", 0.5),
                    parameters=parsed.get("parameters", {}),
                    needs_clarification=parsed.get("needs_clarification", False)
                )
        except Exception as e:
            print(f"意图识别失败: {e}")
            pass
        
        # 回退到关键词匹配
        return self._keyword_match(user_input)
    
    def _keyword_match(self, user_input: str) -> TaskIntent:
        """基于关键词的意图匹配（回退方案）"""
        user_lower = user_input.lower()
        scores = {}
        
        for agent_key, agent_info in self.agents.items():
            score = 0
            for keyword in agent_info["keywords"]:
                if keyword in user_lower:
                    score += 1
            scores[agent_key] = score
        
        # 选择得分最高的
        best_agent = max(scores.keys(), key=lambda k: scores[k])
        confidence = min(scores[best_agent] * 0.3, 0.9)  # 最高 0.9
        
        return TaskIntent(
            primary_agent=best_agent if scores[best_agent] > 0 else "chat",
            secondary_agents=[],
            task_type="keyword_match",
            confidence=confidence,
            parameters={},
            needs_clarification=scores[best_agent] == 0
        )
    
    def _handle_knowledge_task(self, user_input: str, intent: TaskIntent, context: List[dict]) -> dict:
        """处理知识管理任务"""
        # 使用工具 Agent 处理
        if self.tool_agent:
            result = self.tool_agent.execute(user_input, context)
            return {
                "response": result.get("response", ""),
                "tool_calls": result.get("tool_calls", []),
                "suggestions": ["继续导入", "搜索知识", "生成问答"]
            }
        
        # 简单回复
        return {
            "response": "我可以帮您导入知识。请使用网页链接或上传文件。",
            "suggestions": ["导入网页", "上传文件", "搜索知识"]
        }
    
    def _handle_interview_task(self, user_input: str, intent: TaskIntent, context: List[dict]) -> dict:
        """处理面试任务"""
        params = intent.parameters
        category = params.get("category", "")
        difficulty = params.get("difficulty", "中等")
        num = params.get("num", 5)
        
        if not category:
            # 列出可用分类
            categories = self.kb.list_categories()
            return {
                "response": f"请选择面试领域：{', '.join(categories)}",
                "suggestions": categories[:5]
            }
        
        # 生成面试题
        result = self.interviewer.start_interview(category, num, difficulty)
        
        return {
            "response": result,
            "suggestions": ["下一题", "评估回答", "换领域"]
        }
    
    def _handle_qa_task(self, user_input: str, intent: TaskIntent, context: List[dict]) -> dict:
        """处理问答任务"""
        # 检查是否是直接提问
        if "?" in user_input or "？" in user_input or any(
            kw in user_input for kw in ["什么是", "怎么", "如何", "为什么"]
        ):
            # 直接问答
            category = intent.parameters.get("category", "")
            answer = f"[问答功能已移除] 知识库问答: {user_input}"
            
            return {
                "response": answer,
                "suggestions": ["继续提问", "生成问答对", "相关面试题"]
            }
        
        # 生成问答对
        params = intent.parameters
        category = params.get("category", "")
        difficulty = params.get("difficulty", "中等")
        num = params.get("num", 5)
        
        result = f"[问答生成功能已移除]"
        
        return {
            "response": result,
            "suggestions": ["继续生成", "开始面试", "导入更多知识"]
        }
    
    def _handle_chat_task(self, user_input: str, intent: TaskIntent, context: List[dict]) -> dict:
        """处理自由对话"""
        # 使用 LLM 直接回复
        system_prompt = """你是知识库 Agent 助手，可以帮助用户：
1. 导入和管理知识（文件、网页、文本）
2. 模拟技术面试
3. 生成问答对
4. 智能问答

请友好地回答用户的问题，并引导用户使用合适的功能。"""
        
        messages = [{"role": "system", "content": system_prompt}]
        messages.extend(context[-5:])  # 最近 5 轮
        messages.append({"role": "user", "content": user_input})
        
        try:
            result = self.llm.invoke(messages)
            response = result.content if hasattr(result, 'content') else str(result)
        except Exception as e:
            response = f"抱歉，我遇到了问题: {e}"
        
        return {
            "response": response,
            "suggestions": ["导入知识", "模拟面试", "智能问答"]
        }
    
    def _parse_json(self, text: str) -> Optional[dict]:
        """解析 JSON"""
        try:
            return json.loads(text)
        except:
            pass
        
        import re
        cleaned = re.sub(r'```(?:json)?\s*|\s*```', '', text).strip()
        try:
            return json.loads(cleaned)
        except:
            pass
        
        match = re.search(r'\{[\s\S]*\}', text)
        if match:
            try:
                return json.loads(match.group())
            except:
                pass
        
        return None


class MultiAgentCollaboration:
    """多 Agent 协作器
    
    用于处理需要多个 Agent 配合的复杂任务
    """
    
    def __init__(self, orchestrator: AgentOrchestrator):
        self.orchestrator = orchestrator
    
    def execute_workflow(self, workflow: List[dict], initial_input: str) -> dict:
        """执行工作流
        
        Args:
            workflow: 工作流定义，如 [
                {"agent": "knowledge", "action": "search", "params": {...}},
                {"agent": "qa", "action": "generate", "params": {...}}
            ]
            initial_input: 初始输入
            
        Returns:
            最终结果
        """
        results = []
        current_input = initial_input
        
        for step in workflow:
            agent_name = step.get("agent")
            action = step.get("action")
            params = step.get("params", {})
            
            # 执行步骤
            intent = TaskIntent(
                primary_agent=agent_name,
                secondary_agents=[],
                task_type=action,
                confidence=1.0,
                parameters=params,
                needs_clarification=False
            )
            
            agent_info = self.orchestrator.agents.get(agent_name)
            if agent_info:
                result = agent_info["handler"](current_input, intent, [])
                results.append({
                    "step": step,
                    "result": result
                })
                
                # 更新输入（供下一步使用）
                current_input = result.get("response", "")
        
        return {
            "workflow_results": results,
            "final_output": current_input
        }
