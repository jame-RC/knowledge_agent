"""问答记录管理模块"""

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from .config import Config


class QARecords:
    """问答记录管理器"""

    def __init__(self, config: Config):
        self.config = config
        self._records_file = config.RECORDS_DIR / "qa_records.json"
        self._records: list[dict] = []
        self._load()

    def _load(self):
        """加载已有记录"""
        if self._records_file.exists():
            try:
                with open(self._records_file, "r", encoding="utf-8") as f:
                    self._records = json.load(f)
            except Exception:
                self._records = []

    def _save(self):
        """保存记录"""
        with open(self._records_file, "w", encoding="utf-8") as f:
            json.dump(self._records, f, ensure_ascii=False, indent=2)

    def add_record(self, record: dict):
        """添加一条记录"""
        if "id" not in record:
            import hashlib
            content = record.get("question", "") + str(datetime.now().timestamp())
            record["id"] = hashlib.md5(content.encode()).hexdigest()[:12]
        if "created_at" not in record:
            record["created_at"] = datetime.now().isoformat()
        self._records.append(record)
        self._save()

    def add_note(self, question: str, answer: str, category: str = ""):
        """保存一条笔记"""
        import hashlib
        note_id = hashlib.md5((question + str(datetime.now().timestamp())).encode()).hexdigest()[:12]
        self.add_record({
            "id": note_id,
            "type": "note",
            "question": question,
            "answer": answer,
            "category": category or "未分类",
            "created_at": datetime.now().isoformat(),
        })
        return note_id

    def list_records(self, category: str = "", limit: int = 50, type_filter: str = "") -> list[dict]:
        """查询记录"""
        results = self._records[:]
        if category:
            results = [r for r in results if r.get("category") == category]
        if type_filter:
            results = [r for r in results if r.get("type") == type_filter]
        return results[-limit:][::-1]

    def get_record(self, record_id: str) -> Optional[dict]:
        for r in self._records:
            if r.get("id") == record_id:
                return r
        return None

    def search_records(self, keyword: str) -> list[dict]:
        return [
            r for r in self._records
            if keyword.lower() in r.get("question", "").lower()
            or keyword.lower() in r.get("answer", "").lower()
        ]

    def delete_record(self, record_id: str) -> bool:
        before = len(self._records)
        self._records = [r for r in self._records if r.get("id") != record_id]
        if len(self._records) < before:
            self._save()
            return True
        return False

    def update_record(self, record_id: str, updates: dict) -> bool:
        """更新指定记录"""
        for r in self._records:
            if r.get("id") == record_id:
                r.update(updates)
                self._save()
                return True
        return False

    def export_records(self, file_path: str = "") -> str:
        """导出记录为 JSON 文件"""
        path = Path(file_path) if file_path else self.config.RECORDS_DIR / f"export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self._records, f, ensure_ascii=False, indent=2)
        return str(path)

    def get_stats(self) -> dict:
        """获取记录统计"""
        total = len(self._records)
        by_type = {}
        by_category = {}
        for r in self._records:
            rtype = r.get("type", "qa")
            by_type[rtype] = by_type.get(rtype, 0) + 1
            cat = r.get("category", "未分类")
            by_category[cat] = by_category.get(cat, 0) + 1
        return {
            "total": total,
            "by_type": by_type,
            "by_category": by_category,
        }

    def clear(self) -> int:
        count = len(self._records)
        self._records = []
        self._save()
        return count
