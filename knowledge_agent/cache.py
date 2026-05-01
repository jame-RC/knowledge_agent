"""缓存层模块

提供多级缓存支持：内存 LRU 缓存 + 可选的 Redis 缓存
"""

import json
import hashlib
from functools import wraps, lru_cache
from typing import Optional, Callable, Any
from datetime import datetime, timedelta
from pathlib import Path


class CacheManager:
    """缓存管理器"""
    
    def __init__(self, default_ttl: int = 3600):
        """
        Args:
            default_ttl: 默认过期时间（秒）
        """
        self.default_ttl = default_ttl
        self._memory_cache: dict[str, tuple[Any, datetime]] = {}
    
    def _make_key(self, *args, **kwargs) -> str:
        """生成缓存键"""
        key_data = json.dumps({"args": args, "kwargs": kwargs}, sort_keys=True, default=str)
        return hashlib.md5(key_data.encode()).hexdigest()
    
    def get(self, key: str) -> Optional[Any]:
        """获取缓存值"""
        if key not in self._memory_cache:
            return None
        
        value, expire_time = self._memory_cache[key]
        if datetime.now() > expire_time:
            del self._memory_cache[key]
            return None
        
        return value
    
    def set(self, key: str, value: Any, ttl: Optional[int] = None):
        """设置缓存值"""
        ttl = ttl or self.default_ttl
        expire_time = datetime.now() + timedelta(seconds=ttl)
        self._memory_cache[key] = (value, expire_time)
    
    def delete(self, key: str):
        """删除缓存"""
        if key in self._memory_cache:
            del self._memory_cache[key]
    
    def clear(self):
        """清空所有缓存"""
        self._memory_cache.clear()
    
    def cached(self, ttl: Optional[int] = None, key_prefix: str = ""):
        """装饰器：缓存函数结果
        
        用法：
            @cache.cached(ttl=3600, key_prefix="search")
            def search(query: str):
                ...
        """
        def decorator(func: Callable) -> Callable:
            @wraps(func)
            def wrapper(*args, **kwargs):
                # 生成缓存键
                cache_key = f"{key_prefix}:{self._make_key(*args, **kwargs)}"
                
                # 尝试获取缓存
                cached_value = self.get(cache_key)
                if cached_value is not None:
                    return cached_value
                
                # 执行函数
                result = func(*args, **kwargs)
                
                # 存入缓存
                self.set(cache_key, result, ttl)
                
                return result
            
            # 添加清除缓存的方法
            wrapper.cache_clear = lambda: self.clear()
            
            return wrapper
        return decorator


class CachedKnowledgeBase:
    """带缓存的知识库包装器"""
    
    def __init__(self, kb, cache: Optional[CacheManager] = None):
        self.kb = kb
        self.cache = cache or CacheManager()
    
    def semantic_search(self, query: str, top_k: int = 5) -> list:
        """带缓存的语义搜索"""
        cache_key = f"search:{hashlib.md5(query.encode()).hexdigest()}:{top_k}"
        
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached
        
        results = self.kb.semantic_search(query, top_k)
        self.cache.set(cache_key, results, ttl=1800)  # 30分钟缓存
        return results
    
    def get_knowledge(self, doc_id: str):
        """带缓存的知识获取"""
        cache_key = f"doc:{doc_id}"
        
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached
        
        doc = self.kb.get_knowledge(doc_id)
        if doc:
            self.cache.set(cache_key, doc, ttl=3600)  # 1小时缓存
        return doc
    
    def list_knowledge(self, category: str = "") -> list:
        """带缓存的知识列表"""
        cache_key = f"list:{category or 'all'}"
        
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached
        
        items = self.kb.list_knowledge(category)
        self.cache.set(cache_key, items, ttl=600)  # 10分钟缓存
        return items
    
    def get_stats(self) -> dict:
        """带缓存的统计信息"""
        cache_key = "stats"
        
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached
        
        stats = self.kb.get_stats()
        self.cache.set(cache_key, stats, ttl=300)  # 5分钟缓存
        return stats
    
    def invalidate_cache(self, doc_id: Optional[str] = None):
        """使缓存失效（增删改知识后调用）"""
        if doc_id:
            self.cache.delete(f"doc:{doc_id}")
            self.cache.delete("stats")
            # 清除列表缓存（匹配 list: 前缀的 key）
            for key in list(self.cache._memory_cache.keys()):
                if key.startswith("list:"):
                    self.cache.delete(key)
        else:
            self.cache.clear()
    
    # 透传其他方法
    def __getattr__(self, name):
        return getattr(self.kb, name)


class QueryCache:
    """查询结果缓存（专门用于问答查询）"""
    
    def __init__(self, max_size: int = 1000):
        self.max_size = max_size
        self.cache: dict[str, tuple[str, datetime]] = {}
        self.access_count: dict[str, int] = {}
    
    def _make_key(self, query: str, category: str = "") -> str:
        """生成查询缓存键"""
        key_data = f"{category}:{query.lower().strip()}"
        return hashlib.md5(key_data.encode()).hexdigest()
    
    def get(self, query: str, category: str = "") -> Optional[str]:
        """获取缓存的答案"""
        key = self._make_key(query, category)
        
        if key not in self.cache:
            return None
        
        answer, timestamp = self.cache[key]
        # 检查是否过期（24小时）
        if datetime.now() - timestamp > timedelta(hours=24):
            del self.cache[key]
            del self.access_count[key]
            return None
        
        # 更新访问计数
        self.access_count[key] = self.access_count.get(key, 0) + 1
        return answer
    
    def set(self, query: str, answer: str, category: str = ""):
        """缓存答案"""
        # 如果缓存满了，清理最少访问的
        if len(self.cache) >= self.max_size:
            self._evict_lru()
        
        key = self._make_key(query, category)
        self.cache[key] = (answer, datetime.now())
        self.access_count[key] = 1
    
    def _evict_lru(self):
        """清理最少访问的缓存项"""
        if not self.access_count:
            return
        
        # 找出访问次数最少的
        min_key = min(self.access_count.keys(), key=lambda k: self.access_count[k])
        del self.cache[min_key]
        del self.access_count[min_key]
    
    def clear(self):
        """清空缓存"""
        self.cache.clear()
        self.access_count.clear()
    
    def get_stats(self) -> dict:
        """获取缓存统计"""
        return {
            "total_cached": len(self.cache),
            "max_size": self.max_size,
            "hit_rate": self._calculate_hit_rate()
        }
    
    def _calculate_hit_rate(self) -> float:
        """计算命中率（简化版）"""
        if not self.access_count:
            return 0.0
        total_accesses = sum(self.access_count.values())
        if total_accesses == 0:
            return 0.0
        # 访问次数 > 1 表示命中缓存
        hits = sum(1 for count in self.access_count.values() if count > 1)
        return round(hits / len(self.access_count), 2)
