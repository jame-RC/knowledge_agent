"""面试官模拟模块 - 优化版

基于知识库内容，模拟真实技术面试场景。
优化重点：
1. 分层递进式提问 - 从基础到深入
2. 场景化问题设计 - 结合实际工作场景
3. 追问机制 - 根据回答深度调整问题
4. 结构化评估 - 多维度量化评分
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict

from hello_agents import HelloAgentsLLM

from .config import Config
from .knowledge_base import KnowledgeBase
from .qa_records import QARecords
from .prompts import PromptManager, default_manager


class Interviewer:
    """面试官模拟器 - 优化版"""

    # 面试难度定义
    DIFFICULTY_LEVELS = {
        "简单": {
            "depth": "基础概念理解",
            "question_types": ["概念解释", "基础应用", "优缺点对比"],
            "expected_detail": "能说明基本概念和简单应用即可"
        },
        "中等": {
            "depth": "原理理解和实践应用",
            "question_types": ["原理分析", "场景设计", "问题排查", "方案对比"],
            "expected_detail": "需要理解底层原理，能结合实际场景分析"
        },
        "困难": {
            "depth": "深入原理和复杂场景",
            "question_types": ["架构设计", "性能优化", "故障分析", "前沿技术"],
            "expected_detail": "深入底层实现，能设计完整方案并分析 trade-off"
        }
    }

    def __init__(self, llm: HelloAgentsLLM, kb: KnowledgeBase, records: QARecords, config: Config, prompt_mgr: PromptManager = None):
        self.llm = llm
        self.kb = kb
        self.records = records
        self.config = config
        self.prompt_mgr = prompt_mgr or default_manager
        self.history: list[dict] = []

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

    def start_interview(self, category: str, num_questions: int = 5, difficulty: str = "中等", progress_callback=None) -> str:
        """开始面试 - 生成结构化面试题"""
        self.history = []

        knowledge_texts = self.kb.get_knowledge_texts(category)
        if not knowledge_texts:
            return f"❌ 分类「{category}」下没有知识内容，请先导入知识。"

        # 构建知识上下文
        if progress_callback:
            progress_callback(0, 2, "正在分析知识内容")
        
        context = self._build_knowledge_context(knowledge_texts)
        difficulty_config = self.DIFFICULTY_LEVELS.get(difficulty, self.DIFFICULTY_LEVELS["中等"])

        prompt = self.prompt_mgr.render("interview_generate",
            difficulty=difficulty,
            category=category,
            depth=difficulty_config['depth'],
            question_types=', '.join(difficulty_config['question_types']),
            expected_detail=difficulty_config['expected_detail'],
            context=context,
            num_questions=num_questions)

        if progress_callback:
            progress_callback(1, 2, "正在生成面试题")

        try:
            resp = self._invoke_llm(prompt)
        except Exception as e:
            return f"❌ 生成面试题失败: {e}"

        questions = self._parse_questions(resp)
        if not questions:
            return "⚠️ 未能生成有效的面试题，请重试。"

        self.history = questions

        return self._format_interview_output(questions, category, difficulty)

    def interactive_interview(self, category: str, difficulty: str = "中等", previous_answer: str = "") -> str:
        """交互式面试 - 支持追问"""
        knowledge_texts = self.kb.get_knowledge_texts(category)
        if not knowledge_texts:
            return f"❌ 分类「{category}」下没有知识内容。"

        context = self._build_knowledge_context(knowledge_texts[:3])
        difficulty_config = self.DIFFICULTY_LEVELS.get(difficulty, self.DIFFICULTY_LEVELS["中等"])

        # 如果有上一题的回答，生成追问
        if previous_answer and self.history:
            return self._generate_follow_up(previous_answer)

        prompt = self.prompt_mgr.render("interview_single",
            category=category,
            difficulty=difficulty,
            depth=difficulty_config['depth'],
            context=context)

        try:
            resp = self._invoke_llm(prompt)
        except Exception as e:
            return f"❌ 出题失败: {e}"

        q = self._parse_questions(resp)
        if not q:
            return "⚠️ 出题失败"

        question = q[0] if isinstance(q, list) else q
        self.history.append(question)

        return self._format_single_question(question, category, difficulty)

    def _generate_follow_up(self, previous_answer: str) -> str:
        """基于上一题回答生成追问"""
        if not self.history:
            return "❌ 还没有面试题"

        last_q = self.history[-1]
        
        prompt = self.prompt_mgr.render("interview_followup",
            last_question=last_q.get('question', ''),
            last_examination_points=', '.join(last_q.get('examination_points', [])),
            previous_answer=previous_answer)

        try:
            resp = self._invoke_llm(prompt)
            result = self._parse_questions(resp)
            if result and isinstance(result, list):
                result = result[0]
            elif not result:
                result = {}
        except Exception as e:
            return f"❌ 生成追问失败: {e}"

        return self._format_follow_up(result)

    def evaluate_answer(self, user_answer: str) -> str:
        """评估用户答案 - 多维度量化评分"""
        if not self.history:
            return "❌ 还没有面试题，请先生成题目。"

        last_q = self.history[-1]
        scoring_criteria = last_q.get('scoring_criteria', {
            "accuracy": {"weight": 0.3, "description": "技术准确性"},
            "completeness": {"weight": 0.25, "description": "要点覆盖度"},
            "depth": {"weight": 0.25, "description": "理解深度"},
            "expression": {"weight": 0.2, "description": "表达逻辑"}
        })

        prompt = self.prompt_mgr.render("interview_evaluate",
            last_question=last_q.get('question', ''),
            last_examination_points=', '.join(last_q.get('examination_points', [])),
            ref_excellent=last_q.get('reference_answer', {}).get('excellent', '深入理解原理，有实践经验'),
            ref_good=last_q.get('reference_answer', {}).get('good', '理解正确，思路清晰'),
            ref_pass=last_q.get('reference_answer', {}).get('pass', '基本概念正确'),
            user_answer=user_answer,
            scoring_criteria_json=json.dumps(scoring_criteria, ensure_ascii=False, indent=2))

        try:
            resp = self._invoke_llm(prompt)
        except Exception as e:
            return f"❌ 评估失败: {e}"

        # 记录评估结果
        self.records.add_record({
            "type": "interview",
            "category": "面试评估",
            "question": last_q.get("question", ""),
            "reference_answer": last_q.get("answer", ""),
            "user_answer": user_answer,
            "evaluation": resp,
            "created_at": datetime.now().isoformat(),
        })

        return self._format_evaluation(resp)

    def _build_knowledge_context(self, knowledge_texts: list) -> str:
        """构建知识上下文"""
        contexts = []
        for i, k in enumerate(knowledge_texts[:5], 1):
            title = k.get('title', '未知')
            content = k.get('content', '')[:1500]
            summary = k.get('summary', '')
            contexts.append(f"【{i}】{title}\n摘要：{summary}\n内容：{content[:1000]}...")
        return "\n\n".join(contexts)

    def _format_interview_output(self, questions: list, category: str, difficulty: str) -> str:
        """格式化面试题输出"""
        output = [
            f"🎯 技术面试 - {category} ({difficulty}难度)",
            f"共 {len(questions)} 道题\n",
            "=" * 50
        ]

        for i, q in enumerate(questions, 1):
            output.append(f"\n📌 第 {i} 题 [{q.get('type', '未知类型')}]")
            output.append(f"{q.get('question', '')}")
            
            if q.get('examination_points'):
                output.append(f"\n🔍 考察点：{', '.join(q['examination_points'])}")
            
            if q.get('follow_up'):
                output.append(f"💡 追问方向：{', '.join(q['follow_up'])}")
            
            ref = q.get('reference_answer', {})
            output.append(f"\n✅ 参考答案：")
            output.append(f"\n  【优秀】{ref.get('excellent', 'N/A')}")
            output.append(f"\n  【良好】{ref.get('good', 'N/A')}")
            output.append(f"\n  【合格】{ref.get('pass', 'N/A')}")
            
            scoring = q.get('scoring_criteria', {})
            if scoring:
                output.append(f"\n📊 评分权重：")
                for dim, cfg in scoring.items():
                    output.append(f"  - {cfg.get('description', dim)}：{cfg.get('weight', 0)*100:.0f}%")
            
            output.append("\n" + "-" * 50)

        return "\n".join(output)

    def _format_single_question(self, question: dict, category: str, difficulty: str) -> str:
        """格式化单题输出"""
        output = [
            f"🎯 面试官提问 ({category} - {difficulty})",
            "=" * 50,
            f"\n📌 {question.get('question', '')}",
        ]

        if question.get('hints'):
            output.append(f"\n💡 提示：{', '.join(question['hints'])}")

        if question.get('examination_points'):
            output.append(f"\n🔍 考察点：{', '.join(question['examination_points'])}")

        ref = question.get('reference_answer', {})
        if ref.get('key_points'):
            output.append(f"\n✅ 回答要点：")
            for point in ref['key_points']:
                output.append(f"  • {point}")

        return "\n".join(output)

    def _format_follow_up(self, result: dict) -> str:
        """格式化追问输出"""
        quality_map = {
            "excellent": "优秀 👏",
            "good": "良好 👍",
            "needs_guidance": "需引导 💡"
        }
        
        output = [
            "📝 回答评估与追问",
            "=" * 50,
            f"\n评价：{result.get('evaluation', '')}",
            f"质量：{quality_map.get(result.get('quality'), result.get('quality', '未知'))}",
        ]

        if result.get('covered_points'):
            output.append(f"\n✅ 已覆盖：{', '.join(result['covered_points'])}")
        
        if result.get('missing_points'):
            output.append(f"❌ 未覆盖：{', '.join(result['missing_points'])}")

        follow_up = result.get('follow_up', {})
        if follow_up:
            output.append(f"\n🔍 追问：{follow_up.get('question', '')}")
            output.append(f"目的：{follow_up.get('purpose', '')}")
            output.append(f"期望：{follow_up.get('expected', '')}")

        return "\n".join(output)

    def _format_evaluation(self, eval_text: str) -> str:
        """格式化评估结果"""
        try:
            eval_data = json.loads(eval_text) if isinstance(eval_text, str) else eval_text
        except:
            return f"📝 面试评估\n\n{eval_text}"

        scores = eval_data.get('scores', {})
        total = eval_data.get('total_score', 0)
        level = eval_data.get('level', '未知')
        passed = eval_data.get('passed', False)

        output = [
            "📝 面试评估报告",
            "=" * 50,
            f"\n📊 总分：{total} 分 - {level} {'✅ 通过' if passed else '❌ 未通过'}",
            "\n📈 各维度评分："
        ]

        for dim, score_data in scores.items():
            score = score_data.get('score', 0) if isinstance(score_data, dict) else score_data
            comment = score_data.get('comment', '') if isinstance(score_data, dict) else ''
            output.append(f"  • {dim}: {score}分 - {comment}")

        if eval_data.get('strengths'):
            output.append(f"\n✅ 优点：")
            for s in eval_data['strengths']:
                output.append(f"  • {s}")

        if eval_data.get('weaknesses'):
            output.append(f"\n⚠️ 不足：")
            for w in eval_data['weaknesses']:
                output.append(f"  • {w}")

        if eval_data.get('suggestions'):
            output.append(f"\n💡 改进建议：")
            for s in eval_data['suggestions']:
                output.append(f"  • {s}")

        if eval_data.get('summary'):
            output.append(f"\n📝 总结：{eval_data['summary']}")

        return "\n".join(output)

    def _parse_questions(self, text: str) -> list:
        """解析 LLM 返回的 JSON 题目列表"""
        # 1. 直接解析完整文本
        try:
            data = json.loads(text)
            if isinstance(data, list):
                return data
            if isinstance(data, dict):
                return [data]
        except json.JSONDecodeError:
            pass

        # 2. 去掉 ```json 标记后解析
        import re as _re
        cleaned = _re.sub(r'```(?:json)?\s*|\s*```', '', text).strip()
        if cleaned and cleaned != text:
            try:
                data = json.loads(cleaned)
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    return [data]
            except json.JSONDecodeError:
                pass

        # 3. 正则提取最外层的 [...] 或 {...}
        match = _re.search(r'\[[\s\S]*\]', text)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass

        match = _re.search(r'\{[\s\S]*\}', text)
        if match:
            try:
                return [json.loads(match.group())]
            except json.JSONDecodeError:
                pass

        return []

    # ── v2.3: 结构化输出 + 知识来源 ──

    def _get_knowledge_with_sources(self, category: str, sub_category: str = "") -> tuple:
        """检索知识并返回 (texts, 来源标题列表)"""
        query = f"{category} {sub_category}" if sub_category else category
        knowledge_texts = self.kb.get_knowledge_texts(category, query=query)
        if not knowledge_texts:
            knowledge_texts = self.kb.get_knowledge_texts(category)
        source_titles = [k.get("title", "") for k in knowledge_texts if k.get("title")]
        return knowledge_texts, source_titles

    def start_interview_structured(self, category: str, sub_category: str = "",
                                    num_questions: int = 5, difficulty: str = "中等") -> tuple:
        """批量生成结构化面试题

        Returns:
            (questions_list, source_titles)
        """
        self.history = []

        knowledge_texts, source_titles = self._get_knowledge_with_sources(category, sub_category)
        if not knowledge_texts:
            return [], []

        context = self._build_knowledge_context(knowledge_texts)
        difficulty_config = self.DIFFICULTY_LEVELS.get(difficulty, self.DIFFICULTY_LEVELS["中等"])
        sources_str = "\n".join(f"- {t}" for t in source_titles[:10])

        prompt = self.prompt_mgr.render("interview_generate",
            difficulty=difficulty,
            category=f"{category} > {sub_category}" if sub_category else category,
            depth=difficulty_config['depth'],
            question_types=', '.join(difficulty_config['question_types']),
            expected_detail=difficulty_config['expected_detail'],
            context=context,
            num_questions=num_questions)

        # Add source reference instruction
        prompt += f"\n\n## 知识来源\n以下知识条目用于出题，参考答案需标注引用来源：\n{sources_str}\n\n**重要**：每道题的 reference_answer 中必须包含 '参考来源' 字段，列出引用了哪些知识条目。\n请直接输出 JSON 数组，不要有其他内容。"

        try:
            resp = self._invoke_llm(prompt)
        except Exception as e:
            return [], []

        questions = self._parse_questions(resp)
        self.history = questions
        return questions, source_titles

    def interactive_interview_structured(self, category: str, sub_category: str = "",
                                          difficulty: str = "中等") -> tuple:
        """交互式出题（结构化），支持多轮面试"""
        knowledge_texts, source_titles = self._get_knowledge_with_sources(category, sub_category)
        if not knowledge_texts:
            return {}, []

        context = self._build_knowledge_context(knowledge_texts[:3])
        difficulty_config = self.DIFFICULTY_LEVELS.get(difficulty, self.DIFFICULTY_LEVELS["中等"])

        # 构建已出题目摘要
        prev_str = "（面试刚开始，这是第 1 题）"
        if self.history:
            prev_lines = []
            for i, hq in enumerate(self.history, 1):
                q_text = hq.get("question", "")[:100]
                prev_lines.append(f"第{i}题: {q_text}")
            prev_str = "\n".join(prev_lines)
            prev_str += f"\n\n已出{len(self.history)}题，请按出题策略推进深度。"

        prompt = self.prompt_mgr.render("interview_single",
            category=f"{category} > {sub_category}" if sub_category else category,
            difficulty=difficulty,
            depth=difficulty_config['depth'],
            context=context,
            previous_questions=prev_str)

        sources_str = "\n".join(f"- {t}" for t in source_titles[:5])
        prompt += f"\n\n## 参考来源\n{sources_str}\n\n**重要**：参考答案中需标注参考来源。\n只输出 JSON。"

        try:
            resp = self._invoke_llm(prompt)
        except Exception:
            return {}, []

        q_list = self._parse_questions(resp)
        question = q_list[0] if isinstance(q_list, list) and q_list else (q_list if isinstance(q_list, dict) else {})
        if question:
            self.history.append(question)
        return question, source_titles

    def generate_single_question(self, category: str, sub_category: str = "",
                                   difficulty: str = "中等",
                                   knowledge_texts: list = None,
                                   source_titles: list = None,
                                   previous_questions: list = None,
                                   question_types: str = "") -> dict:
        """逐题生成 — 每次只让 LLM 生成一道面试题

        用于 SSE 流式场景：循环调用此方法，每生成一道立刻推送。

        Args:
            category: 主分类
            sub_category: 子分类
            difficulty: 难度
            knowledge_texts: 预检索的知识文本（避免重复检索）
            source_titles: 知识来源标题
            previous_questions: 已生成的题目列表（用于避免重复）

        Returns:
            单道题目的 dict，失败返回 {}
        """
        if knowledge_texts is None:
            knowledge_texts, source_titles = self._get_knowledge_with_sources(
                category, sub_category)

        if not knowledge_texts:
            return {}

        context = self._build_knowledge_context(knowledge_texts)
        difficulty_config = self.DIFFICULTY_LEVELS.get(
            difficulty, self.DIFFICULTY_LEVELS["中等"])

        # 已生成题目列表（避免 LLM 重复出题）
        prev_str = "（暂无，这是第 1 道题）"
        if previous_questions:
            prev_lines = []
            for i, pq in enumerate(previous_questions, 1):
                q_text = pq.get("question", "")[:120]
                q_type = pq.get("type", "")
                prev_lines.append(f"{i}. [{q_type}] {q_text}")
            prev_str = "\n".join(prev_lines)

        prompt = self.prompt_mgr.render(
            "interview_generate_single",
            difficulty=difficulty,
            category=f"{category} > {sub_category}" if sub_category else category,
            depth=difficulty_config["depth"],
            question_types=", ".join(difficulty_config["question_types"]),
            expected_detail=difficulty_config["expected_detail"],
            context=context,
        )

        # 注入已生成题目（模板用 {{previous_questions}} 占位）
        prompt = prompt.replace("{previous_questions}", prev_str)

        # 注入用户题型偏好
        if question_types and question_types.strip():
            types_list = [t.strip() for t in question_types.split(",") if t.strip()]
            if types_list:
                types_str = "、".join(types_list)
                prompt += f"\n\n## ⚠️ 用户指定的题型偏好\n用户希望生成以下类型的面试题：{types_str}。请**只出这些类型**的题目，不要出其他类型。"

        try:
            resp = self._invoke_llm(prompt)
        except Exception:
            return {}

        q_list = self._parse_questions(resp)
        question = (
            q_list[0] if isinstance(q_list, list) and q_list else
            (q_list if isinstance(q_list, dict) else {})
        )
        if question:
            self.history.append(question)
        return question

    def format_question_card(self, q: dict) -> str:
        """生成单道面试题卡片 HTML"""
        idx = q.get("index", 1)
        q_type = q.get("type", "")
        difficulty = q.get("difficulty", "")
        question_text = q.get("question", "")
        exam_points = q.get("examination_points", [])
        follow_ups = q.get("follow_up", q.get("follow_up", []))
        ref = q.get("reference_answer", {})
        scoring = q.get("scoring_criteria", {})
        source_titles = q.get("source_titles", [])

        diff_colors = {"简单": "#4caf50", "中等": "#ff9800", "困难": "#f44336"}
        diff_color = diff_colors.get(difficulty, "#999")

        parts = [
            f'<div class="interview-card" style="background:var(--surface);border-radius:12px;padding:20px;margin-bottom:16px;box-shadow:var(--shadow-sm)">',
            f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">',
            f'<span style="font-weight:700;font-size:1.1em">第{idx}题</span>',
            f'<div style="display:flex;gap:8px">',
            f'<span style="background:{diff_color};color:#fff;padding:2px 10px;border-radius:12px;font-size:0.85em">{difficulty}</span>',
        ]
        if q_type:
            parts.append(f'<span style="background:var(--bg);padding:2px 10px;border-radius:12px;font-size:0.85em">{q_type}</span>')
        parts.append('</div></div>')

        # 题干
        parts.append(f'<div style="font-size:1.05em;line-height:1.7;margin-bottom:16px">{question_text}</div>')

        # 考察点
        if exam_points:
            parts.append('<details style="margin-bottom:12px"><summary style="cursor:pointer;font-weight:600">🔍 考察点</summary>')
            parts.append('<ul style="margin-top:8px">')
            for p in exam_points:
                parts.append(f'<li>{p}</li>')
            parts.append('</ul></details>')

        # 追问方向
        if follow_ups:
            parts.append('<details style="margin-bottom:12px"><summary style="cursor:pointer;font-weight:600">💡 追问方向</summary>')
            parts.append('<ul style="margin-top:8px">')
            for f in follow_ups:
                parts.append(f'<li>{f}</li>')
            parts.append('</ul></details>')

        # 知识来源（可见区域，不折叠）
        if source_titles:
            parts.append('<div style="margin-bottom:12px;padding:8px 12px;background:var(--bg);border-radius:8px;font-size:0.9em;display:flex;align-items:flex-start;gap:6px">')
            parts.append('<span style="flex-shrink:0;">📄</span>')
            parts.append('<span><strong>参考知识：</strong>')
            parts.append('、'.join(source_titles[:5]))
            parts.append('</span></div>')

        # 参考答案（默认隐藏）
        parts.append('<details style="margin-bottom:12px"><summary style="cursor:pointer;font-weight:600;color:var(--primary)">✅ 参考答案（点击展开）</summary>')
        for level, label in [("excellent", "优秀"), ("good", "良好"), ("pass", "合格")]:
            if ref.get(level):
                parts.append(f'<div style="margin-top:12px"><strong>【{label}】</strong></div>')
                parts.append(f'<div style="white-space:pre-wrap;line-height:1.7;margin-top:4px">{ref[level]}</div>')
        parts.append('</details>')

        # 评分维度
        if scoring:
            parts.append('<details><summary style="cursor:pointer;font-weight:600">📊 评分权重</summary>')
            parts.append('<div style="margin-top:8px;display:flex;gap:12px;flex-wrap:wrap">')
            for dim, cfg in scoring.items():
                w = cfg.get("weight", 0) if isinstance(cfg, dict) else 0
                d = cfg.get("description", dim) if isinstance(cfg, dict) else dim
                parts.append(f'<span style="background:var(--bg);padding:4px 10px;border-radius:8px">{d}: {int(w*100)}%</span>')
            parts.append('</div></details>')

        # 加入记录按钮（传索引，完整数据存在 window._cardData 中）
        parts.append(f'''<div style="margin-top:16px;text-align:right">
            <button class="btn btn-sm" onclick="window._saveQuestionCard({idx})">📋 加入记录</button>
        </div>''')

        parts.append('</div>')
        return "\n".join(parts)
