"""Prompt 模板管理器

将散落在代码中的 prompt 集中管理为 YAML 模板文件，
支持变量注入和版本管理。

用法:
    mgr = PromptManager()
    prompt = mgr.render("classify", categories_str="机器学习, 深度学习", text_sample="...")
"""

import yaml
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class PromptTemplate:
    """单个 Prompt 模板"""
    name: str
    version: str
    description: str
    template: str
    variables: list[str] = field(default_factory=list)


class PromptManager:
    """Prompt 模板管理器

    从 YAML 文件加载模板，支持变量注入。
    每个模板文件包含 name, version, description, variables, template 字段。
    """

    def __init__(self, prompts_dir: Optional[str] = None):
        if prompts_dir is None:
            prompts_dir = str(Path(__file__).parent)
        self._dir = Path(prompts_dir)
        self._cache: dict[str, PromptTemplate] = {}

    def load(self, name: str) -> PromptTemplate:
        """加载指定名称的模板"""
        if name in self._cache:
            return self._cache[name]

        file_path = self._dir / f"{name}.yaml"
        if not file_path.exists():
            raise FileNotFoundError(f"提示模板不存在: {file_path}")

        with open(file_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        tmpl = PromptTemplate(
            name=data.get("name", name),
            version=str(data.get("version", "1.0")),
            description=data.get("description", ""),
            template=data.get("template", ""),
            variables=data.get("variables", []),
        )
        self._cache[name] = tmpl
        return tmpl

    def render(self, template_name: str, **kwargs) -> str:
        """加载模板并注入变量

        Args:
            template_name: 模板名称（不含 .yaml 后缀）
            **kwargs: 模板变量键值对

        Returns:
            渲染后的 prompt 文本

        Raises:
            FileNotFoundError: 模板文件不存在
            KeyError: 缺少必需的模板变量
        """
        tmpl = self.load(template_name)

        # 检查缺少的变量
        missing = set(tmpl.variables) - set(kwargs.keys())
        if missing:
            raise KeyError(
                f"模板 '{template_name}' 缺少必需变量: {', '.join(sorted(missing))}"
            )

        # 使用 safe format_map，对未提供变量留空
        return tmpl.template.format_map(kwargs)

    def list_templates(self) -> list[dict]:
        """列出所有可用模板"""
        templates = []
        for f in sorted(self._dir.glob("*.yaml")):
            try:
                tmpl = self.load(f.stem)
                templates.append({
                    "name": tmpl.name,
                    "version": tmpl.version,
                    "description": tmpl.description,
                    "variables": tmpl.variables,
                })
            except Exception:
                continue
        return templates

    def clear_cache(self):
        """清除模板缓存"""
        self._cache.clear()


# 全局单例
default_manager = PromptManager()
