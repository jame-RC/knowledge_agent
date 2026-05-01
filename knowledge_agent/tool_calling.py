"""工具调用模式模块

实现 ReAct (Reasoning + Acting) 模式，让 LLM 能够调用工具完成任务。
"""

import json
from typing import Callable, Optional
from dataclasses import dataclass
from datetime import datetime

from hello_agents import HelloAgentsLLM
from .prompts import PromptManager, default_manager


@dataclass
class Tool:
    """工具定义"""
    name: str
    description: str
    parameters: dict
    func: Callable


class ToolCallingAgent:
    """支持工具调用的 Agent
    
    工作流程：
    1. 用户输入 -> LLM 分析需要调用什么工具
    2. 执行工具 -> 获取结果
    3. LLM 基于工具结果生成最终回复
    """
    
    def __init__(self, llm: HelloAgentsLLM, prompt_mgr: PromptManager = None):
        self.llm = llm
        self.prompt_mgr = prompt_mgr or default_manager
        self.tools: dict[str, Tool] = {}
        self.tool_schemas: list[dict] = []
    
    def register_tool(self, name: str, description: str, parameters: dict, func: Callable):
        """注册一个工具"""
        self.tools[name] = Tool(name, description, parameters, func)
        self.tool_schemas.append({
            "name": name,
            "description": description,
            "parameters": parameters
        })
    
    def execute(self, user_input: str, context: Optional[list] = None) -> dict:
        """执行用户请求
        
        Returns:
            {
                "thought": "思考过程",
                "tool_calls": [{"name": "工具名", "arguments": {}}],
                "tool_results": ["工具执行结果"],
                "response": "最终回复"
            }
        """
        # 第一步：让 LLM 决定调用什么工具
        tool_call = self._decide_tool(user_input, context)
        
        if not tool_call:
            # 不需要工具，直接回答
            return {
                "thought": "直接回答",
                "tool_calls": [],
                "tool_results": [],
                "response": self._generate_response(user_input, context)
            }
        
        # 第二步：执行工具
        tool_results = []
        for call in tool_call.get("calls", []):
            name = call.get("name")
            arguments = call.get("arguments", {})
            
            if name in self.tools:
                try:
                    result = self.tools[name].func(**arguments)
                    tool_results.append({
                        "name": name,
                        "status": "success",
                        "result": result
                    })
                except Exception as e:
                    tool_results.append({
                        "name": name,
                        "status": "error",
                        "error": str(e)
                    })
            else:
                tool_results.append({
                    "name": name,
                    "status": "error",
                    "error": f"工具 {name} 不存在"
                })
        
        # 第三步：基于工具结果生成回复
        response = self._generate_response_with_tools(
            user_input, tool_call, tool_results, context
        )
        
        return {
            "thought": tool_call.get("thought", ""),
            "tool_calls": tool_call.get("calls", []),
            "tool_results": tool_results,
            "response": response
        }
    
    def _decide_tool(self, user_input: str, context: Optional[list]) -> Optional[dict]:
        """让 LLM 决定调用什么工具"""
        tools_desc = json.dumps(self.tool_schemas, ensure_ascii=False, indent=2)
        
        prompt = self.prompt_mgr.render("tool_decide",
            tools_desc=tools_desc,
            user_input=user_input)
        
        messages = context + [{"role": "user", "content": prompt}] if context else [{"role": "user", "content": prompt}]
        
        try:
            result = self.llm.invoke(messages)
            content = result.content if hasattr(result, 'content') else str(result)
            
            # 解析 JSON
            parsed = self._parse_json(content)
            if parsed and parsed.get("need_tool"):
                return parsed
            return None
        except Exception:
            return None
    
    def _generate_response(self, user_input: str, context: Optional[list]) -> str:
        """直接生成回复（不需要工具时）"""
        messages = context + [{"role": "user", "content": user_input}] if context else [{"role": "user", "content": user_input}]
        
        try:
            result = self.llm.invoke(messages)
            return result.content if hasattr(result, 'content') else str(result)
        except Exception as e:
            return f"生成回复失败: {e}"
    
    def _generate_response_with_tools(self, user_input: str, tool_call: dict, 
                                       tool_results: list, context: Optional[list]) -> str:
        """基于工具结果生成回复"""
        tool_info = json.dumps({
            "thought": tool_call.get("thought", ""),
            "results": tool_results
        }, ensure_ascii=False, indent=2)
        
        prompt = self.prompt_mgr.render("tool_response",
            user_input=user_input,
            tool_info=tool_info)
        
        messages = context + [{"role": "user", "content": prompt}] if context else [{"role": "user", "content": prompt}]
        
        try:
            result = self.llm.invoke(messages)
            return result.content if hasattr(result, 'content') else str(result)
        except Exception as e:
            return f"生成回复失败: {e}"
    
    def _parse_json(self, text: str) -> Optional[dict]:
        """解析 JSON，支持多种格式"""
        # 尝试直接解析
        try:
            return json.loads(text)
        except:
            pass
        
        # 去掉代码块标记
        import re
        cleaned = re.sub(r'```(?:json)?\s*|\s*```', '', text).strip()
        try:
            return json.loads(cleaned)
        except:
            pass
        
        # 提取 JSON 对象
        match = re.search(r'\{[\s\S]*\}', text)
        if match:
            try:
                return json.loads(match.group())
            except:
                pass
        
        return None


