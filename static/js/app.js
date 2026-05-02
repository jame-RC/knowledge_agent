/**
 * 知识库 Agent - 前端应用
 * 采用模块化设计，确保代码可维护性和可扩展性
 */

// ========================================
// 全局配置和状态
// ========================================
const CONFIG = {
    API_BASE: '',
    DEFAULT_PAGE: 'dashboard',
    DEBOUNCE_DELAY: 300
};

const state = {
    currentPage: CONFIG.DEFAULT_PAGE,
    categories: [],
    isLoading: false,
    chatHistory: [],
    currentSessionId: null,
    sessions: []
};

// ========================================
// 工具函数
// ========================================

/**
 * API 请求封装
 */
async function api(method, path, body = null) {
    const options = {
        method,
        headers: {}
    };

    if (body instanceof FormData) {
        options.body = body;
    } else if (body) {
        options.headers['Content-Type'] = 'application/x-www-form-urlencoded';
        options.body = new URLSearchParams(body);
    }

    try {
        const response = await fetch(CONFIG.API_BASE + path, options);
        const data = await response.json();
        return data;
    } catch (error) {
        console.error('API Error:', error);
        throw error;
    }
}

/**
 * HTML 转义
 */
function escapeHtml(str) {
    if (!str) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}

/**
 * 防抖函数
 */
function debounce(fn, delay) {
    let timeout;
    return function (...args) {
        clearTimeout(timeout);
        timeout = setTimeout(() => fn.apply(this, args), delay);
    };
}

// ========================================
// UI 组件
// ========================================

/**
 * Toast 通知系统
 */
const Toast = {
    container: document.getElementById('toastContainer'),

    show(message, type = 'info', title = '') {
        const icons = {
            success: '✅',
            error: '❌',
            warning: '⚠️',
            info: 'ℹ️'
        };

        const toast = document.createElement('div');
        toast.className = `toast ${type}`;
        toast.innerHTML = `
            <span class="toast-icon">${icons[type]}</span>
            <div class="toast-content">
                ${title ? `<div class="toast-title">${escapeHtml(title)}</div>` : ''}
                <div class="toast-message">${escapeHtml(message)}</div>
            </div>
            <button class="toast-close" onclick="this.parentElement.remove()">×</button>
        `;

        this.container.appendChild(toast);

        // 自动移除
        setTimeout(() => {
            toast.style.opacity = '0';
            toast.style.transform = 'translateX(100%)';
            setTimeout(() => toast.remove(), 300);
        }, 4000);
    }
};

/**
 * 加载状态管理
 */
const Loading = {
    overlay: document.getElementById('loadingOverlay'),

    show() {
        this.overlay.classList.add('active');
        state.isLoading = true;
    },

    hide() {
        this.overlay.classList.remove('active');
        state.isLoading = false;
    }
};

/**
 * 确认对话框
 */
const ConfirmDialog = {
    overlay: document.getElementById('confirmModal'),
    titleEl: document.getElementById('confirmTitle'),
    messageEl: document.getElementById('confirmMessage'),
    okBtn: document.getElementById('confirmOk'),
    cancelBtn: document.getElementById('confirmCancel'),
    resolve: null,

    init() {
        this.okBtn.addEventListener('click', () => {
            this.overlay.classList.remove('active');
            if (this.resolve) this.resolve(true);
        });

        this.cancelBtn.addEventListener('click', () => {
            this.overlay.classList.remove('active');
            if (this.resolve) this.resolve(false);
        });

        this.overlay.addEventListener('click', (e) => {
            if (e.target === this.overlay) {
                this.overlay.classList.remove('active');
                if (this.resolve) this.resolve(false);
            }
        });
    },

    show(title, message) {
        this.titleEl.textContent = title;
        this.messageEl.textContent = message;
        this.overlay.classList.add('active');

        return new Promise((resolve) => {
            this.resolve = resolve;
        });
    }
};

// ========================================
// 页面渲染函数
// ========================================

