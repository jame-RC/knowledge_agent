"""网页内容加载模块

支持动态渲染的 SPA 站点（Docsify、Vue、React 等）。
优先使用 Playwright 渲染，回退到静态 requests。
"""

import re
from datetime import datetime
from typing import Optional

import requests
from hello_agents import HelloAgentsLLM

from .config import Config
from .knowledge_base import KnowledgeBase


class WebLoader:
    """网站链接内容加载器"""

    def __init__(self, llm: HelloAgentsLLM, knowledge_base: KnowledgeBase):
        self.llm = llm
        self.kb = knowledge_base

    def load_url(self, url: str, title: str = "", depth: str = "single",
                 progress_callback=None) -> str:
        """加载网页并导入知识库

        Args:
            url: 网页地址
            title: 自定义标题
            depth: "single" 仅当前页, "full" 爬取全部子页面（SPA 站点）
            progress_callback: 进度回调 fn(step, total, msg)
        """
        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        if depth == "full":
            return self._load_deep(url, title, progress_callback)

        if progress_callback:
            progress_callback(0, 3, "正在获取网页")
        else:
            print(f"🌐 正在获取网页: {url}")
        text = self._fetch_url(url)
        if not text.strip():
            return f"❌ 无法获取网页内容: {url}"

        # 检测 SPA 站点，自动升级为深度抓取
        if self._needs_dynamic_render(text):
            rendered = self._fetch_with_playwright(url)
            if rendered and len(self._clean_html(rendered).strip()) > 500:
                text = rendered
            else:
                print("  ⚠️ 检测到 SPA 站点但动态渲染失败，尝试深度抓取...")
                return self._load_deep(url, title, progress_callback)

        if progress_callback:
            progress_callback(1, 3, "正在清理 HTML")
        text = self._clean_html(text)
        if len(text) > 50000:
            if progress_callback:
                progress_callback(2, 3, "内容过长已截取")
            text = text[:100000]

        page_title = title or url
        return self.kb.import_text(text, page_title,
            progress_callback=lambda s, t, d: progress_callback(s + 1, t + 1, d) if progress_callback else None)

    def _load_deep(self, url: str, title: str = "",
                   progress_callback=None) -> str:
        """深度抓取 SPA 站点全部子页面"""
        if progress_callback:
            progress_callback(0, 3, "正在渲染 SPA 首页...")
        else:
            print(f"🔍 深度抓取: {url}")

        combined = self.crawl_spa(url,
            progress_callback=lambda i, total, name:
                progress_callback(0, total, f"抓取章节 ({i}/{total}): {name}") if progress_callback else None)

        if not combined or not combined.strip():
            return f"❌ 未能从 {url} 提取到内容"

        if len(combined) > 50000:
            combined = combined[:100000]

        if progress_callback:
            progress_callback(2, 3, f"已抓取全部章节，正在导入...")
        page_title = title or url
        return self.kb.import_text(combined, page_title,
            progress_callback=lambda s, t, d: progress_callback(s + 1, t + 1, d) if progress_callback else None)

    def crawl_spa(self, url: str, max_pages: int = 50,
                  wait_timeout: int = 5000, progress_callback=None) -> str:
        """爬取 SPA 文档站点的全部章节

        Args:
            url: 站点首页地址
            max_pages: 最多爬取页数
            wait_timeout: 每页渲染等待时间（毫秒）
            progress_callback: fn(index, total, page_name)

        Returns:
            合并后的全部文本内容
        """
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print("  [WARN] Playwright 未安装，无法深度抓取")
            return ""

        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"]
            )
            context = browser.new_context(
                user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                            "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36")
            )
            page = context.new_page()

            # 1. 加载首页，提取侧边栏链接
            loaded = False
            for strategy in ["load", "domcontentloaded", "commit"]:
                try:
                    page.goto(url, wait_until=strategy, timeout=30000)
                    loaded = True
                    break
                except Exception:
                    continue

            if not loaded:
                browser.close()
                print(f"  [WARN] 首页加载失败: 所有策略均超时")
                return ""

            page.wait_for_timeout(15000)  # 等待 SPA JS 渲染侧边栏

            links = page.evaluate("""() => {
                const links = [];
                const origin = window.location.origin;
                const pathname = window.location.pathname;
                const seen = new Set();
                document.querySelectorAll('a').forEach(a => {
                    const raw = a.getAttribute('href') || '';
                    const text = (a.textContent || '').trim();
                    if (!raw || !text || text.length < 2) return;
                    // Filter: hash-routed path like #/chapter/xxx, exclude ?id= anchors
                    if (!raw.startsWith('#/') || raw.includes('?id=')) return;
                    // Skip index-only links (just chapter/ without sub-page)
                    const fullUrl = origin + pathname + raw;
                    if (!seen.has(fullUrl)) {
                        seen.add(fullUrl);
                        links.push({ href: fullUrl, text: text });
                    }
                });
                return links;
            }""")

            if not links:
                browser.close()
                print("  [WARN] Playwright 渲染未找到侧边栏，尝试 GitHub 直读...")
                # Fallback: try GitHub raw for Docsify sites
                gh_result = self._crawl_github_docsify(url, max_pages)
                if gh_result:
                    return gh_result
                print("  [WARN] GitHub fallback 也失败，回退到单页抓取")
                return ""

            # 去重（按 hash 路径）并限制数量
            unique_links = []
            seen_paths = set()
            for link in links:
                # Extract the hash path as key for dedup
                key = link["href"].split("#")[1] if "#" in link["href"] else link["href"]
                if key and key not in seen_paths:
                    seen_paths.add(key)
                    unique_links.append(link)
            links = unique_links[:max_pages]

            total = len(links)
            print(f"  发现 {total} 个章节链接")

            # 2. 逐个访问，提取内容
            text_accumulator = []

            for i, link in enumerate(links):
                chapter_title = link["text"] or f"章节 {i+1}"
                try:
                    for strategy in ["load", "commit"]:
                        try:
                            page.goto(link["href"], wait_until=strategy,
                                      timeout=wait_timeout)
                            break
                        except Exception:
                            continue
                    page.wait_for_timeout(4000)

                    # 提取内容区域
                    content = page.evaluate("""() => {
                        const selectors = [
                            '.markdown-section', '.content', 'article',
                            'main', '.main-content', '.doc-content',
                            '.post-content', '#content', '.page-content'
                        ];
                        for (const sel of selectors) {
                            const el = document.querySelector(sel);
                            if (el) return el.innerText || '';
                        }
                        return document.body ? document.body.innerText : '';
                    }""")

                    if content and len(content.strip()) > 50:
                        text_accumulator.append(
                            f"## {chapter_title}\n\n{content.strip()}\n\n---"
                        )

                    if progress_callback:
                        progress_callback(i + 1, total, chapter_title)

                except Exception as e:
                    print(f"  [WARN] 跳过 {chapter_title}: {e}")
                    if progress_callback:
                        progress_callback(i + 1, total, f"{chapter_title} (跳过)")

            browser.close()

        if not text_accumulator:
            return ""

        combined = "\n\n".join(text_accumulator)
        print(f"  ✅ 深度抓取完成: {len(text_accumulator)}/{total} 个章节, "
              f"共 {len(combined)} 字")
        return combined

    def _crawl_github_docsify(self, url: str, max_pages: int = 50) -> str:
        """GitHub Docsify 站点专用：直接读取 _sidebar.md + 原始 .md 文件

        适用于 datawhalechina.github.io/xxx 这类 GitHub Pages + Docsify 站点。
        """
        import re as _re
        # Parse GitHub Pages URL: https://USER.github.io/REPO/
        match = _re.match(
            r'https?://([\w.-]+)\.github\.io/([\w.-]+)/?', url)
        if not match:
            return ""

        user, repo = match.group(1), match.group(2)
        sidebar_url = (
            f"https://raw.githubusercontent.com/{user}/{repo}"
            f"/main/docs/_sidebar.md"
        )
        base_raw = f"https://raw.githubusercontent.com/{user}/{repo}/main/docs"

        try:
            resp = requests.get(sidebar_url, timeout=15)
            if resp.status_code != 200:
                # Try master branch
                sidebar_url = sidebar_url.replace("/main/", "/master/")
                base_raw = base_raw.replace("/main/", "/master/")
                resp = requests.get(sidebar_url, timeout=15)
                if resp.status_code != 200:
                    return ""
        except Exception:
            return ""

        sidebar_md = resp.text
        # Parse links: [text](path/to/file.md)
        md_links = _re.findall(r'\[([^\]]+)\]\(([^)]+\.md)\)', sidebar_md)
        if not md_links:
            return ""

        # Deduplicate by path
        seen = set()
        unique_links = []
        for text, path in md_links:
            if path not in seen and not text.startswith("规划中"):
                seen.add(path)
                unique_links.append((text.strip(), path.strip()))

        unique_links = unique_links[:max_pages]
        total = len(unique_links)
        print(f"  GitHub: 从 _sidebar.md 发现 {total} 个章节")

        parts = []
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"
        }
        for i, (title, path) in enumerate(unique_links):
            file_url = f"{base_raw}/{path}"
            try:
                r = requests.get(file_url, headers=headers, timeout=15)
                if r.status_code == 200:
                    md_text = r.text
                    if len(md_text.strip()) > 100:
                        parts.append(f"## {title}\n\n{md_text}\n\n---")
                else:
                    print(f"  [SKIP] {title}: HTTP {r.status_code}")
            except Exception as e:
                print(f"  [SKIP] {title}: {e}")

        if not parts:
            return ""

        combined = "\n\n".join(parts)
        print(f"  [OK] GitHub 直读完成: {len(parts)}/{total} 个章节, "
              f"共 {len(combined)} 字")
        return combined

    def load_urls(self, urls: list[str], progress_callback=None) -> str:
        """批量导入多个网页"""
        results = []
        success = 0
        failed = 0
        total = len(urls)
        for i, url in enumerate(urls, 1):
            if progress_callback:
                progress_callback(i - 1, total, f"正在处理: {url}")
            else:
                print(f"\n[{i}/{total}] 处理: {url}")
            try:
                def _make_cb(idx=i, total=total):
                    def _cb(s, t, d):
                        if progress_callback:
                            progress_callback(idx - 1 + s / t, total, d)
                    return _cb
                result = self.load_url(url, progress_callback=_make_cb())
                if "✅" in result:
                    success += 1
                else:
                    failed += 1
                results.append(f"  {result}")
            except Exception as e:
                failed += 1
                results.append(f"  ❌ {url}: 错误: {e}")

        summary = (
            f"\n📊 网页批量导入完成\n"
            f"  ✅ 成功: {success} | ❌ 失败: {failed}\n"
        )
        return summary + "\n" + "\n".join(results)

    def _fetch_url(self, url: str) -> str:
        """获取网页内容 — 优先 Playwright 动态渲染，回退到静态请求"""
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        }
        try:
            resp = requests.get(url, headers=headers, timeout=30)
            resp.raise_for_status()
            html = resp.text
        except requests.RequestException:
            return ""

        # 检测是否需要动态渲染
        if self._needs_dynamic_render(html):
            rendered = self._fetch_with_playwright(url)
            if rendered and len(rendered.strip()) > 0:
                return rendered

        return html

    def _needs_dynamic_render(self, html: str) -> bool:
        """检测页面是否需要浏览器渲染才能获取完整内容"""
        if len(html) < 3000:
            return True
        text = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL | re.IGNORECASE)
        text = self._extract_text_simple(text)
        if len(text) < 300:
            return True
        return False

    @staticmethod
    def _extract_text_simple(html: str) -> str:
        """简易去标签，快速判断内容量"""
        text = re.sub(r"<[^>]+>", "", html)
        text = re.sub(r"\s+", " ", text).strip()
        return text

    def _fetch_with_playwright(self, url: str) -> str:
        """使用 Playwright 渲染动态页面（SPA 站点专用）"""
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    headless=True,
                    args=["--no-sandbox", "--disable-dev-shm-usage"]
                )
                context = browser.new_context(
                    user_agent=(
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/120.0.0.0 Safari/537.36"
                    )
                )
                page = context.new_page()
                # 等待网络空闲（SPA 资源加载完）
                page.goto(url, wait_until="networkidle", timeout=30000)
                # 给 JS 渲染额外时间
                page.wait_for_timeout(3000)
                html = page.content()
                browser.close()
                return html
        except Exception as e:
            print(f"  ⚠️ Playwright 动态渲染失败: {e}")
            return ""

    def _clean_html(self, html: str) -> str:
        """将 HTML 转换为纯文本"""
        try:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(html, "html.parser")

            # 移除无用元素
            for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript"]):
                tag.decompose()

            text = soup.get_text(separator="\n", strip=True)

            # 清理多余空行
            lines = [line.strip() for line in text.split("\n") if line.strip()]
            text = "\n".join(lines)

            return text
        except ImportError:
            text = re.sub(r"<[^>]+>", "", html)
            text = re.sub(r"\s+", " ", text).strip()
            return text