class KnowledgeToolAgent(ToolCallingAgent):
    """知识库专用工具 Agent"""
    
    def __init__(self, llm: HelloAgentsLLM, kb, interviewer, qa_gen=None):
        super().__init__(llm)
        self.kb = kb
        self.interviewer = interviewer
        self.qa_gen = qa_gen  # deprecated
        
        # 注册知识库相关工具
        self._register_knowledge_tools()
    
    def _register_knowledge_tools(self):
        """注册知识库工具"""
        
        # 1. 搜索知识
        self.register_tool(
            name="search_knowledge",
            description="搜索知识库中的相关内容",
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "搜索关键词或问题"
                    },
                    "category": {
                        "type": "string",
                        "description": "限定分类（可选）"
                    }
                },
                "required": ["query"]
            },
            func=self._tool_search
        )
        
        # 2. 生成面试题
        self.register_tool(
            name="generate_interview",
            description="基于知识库生成面试题",
            parameters={
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "description": "面试领域分类"
                    },
                    "difficulty": {
                        "type": "string",
                        "enum": ["简单", "中等", "困难"],
                        "description": "题目难度"
                    },
                    "num": {
                        "type": "integer",
                        "description": "题目数量",
                        "default": 5
                    }
                },
                "required": ["category"]
            },
            func=self._tool_interview
        )
        
        # 3. 生成问答对
        self.register_tool(
            name="generate_qa",
            description="基于知识库生成问答对",
            parameters={
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "description": "分类（可选）"
                    },
                    "num": {
                        "type": "integer",
                        "description": "问答对数量",
                        "default": 5
                    },
                    "difficulty": {
                        "type": "string",
                        "enum": ["简单", "中等", "困难"],
                        "description": "难度"
                    }
                }
            },
            func=self._tool_qa
        )
        
        # 4. 获取知识库统计
        self.register_tool(
            name="get_stats",
            description="获取知识库统计信息",
            parameters={
                "type": "object",
                "properties": {}
            },
            func=self._tool_stats
        )
    
    def _tool_search(self, query: str, category: str = "") -> str:
        """搜索知识工具"""
        results = self.kb.semantic_search(query, top_k=3)
        if not results:
            return "未找到相关知识"
        
        output = []
        for i, doc in enumerate(results, 1):
            output.append(f"[{i}] {doc.get('title', '未知')}")
            output.append(f"    分类: {doc.get('category', '未知')}")
            output.append(f"    摘要: {doc.get('summary', '')[:100]}...")
        
        return "\n".join(output)
    
    def _tool_interview(self, category: str, difficulty: str = "中等", num: int = 5) -> str:
        """生成面试题工具"""
        result = self.interviewer.start_interview(category, num, difficulty)
        return result
    
    def _tool_qa(self, category: str = "", num: int = 5, difficulty: str = "中等") -> str:
        """生成问答对工具"""
        result = f"[问答生成功能已移除]" if self.qa_gen is None else self.qa_gen.generate(category, num, difficulty)
        return result
    
    def _tool_stats(self) -> str:
        """获取统计工具"""
        stats = self.kb.get_stats()
        return json.dumps(stats, ensure_ascii=False, indent=2)
