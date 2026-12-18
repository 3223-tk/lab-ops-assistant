# 后端镜像：把 FastAPI 服务 + 依赖 + 语料打成一个可移植的盒子
FROM python:3.12-slim

# 容器内工作目录，后续命令都在这里执行
WORKDIR /app

# 先只复制依赖清单并安装——这样改业务代码时 Docker 能复用这层缓存，构建快
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 再复制业务代码、语料、索引（.dockerignore 会把 .env/.venv 等挡在外面）
COPY backend/ ./backend/
COPY data/ ./data/

# 容器监听 8000 端口（只是声明，实际映射在 compose 里配）
EXPOSE 8000

# 启动命令：uvicorn 绑定 0.0.0.0 才能让容器外部访问到
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
