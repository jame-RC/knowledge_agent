FROM python:3.12-slim

WORKDIR /app

# 系统依赖（Playwright 需要）
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Python 依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Playwright 浏览器（用于动态网页渲染）
RUN playwright install chromium && \
    playwright install-deps chromium

# 应用代码
COPY . .

# 数据卷
RUN mkdir -p /app/data/knowledge /app/data/records /app/data/sessions /app/data/interviews /app/data/logs /app/data/metrics /app/data/temp

EXPOSE 7860

CMD ["python", "main.py"]
