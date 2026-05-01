import os
from pathlib import Path


class Config:
    """全局配置"""

    # 项目根目录
    PROJECT_ROOT = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    # 数据目录
    DATA_DIR = PROJECT_ROOT / "data"
    KNOWLEDGE_DIR = DATA_DIR / "knowledge"
    RECORDS_DIR = DATA_DIR / "records"
    TEMP_DIR = DATA_DIR / "temp"

    # 知识分类层级（主类 → 子类列表）
    CATEGORY_HIERARCHY = {
        "机器学习": ["监督学习", "无监督学习", "特征工程", "模型评估", "集成学习"],
        "深度学习": ["CNN", "RNN/LSTM", "Transformer", "GAN/生成模型", "优化与训练"],
        "自然语言处理": ["文本分类", "命名实体识别", "机器翻译", "情感分析", "预训练模型"],
        "计算机视觉": ["图像分类", "目标检测", "图像分割", "OCR", "视频理解"],
        "大语言模型": ["RAG", "Agent", "Prompt工程", "微调与RLHF", "推理优化", "上下文学习"],
        "强化学习": ["Policy Gradient", "Q-Learning", "Actor-Critic", "多智能体"],
        "推荐系统": ["协同过滤", "深度学习推荐", "排序模型", "召回策略"],
        "语音与多模态": ["语音识别", "语音合成", "多模态模型", "音视频处理"],
        "模型工程": ["模型部署", "模型压缩与量化", "ML监控", "向量数据库"],
        "知识图谱": ["实体抽取", "关系抽取", "图数据库", "知识推理"],
        "数学与理论": ["线性代数", "概率统计", "优化理论", "信息论"],
        "其他": ["通用概念"],
    }

    # 支持的导入格式
    SUPPORTED_FILE_EXTENSIONS = {
        ".pdf": "PDF 文档",
        ".docx": "Word 文档",
        ".doc": "Word 文档",
        ".xlsx": "Excel 表格",
        ".pptx": "PPT 演示",
        ".txt": "纯文本",
        ".md": "Markdown",
        ".html": "网页",
        ".htm": "网页",
        ".csv": "CSV 数据",
        ".json": "JSON 数据",
        ".xml": "XML 数据",
        ".png": "图片",
        ".jpg": "图片",
        ".jpeg": "图片",
        ".gif": "图片",
        ".bmp": "图片",
        ".tiff": "图片",
        ".webp": "图片",
        ".mp3": "音频",
        ".wav": "音频",
        ".m4a": "音频",
    }

    # LLM 配置
    LLM_MODEL = os.getenv("LLM_MODEL_ID", "")
    LLM_API_KEY = os.getenv("LLM_API_KEY", "")
    LLM_BASE_URL = os.getenv("LLM_BASE_URL", "")
    LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", "120"))

    def __init__(self):
        self._ensure_dirs()

    def _ensure_dirs(self):
        for d in [self.DATA_DIR, self.KNOWLEDGE_DIR, self.RECORDS_DIR, self.TEMP_DIR]:
            d.mkdir(parents=True, exist_ok=True)

    # ── 分类 API ──

    @property
    def main_categories(self) -> list:
        """返回主类列表（预设 + 已创建的主类）"""
        cats = set(self.CATEGORY_HIERARCHY.keys())
        for d in self.KNOWLEDGE_DIR.iterdir():
            if d.is_dir() and not d.name.startswith("_"):
                cats.add(d.name)
        return sorted(cats)

    def get_sub_categories(self, main_cat: str) -> list:
        """返回某主类的子类列表（预设 + 已创建的子类目录）"""
        subs = set(self.CATEGORY_HIERARCHY.get(main_cat, []))
        main_dir = self.KNOWLEDGE_DIR / main_cat
        if main_dir.exists():
            for d in main_dir.iterdir():
                if d.is_dir() and not d.name.startswith("_"):
                    subs.add(d.name)
        return sorted(subs)

    def add_sub_category(self, main_cat: str, sub_cat: str):
        """动态添加子类（创建目录，加入预设列表）"""
        main_cat = main_cat.strip()
        sub_cat = sub_cat.strip()
        if not main_cat or not sub_cat:
            return
        dir_path = self.KNOWLEDGE_DIR / main_cat / sub_cat
        dir_path.mkdir(parents=True, exist_ok=True)
        if main_cat not in self.CATEGORY_HIERARCHY:
            self.CATEGORY_HIERARCHY[main_cat] = []
        if sub_cat not in self.CATEGORY_HIERARCHY[main_cat]:
            self.CATEGORY_HIERARCHY[main_cat].append(sub_cat)

    @property
    def knowledge_categories(self) -> list:
        """向后兼容：返回主类列表"""
        return self.main_categories

    def get_category_dir(self, main_cat: str, sub_cat: str = "") -> Path:
        """返回知识存储目录（主类/子类），自动创建"""
        if sub_cat:
            dir_path = self.KNOWLEDGE_DIR / main_cat / sub_cat
        else:
            dir_path = self.KNOWLEDGE_DIR / main_cat
        dir_path.mkdir(parents=True, exist_ok=True)
        return dir_path

    def build_category_hierarchy_text(self) -> str:
        """生成分类层级文本，供 LLM prompt 使用"""
        lines = []
        for main_cat, subs in self.CATEGORY_HIERARCHY.items():
            subs_str = "、".join(subs)
            lines.append(f"- {main_cat}：{subs_str}")
        return "\n".join(lines)
