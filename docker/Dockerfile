# 前端只在构建阶段使用 Node，运行时仍是一个 Python 服务。
FROM node:24-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers
WORKDIR /srv/researchflow
ARG INSTALL_MODELS=false
# 依赖层与业务源码分离，修改组件或业务代码不必重新下载 Python 依赖。
COPY pyproject.toml /tmp/researchflow-pyproject.toml
RUN python -c 'import tomllib; c=tomllib.load(open("/tmp/researchflow-pyproject.toml","rb")); open("/tmp/requirements.txt","w").write("\n".join(c["project"]["dependencies"]+["setuptools>=75","wheel"]))' \
    && pip install --no-cache-dir -r /tmp/requirements.txt \
    && if [ "$INSTALL_MODELS" = "true" ]; then pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir 'sentence-transformers>=3.4,<6'; fi
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && python -m playwright install --with-deps --only-shell chromium
COPY . .
COPY --from=frontend /build/dist ./frontend/dist
RUN pip install --no-deps --no-build-isolation . \
    && useradd --create-home researchflow \
    && mkdir -p storage /home/researchflow/.cache \
    && chown -R researchflow:researchflow storage /home/researchflow/.cache
USER researchflow
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
