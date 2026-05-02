"""项目分析器 — 扫描本地目录或 GitHub 仓库，提取结构化分析报告"""

import os, json, shutil, subprocess, re, tempfile
from pathlib import Path
from typing import Optional
from collections import Counter

# 扫描时跳过的目录
_SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", "__pypackages__", ".pytest_cache",
    ".venv", "venv", ".env", ".next", "dist", "build", "target", ".idea",
    ".vscode", "*.egg-info", ".mypy_cache", ".ruff_cache", ".tox",
    "coverage", "htmlcov", ".coverage", "site-packages",
}

# 关键配置文件名（不区分大小写）
_KEY_CONFIG_FILES = {
    "package.json", "requirements.txt", "setup.py", "pyproject.toml",
    "cargo.toml", "go.mod", "go.sum", "pom.xml", "build.gradle",
    "gemfile", "composer.json", "cmakelists.txt", "dockerfile",
    "docker-compose.yml", "docker-compose.yaml", "tsconfig.json",
    "vite.config.js", "vite.config.ts", "webpack.config.js",
    "tailwind.config.js", "tailwind.config.ts", ".eslintrc.js",
    ".eslintrc.json", ".prettierrc", "makefile", "next.config.js",
    "next.config.mjs", ".env.example", ".gitignore", ".dockerignore",
}

# 语言推断：扩展名 → 语言名
_EXT_TO_LANG = {
    ".py": "Python", ".js": "JavaScript", ".ts": "TypeScript",
    ".tsx": "TypeScript/React", ".jsx": "JavaScript/React",
    ".rs": "Rust", ".go": "Go", ".java": "Java", ".kt": "Kotlin",
    ".swift": "Swift", ".c": "C", ".cpp": "C++", ".h": "C/C++ Header",
    ".cs": "C#", ".rb": "Ruby", ".php": "PHP", ".scala": "Scala",
    ".vue": "Vue", ".svelte": "Svelte", ".sql": "SQL",
    ".html": "HTML", ".css": "CSS", ".scss": "SCSS",
    ".yaml": "YAML", ".yml": "YAML", ".json": "JSON",
    ".md": "Markdown", ".toml": "TOML", ".sh": "Shell",
    ".dockerfile": "Dockerfile",
}