const Pages = {
    /**
     * 仪表盘
     */
    async dashboard() {
        try {
            const [statsRes, recentRes] = await Promise.all([
                api('GET', '/api/stats'),
                api('GET', '/api/recent')
            ]);

            if (statsRes.status !== 'ok') {
                return `<div class="result-box error">加载统计数据失败</div>`;
            }

            const stats = statsRes.data;
            const recent = recentRes.data || {};

            // 分类标签
            const categoryTags = Object.entries(stats.category_counts || {})
                .filter(([_, count]) => count > 0)
                .map(([cat, count]) =>
                    `<span class="tag tag-primary">📁 ${escapeHtml(cat)}: ${count}</span>`
                ).join('');

            // 最近知识
            const knowledgeList = (recent.knowledge || []).map(item => `
                <div class="item-card" onclick="navigateTo('knowledge')">
                    <div class="item-title">${escapeHtml(item.title)}</div>
                    <div class="item-meta">📂 ${escapeHtml(item.category)}</div>
                </div>
            `).join('') || `
                <div class="empty-state">
                    <div class="empty-state-icon">📭</div>
                    <div class="empty-state-title">暂无知识</div>
                </div>
            `;

            // 最近记录
            const recordsList = (recent.records || []).map(item => `
                <div class="item-card">
                    <div class="item-title">${escapeHtml(item.question?.slice(0, 80) || '')}</div>
                    <div class="item-meta">🕐 ${(item.created_at || '').slice(0, 10)} · 📂 ${escapeHtml(item.category || '')}</div>
                </div>
            `).join('') || `
                <div class="empty-state">
                    <div class="empty-state-icon">📊</div>
                    <div class="empty-state-title">暂无记录</div>
                </div>
            `;

            return `
                <div class="page-header">
                    <h2>📊 仪表盘</h2>
                    <p>系统概览与快捷操作</p>
                </div>

                <!-- 统计卡片 -->
                <div class="stats-grid">
                    <div class="stat-card">
                        <div class="stat-value">${stats.knowledge_total || 0}</div>
                        <div class="stat-label">知识条目</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">${stats.categories || 0}</div>
                        <div class="stat-label">分类</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">${stats.records_total || 0}</div>
                        <div class="stat-label">问答记录</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">${stats.daily_new || 0}</div>
                        <div class="stat-label">今日新增</div>
                    </div>
                </div>

                <!-- 分类标签 -->
                <div style="margin-bottom: 20px;">${categoryTags}</div>

                <!-- 快捷操作 -->
                <div class="quick-actions">
                    <div class="quick-action" onclick="navigateTo('import')">
                        <span class="quick-action-icon">📥</span>
                        <span class="quick-action-label">导入知识</span>
                    </div>
                    <div class="quick-action" onclick="navigateTo('knowledge')">
                        <span class="quick-action-icon">📚</span>
                        <span class="quick-action-label">浏览知识库</span>
                    </div>
                    <div class="quick-action" onclick="navigateTo('interview')">
                        <span class="quick-action-icon">🎯</span>
                        <span class="quick-action-label">模拟面试</span>
                    </div>
                    <div class="quick-action" onclick="navigateTo('chat')">
                        <span class="quick-action-icon">💬</span>
                        <span class="quick-action-label">智能问答</span>
                    </div>
                </div>

                <!-- 两列布局 -->
                <div class="two-column">
                    <div class="card">
                        <div class="card-header">
                            <h3>📄 最近知识</h3>
                        </div>
                        <div class="card-body">
                            <div class="item-list">${knowledgeList}</div>
                        </div>
                    </div>
                    <div class="card">
                        <div class="card-header">
                            <h3>📊 最近记录</h3>
                        </div>
                        <div class="card-body">
                            <div class="item-list">${recordsList}</div>
                        </div>
                    </div>
                </div>
            `;
        } catch (error) {
            return `<div class="result-box error">加载失败: ${escapeHtml(error.message)}</div>`;
        }
    },

    /**
     * 导入知识
     */
    async import() {
        // 获取分类列表
        const catsRes = await api('GET', '/api/categories');
        const categories = catsRes.data || {}; // now dict: {main_cat: [sub_cats]}

        setTimeout(() => {
            this.initImportPage();
        }, 0);

        return `
            <div class="page-header">
                <h2>📥 导入知识</h2>
                <p>支持文件上传、文本粘贴和网页链接导入</p>
            </div>

            <div class="card">
                <div class="card-body">
                    <div class="tabs">
                        <button class="tab active" data-tab="file">📄 文件上传</button>
                        <button class="tab" data-tab="text">✏️ 粘贴文本</button>
                        <button class="tab" data-tab="url">🌐 网页链接</button>
                    </div>

                    <!-- 文件上传 -->
                    <div class="tab-content active" id="tab-file">
                        <div class="upload-zone" id="uploadZone">
                            <div class="upload-zone-icon">📁</div>
                            <div class="upload-zone-text"><strong>点击上传</strong> 或拖拽文件到此处</div>
                            <div class="upload-zone-hint">支持 PDF · Word · Excel · PPT · TXT · MD · 图片 · 音频</div>
                        </div>
                        <input type="file" id="fileInput" class="upload-input" multiple
                            accept=".pdf,.docx,.doc,.xlsx,.pptx,.txt,.md,.csv,.png,.jpg,.jpeg,.gif,.bmp,.webp,.mp3,.wav,.m4a">
                        <div id="fileList"></div>
                        <div id="fileResult"></div>
                    </div>

                    <!-- 文本导入 -->
                    <div class="tab-content" id="tab-text">
                        <div class="form-group">
                            <label>内容</label>
                            <textarea id="textContent" rows="8" placeholder="粘贴或输入文本内容..."></textarea>
                        </div>
                        <div class="form-row">
                            <div>
                                <label>标题（可选）</label>
                                <input type="text" id="textTitle" placeholder="为这段内容起个标题">
                            </div>
                            <div style="flex: 0 0 auto;">
                                <button class="btn btn-primary btn-lg" id="importTextBtn">
                                    📥 导入文本
                                </button>
                            </div>
                        </div>
                        <div id="textResult"></div>
                    </div>

                    <!-- URL 导入 -->
                    <div class="tab-content" id="tab-url">
                        <div class="form-row">
                            <div>
                                <label>网址</label>
                                <input type="url" id="urlInput" placeholder="https://example.com">
                            </div>
                            <div style="flex: 0 0 auto;">
                                <button class="btn btn-primary btn-lg" id="importUrlBtn">
                                    🌐 导入网页
                                </button>
                            </div>
                        </div>
                        <div style="margin: 8px 0;">
                            <label style="font-weight: normal; cursor: pointer;">
                                <input type="checkbox" id="depthCheck" style="width: auto; margin-right: 6px;">
                                深度抓取（SPA 站点全部章节）
                            </label>
                        </div>
                        <div id="urlResult"></div>
                    </div>
                </div>
            </div>
        `;
    },

    initImportPage() {
        // 恢复之前导入的结果（跨页面保留）
        if (window._importResults && window._importResults.length > 0) {
            const resultDiv = document.getElementById('fileResult');
            for (const r of window._importResults) {
                resultDiv.innerHTML += `<div class="result-box success" style="margin-top:8px;">
                    <strong>${escapeHtml(r.title || '')}:</strong> ${escapeHtml(r.message || '')}
                </div>`;
            }
            window._importResults = [];
        }

        // Tab 切换
        document.querySelectorAll('.tab').forEach(tab => {
            tab.addEventListener('click', () => {
                document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
                document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
                tab.classList.add('active');
                document.getElementById(`tab-${tab.dataset.tab}`).classList.add('active');
            });
        });

        // 文件上传
        const uploadZone = document.getElementById('uploadZone');
        const fileInput = document.getElementById('fileInput');

        uploadZone.addEventListener('click', () => fileInput.click());

        uploadZone.addEventListener('dragover', (e) => {
            e.preventDefault();
            uploadZone.classList.add('dragover');
        });

        uploadZone.addEventListener('dragleave', () => {
            uploadZone.classList.remove('dragover');
        });

        uploadZone.addEventListener('drop', (e) => {
            e.preventDefault();
            uploadZone.classList.remove('dragover');
            if (e.dataTransfer.files.length) {
                this.handleFiles(e.dataTransfer.files);
            }
        });

        fileInput.addEventListener('change', () => {
            if (fileInput.files.length) {
                this.handleFiles(fileInput.files);
            }
        });

        // 文本导入
        document.getElementById('importTextBtn').addEventListener('click', async () => {
            const content = document.getElementById('textContent').value.trim();
            const title = document.getElementById('textTitle').value.trim();
            const resultDiv = document.getElementById('textResult');

            if (!content) {
                resultDiv.innerHTML = '<div class="result-box error">请输入内容</div>';
                return;
            }

            resultDiv.innerHTML = '<div class="result-box info"><span class="spinner-sm"></span> 正在导入...</div>';

            try {
                const res = await api('POST', '/api/knowledge/import-text', { text: content, title });
                resultDiv.innerHTML = `<div class="result-box ${res.status === 'ok' ? 'success' : 'error'}">${escapeHtml(res.data?.result || res.msg)}</div>`;
                if (res.status === 'ok') {
                    document.getElementById('textContent').value = '';
                    document.getElementById('textTitle').value = '';
                }
            } catch (error) {
                resultDiv.innerHTML = `<div class="result-box error">导入失败: ${escapeHtml(error.message)}</div>`;
            }
        });

        // URL 导入（SSE 流式进度）
        document.getElementById('importUrlBtn').addEventListener('click', async () => {
            const url = document.getElementById('urlInput').value.trim();
            const resultDiv = document.getElementById('urlResult');
            const depth = document.getElementById('depthCheck').checked ? 'full' : 'single';

            if (!url) {
                resultDiv.innerHTML = '<div class="result-box error">请输入网址</div>';
                return;
            }

            resultDiv.innerHTML = `<div class="result-box info">
                <div style="display:flex;justify-content:space-between;margin-bottom:4px;">
                    <strong>${escapeHtml(url.substring(0, 60))}...</strong>
                    <span class="progress-msg" style="font-size:0.85em;color:var(--text-tertiary);">准备中...</span>
                </div>
                <div style="background:var(--border-color);border-radius:4px;height:6px;overflow:hidden;">
                    <div class="progress-fill" style="background:var(--primary);height:100%;width:0%;transition:width 0.3s;"></div>
                </div>
            </div>`;

            try {
                const resp = await fetch('/api/knowledge/import-url', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
                    body: new URLSearchParams({ url, depth })
                });
                if (!resp.ok) throw new Error(`HTTP ${resp.status}`);

                const reader = resp.body.getReader();
                const decoder = new TextDecoder();
                let buffer = '';

                const self = this;
                function processChunk() {
                    reader.read().then(({ done, value }) => {
                        if (done) {
                            if (resultDiv.querySelector('.progress-fill')) {
                                resultDiv.innerHTML = '<div class="result-box error">导入异常结束，请重试</div>';
                            }
                            return;
                        }
                        buffer += decoder.decode(value, { stream: true });
                        const lines = buffer.split('\n');
                        buffer = lines.pop() || '';

                        for (const line of lines) {
                            if (line.startsWith('event: ')) continue;
                            if (!line.startsWith('data: ')) continue;
                            try {
                                const data = JSON.parse(line.substring(6));
                                if (data.progress !== undefined) {
                                    const bar = resultDiv.querySelector('.progress-fill');
                                    const msg = resultDiv.querySelector('.progress-msg');
                                    if (bar) bar.style.width = data.progress + '%';
                                    if (msg) msg.textContent = data.message || '';
                                } else if (data.message && data.doc_id) {
                                    resultDiv.innerHTML = `<div class="result-box success">${escapeHtml(data.message)}</div>`;
                                    document.getElementById('urlInput').value = '';
                                    document.getElementById('depthCheck').checked = false;
                                    if (!window._importResults) window._importResults = [];
                                    window._importResults.push(data);
                                    return;
                                } else if (data.message) {
                                    resultDiv.innerHTML = `<div class="result-box error">${escapeHtml(data.message)}</div>`;
                                    return;
                                }
                            } catch(e) {}
                        }
                        processChunk();
                    });
                }
                processChunk();
            } catch (error) {
                resultDiv.innerHTML = `<div class="result-box error">导入失败: ${escapeHtml(error.message)}</div>`;
            }
        });
    },

    async handleFiles(files) {
        const fileList = document.getElementById('fileList');
        const resultDiv = document.getElementById('fileResult');

        fileList.innerHTML = `<div class="result-box info">已选择 ${files.length} 个文件，开始导入...</div>`;
        resultDiv.innerHTML = '';

        // 全局进度状态（跨页面保留）
        if (!window._importProgress) window._importProgress = {};
        if (!window._importResults) window._importResults = [];

        for (const file of files) {
            const fileKey = file.name + '_' + Date.now();
            window._importProgress[fileKey] = { name: file.name, phase: 'upload', progress: 0, message: '正在上传...' };

            // 创建进度条
            const barId = 'progress_' + fileKey.replace(/[^a-zA-Z0-9]/g, '_');
            resultDiv.innerHTML += `
                <div class="result-box info" id="${barId}" style="margin-top:8px;">
                    <div style="display:flex;justify-content:space-between;margin-bottom:4px;">
                        <strong>${escapeHtml(file.name)}</strong>
                        <span class="progress-msg" style="font-size:0.85em;color:var(--text-tertiary);">准备中...</span>
                    </div>
                    <div style="background:var(--border-color);border-radius:4px;height:6px;overflow:hidden;">
                        <div class="progress-fill" style="background:var(--primary);height:100%;width:0%;transition:width 0.3s;"></div>
                    </div>
                </div>`;

            const formData = new FormData();
            formData.append('file', file);

            try {
                const resp = await fetch('/api/knowledge/import-file', { method: 'POST', body: formData });
                if (!resp.ok) throw new Error(`HTTP ${resp.status}`);

                const reader = resp.body.getReader();
                const decoder = new TextDecoder();
                let buffer = '';

                const bar = document.getElementById(barId);
                function processFileChunk() {
                    reader.read().then(({ done, value }) => {
                        if (done) return;
                    buffer += decoder.decode(value, { stream: true });
                    const lines = buffer.split('\n');
                    buffer = lines.pop() || '';

                    for (const line of lines) {
                        if (line.startsWith('event: ')) continue;
                        if (!line.startsWith('data: ')) continue;
                        try {
                            const data = JSON.parse(line.substring(6));
                            if (data.progress !== undefined) {
                                window._importProgress[fileKey] = { name: file.name, phase: data.phase, progress: data.progress, message: data.message };
                                const b = document.getElementById(barId);
                                if (b && b.isConnected) {
                                    b.querySelector('.progress-fill').style.width = data.progress + '%';
                                    b.querySelector('.progress-msg').textContent = data.message || '';
                                }
                            } else if (data.message) {
                                if (data.doc_id) {
                                    window._importResults.push(data);
                                    const b = document.getElementById(barId);
                                    if (b && b.isConnected) {
                                        b.className = 'result-box success';
                                        b.innerHTML = `<strong>${escapeHtml(file.name)}:</strong> ${escapeHtml(data.message)}`;
                                    }
                                } else {
                                    const b = document.getElementById(barId);
                                    if (b && b.isConnected) {
                                        b.className = 'result-box error';
                                        b.innerHTML = `<strong>${escapeHtml(file.name)}:</strong> ${escapeHtml(data.message)}`;
                                    }
                                }
                            }
                        } catch(e) {}
                    }
                    processFileChunk();
                });
            }
            processFileChunk();
            } catch (error) {
                const bar = document.getElementById(barId);
                if (bar && bar.isConnected) {
                    bar.className = 'result-box error';
                    bar.innerHTML = `<strong>${escapeHtml(file.name)}:</strong> ${escapeHtml(error.message)}`;
                }
            }
        }

        fileList.innerHTML = '';
        delete window._importProgress;
    },

    /**
     * 知识库
     */
    async knowledge() {
        const [catsRes, itemsRes] = await Promise.all([
            api('GET', '/api/categories'),
            api('GET', '/api/knowledge')
        ]);

        const categories = catsRes.data || {}; // now dict: {main_cat: [sub_cats]}
        const items = itemsRes.data || [];

        setTimeout(() => {
            this.initKnowledgePage(categories);
        }, 0);

        return `
            <div class="page-header">
                <h2>📚 知识库</h2>
                <p>浏览、搜索和管理知识条目</p>
            </div>

            <div class="card">
                <div class="card-body">
                    <div class="form-row">
                        <div style="flex: 0 0 200px;">
                            <label>主类</label>
                            <select id="knowledgeCategory">
                                <option value="">全部主类</option>
                                ${Object.keys(categories).map(c => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join('')}
                            </select>
                        </div>
                        <div style="flex: 0 0 180px;">
                            <label>子类</label>
                            <select id="knowledgeSubCategory">
                                <option value="">全部子类</option>
                            </select>
                        </div>
                        <div style="flex: 2;">
                            <label>搜索</label>
                            <input type="text" id="knowledgeSearch" placeholder="🔍 搜索知识标题或内容...">
                        </div>
                        <div style="flex: 0 0 auto;">
                            <label>&nbsp;</label>
                            <button class="btn btn-primary" id="knowledgeSearchBtn">搜索</button>
                        </div>
                    </div>

                    <div id="knowledgeList">
                        ${this.renderKnowledgeList(items)}
                    </div>
                </div>
            </div>
        `;
    },

    initKnowledgePage(categories) {
        const self = this;
        // 暴露给 inline onclick 的全局方法
        window._kbShowDetail = (id) => self.showDetail(id);
        window._kbDelete = (id) => self.deleteItem(id);
        window._kbRename = (id, title) => self.startRename(id, title);
        window._kbDoRename = (id, title) => self.doRename(id, title);

        const categorySelect = document.getElementById('knowledgeCategory');
        const subCategorySelect = document.getElementById('knowledgeSubCategory');
        const searchInput = document.getElementById('knowledgeSearch');
        const searchBtn = document.getElementById('knowledgeSearchBtn');
        const listDiv = document.getElementById('knowledgeList');

        // 联动：主类变化时更新子类选项
        categorySelect.addEventListener('change', () => {
            const mainCat = categorySelect.value;
            subCategorySelect.innerHTML = '<option value="">全部子类</option>';
            if (mainCat && categories[mainCat]) {
                categories[mainCat].forEach(sub => {
                    subCategorySelect.innerHTML += `<option value="${escapeHtml(sub)}">${escapeHtml(sub)}</option>`;
                });
            }
            doSearch();
        });
        subCategorySelect.addEventListener('change', doSearch);

        const doSearch = async () => {
            const category = categorySelect.value;
            const subCategory = subCategorySelect.value;
            const search = searchInput.value.trim();

            let url = '/api/knowledge';
            const params = [];
            if (category) params.push(`category=${encodeURIComponent(category)}`);
            if (subCategory) params.push(`sub_category=${encodeURIComponent(subCategory)}`);
            if (search) params.push(`search=${encodeURIComponent(search)}`);
            if (params.length) url += '?' + params.join('&');

            try {
                const res = await api('GET', url);
                listDiv.innerHTML = self.renderKnowledgeList(res.data || []);
            } catch (error) {
                listDiv.innerHTML = `<div class="result-box error">搜索失败: ${escapeHtml(error.message)}</div>`;
            }
        };

        searchBtn.addEventListener('click', doSearch);
        searchInput.addEventListener('keypress', (e) => {
            if (e.key === 'Enter') doSearch();
        });
    },

    // ── 详情模态框 ──

    async showDetail(docId) {
        const res = await api('GET', `/api/knowledge/${docId}`);
        const doc = res.data;
        if (!doc) return;

        const overlay = document.createElement('div');
        overlay.className = 'modal-overlay active';
        overlay.innerHTML = `
            <div class="modal" style="max-width: 800px; max-height: 85vh; overflow-y: auto; width: 95%;">
                <div style="display: flex; justify-content: space-between; align-items: start; margin-bottom: 16px;">
                    <h3 style="margin: 0;">${escapeHtml(doc.title)}</h3>
                    <button class="btn btn-sm" id="closeDetail">✕</button>
                </div>
                <div class="item-meta" style="margin-bottom: 12px;">
                    📂 ${escapeHtml(doc.category)} · 🆔 ${escapeHtml(doc.id)} · 🕒 ${escapeHtml(doc.created_at || '')}
                </div>
                <div style="background: var(--bg); padding: 12px; border-radius: 8px; margin-bottom: 16px;">
                    <strong>摘要</strong>
                    <p style="margin: 4px 0 0;">${escapeHtml(doc.summary || '无')}</p>
                </div>
                <div style="white-space: pre-wrap; line-height: 1.7;">${escapeHtml(doc.content || '无内容')}</div>
            </div>
        `;
        document.body.appendChild(overlay);

        const closeModal = () => {
            overlay.classList.remove('active');
            setTimeout(() => overlay.remove(), 200);
        };
        overlay.addEventListener('click', (e) => {
            if (e.target === overlay) closeModal();
        });
        overlay.querySelector('#closeDetail').addEventListener('click', closeModal);
    },

