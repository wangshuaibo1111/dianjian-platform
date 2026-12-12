# LangChainRAG（项目二：RAG 知识服务）
# 本机 registry 拉取受限，使用已缓存的 python:3.12-slim。
FROM python:3.12-slim
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_PORT=8001

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r backend/requirements.txt

# rank_bm25 是 BM25 检索的运行时依赖，原 requirements.txt 漏列；
# 单独一层安装，避免改动 requirements 导致上面的重依赖层缓存失效。
RUN pip install --no-cache-dir rank_bm25

COPY backend ./backend
COPY data ./data

WORKDIR /app/backend
EXPOSE 8001
CMD ["python", "run.py"]