class ProjectAnalyzer:
    """扫描项目目录，提取结构化分析信息"""

    def __init__(self, config=None):
        self.config = config
        self._last_project_dir: Optional[Path] = None

    # ── 核心分析 ──

    def analyze_directory(self, project_path: Path, max_depth: int = 4) -> dict:
        """扫描项目目录，返回结构化分析 dict"""
        path = Path(project_path)
        if not path.exists():
            raise FileNotFoundError(f"目录不存在: {path}")

        files = []
        dirs_scanned = 0
        total_size = 0
        ext_counter = Counter()

        # 扫描文件
        for root, dirnames, filenames in os.walk(path):
            depth = len(Path(root).relative_to(path).parts)
            if depth >= max_depth:
                dirnames.clear()
            else:
                dirnames[:] = [d for d in dirnames if self._should_include(d, None)]

            for fname in filenames:
                fp = Path(root) / fname
                if not self._should_include(fname, None):
                    continue
                try:
                    fsize = fp.stat().st_size
                except OSError:
                    fsize = 0
                total_size += fsize
                ext_counter[fp.suffix.lower()] += 1
                files.append({
                    "name": fname,
                    "relpath": str(fp.relative_to(path)),
                    "size": fsize,
                    "ext": fp.suffix.lower(),
                })

            dirs_scanned += 1

        # 目录树
        tree = self._build_tree(path, max_depth)

        # 读取关键配置文件
        key_files = {}
        for cfg_name in _KEY_CONFIG_FILES:
            found = self._find_file(path, cfg_name)
            if found:
                content = self._read_limited(found, 4000)
                if content.strip():
                    key_files[cfg_name] = content

        # README
        readme = ""
        for candidate in ["README.md", "README.rst", "README.txt", "README", "readme.md"]:
            rp = path / candidate
            if rp.exists():
                readme = self._read_limited(rp, 5000)
                break

        # 技术栈推断
        tech_stack = self._infer_tech_stack(ext_counter, key_files, readme)

        analysis = {
            "project_name": path.resolve().name,
            "directory_tree": tree,
            "key_files": key_files,
            "readme": readme,
            "file_stats": dict(ext_counter.most_common(30)),
            "tech_stack": tech_stack,
            "total_files": len(files),
            "total_size_kb": round(total_size / 1024, 1),
        }
        self._last_project_dir = path
        return analysis

    def analyze_github(self, github_url: str) -> dict:
        """Clone GitHub 仓库并分析"""
        # 解析 owner/repo
        m = re.match(r'https?://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?$', github_url.strip().rstrip("/"))
        if not m:
            raise ValueError(f"无法解析 GitHub URL: {github_url}")
        owner, repo = m.group(1), m.group(2)

        # 尝试 git clone
        project_dir = self._try_git_clone(github_url, owner, repo)
        if project_dir:
            return self.analyze_directory(project_dir)

        # 回退：GitHub API
        return self._analyze_via_api(owner, repo)

    # ── 格式化 ──

    def format_for_prompt(self, analysis: dict) -> str:
        """将分析结果格式化为 LLM prompt 文本"""
        parts = []

        parts.append(f"## 项目概况")
        parts.append(f"- 项目名称: {analysis.get('project_name', '未知')}")
        parts.append(f"- 文件总数: {analysis.get('total_files', 0)}")
        parts.append(f"- 总大小: {analysis.get('total_size_kb', 0)} KB")
        if analysis.get("tech_stack"):
            parts.append(f"- 技术栈: {', '.join(analysis['tech_stack'])}")

        parts.append(f"\n## 目录结构")
        parts.append("```")
        parts.append(analysis.get("directory_tree", "(空)"))
        parts.append("```")

        if analysis.get("readme"):
            parts.append(f"\n## README")
            parts.append(analysis["readme"])

        if analysis.get("key_files"):
            parts.append(f"\n## 关键文件内容")
            for fname, content in analysis["key_files"].items():
                parts.append(f"### {fname}")
                parts.append("```")
                parts.append(content[:3000])
                parts.append("```")

        if analysis.get("file_stats"):
            parts.append(f"\n## 文件统计（按扩展名）")
            for ext, count in sorted(analysis["file_stats"].items(), key=lambda x: -x[1])[:15]:
                lang = _EXT_TO_LANG.get(ext, "")
                parts.append(f"- {ext}: {count} 个" + (f" ({lang})" if lang else ""))

        return "\n".join(parts)

    # ── 上传文件重建 ──

    def reconstruct_from_upload(self, files: list, path_list: list) -> Path:
        """将上传的文件列表按路径重建为本地目录"""
        import uuid
        target = (Path(self.config.TEMP_DIR) if self.config
                  else Path(tempfile.gettempdir())) / f"upload_{uuid.uuid4().hex[:8]}"
        target.mkdir(parents=True, exist_ok=True)

        # path_list: [{"name": "main.py", "path": "src/main.py"}, ...]
        path_map = {p["name"]: p.get("path", p["name"]) for p in path_list}

        for f in files:
            rel = path_map.get(f.filename, f.filename)
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            content = f.file.read()
            dest.write_bytes(content)

        self._last_project_dir = target
        return target

    # ── 内部方法 ──

    def _should_include(self, name: str, _ext: Optional[str]) -> bool:
        """判断文件/目录是否应包含在扫描中"""
        if name.startswith(".") and name not in (".env.example", ".gitignore", ".dockerignore"):
            return False
        if name in _SKIP_DIRS or name.endswith((".pyc", ".pyo", ".class", ".o", ".obj", ".dll", ".so", ".dylib")):
            return False
        return True

    def _build_tree(self, root: Path, max_depth: int = 4) -> str:
        """生成缩进目录树文本"""
        lines = [root.name + "/"]

        def walk(p: Path, prefix: str, depth: int):
            if depth >= max_depth:
                return
            try:
                entries = sorted(p.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))
            except PermissionError:
                return
            entries = [e for e in entries if self._should_include(e.name, None)]
            for i, entry in enumerate(entries):
                is_last = (i == len(entries) - 1)
                connector = "└── " if is_last else "├── "
                if entry.is_dir():
                    lines.append(f"{prefix}{connector}{entry.name}/")
                    walk(entry, prefix + ("    " if is_last else "│   "), depth + 1)
                else:
                    lines.append(f"{prefix}{connector}{entry.name}")

        walk(root, "", 0)
        return "\n".join(lines)

    def _find_file(self, root: Path, name: str) -> Optional[Path]:
        """在项目根目录下查找配置文件（不区分大小写）"""
        name_lower = name.lower()
        for f in root.iterdir():
            if f.is_file() and f.name.lower() == name_lower:
                return f
        # 也查一层子目录（如 .github/workflows/）
        for sub in root.iterdir():
            if sub.is_dir() and not sub.name.startswith("."):
                candidate = sub / name
                if candidate.exists():
                    return candidate
        return None

    def _read_limited(self, path: Path, max_chars: int) -> str:
        """读取文件内容，限制最大字符数"""
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
            return text[:max_chars]
        except Exception:
            return ""

    def _infer_tech_stack(self, ext_counter: Counter, key_files: dict,
                          readme: str) -> list:
        """从扩展名和配置文件推断技术栈"""
        stack = []
        lang_map = {}

        for ext, lang in _EXT_TO_LANG.items():
            if ext in ext_counter:
                lang_map[lang] = lang_map.get(lang, 0) + ext_counter[ext]

        # Top 3 语言
        for lang, _ in sorted(lang_map.items(), key=lambda x: -x[1])[:3]:
            stack.append(lang)

        # 从配置文件推断框架
        cfg_names = {k.lower() for k in key_files}
        content_all = " ".join(key_files.values()) + " " + readme

        framework_hints = {
            "fastapi": "FastAPI", "flask": "Flask", "django": "Django",
            "next.js": "Next.js", "react": "React", "vue": "Vue",
            "svelte": "Svelte", "express": "Express", "nestjs": "NestJS",
            "spring": "Spring", "gin": "Gin", "actix": "Actix",
            "pytorch": "PyTorch", "tensorflow": "TensorFlow",
            "tailwind": "Tailwind CSS", "prisma": "Prisma", "drizzle": "Drizzle",
            "docker": "Docker", "kubernetes": "Kubernetes",
            "langchain": "LangChain", "llamaindex": "LlamaIndex",
            "pytest": "pytest", "vitest": "Vitest", "jest": "Jest",
            "electron": "Electron", "tauri": "Tauri",
            "sqlite": "SQLite", "postgresql": "PostgreSQL", "mysql": "MySQL",
            "mongodb": "MongoDB", "redis": "Redis",
        }

        for hint, label in framework_hints.items():
            if hint.lower() in content_all.lower() or (
                hint.lower() in cfg_names and hint not in [s.lower() for s in stack]
            ):
                if label not in stack:
                    stack.append(label)

        if any("Dockerfile" in k for k in key_files):
            if "Docker" not in stack:
                stack.append("Docker")

        return stack

    def _try_git_clone(self, url: str, owner: str, repo: str) -> Optional[Path]:
        """尝试 git clone，失败返回 None"""
        target = (Path(self.config.TEMP_DIR) if self.config
                  else Path(tempfile.gettempdir())) / f"gh_{owner}_{repo}"
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        try:
            subprocess.run(
                ["git", "clone", "--depth", "1", url, str(target)],
                capture_output=True, timeout=120, check=True,
                creationflags=(0x08000000 if os.name == "nt" else 0)
            )
            self._last_project_dir = target
            return target
        except Exception:
            shutil.rmtree(target, ignore_errors=True)
            return None

    def _analyze_via_api(self, owner: str, repo: str) -> dict:
        """通过 GitHub API 获取仓库信息并分析"""
        import requests

        headers = {"Accept": "application/vnd.github.v3+json",
                    "User-Agent": "knowledge-agent"}

        # 获取仓库信息
        info_url = f"https://api.github.com/repos/{owner}/{repo}"
        try:
            resp = requests.get(info_url, headers=headers, timeout=30)
            resp.raise_for_status()
            repo_info = resp.json()
        except Exception as e:
            raise RuntimeError(f"无法访问 GitHub 仓库: {e}")

        # 获取目录树
        contents_url = f"https://api.github.com/repos/{owner}/{repo}/contents"
        try:
            resp = requests.get(contents_url, headers=headers, timeout=30)
            resp.raise_for_status()
            contents = resp.json()
        except Exception:
            contents = []

        # 构建简化的分析结果
        desc = repo_info.get("description", "") or ""
        language = repo_info.get("language", "") or ""
        topics = repo_info.get("topics", []) or []

        tree_lines = [repo + "/"]
        for item in contents[:50]:
            if isinstance(item, dict):
                name = item.get("name", "")
                if item.get("type") == "dir":
                    tree_lines.append(f"├── {name}/")
                else:
                    tree_lines.append(f"├── {name}")

        analysis = {
            "project_name": repo,
            "directory_tree": "\n".join(tree_lines),
            "key_files": {},
            "readme": desc,
            "file_stats": {},
            "tech_stack": [language] + topics[:5] if language else topics[:5],
            "total_files": len(contents),
            "total_size_kb": repo_info.get("size", 0),
        }
        self._last_project_dir = None
        return analysis
