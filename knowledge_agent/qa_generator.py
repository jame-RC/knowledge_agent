"""问答对生成模块 - 优化版

基于知识库自动生成高质量问答对，支持多种问答场景。
优化重点：
1. 知识提炼 - 从内容中提取核心知识点
2. 问题多样性 - 覆盖不同角度和层次
3. 答案准确性 - 基于原文，不编造
4. 实用性 - 问答对可用于复习和测试
"""

import json
import re
from datetime import datetime
from typing import Optional, List, Dict

from hello_agents import HelloAgentsLLM

from .config import Config
from .knowledge_base import KnowledgeBase
from .qa_records import QARecords
from .prompts import PromptManager, default_manager


class QAGenerator:
    """问答对生成器 - 优化版"""

    # 问答类型定义
    QA_TYPES = {
        "concept": {
            "name": "概念理解",
            "description": "解释核心概念、术语、原理",
            "example": "什么是RAG？它解决了什么问题？"
        },
        "comparison": {
            "name": "对比分析",
            "description": "比较不同方案、技术的优缺点",
            "example": "RAG和微调相比有什么优势和劣势？"
        },
        "application": {
            "name": "实践应用",
            "description": "在实际场景中如何应用",
            "example": "在一个电商推荐系统中，如何使用RAG提升推荐质量？"
        },
        "why": {
            "name": "原因分析",
            "description": "解释为什么要这样做",
            "example": "为什么RAG需要文本分块？分块大小如何影响效果？"
        },
        "how": {
            "name": "实现方法",
            "description": "具体的实现步骤和方法",
            "example": "如何构建一个RAG系统？需要哪些组件？"
        },
        "troubleshooting": {
            "name": "问题排查",
            "description": "常见问题及解决方案",
            "example": "RAG检索不到相关内容可能是什么原因？如何优化？"
        }
    }

    def __init__(self, llm: HelloAgentsLLM, kb: KnowledgeBase, records: QARecords, config: Config, prompt_mgr: PromptManager = None):
        self.llm = llm
        self.kb = kb
        self.records = records
        self.config = config
        self.prompt_mgr = prompt_mgr or default_manager

    def _invoke_llm(self, prompt: str) -> str:
        """调用 LLM 并处理返回结果（兼容字符串和对象返回）"""
        try:
            result = self.llm.invoke([{"role": "user", "content": prompt}])
            if isinstance(result, str):
                return result
            elif hasattr(result, 'content'):
                return result.content
            elif isinstance(result, dict):
                return result.get('content', str(result))
            else:
                return str(result)
        except Exception as e:
            raise e

    def generate(self, category: str = "", num_pairs: int = 5, difficulty: str = "中等", progress_callback=None) -> str:
        """生成问答对 - 基于知识库内容"""
        # 使用语义检索获取最相关知识
        query = f"{category} 核心知识点" if category else "重要知识点"
        knowledge_texts = self.kb.get_knowledge_texts(category, query=query)

        if not knowledge_texts:
            return f"❌ 没有可用的知识内容。"

        if progress_callback:
            progress_callback(0, 2, f"已检索到 {len(knowledge_texts)} 篇相关知识")

        # 构建上下文（优先取最相关的）
        context = self._build_knowledge_context(knowledge_texts[:5])
        
        # 构建问答类型说明
        qa_types_desc = self._build_qa_types_description()

        cat_desc = f"分类: {category}" if category else "全部知识"
        
        prompt = self.prompt_mgr.render("qa_generate",
            num_pairs=num_pairs,
            cat_desc=cat_desc,
            context=context,
            qa_types_desc=qa_types_desc,
            difficulty=difficulty,
            difficulty_desc=self._get_difficulty_description(difficulty),
            category=category or '通用')

        if progress_callback:
            progress_callback(1, 2, "正在生成问答对")

        try:
            resp = self._invoke_llm(prompt)
        except Exception as e:
            return f"❌ 生成问答对失败: {e}"

        qa_pairs = self._parse_qa_pairs(resp)
        if not qa_pairs:
            return "⚠️ 未能生成有效的问答对，请重试。"

        # 保存记录
        for qa in qa_pairs:
            qa["category"] = category or "全部"
            qa["created_at"] = datetime.now().isoformat()
            self.records.add_record(qa)

        return self._format_qa_output(qa_pairs, cat_desc)

    def generate_from_url(self, url: str, num_pairs: int = 3, progress_callback=None) -> str:
        """从网页内容生成问答对"""
        if progress_callback:
            progress_callback(0, 3, "正在获取网页内容")

        from .web_loader import WebLoader
        loader = WebLoader(self.llm, self.kb)
        text = loader._fetch_url(url)

        if not text.strip():
            return f"❌ 无法获取网页内容: {url}"

        if progress_callback:
            progress_callback(1, 3, "正在解析网页")

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript"]):
            tag.decompose()
        clean_text = soup.get_text(separator="\n", strip=True)[:10000]

        if progress_callback:
            progress_callback(2, 3, "正在生成问答对")

        prompt = self.prompt_mgr.render("qa_from_url",
            num_pairs=num_pairs,
            clean_text=clean_text[:8000])

        try:
            resp = self._invoke_llm(prompt)
        except Exception as e:
            return f"❌ 生成失败: {e}"

        qa_pairs = self._parse_qa_pairs(resp)
        if not qa_pairs:
            return "⚠️ 未能生成有效问答对"

        for qa in qa_pairs:
            qa["category"] = "网页"
            qa["source"] = url
            qa["created_at"] = datetime.now().isoformat()
            self.records.add_record(qa)

        return self._format_url_qa_output(qa_pairs, url)

    def ask(self, question: str, category: str = "") -> str:
        """基于知识库问答 - 使用语义检索"""
        # 使用语义检索获取最相关知识
        knowledge_texts = self.kb.get_knowledge_texts(category, query=question)

        if not knowledge_texts:
            context = "（没有相关参考知识）"
        else:
            # 构建上下文
            context = self._build_knowledge_context(knowledge_texts[:3])

        prompt = self.prompt_mgr.render("qa_ask",
            context=context,
            question=question)

        try:
            answer = self._invoke_llm(prompt)
        except Exception as e:
            return f"❌ 问答失败: {e}"

        cat_label = category if category else "全部知识"
        self.records.add_record({
            "type": "qa",
            "category": category or "全部",
            "question": question,
            "answer": answer,
            "created_at": datetime.now().isoformat(),
        })

        return f"❓ Q: {question}\n\n📂 来源: {cat_label}\n\n💡 A: {answer}"

    def _build_knowledge_context(self, knowledge_texts: list) -> str:
        """构建知识上下文"""
        contexts = []
        for i, k in enumerate(knowledge_texts, 1):
            title = k.get('title', '未知')
            content = k.get('content', '')[:2000]
            summary = k.get('summary', '')
            contexts.append(f"【{i}】{title}\n摘要：{summary}\n内容：{content[:1500]}...")
        return "\n\n".join(contexts)

    def _build_qa_types_description(self) -> str:
        """构建问答类型说明"""
        desc = []
        for key, info in self.QA_TYPES.items():
            desc.append(f"- **{info['name']}** ({key}): {info['description']}\n  示例：{info['example']}")
        return "\n".join(desc)

    def _get_difficulty_description(self, difficulty: str) -> str:
        """获取难度描述"""
        descriptions = {
            "简单": "基础概念，直接能在原文中找到答案",
            "中等": "需要理解和归纳，涉及多个知识点",
            "困难": "需要深入分析和综合，可能涉及推断"
        }
        return descriptions.get(difficulty, "中等难度")

    def _format_qa_output(self, qa_pairs: list, cat_desc: str) -> str:
        """格式化问答对输出 - 显示完整答案"""
        output = [
            f"📚 问答对生成完成（{cat_desc}）",
            f"共 {len(qa_pairs)} 个问答对\n",
            "=" * 50
        ]

        for i, qa in enumerate(qa_pairs, 1):
            q_type = self.QA_TYPES.get(qa.get('type', 'concept'), {}).get('name', qa.get('type', '未知'))
            answer = qa.get('answer', '')
            
            output.append(f"\n【{i}】[{q_type}] {qa.get('difficulty', '未知')}")
            output.append(f"Q: {qa.get('question', '')}")
            
            # 显示完整答案，不截断
            output.append(f"\n💡 A: ")
            output.append(answer)
            
            if qa.get('keywords'):
                output.append(f"\n\n🏷️ 关键词: {', '.join(qa['keywords'])}")
            
            if qa.get('explanation'):
                output.append(f"\n💡 说明: {qa['explanation']}")
            
            if qa.get('source'):
                output.append(f"\n📄 来源: {qa['source'][:100]}...")
            
            output.append("\n" + "=" * 50)

        return "\n".join(output)

    def _format_url_qa_output(self, qa_pairs: list, url: str) -> str:
        """格式化网页问答对输出 - 显示完整答案"""
        result = [f"🌐 从网页生成 {len(qa_pairs)} 个问答对", f"来源: {url}\n"]
        
        for i, qa in enumerate(qa_pairs, 1):
            answer = qa.get('answer', '')
            result.append(f"\n{'='*50}")
            result.append(f"【{i}】[{qa.get('type', '未知')}] {qa.get('difficulty', '未知')}")
            result.append(f"Q: {qa.get('question', '')}")
            result.append(f"\n💡 A: ")
            result.append(answer)  # 显示完整答案
            if qa.get('keywords'):
                result.append(f"\n🏷️ 关键词: {', '.join(qa['keywords'])}")
            result.append(f"\n{'='*50}")

        return "\n".join(result)

    def _parse_qa_pairs(self, text: str) -> list:
        """解析 LLM 返回的 JSON"""
        # 1. 直接解析完整文本
        try:
            data = json.loads(text)
            if isinstance(data, list):
                return data
        except json.JSONDecodeError:
            pass

        # 2. 尝试去掉 ```json 标记后解析
        cleaned = re.sub(r'```(?:json)?\s*|\s*```', '', text).strip()
        if cleaned and cleaned != text:
            try:
                data = json.loads(cleaned)
                if isinstance(data, list):
                    return data
            except json.JSONDecodeError:
                pass

        # 3. 用正则提取最外层的 [...]
        match = re.search(r'\[[\s\S]*\]', text)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass

        return []