// ── 删除 ──

    async deleteItem(docId) {
        if (!confirm('确定要删除这条知识吗？此操作不可撤销。')) return;
        const res = await api('DELETE', `/api/knowledge/${docId}`);
        if (res.status === 'ok') {
            document.getElementById('knowledgeSearchBtn').click();
        }
    },

    // ── 重命名 ──

    startRename(docId, oldTitle) {
        const newTitle = prompt('请输入新标题：', oldTitle);
        if (!newTitle || newTitle.trim() === oldTitle || !newTitle.trim()) return;
        this.doRename(docId, newTitle.trim());
    },

    async doRename(docId, newTitle) {
        const res = await api('PUT', `/api/knowledge/${docId}`, { title: newTitle });
        if (res.status === 'ok') {
            document.getElementById('knowledgeSearchBtn').click();
        }
    },

    renderKnowledgeList(items) {
        if (!items || items.length === 0) {
            return `
                <div class="empty-state">
                    <div class="empty-state-icon">📚</div>
                    <div class="empty-state-title">知识库为空</div>
                    <div class="empty-state-desc">点击"导入知识"添加您的第一条知识</div>
                </div>
            `;
        }

        return `
            <div class="item-list">
                ${items.map(item => `
                    <div class="item-card" style="display: flex; justify-content: space-between; align-items: center;">
                        <div style="flex: 1; cursor: pointer; min-width: 0;" onclick="window._kbShowDetail('${escapeHtml(item.id)}')">
                            <div class="item-title">${escapeHtml(item.title)}</div>
                            ${item.summary ? `<div class="item-summary" style="color:var(--text-tertiary);font-size:0.85em;line-height:1.5;margin-top:4px;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;">${escapeHtml(item.summary)}</div>` : ''}
                            <div class="item-meta">
                                📂 ${escapeHtml(item.category)}${item.sub_category ? ' > ' + escapeHtml(item.sub_category) : ''} · 🆔 ${escapeHtml(item.id)} · 🕒 ${escapeHtml((item.created_at || '').substring(0, 10))}
                            </div>
                        </div>
                        <div style="display: flex; gap: 6px; flex-shrink: 0; margin-left: 12px;">
                            <button class="btn btn-sm" title="重命名"
                                onclick="event.stopPropagation(); window._kbRename('${escapeHtml(item.id)}', '${escapeHtml(item.title).replace(/'/g, "\\'")}')">
                                ✏️
                            </button>
                            <button class="btn btn-sm btn-danger" title="删除"
                                onclick="event.stopPropagation(); window._kbDelete('${escapeHtml(item.id)}')">
                                🗑️
                            </button>
                        </div>
                    </div>
                `).join('')}
            </div>
        `;
    },

    /**
     * 模拟面试
     */
    async interview() {
        const catsRes = await api('GET', '/api/categories');
        const categories = catsRes.data || {};

        setTimeout(() => {
            this.initInterviewPage(categories);
        }, 0);

        return `
            <div class="page-header">
                <h2>🎯 模拟面试</h2>
                <p>选择知识领域，AI 模拟面试官出题并评估回答</p>
            </div>

            <div class="card">
                <div class="card-body">
                    <div class="tabs">
                        <button class="tab active" data-tab="batch">📋 批量出题</button>
                        <button class="tab" data-tab="interactive">💬 交互模式</button>
                        <button class="tab" data-tab="project-grilling">🔥 项目拷打</button>
                    </div>

                    <!-- 批量出题 -->
                    <div class="tab-content active" id="tab-batch">
                        <div class="form-row">
                            <div>
                                <label>主类</label>
                                <select id="batchMainCategory">
                                    <option value="">选择主类</option>
                                    ${Object.keys(categories).map(c => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join('')}
                                </select>
                            </div>
                            <div>
                                <label>子类</label>
                                <select id="batchSubCategory">
                                    <option value="">全部子类</option>
                                </select>
                            </div>
                            <div>
                                <label>难度</label>
                                <select id="batchDifficulty">
                                    <option>简单</option>
                                    <option selected>中等</option>
                                    <option>困难</option>
                                </select>
                            </div>
                            <div>
                                <label>题目数量</label>
                                <input type="number" id="batchNum" value="5" min="1" max="10">
                            </div>
                        </div>
                        <div style="margin-bottom:12px;">
                            <label style="margin-bottom:4px;">题型偏好（可多选，不选则均匀分布）</label>
                            <div style="display:flex;gap:8px;flex-wrap:wrap;font-size:0.9em;">
                                <label style="display:flex;align-items:center;gap:4px;cursor:pointer;">
                                    <input type="checkbox" class="batch-qtype" value="概念辨析"> 概念辨析
                                </label>
                                <label style="display:flex;align-items:center;gap:4px;cursor:pointer;">
                                    <input type="checkbox" class="batch-qtype" value="原理深挖"> 原理深挖
                                </label>
                                <label style="display:flex;align-items:center;gap:4px;cursor:pointer;">
                                    <input type="checkbox" class="batch-qtype" value="工程实践"> 工程实践
                                </label>
                                <label style="display:flex;align-items:center;gap:4px;cursor:pointer;">
                                    <input type="checkbox" class="batch-qtype" value="方案设计"> 方案设计
                                </label>
                                <label style="display:flex;align-items:center;gap:4px;cursor:pointer;">
                                    <input type="checkbox" class="batch-qtype" value="开放讨论"> 开放讨论
                                </label>
                            </div>
                        </div>
                        <div style="display:flex;gap:8px;align-items:center;">
                            <button class="btn btn-primary btn-lg" id="generateBatchBtn">
                                🎯 生成面试题
                            </button>
                            <button class="btn btn-secondary btn-sm" id="clearBatchBtn" style="display:none;">
                                🗑️ 清空题目
                            </button>
                        </div>
                        <div id="batchResult"></div>
                    </div>

                    <!-- 交互模式 -->
                    <div class="tab-content" id="tab-interactive">
                        <div class="form-row">
                            <div>
                                <label>主类</label>
                                <select id="interactiveMainCategory">
                                    <option value="">选择主类</option>
                                    ${Object.keys(categories).map(c => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join('')}
                                </select>
                            </div>
                            <div>
                                <label>子类</label>
                                <select id="interactiveSubCategory">
                                    <option value="">全部子类</option>
                                </select>
                            </div>
                            <div>
                                <label>难度</label>
                                <select id="interactiveDifficulty">
                                    <option>简单</option>
                                    <option selected>中等</option>
                                    <option>困难</option>
                                </select>
                            </div>
                        </div>
                        <button class="btn btn-secondary" id="getQuestionBtn">🎯 出题</button>
                        <div id="questionArea" style="margin-top: 16px;"></div>
                        <div class="form-group" style="margin-top: 16px;">
                            <label>你的回答</label>
                            <textarea id="answerInput" rows="5" placeholder="仔细思考后输入回答..."></textarea>
                        </div>
                        <button class="btn btn-primary" id="submitAnswerBtn">📝 提交回答</button>
                        <div id="evaluationResult"></div>
                    </div>

                    <!-- 项目拷打 -->
                    <div class="tab-content" id="tab-project-grilling">
                        <p style="color:var(--text-secondary);margin-bottom:16px;">
                            上传项目文件夹或输入 GitHub 仓库地址，AI 将分析项目并生成简历描述和面试提问。
                        </p>

                        <div style="display:flex;gap:8px;margin-bottom:16px;">
                            <button class="btn btn-secondary btn-sm project-source-btn active" data-source="folder">📁 上传文件夹</button>
                            <button class="btn btn-secondary btn-sm project-source-btn" data-source="github">🌐 GitHub 仓库</button>
                        </div>

                        <div id="project-folder-section">
                            <div class="upload-zone" id="projectUploadZone">
                                <div class="upload-zone-icon">📁</div>
                                <div class="upload-zone-text"><strong>点击选择</strong> 或拖拽整个项目文件夹到此区域</div>
                                <div class="upload-zone-hint">支持任意项目类型 · 自动识别技术栈</div>
                            </div>
                            <input type="file" id="projectFolderInput" style="display:none;" webkitdirectory multiple>
                            <div id="projectFileList"></div>
                        </div>

                        <div id="project-github-section" style="display:none;">
                            <div class="form-row">
                                <div style="flex:1;">
                                    <label>GitHub 仓库地址</label>
                                    <input type="url" id="projectGithubUrl" placeholder="https://github.com/username/repository">
                                </div>
                                <div style="flex:0 0 auto;align-self:flex-end;">
                                    <button class="btn btn-primary" id="projectAnalyzeGithubBtn">🔍 分析仓库</button>
                                </div>
                            </div>
                        </div>

                        <div id="projectAnalysisResult"></div>

                        <div id="projectActions" style="display:none;margin-top:16px;">
                            <div style="margin-bottom:12px;">
                                <label>生成偏好（可选）</label>
                                <input type="text" id="projectResumeRequirements" placeholder="如：突出性能优化、面向金融行业、强调团队协作...">
                            </div>
                            <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
                                <button class="btn btn-primary btn-lg" id="projectGenerateResumeBtn">📝 生成简历描述</button>
                                <button class="btn btn-primary btn-lg" id="projectGenerateInterviewBtn">🎯 生成面试提问</button>
                                <button class="btn btn-secondary btn-sm" id="projectClearBtn" style="display:none;">🗑️ 清空</button>
                            </div>
                        </div>

                        <div id="projectGenResult"></div>
                    </div>
                </div>
            </div>
        `;
    },

    initInterviewPage(categories) {
        const self = this;
        // Global helper for save-to-records button
        window._saveRecord = async (question, answer, category, subCategory, qType, difficulty, source) => {
            const res = await api('POST', '/api/records', { question, answer, category, sub_category: subCategory, q_type: qType, difficulty, source });
            if (res.status === 'ok') {
                Toast.show('已加入记录', 'success');
            }
        };

        // Save question card by index (data stored in _cardData to avoid truncation)
        window._cardData = {};
        window._saveQuestionCard = async (idx) => {
            const q = window._cardData[idx];
            if (!q) { Toast.show('题目数据丢失，请重新生成', 'error'); return; }
            const ref = q.reference_answer || {};
            const answer = ref.excellent || ref.good || ref.pass || '';
            await window._saveRecord(q.question, answer, q.category, q.sub_category || '', q.type, q.difficulty, (q.source_titles || []).join(','));
        };

        // Tab switching
        document.querySelectorAll('.tab').forEach(tab => {
            tab.addEventListener('click', () => {
                document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
                document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
                tab.classList.add('active');
                document.getElementById('tab-' + tab.dataset.tab).classList.add('active');
            });
        });

        // Category linkage for batch mode
        const batchMain = document.getElementById('batchMainCategory');
        const batchSub = document.getElementById('batchSubCategory');
        batchMain.addEventListener('change', () => {
            batchSub.innerHTML = '<option value="">全部子类</option>';
            const subs = categories[batchMain.value] || [];
            subs.forEach(s => { batchSub.innerHTML += `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`; });
        });

        // Category linkage for interactive mode
        const intMain = document.getElementById('interactiveMainCategory');
        const intSub = document.getElementById('interactiveSubCategory');
        intMain.addEventListener('change', () => {
            intSub.innerHTML = '<option value="">全部子类</option>';
            const subs = categories[intMain.value] || [];
            subs.forEach(s => { intSub.innerHTML += `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`; });
        });

        // ── 恢复之前生成的题目卡片 ──
        const batchResult = document.getElementById('batchResult');
        function restoreBatchCards() {
            const div = document.getElementById('batchResult');
            if (!div) return;
            if (window._batchGenerating) {
                // 还在生成中：显示进度 + 已生成的卡片
                div.innerHTML = `<div class="stream-loader result-box info"><span class="spinner-sm"></span><span class="loading-text">${window._batchLoadingMsg || '正在生成面试题...'}</span></div>`;
                if (window._batchCards && window._batchCards.length > 0) {
                    div.innerHTML += window._batchCards.join('');
                }
                document.getElementById('clearBatchBtn').style.display = '';
            } else if (window._batchCards && window._batchCards.length > 0) {
                div.innerHTML = window._batchCards.join('');
                document.getElementById('clearBatchBtn').style.display = '';
                window._cardData = Object.assign({}, window._batchCardData || {});
            }
        }
        restoreBatchCards();

        // ── 清空按钮 ──
        document.getElementById('clearBatchBtn').addEventListener('click', () => {
            window._batchCards = [];
            window._batchCardData = {};
            window._cardData = {};
            window._batchGenerating = false;
            batchResult.innerHTML = '';
            document.getElementById('clearBatchBtn').style.display = 'none';
        });

        // ── 批量出题 SSE ──
        document.getElementById('generateBatchBtn').addEventListener('click', () => {
            const category = batchMain.value;
            const subCategory = batchSub.value;
            const difficulty = document.getElementById('batchDifficulty').value;
            const num = parseInt(document.getElementById('batchNum').value);

            if (!category) { batchResult.innerHTML = '<div class="result-box error">请选择主类</div>'; return; }

            // 已有题目数量，新题目顺延索引
            const existingCount = window._batchCards ? window._batchCards.length : 0;
            const startIndex = existingCount + 1;

            window._batchGenerating = true;
            window._batchLoadingMsg = '正在生成面试题...';
            if (!window._batchCards) window._batchCards = [];
            if (!window._batchCardData) window._batchCardData = {};

            let elapsed = 0;
            let loadingMsg = '正在生成面试题...';

            // 获取当前页面的 resultDiv 来创建 loader
            function getResultDiv() { return document.getElementById('batchResult'); }

            // 在已有内容上方插入 loader
            const div = getResultDiv();
            const loaderHTML = '<div class="stream-loader result-box info"><span class="spinner-sm"></span><span class="loading-text">正在生成面试题... (0s)</span></div>';
            if (div) {
                div.insertAdjacentHTML('afterbegin', loaderHTML);
            }

            const timerId = setInterval(() => {
                elapsed++;
                const div = getResultDiv();
                if (!div || !div.isConnected) return;
                const el = div.querySelector('.loading-text');
                if (el) el.textContent = `${loadingMsg} (${elapsed}s)`;
            }, 1000);

            // 读取题型偏好
            const qTypes = [];
            document.querySelectorAll('.batch-qtype:checked').forEach(cb => qTypes.push(cb.value));
            const qTypeStr = qTypes.length > 0 ? qTypes.join(',') : '';

            const formData = new URLSearchParams();
            formData.append('category', category);
            formData.append('sub_category', subCategory);
            formData.append('num', num);
            formData.append('difficulty', difficulty);
            formData.append('question_types', qTypeStr);

            fetch('/api/interview/generate/stream', { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: formData.toString() })
                .then(response => {
                    if (!response.ok) throw new Error(`HTTP ${response.status}`);
                    const reader = response.body.getReader();
                    const decoder = new TextDecoder();
                    let buffer = '';
                    let cardCount = 0;

                    function processChunk() {
                        reader.read().then(({ done, value }) => {
                            if (done) {
                                clearInterval(timerId);
                                window._batchGenerating = false;
                                // 移除 loader
                                const div = getResultDiv();
                                if (div && div.isConnected) {
                                    const loader = div.querySelector('.stream-loader');
                                    if (loader) loader.remove();
                                }
                                const clearBtn = document.getElementById('clearBatchBtn');
                                if (clearBtn) clearBtn.style.display = '';
                                return;
                            }
                            buffer += decoder.decode(value, { stream: true });
                            const lines = buffer.split('\n');
                            buffer = lines.pop() || '';

                            for (const line of lines) {
                                if (line.startsWith('event: ')) continue;
                                if (line.startsWith('data: ')) {
                                    try {
                                        const data = JSON.parse(line.substring(6));
                                        if (data.html) {
                                            const cardIdx = startIndex + cardCount;
                                            let cardHtml = data.html;
                                            cardHtml = cardHtml.replace(/第\d+题/, `第${cardIdx}题`);
                                            cardHtml = cardHtml.replace(/window\._saveQuestionCard\(\d+\)/, `window._saveQuestionCard(${cardIdx})`);

                                            if (data.question) {
                                                window._cardData[cardIdx] = data.question;
                                                window._batchCardData[cardIdx] = data.question;
                                            }

                                            // 插入到 loader 下方（最新题目在最上面）
                                            const div = getResultDiv();
                                            if (div && div.isConnected) {
                                                const loader = div.querySelector('.stream-loader');
                                                if (loader) {
                                                    loader.insertAdjacentHTML('afterend', cardHtml);
                                                } else {
                                                    div.insertAdjacentHTML('afterbegin', cardHtml);
                                                }
                                            }

                                            // 持久化（新题目在最前面）
                                            window._batchCards.unshift(cardHtml);

                                            cardCount++;
                                        } else if (data.message) {
                                            loadingMsg = data.message;
                                            window._batchLoadingMsg = data.message;
                                            elapsed = 0;
                                            const div = getResultDiv();
                                            if (div && div.isConnected) {
                                                let loader = div.querySelector('.stream-loader');
                                                if (!loader) {
                                                    loader = document.createElement('div');
                                                    loader.className = 'stream-loader result-box info';
                                                    loader.innerHTML = '<span class="spinner-sm"></span><span class="loading-text"></span>';
                                                    div.insertAdjacentElement('afterbegin', loader);
                                                }
                                                const el = loader.querySelector('.loading-text');
                                                if (el) el.textContent = `${loadingMsg} (0s)`;
                                            }
                                        }
                                    } catch(e) {}
                                }
                            }
                            processChunk();
                        });
                    }
                    processChunk();
                })
                .catch(err => { clearInterval(timerId); window._batchGenerating = false; const div = getResultDiv(); if (div && div.isConnected) div.innerHTML = `<div class="result-box error">生成失败: ${escapeHtml(err.message)}</div>`; });
        });

        // ── 交互模式 SSE ──
        document.getElementById('getQuestionBtn').addEventListener('click', () => {
            const category = intMain.value;
            const subCategory = intSub.value;
            const difficulty = document.getElementById('interactiveDifficulty').value;
            const qArea = document.getElementById('questionArea');
            const evalDiv = document.getElementById('evaluationResult');

            if (!category) { qArea.innerHTML = '<div class="result-box error">请选择主类</div>'; return; }

            // 激活连续面试模式
            window._interactiveActive = true;
            stopBtn.style.display = '';
            document.getElementById('submitAnswerBtn').textContent = '📝 提交回答（自动出下一题）';
            document.getElementById('getQuestionBtn').textContent = '🔄 换一题';

            let elapsed = 0;
            const timerId = setInterval(() => {
                elapsed++;
                const el = qArea.querySelector('.loading-text');
                if (el) el.textContent = `正在出题... (${elapsed}s)`;
            }, 1000);

            qArea.innerHTML = '<div class="result-box info"><span class="spinner-sm"></span><span class="loading-text">正在出题... (0s)</span></div>';
            evalDiv.innerHTML = '';

            const formData = new URLSearchParams();
            formData.append('category', category);
            formData.append('sub_category', subCategory);
            formData.append('difficulty', difficulty);

            fetch('/api/interview/interactive/stream', { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: formData.toString() })
                .then(response => {
                    if (!response.ok) throw new Error(`HTTP ${response.status}`);
                    const reader = response.body.getReader();
                    const decoder = new TextDecoder();
                    let buffer = '';
                    function read() {
                        reader.read().then(({ done, value }) => {
                            if (done) { clearInterval(timerId); return; }
                            buffer += decoder.decode(value, { stream: true });
                            const lines = buffer.split('\n');
                            buffer = lines.pop() || '';
                            for (const line of lines) {
                                if (line.startsWith('event: ')) continue;
                                if (line.startsWith('data: ')) {
                                    try {
                                        const data = JSON.parse(line.substring(6));
                                        if (data.html) {
                                            if (data.question) window._cardData[1] = data.question;
                                            qArea.innerHTML = data.html;
                                        }
                                    } catch(e) {}
                                }
                            }
                            read();
                        });
                    }
                    read();
                })
                .catch(err => {
                    clearInterval(timerId);
                    qArea.innerHTML = `<div class="result-box error">出题失败: ${escapeHtml(err.message)}</div>`;
                });
        });

        // ── 自动出题状态 ──
        window._interactiveActive = false;
        const stopBtn = document.createElement('button');
        stopBtn.className = 'btn btn-danger btn-sm';
        stopBtn.textContent = '⏹ 结束面试';
        stopBtn.style.display = 'none';
        stopBtn.style.marginLeft = '8px';
        document.getElementById('submitAnswerBtn').parentNode.appendChild(stopBtn);

        stopBtn.addEventListener('click', () => {
            window._interactiveActive = false;
            stopBtn.style.display = 'none';
            document.getElementById('submitAnswerBtn').textContent = '📝 提交回答';
            document.getElementById('getQuestionBtn').textContent = '💬 开始面试';
        });

        function triggerNextQuestion() {
            if (!window._interactiveActive) return;
            const qArea = document.getElementById('questionArea');
            // Show countdown hint
            const hint = document.createElement('div');
            hint.style.cssText = 'text-align:center;color:var(--text-tertiary);font-size:0.85em;margin-top:8px;';
            hint.textContent = '3 秒后自动出下一题...';
            qArea.appendChild(hint);

            let count = 3;
            const countId = setInterval(() => {
                count--;
                if (count <= 0) { clearInterval(countId); hint.remove(); document.getElementById('getQuestionBtn').click(); }
                else { hint.textContent = `${count} 秒后自动出下一题...`; }
            }, 1000);
        }

        // ── 提交评估 SSE ──
        document.getElementById('submitAnswerBtn').addEventListener('click', () => {
            const answer = document.getElementById('answerInput').value.trim();
            const evalDiv = document.getElementById('evaluationResult');
            if (!answer) { evalDiv.innerHTML = '<div class="result-box error">请输入回答</div>'; return; }

            let elapsed = 0;
            const timerId = setInterval(() => {
                elapsed++;
                const el = evalDiv.querySelector('.loading-text');
                if (el) el.textContent = `正在评估... (${elapsed}s)`;
            }, 1000);

            evalDiv.innerHTML = '<div class="result-box info"><span class="spinner-sm"></span><span class="loading-text">正在评估... (0s)</span></div>';

            const formData = new URLSearchParams();
            formData.append('answer', answer);

            fetch('/api/interview/evaluate/stream', { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: formData.toString() })
                .then(response => {
                    if (!response.ok) throw new Error(`HTTP ${response.status}`);
                    const reader = response.body.getReader();
                    const decoder = new TextDecoder();
                    let buffer = '';
                    function read() {
                        reader.read().then(({ done, value }) => {
                            if (done) {
                                clearInterval(timerId);
                                // 如果面试进行中，自动出下一题
                                if (window._interactiveActive) {
                                    triggerNextQuestion();
                                }
                                return;
                            }
                            buffer += decoder.decode(value, { stream: true });
                            const lines = buffer.split('\n');
                            buffer = lines.pop() || '';
                            for (const line of lines) {
                                if (line.startsWith('event: ')) continue;
                                if (line.startsWith('data: ')) {
                                    try {
                                        const data = JSON.parse(line.substring(6));
                                        if (data.html) evalDiv.innerHTML = data.html;
                                    } catch(e) {}
                                }
                            }
                            read();
                        });
                    }
                    read();
                })
                .catch(err => {
                    clearInterval(timerId);
                    evalDiv.innerHTML = `<div class="result-box error">评估失败: ${escapeHtml(err.message)}</div>`;
                });
        });

        this.initProjectGrilling();
    },

    initProjectGrilling() {
        // ── 源切换 ──
        document.querySelectorAll('.project-source-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                document.querySelectorAll('.project-source-btn').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
                document.getElementById('project-folder-section').style.display = btn.dataset.source === 'folder' ? '' : 'none';
                document.getElementById('project-github-section').style.display = btn.dataset.source === 'github' ? '' : 'none';
            });
        });

        // ── 文件夹上传 ──
        const uploadZone = document.getElementById('projectUploadZone');
        const folderInput = document.getElementById('projectFolderInput');
        const fileList = document.getElementById('projectFileList');

        uploadZone.addEventListener('click', () => folderInput.click());

        uploadZone.addEventListener('dragover', (e) => {
            e.preventDefault();
            uploadZone.classList.add('upload-zone-drag');
        });
        uploadZone.addEventListener('dragleave', () => {
            uploadZone.classList.remove('upload-zone-drag');
        });
        uploadZone.addEventListener('drop', (e) => {
            e.preventDefault();
            uploadZone.classList.remove('upload-zone-drag');
            const items = e.dataTransfer.items;
            if (items) {
                const files = [];
                const paths = [];
                const promises = [];
                for (let i = 0; i < items.length; i++) {
                    promises.push(traverseFileTree(items[i].webkitGetAsEntry(), '', files, paths));
                }
                Promise.all(promises).then(() => {
                    handleProjectFiles(files, paths);
                });
            }
        });

        folderInput.addEventListener('change', () => {
            const files = Array.from(folderInput.files);
            const paths = files.map(f => ({ name: f.name, path: f.webkitRelativePath || f.name }));
            fileList.innerHTML = `<div style="margin-top:8px;color:var(--text-secondary);font-size:0.9em;">已选择 ${files.length} 个文件</div>`;
            handleProjectFiles(files, paths);
        });

        async function traverseFileTree(entry, prefix, files, paths) {
            if (entry.isFile) {
                const file = await getFile(entry);
                files.push(file);
                paths.push({ name: entry.name, path: prefix + entry.name });
            } else if (entry.isDirectory) {
                const reader = entry.createReader();
                const entries = await readAllEntries(reader);
                for (const e of entries) {
                    await traverseFileTree(e, prefix + entry.name + '/', files, paths);
                }
            }
        }

        function getFile(entry) {
            return new Promise((resolve) => entry.file(resolve));
        }

        function readAllEntries(reader) {
            return new Promise((resolve) => {
                const all = [];
                function readBatch() {
                    reader.readEntries((entries) => {
                        if (entries.length === 0) resolve(all);
                        else { all.push(...entries); readBatch(); }
                    });
                }
                readBatch();
            });
        }

        async function handleProjectFiles(files, paths) {
            const resultDiv = document.getElementById('projectAnalysisResult');
            resultDiv.innerHTML = '<div class="result-box info"><span class="spinner-sm"></span> 正在分析项目...</div>';

            const formData = new FormData();
            for (const f of files) formData.append('files', f);
            formData.append('paths', JSON.stringify(paths));

            try {
                const resp = await fetch('/api/project/analyze-folder', { method: 'POST', body: formData });
                const data = await resp.json();
                if (data.status === 'ok') {
                    window._currentProjectId = data.data.project_id;
                    showAnalysisResult(data.data);
                } else {
                    resultDiv.innerHTML = `<div class="result-box error">${escapeHtml(data.msg)}</div>`;
                }
            } catch (e) {
                resultDiv.innerHTML = `<div class="result-box error">分析失败: ${escapeHtml(e.message)}</div>`;
            }
        }

        // ── GitHub 分析 ──
        document.getElementById('projectAnalyzeGithubBtn').addEventListener('click', async () => {
            const url = document.getElementById('projectGithubUrl').value.trim();
            const resultDiv = document.getElementById('projectAnalysisResult');
            if (!url) { resultDiv.innerHTML = '<div class="result-box error">请输入 GitHub 仓库地址</div>'; return; }

            resultDiv.innerHTML = '<div class="result-box info"><span class="spinner-sm"></span> 正在分析 GitHub 仓库...</div>';
            try {
                const resp = await api('POST', '/api/project/analyze-github', { github_url: url });
                if (resp.status === 'ok') {
                    window._currentProjectId = resp.data.project_id;
                    showAnalysisResult(resp.data);
                } else {
                    resultDiv.innerHTML = `<div class="result-box error">${escapeHtml(resp.msg)}</div>`;
                }
            } catch (e) {
                resultDiv.innerHTML = `<div class="result-box error">分析失败: ${escapeHtml(e.message)}</div>`;
            }
        });

        // ── 显示分析结果 ──
        function showAnalysisResult(data) {
            const div = document.getElementById('projectAnalysisResult');
            let html = '<div class="result-box success" style="margin-bottom:12px;">';
            html += `<strong>✅ ${escapeHtml(data.project_name || '项目')} 分析完成</strong>`;
            html += `<span style="margin-left:12px;font-size:0.9em;">${data.total_files || 0} 个文件</span>`;
            if (data.tech_stack && data.tech_stack.length > 0) {
                html += '<div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap;">';
                for (const t of data.tech_stack) {
                    html += `<span class="tag tag-primary">${escapeHtml(t)}</span>`;
                }
                html += '</div>';
            }
            html += '</div>';
            div.innerHTML = html;
            document.getElementById('projectActions').style.display = '';
        }

        // ── 生成简历描述 (SSE) ──
        document.getElementById('projectGenerateResumeBtn').addEventListener('click', () => {
            const resultDiv = document.getElementById('projectGenResult');
            const pid = window._currentProjectId;
            if (!pid) { resultDiv.innerHTML = '<div class="result-box error">请先分析项目</div>'; return; }

            const reqInput = document.getElementById('projectResumeRequirements');
            const requirements = reqInput ? reqInput.value.trim() : '';

            let fullText = '';
            resultDiv.innerHTML = '<div class="stream-loader result-box info"><span class="spinner-sm"></span><span class="loading-text">正在生成简历描述...</span></div>';

            fetch('/api/project/generate-resume', {
                method: 'POST',
                headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
                body: new URLSearchParams({ project_id: pid, requirements: requirements })
            }).then(response => {
                const reader = response.body.getReader();
                const decoder = new TextDecoder();
                let buffer = '';

                function process() {
                    reader.read().then(({ done, value }) => {
                        if (done) return;
                        buffer += decoder.decode(value, { stream: true });
                        const lines = buffer.split('\n');
                        buffer = lines.pop() || '';
                        for (const line of lines) {
                            if (line.startsWith('event: ')) continue;
                            if (line.startsWith('data: ')) {
                                try {
                                    const data = JSON.parse(line.substring(6));
                                    if (data.token) {
                                        fullText += data.token;
                                        resultDiv.innerHTML = `<div class="result-box info" style="white-space:pre-wrap;line-height:1.7;">${escapeHtml(fullText)}</div>`;
                                    } else if (data.structured) {
                                        const s = data.structured;
                                        // 存储简历文本供面试题生成使用
                                        window._projectResumeText = s.description || fullText;
                                        let html = '<div class="interview-card" style="padding:20px;">';
                                        html += `<h3 style="margin-bottom:8px;">📝 ${escapeHtml(s.project_name || '')}</h3>`;
                                        html += `<p style="color:var(--text-secondary);margin-bottom:16px;">${escapeHtml(s.one_liner || '')}</p>`;
                                        html += `<div style="white-space:pre-wrap;line-height:1.7;margin-bottom:16px;">${escapeHtml(s.description || fullText)}</div>`;
                                        if (s.tech_highlights && s.tech_highlights.length > 0) {
                                            html += '<div style="margin-bottom:12px;"><strong>🔧 技术亮点</strong></div>';
                                            html += '<ul>';
                                            for (const h of s.tech_highlights) html += `<li>${escapeHtml(h)}</li>`;
                                            html += '</ul>';
                                        }
                                        if (s.quantified_impacts && s.quantified_impacts.length > 0) {
                                            html += '<div style="margin-bottom:12px;"><strong>📊 项目成果</strong></div>';
                                            html += '<ul>';
                                            for (const imp of s.quantified_impacts) html += `<li>${escapeHtml(imp)}</li>`;
                                            html += '</ul>';
                                        }
                                        if (s.keywords && s.keywords.length > 0) {
                                            html += '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:12px;">';
                                            for (const kw of s.keywords) html += `<span class="tag tag-primary">${escapeHtml(kw)}</span>`;
                                            html += '</div>';
                                        }
                                        html += '</div>';
                                        resultDiv.innerHTML = html;
                                    } else if (data.status === 'done' && !data.structured) {
                                        resultDiv.innerHTML = `<div class="result-box info" style="white-space:pre-wrap;line-height:1.7;">${escapeHtml(fullText)}</div>`;
                                    }
                                } catch(e) {}
                            }
                        }
                        process();
                    });
                }
                process();
            }).catch(err => {
                resultDiv.innerHTML = `<div class="result-box error">生成失败: ${escapeHtml(err.message)}</div>`;
            });
        });

        // ── 生成面试提问 (SSE 逐题推送) ──
        document.getElementById('projectGenerateInterviewBtn').addEventListener('click', () => {
            const resultDiv = document.getElementById('projectGenResult');
            const pid = window._currentProjectId;
            if (!pid) { resultDiv.innerHTML = '<div class="result-box error">请先分析项目</div>'; return; }

            const resumeText = window._projectResumeText;
            if (!resumeText) {
                resultDiv.innerHTML = '<div class="result-box error">请先生成简历描述，再生成面试提问</div>';
                return;
            }

            if (!window._projectCards) window._projectCards = [];
            if (!window._projectCardData) window._projectCardData = {};
            const existingCount = window._projectCards.length;
            const startIndex = existingCount + 1;

            window._projectGenerating = true;
            window._projectLoadingMsg = '正在生成面试题...';

            let elapsed = 0;
            let loadingMsg = '正在生成面试题...';

            resultDiv.insertAdjacentHTML('afterbegin', '<div class="stream-loader result-box info"><span class="spinner-sm"></span><span class="loading-text">正在生成面试题... (0s)</span></div>');

            const timerId = setInterval(() => {
                elapsed++;
                const div = document.getElementById('projectGenResult');
                if (!div || !div.isConnected) return;
                const el = div.querySelector('.loading-text');
                if (el) el.textContent = `${loadingMsg} (${elapsed}s)`;
            }, 1000);

            fetch('/api/project/generate-interview', {
                method: 'POST',
                headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
                body: new URLSearchParams({ project_id: pid, resume_text: resumeText, num: '5', difficulty: '中等' })
            }).then(response => {
                const reader = response.body.getReader();
                const decoder = new TextDecoder();
                let buffer = '';
                let cardCount = 0;

                function processChunk() {
                    reader.read().then(({ done, value }) => {
                        if (done) {
                            clearInterval(timerId);
                            window._projectGenerating = false;
                            const div = document.getElementById('projectGenResult');
                            if (div && div.isConnected) {
                                const loader = div.querySelector('.stream-loader');
                                if (loader) loader.remove();
                            }
                            const clearBtn = document.getElementById('projectClearBtn');
                            if (clearBtn) clearBtn.style.display = '';
                            return;
                        }
                        buffer += decoder.decode(value, { stream: true });
                        const lines = buffer.split('\n');
                        buffer = lines.pop() || '';
                        for (const line of lines) {
                            if (line.startsWith('event: ')) continue;
                            if (line.startsWith('data: ')) {
                                try {
                                    const data = JSON.parse(line.substring(6));
                                    if (data.html) {
                                        const cardIdx = startIndex + cardCount;
                                        let cardHtml = data.html;
                                        cardHtml = cardHtml.replace(/第\d+题/, `第${cardIdx}题`);

                                        if (data.question) {
                                            window._projectCardData[cardIdx] = data.question;
                                        }

                                        const div = document.getElementById('projectGenResult');
                                        if (div && div.isConnected) {
                                            const loader = div.querySelector('.stream-loader');
                                            if (loader) {
                                                loader.insertAdjacentHTML('afterend', cardHtml);
                                            } else {
                                                div.insertAdjacentHTML('afterbegin', cardHtml);
                                            }
                                        }
                                        window._projectCards.unshift(cardHtml);
                                        cardCount++;
                                    } else if (data.message) {
                                        loadingMsg = data.message;
                                        window._projectLoadingMsg = data.message;
                                        elapsed = 0;
                                    }
                                } catch(e) {}
                            }
                        }
                        processChunk();
                    });
                }
                processChunk();
            }).catch(err => {
                clearInterval(timerId);
                window._projectGenerating = false;
                resultDiv.innerHTML = `<div class="result-box error">生成失败: ${escapeHtml(err.message)}</div>`;
            });
        });

        // ── 恢复之前生成的项目卡片 ──
        function restoreProjectCards() {
            const div = document.getElementById('projectGenResult');
            if (!div) return;
            if (window._projectGenerating) {
                div.innerHTML = `<div class="stream-loader result-box info"><span class="spinner-sm"></span><span class="loading-text">${window._projectLoadingMsg || '正在生成面试题...'}</span></div>`;
                if (window._projectCards && window._projectCards.length > 0) {
                    div.innerHTML += window._projectCards.join('');
                }
                document.getElementById('projectClearBtn').style.display = '';
            } else if (window._projectCards && window._projectCards.length > 0) {
                div.innerHTML = window._projectCards.join('');
                document.getElementById('projectClearBtn').style.display = '';
            }
        }
        restoreProjectCards();

        // ── 清空按钮 ──
        document.getElementById('projectClearBtn').addEventListener('click', () => {
            window._projectCards = [];
            window._projectCardData = {};
            window._projectGenerating = false;
            document.getElementById('projectGenResult').innerHTML = '';
            document.getElementById('projectClearBtn').style.display = 'none';
        });
    },

    /**
     * 智能问答（带会话管理）
     */
    async chat() {
        let sessions = [];
        try {
            const res = await api('GET', '/api/sessions');
            sessions = res.data?.sessions || [];
        } catch (e) { console.error('Failed to load sessions:', e); }
        state.sessions = sessions;
        state.currentSessionId = null;

        setTimeout(() => { this.initChatPage(); }, 0);

        const sessionListHtml = sessions.map(s => {
            const summary = escapeHtml(s.summary || '新会话');
            const time = (s.last_active || '').slice(0, 16).replace('T', ' ');
            return `<div class="session-item" data-sid="${escapeHtml(s.session_id)}">
                <div class="session-item-title">${summary}</div>
                <div class="session-item-meta">${time} · ${s.message_count || 0}条</div>
                <button class="session-delete-btn" data-sid="${escapeHtml(s.session_id)}" title="删除">✕</button>
            </div>`;
        }).join('');

        return `
            <div class="page-header">
                <h2>💬 智能问答</h2>
                <p>基于知识库的智能问答，支持多轮对话记忆</p>
            </div>
            <div class="chat-layout">
                <div class="session-sidebar">
                    <button class="btn btn-primary btn-sm session-new-btn" style="width:100%;margin-bottom:12px;">+ 新建对话</button>
                    <div class="session-list">
                        ${sessionListHtml || '<div class="empty-state" style="padding:20px"><div class="empty-state-desc">暂无对话</div></div>'}
                    </div>
                </div>
                <div class="chat-main">
                    <div id="chatMessages" class="chat-messages-area">
                        <div class="empty-state">
                            <div class="empty-state-icon">💬</div>
                            <div class="empty-state-title">开始对话</div>
                            <div class="empty-state-desc">在下方输入问题，AI 会基于知识库回答</div>
                        </div>
                    </div>
                    <div class="chat-input-bar">
                        <input type="text" id="chatInput" placeholder="输入问题..."
                            onkeypress="if(event.key==='Enter')document.getElementById('chatSendBtn').click()">
                        <button class="btn btn-primary" id="chatSendBtn">发送</button>
                    </div>
                </div>
            </div>
        `;
    },

    initChatPage() {
        const self = this;
        const input = document.getElementById('chatInput');
        const sendBtn = document.getElementById('chatSendBtn');
        const msgDiv = document.getElementById('chatMessages');

        // ── 新建对话 ──
        document.querySelector('.session-new-btn')?.addEventListener('click', () => {
            state.currentSessionId = null;
            msgDiv.innerHTML = `<div class="empty-state">
                <div class="empty-state-icon">💬</div>
                <div class="empty-state-title">开始对话</div>
                <div class="empty-state-desc">在下方输入问题，AI 会基于知识库回答</div>
            </div>`;
            document.querySelectorAll('.session-item').forEach(el => el.classList.remove('active'));
        });

        // ── 会话列表事件委托 ──
        document.querySelector('.session-list')?.addEventListener('click', async (e) => {
            const deleteBtn = e.target.closest('.session-delete-btn');
            if (deleteBtn) {
                e.stopPropagation();
                const sid = deleteBtn.dataset.sid;
                const confirmed = await ConfirmDialog.show('删除对话', '确定要删除这个对话吗？');
                if (!confirmed) return;
                try {
                    await api('DELETE', `/api/sessions/${sid}`);
                    deleteBtn.closest('.session-item').remove();
                    if (state.currentSessionId === sid) {
                        state.currentSessionId = null;
                        msgDiv.innerHTML = `<div class="empty-state">
                            <div class="empty-state-icon">💬</div>
                            <div class="empty-state-title">开始对话</div>
                            <div class="empty-state-desc">在下方输入问题，AI 会基于知识库回答</div>
                        </div>`;
                    }
                    Toast.show('对话已删除', 'success');
                } catch (err) {
                    Toast.show('删除失败', 'error');
                }
                return;
            }
            const item = e.target.closest('.session-item');
            if (item) {
                const sid = item.dataset.sid;
                await self._loadChatSession(sid, msgDiv);
            }
        });

        // ── 发送消息 ──
        const sendMessage = () => {
            const message = input.value.trim();
            if (!message) return;
            input.value = '';
            if (msgDiv.querySelector('.empty-state')) msgDiv.innerHTML = '';

            msgDiv.innerHTML += `<div class="chat-msg chat-user"><div class="chat-bubble">${escapeHtml(message)}</div></div>`;

            const loadingId = 'loading_' + Date.now();
            msgDiv.innerHTML += `<div class="chat-msg chat-ai" id="${loadingId}"><div class="chat-bubble"><span class="spinner-sm"></span> 思考中...</div></div>`;
            msgDiv.scrollTop = msgDiv.scrollHeight;

            const formData = new URLSearchParams();
            formData.append('message', message);
            formData.append('stream_mode', 'qa');
            if (state.currentSessionId) {
                formData.append('session_id', state.currentSessionId);
            }

            let fullAnswer = '';
            let sourceTitles = [];

            fetch('/api/chat/stream', { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: formData.toString() })
                .then(response => {
                    if (!response.ok) throw new Error(`HTTP ${response.status}`);
                    const reader = response.body.getReader();
                    const decoder = new TextDecoder();
                    let buffer = '';

                    function read() {
                        reader.read().then(({ done, value }) => {
                            if (done) { finishMessage(); return; }
                            buffer += decoder.decode(value, { stream: true });
                            const lines = buffer.split('\n');
                            buffer = lines.pop() || '';

                            for (const line of lines) {
                                if (line.startsWith('event: ')) continue;
                                if (line.startsWith('data: ')) {
                                    try {
                                        const data = JSON.parse(line.substring(6));
                                        if (data.session_id && !state.currentSessionId) {
                                            state.currentSessionId = data.session_id;
                                        }
                                        if (data.token) {
                                            fullAnswer += data.token;
                                            updateBubble();
                                        }
                                        if (data.source_titles && data.source_titles.length > 0) {
                                            sourceTitles = data.source_titles;
                                        }
                                    } catch(e) {}
                                }
                            }
                            msgDiv.scrollTop = msgDiv.scrollHeight;
                            read();
                        });
                    }

                    function updateBubble() {
                        const el = document.getElementById(loadingId);
                        if (el) el.querySelector('.chat-bubble').innerHTML = escapeHtml(fullAnswer).replace(/\n/g, '<br>');
                    }

                    function finishMessage() {
                        const el = document.getElementById(loadingId);
                        if (!el) return;
                        let html = escapeHtml(fullAnswer).replace(/\n/g, '<br>');
                        if (sourceTitles.length > 0) {
                            html += '<div style="margin-top:12px;padding:8px 12px;background:rgba(0,0,0,0.05);border-radius:8px;font-size:0.85em">📄 参考来源：' + sourceTitles.map(t => escapeHtml(t)).join('、') + '</div>';
                        }
                        const safeQ = encodeURIComponent(message.substring(0, 200));
                        const safeA = encodeURIComponent(fullAnswer.substring(0, 500));
                        html += '<div style="margin-top:8px;text-align:right"><button class="btn btn-sm" onclick="window._saveChatMsg(\'' + safeQ + '\',\'' + safeA + '\')">📋 加入记录</button></div>';
                        el.querySelector('.chat-bubble').innerHTML = html;
                        el.querySelector('.spinner-sm')?.remove();
                        msgDiv.scrollTop = msgDiv.scrollHeight;
                        refreshSessionList();
                    }

                    read();
                })
                .catch(err => {
                    const el = document.getElementById(loadingId);
                    if (el) el.querySelector('.chat-bubble').innerHTML = `<span style="color:var(--danger)">发送失败: ${escapeHtml(err.message)}</span>`;
                });
        };

        window._saveChatMsg = async (encQ, encA) => {
            const q = decodeURIComponent(encQ);
            const a = decodeURIComponent(encA);
            const res = await api('POST', '/api/records', { question: q, answer: a });
            if (res.status === 'ok') Toast.show('已加入记录', 'success');
        };

        sendBtn.addEventListener('click', sendMessage);
    },

    async _loadChatSession(sessionId, msgDiv) {
        state.currentSessionId = sessionId;
        document.querySelectorAll('.session-item').forEach(el => {
            el.classList.toggle('active', el.dataset.sid === sessionId);
        });
        try {
            const res = await api('GET', `/api/sessions/${sessionId}`);
            const messages = res.data?.messages || [];
            if (messages.length === 0) {
                msgDiv.innerHTML = `<div class="empty-state">
                    <div class="empty-state-icon">💬</div>
                    <div class="empty-state-title">空对话</div>
                    <div class="empty-state-desc">开始输入消息吧</div>
                </div>`;
                return;
            }
            msgDiv.innerHTML = messages.map(msg => {
                const isUser = msg.role === 'user';
                const cls = isUser ? 'chat-user' : 'chat-ai';
                return `<div class="chat-msg ${cls}"><div class="chat-bubble">${escapeHtml(msg.content).replace(/\n/g, '<br>')}</div></div>`;
            }).join('');
            msgDiv.scrollTop = msgDiv.scrollHeight;
        } catch (err) {
            msgDiv.innerHTML = `<div class="result-box error">加载对话失败: ${escapeHtml(err.message)}</div>`;
        }
    },


    /**
     * 记录管理
     */
    async records() {
        const [statsRes, recordsRes] = await Promise.all([
            api('GET', '/api/stats'),
            api('GET', '/api/records')
        ]);

        const stats = statsRes.data || {};
        const records = recordsRes.data || [];
        const byType = stats.records_by_type || {};

        setTimeout(() => {
            this.initRecordsPage();
        }, 0);

        const typeStats = Object.entries(byType).map(([type, count]) => `
            <div class="stat-card">
                <div class="stat-value" style="font-size: 28px;">${count}</div>
                <div class="stat-label">${escapeHtml(type)}</div>
            </div>
        `).join('');

        // Store records data for detail modal
        window._recordsData = records;

        window._showRecordDetail = (idx) => {
            const item = window._recordsData[idx];
            if (!item) return;
            const overlay = document.getElementById('recordDetailOverlay');
            const body = document.getElementById('recordDetailBody');
            const header = document.getElementById('recordDetailHeader');

            header.textContent = '记录详情';

            let html = '';
            // Question
            html += '<div style="margin-bottom:16px;">';
            html += '<div style="font-weight:600;color:var(--primary);margin-bottom:6px;">问题</div>';
            html += '<div style="background:var(--primary-light);padding:12px 16px;border-radius:var(--radius);line-height:1.7;">' + escapeHtml(item.question || '') + '</div>';
            html += '</div>';

            // Answer - parse structured fields if present
            const answer = item.answer || '';
            const metaMatch = answer.match(/^【类型】(.+)\n【难度】(.+)\n【分类】(.+)\n【来源】(.+)\n\n([\s\S]*)$/);

            if (metaMatch) {
                // Interview record with structured metadata
                html += '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px;">';
                html += '<span class="tag tag-primary">' + escapeHtml(metaMatch[1].trim()) + '</span>';
                html += '<span class="tag tag-warning">' + escapeHtml(metaMatch[2].trim()) + '</span>';
                html += '<span class="tag tag-info">' + escapeHtml(metaMatch[3].trim()) + '</span>';
                if (metaMatch[4].trim()) html += '<span class="tag tag-success">' + escapeHtml(metaMatch[4].trim()) + '</span>';
                html += '</div>';
                html += '<div style="font-weight:600;color:var(--primary);margin-bottom:6px;">参考答案</div>';
                html += '<div style="background:var(--bg);padding:12px 16px;border-radius:var(--radius);line-height:1.7;white-space:pre-wrap;">' + escapeHtml(metaMatch[5].trim()) + '</div>';
            } else {
                // Chat or plain record - show as conversation
                html += '<div style="font-weight:600;color:var(--primary);margin-bottom:6px;">回答</div>';
                html += '<div style="background:var(--bg);padding:12px 16px;border-radius:var(--radius);line-height:1.7;white-space:pre-wrap;">' + escapeHtml(answer) + '</div>';
            }

            // Metadata footer
            html += '<div style="margin-top:16px;padding-top:12px;border-top:1px solid var(--border-light);display:flex;gap:12px;font-size:0.85em;color:var(--text-tertiary);">';
            if (item.category) html += '<span>📂 ' + escapeHtml(item.category) + '</span>';
            if (item.created_at) html += '<span>🕐 ' + item.created_at.slice(0, 16).replace('T', ' ') + '</span>';
            html += '</div>';

            body.innerHTML = html;
            overlay.className = 'modal-overlay active';

            // Delete button
            window._deleteRecordFromDetail = async () => {
                const confirmed = await ConfirmDialog.show('删除记录', '确定要删除这条记录吗？');
                if (!confirmed) return;
                const res = await api('DELETE', '/api/notes/' + item.id);
                if (res.status === 'ok') {
                    overlay.className = 'modal-overlay';
                    Toast.show('已删除', 'success');
                    loadPage('records');
                }
            };
        };

        window._closeRecordDetail = () => {
            document.getElementById('recordDetailOverlay').className = 'modal-overlay';
        };

        const rows = records.map((item, index) => `
            <tr style="cursor:pointer" onclick="window._showRecordDetail(${index})">
                <td>${index + 1}</td>
                <td><span class="tag tag-primary">${escapeHtml(item.type || 'qa')}</span></td>
                <td>${escapeHtml((item.question || '').slice(0, 80))}</td>
                <td>${(item.created_at || '').slice(0, 10)}</td>
                <td>${escapeHtml(item.category || '')}</td>
            </tr>
        `).join('') || `
            <tr>
                <td colspan="5" style="text-align: center; padding: 40px; color: var(--text-tertiary);">
                    暂无记录
                </td>
            </tr>
        `;

        return `
            <div class="page-header">
                <h2>📋 记录管理</h2>
                <p>查看和管理问答记录</p>
            </div>

            <div class="stats-grid" style="grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));">
                <div class="stat-card">
                    <div class="stat-value">${stats.records_total || 0}</div>
                    <div class="stat-label">总记录</div>
                </div>
                ${typeStats}
            </div>

            <div class="card">
                <div class="card-body">
                    <div style="margin-bottom:12px;">
                        <label>筛选分类</label>
                        <select id="recordsCategoryFilter" style="max-width:300px;">
                            <option value="">全部分类</option>
                            ${[...new Set(records.map(r => r.category || ''))].filter(Boolean).sort().map(c => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join('')}
                        </select>
                    </div>
                    <div class="table-container">
                        <table>
                            <thead>
                                <tr>
                                    <th>#</th>
                                    <th>类型</th>
                                    <th>问题</th>
                                    <th>时间</th>
                                    <th>分类</th>
                                </tr>
                            </thead>
                            <tbody>${rows}</tbody>
                        </table>
                    </div>

                    <div class="form-row" style="margin-top: 20px; margin-bottom: 0;">
                        <div style="flex: 0 0 auto;">
                            <button class="btn btn-secondary" id="exportBtn">📥 导出 JSON</button>
                        </div>
                        <div style="flex: 0 0 auto;">
                            <button class="btn btn-danger" id="clearBtn">🗑️ 清空记录</button>
                        </div>
                        <div id="recordsActionResult"></div>
                    </div>
                </div>
            </div>

            <div class="modal-overlay" id="recordDetailOverlay">
                <div class="modal" style="max-width:640px;max-height:80vh;display:flex;flex-direction:column;">
                    <div class="modal-header" style="display:flex;justify-content:space-between;align-items:center;">
                        <h3 id="recordDetailHeader">记录详情</h3>
                        <button class="btn btn-sm" onclick="window._closeRecordDetail()" style="font-size:18px;padding:4px 8px;">✕</button>
                    </div>
                    <div class="modal-body" id="recordDetailBody" style="overflow-y:auto;flex:1;"></div>
                    <div class="modal-footer">
                        <button class="btn btn-danger btn-sm" onclick="window._deleteRecordFromDetail()">🗑️ 删除</button>
                        <button class="btn btn-secondary btn-sm" onclick="window._closeRecordDetail()">关闭</button>
                    </div>
                </div>
            </div>
        `;
    },

    initRecordsPage() {
        // 分类筛选
        const filterSelect = document.getElementById('recordsCategoryFilter');
        if (filterSelect) {
            filterSelect.addEventListener('change', () => {
                const cat = filterSelect.value;
                const tbody = document.querySelector('#contentArea table tbody');
                if (!tbody) return;
                const rows = tbody.querySelectorAll('tr');
                let visibleIdx = 0;
                rows.forEach(row => {
                    const catCell = row.querySelector('td:last-child');
                    if (!catCell) return;
                    const rowCat = catCell.textContent.trim();
                    if (!cat || rowCat === cat) {
                        row.style.display = '';
                        visibleIdx++;
                        const numCell = row.querySelector('td:first-child');
                        if (numCell) numCell.textContent = visibleIdx;
                    } else {
                        row.style.display = 'none';
                    }
                });
            });
        }

        // 导出
        document.getElementById('exportBtn').addEventListener('click', async () => {
            const resultDiv = document.getElementById('recordsActionResult');
            try {
                const res = await api('GET', '/api/records/export');
                if (res.status === 'ok') {
                    resultDiv.innerHTML = `<span class="tag tag-success">导出成功: ${escapeHtml(res.data?.path || '')}</span>`;
                } else {
                    resultDiv.innerHTML = `<span class="tag tag-danger">${escapeHtml(res.msg)}</span>`;
                }
            } catch (error) {
                resultDiv.innerHTML = `<span class="tag tag-danger">导出失败</span>`;
            }
        });

        // 清空
        document.getElementById('clearBtn').addEventListener('click', async () => {
            const confirmed = await ConfirmDialog.show('确认清空', '确定要清空所有记录吗？此操作不可恢复。');
            if (!confirmed) return;

            const resultDiv = document.getElementById('recordsActionResult');
            try {
                const res = await api('DELETE', '/api/records');
                if (res.status === 'ok') {
                    resultDiv.innerHTML = `<span class="tag tag-success">已清空 ${res.data?.cleared || 0} 条记录</span>`;
                    setTimeout(() => loadPage('records'), 1500);
                } else {
                    resultDiv.innerHTML = `<span class="tag tag-danger">${escapeHtml(res.msg)}</span>`;
                }
            } catch (error) {
                resultDiv.innerHTML = `<span class="tag tag-danger">清空失败</span>`;
            }
        });
    }
};

