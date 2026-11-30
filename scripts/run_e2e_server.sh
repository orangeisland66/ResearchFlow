#!/bin/sh
# 独立演示数据库，不使用开发环境的论文、会话和付费模型。
set -eu
cd "$(dirname "$0")/.."
# 本机优先使用虚拟环境，CI 则使用 setup-python 提供的解释器。
if [ -z "${RF_PYTHON:-}" ]; then
    if [ -x .venv/bin/python ]; then RF_PYTHON=.venv/bin/python; else RF_PYTHON=python3; fi
fi
RF_E2E_DIR=$(mktemp -d /tmp/researchflow-e2e.XXXXXX)
export APP_ENV=test DATABASE_URL="sqlite:///$RF_E2E_DIR/app.db" CHECKPOINT_PATH="$RF_E2E_DIR/checkpoints.sqlite" UPLOAD_DIR="$RF_E2E_DIR/uploads"
export LLM_PROVIDER=demo EMBEDDING_PROVIDER=hash RERANKER_PROVIDER=none TASK_BACKEND=local ALLOW_REGISTRATION=true LANGFUSE_ENABLED=false
"$RF_PYTHON" -m scripts.init_db
exec "$RF_PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port 8011
