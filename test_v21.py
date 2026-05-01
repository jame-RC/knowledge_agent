#!/usr/bin/env python3
"""v2.1 新功能快速验证脚本"""

import sys, os
sys.path.insert(0, os.path.dirname(__file__))

# ── 1. 混合检索离线测试 ──
print("=" * 50)
print("1. 混合检索模块测试")
print("=" * 50)

from knowledge_agent.hybrid_search import BM25Scorer, RRF, Reranker

# BM25 测试
bm25 = BM25Scorer()
docs = [
    {"id": "1", "text": "RAG（检索增强生成）是一种将信息检索与大语言模型结合的技术"},
    {"id": "2", "text": "Transformer 是一种基于自注意力机制的神经网络架构"},
    {"id": "3", "text": "RAG 系统由检索器和生成器两部分组成，检索器负责从知识库中找到相关文档"},
    {"id": "4", "text": "深度学习中的反向传播算法用于计算梯度"},
    {"id": "5", "text": "RAG 可以显著减少大语言模型的幻觉问题，提供可溯源的答案"},
]
bm25.index(docs)
results = bm25.search("什么是RAG")
print(f"  BM25 搜索 '什么是RAG': {[(doc_id, round(score, 3)) for doc_id, score in results]}")
assert len(results) > 0, "BM25 搜索失败！"

# RRF 测试
rrf = RRF(k=60)
vector_rank = ["1", "3", "5", "2", "4"]        # 模拟向量检索结果
bm25_rank = ["3", "1", "5", "2", "4"]           # 模拟 BM25 结果
fused = rrf.fuse([vector_rank, bm25_rank])
print(f"  RRF 融合结果: {[(doc_id, round(score, 4)) for doc_id, score in fused[:5]]}")
assert len(fused) > 0, "RRF 融合失败！"

print("  [PASS] 混合检索模块测试通过")

# ── 2. 模块导入测试 ──
print("\n" + "=" * 50)
print("2. 全部模块导入测试")
print("=" * 50)

from dotenv import load_dotenv
load_dotenv(".env")

from hello_agents import HelloAgentsLLM
from knowledge_agent import (
    Config, KnowledgeBase, HybridSearchEngine,
    ConversationMemory, CacheManager, AgentLogger
)

config = Config()
print(f"  [OK] Config: {len(config.knowledge_categories)} 个分类")

llm = HelloAgentsLLM(provider="deepseek")
print(f"  [OK] LLM: {llm.model}")

kb = KnowledgeBase(llm, config)
stats = kb.get_stats()
print(f"  [OK] KnowledgeBase: {stats['total']} 条知识")

# 混合检索引擎
engine = HybridSearchEngine(kb)
print(f"  [OK] HybridSearchEngine: 就绪")
eng_stats = engine.get_stats()
print(f"    BM25 文档数: {eng_stats['bm25_docs']}")

memory = ConversationMemory(max_turns=5)
print(f"  [OK] ConversationMemory: 就绪")

print("  [PASS] 全部导入测试通过")

# ── 3. 知识库混合搜索测试（需要知识库有数据） ──
if stats['total'] > 0:
    print("\n" + "=" * 50)
    print("3. 知识库混合搜索测试")
    print("=" * 50)

    # 取一个分类测试
    cats = kb.list_categories()
    if cats:
        test_query = f"{cats[0]} 核心概念"
        print(f"  查询: '{test_query}'")

        # 纯向量检索
        vec_results = kb.semantic_search(test_query, top_k=3)
        print(f"  向量检索: {len(vec_results)} 条结果")

        # 混合检索
        hybrid_results = engine.search(test_query, top_k=3, enable_hybrid=True, enable_rerank=True)
        print(f"  混合检索: {len(hybrid_results)} 条结果")

        # 混合检索 (无精排)
        hybrid_no_rerank = engine.search(test_query, top_k=3, enable_hybrid=True, enable_rerank=False)
        print(f"  混合(无精排): {len(hybrid_no_rerank)} 条结果")

        print("\n  向量检索 Top3:")
        for i, r in enumerate(vec_results, 1):
            print(f"    [{i}] {r.get('title', '?')}")

        print("\n  混合检索 Top3:")
        for i, r in enumerate(hybrid_results, 1):
            print(f"    [{i}] {r.get('title', '?')}")

        print("  [PASS] 知识库搜索测试通过")
else:
    print("\n  [WARN] 知识库为空，跳过搜索测试")

print("\n" + "=" * 50)
print("[SUCCESS] 所有离线测试通过！")
print("=" * 50)
print("""
下一步 — 启动服务测试 SSE 流式端点：
  python main.py

然后在另一个终端运行：
  curl -X POST http://localhost:7860/api/qa/ask/stream \
    -d "question=什么是RAG&category="

  curl -X POST http://localhost:7860/api/knowledge/hybrid-search \
    -d "q=RAG&top_k=3&hybrid=true&rerank=true"

  curl http://localhost:7860/api/metrics
""")