// ========================================
// 会话列表刷新
// ========================================

async function refreshSessionList() {
    try {
        const res = await api('GET', '/api/sessions');
        const sessions = res.data?.sessions || [];
        state.sessions = sessions;
        const listEl = document.querySelector('.session-list');
        if (!listEl) return;
        if (sessions.length === 0) {
            listEl.innerHTML = '<div class="empty-state" style="padding:20px"><div class="empty-state-desc">暂无对话</div></div>';
            return;
        }
        listEl.innerHTML = sessions.map(s => {
            const summary = escapeHtml(s.summary || '新会话');
            const time = (s.last_active || '').slice(0, 16).replace('T', ' ');
            const isActive = s.session_id === state.currentSessionId;
            return `<div class="session-item${isActive ? ' active' : ''}" data-sid="${escapeHtml(s.session_id)}">
                <div class="session-item-title">${summary}</div>
                <div class="session-item-meta">${time} · ${s.message_count || 0}条</div>
                <button class="session-delete-btn" data-sid="${escapeHtml(s.session_id)}" title="删除">✕</button>
            </div>`;
        }).join('');
    } catch (e) {
        console.error('Failed to refresh sessions:', e);
    }
}

// ========================================
// 导航和路由
// ========================================

const pageTitles = {
    dashboard: '仪表盘',
    import: '导入知识',
    knowledge: '知识库',
    interview: '模拟面试',
    chat: '智能问答',
    records: '记录管理'
};

async function loadPage(pageName) {
    if (!Pages[pageName]) {
        console.error('Unknown page:', pageName);
        return;
    }

    state.currentPage = pageName;

    // 更新导航状态
    document.querySelectorAll('.nav-item').forEach(item => {
        item.classList.toggle('active', item.dataset.page === pageName);
    });

    // 更新页面标题
    document.getElementById('pageTitle').textContent = pageTitles[pageName] || pageName;

    // 显示加载
    Loading.show();

    try {
        const content = await Pages[pageName]();
        const contentArea = document.getElementById('contentArea');
        contentArea.innerHTML = content;
        contentArea.classList.add('fade-in');
        setTimeout(() => contentArea.classList.remove('fade-in'), 300);
    } catch (error) {
        document.getElementById('contentArea').innerHTML = `
            <div class="result-box error">页面加载失败: ${escapeHtml(error.message)}</div>
        `;
    } finally {
        Loading.hide();
    }

    // 移动端关闭菜单
    if (window.innerWidth <= 768) {
        document.querySelector('.sidebar').classList.remove('active');
        document.querySelector('.sidebar-overlay')?.classList.remove('active');
    }
}

function navigateTo(page) {
    loadPage(page);
}

// ========================================
// 初始化
// ========================================

document.addEventListener('DOMContentLoaded', () => {
    // 初始化确认对话框
    ConfirmDialog.init();

    // 导航点击事件
    document.querySelectorAll('.nav-item').forEach(item => {
        item.addEventListener('click', (e) => {
            e.preventDefault();
            loadPage(item.dataset.page);
        });
    });

    // 刷新按钮
    document.getElementById('refreshBtn').addEventListener('click', () => {
        loadPage(state.currentPage);
        Toast.show('页面已刷新', 'success');
    });

    // 移动端菜单切换
    const menuToggle = document.getElementById('menuToggle');
    const sidebar = document.querySelector('.sidebar');

    // 创建遮罩层
    const overlay = document.createElement('div');
    overlay.className = 'sidebar-overlay';
    document.body.appendChild(overlay);

    menuToggle.addEventListener('click', () => {
        sidebar.classList.toggle('active');
        overlay.classList.toggle('active');
    });

    overlay.addEventListener('click', () => {
        sidebar.classList.remove('active');
        overlay.classList.remove('active');
    });

    // 加载默认页面
    loadPage(CONFIG.DEFAULT_PAGE);
});
