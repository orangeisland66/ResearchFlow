from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import text

from app.api.router import router
from app.core.config import get_settings
from app.core.database import get_engine
from app.core.exceptions import install_handlers
from app.core.logging import install_logging

app = FastAPI(title="ResearchFlow", version="2.0.0", description="科研文献检索与可恢复研究工作流")
install_handlers(app)
install_logging(app)
app.include_router(router)
frontend = Path(__file__).resolve().parent.parent / "frontend" / "dist"
app.mount("/assets", StaticFiles(directory=frontend / "assets", check_dir=False), name="assets")
app.mount("/fonts", StaticFiles(directory=frontend / "fonts", check_dir=False), name="fonts")


@app.get("/health")
def health():
    settings = get_settings()
    return {
        "status": "ok",
        "service": "ResearchFlow",
        "llm_provider": settings.llm_provider,
        "task_backend": settings.task_backend,
    }


@app.get("/ready")
def ready():
    with get_engine().connect() as connection:
        connection.execute(text("SELECT 1"))
    settings = get_settings()
    if settings.task_backend == "celery":
        try:
            with Redis.from_url(
                settings.redis_url, socket_connect_timeout=1, socket_timeout=1
            ) as broker:
                broker.ping()
        except RedisError as exc:
            raise HTTPException(503, "Redis 任务队列暂不可用") from exc
    return {"status": "ready"}


@app.get("/{path:path}", include_in_schema=False)
def frontend_route(path: str):
    # 仅前端页面使用 history fallback；拼错 API/资源路径仍返回真实 404。
    if path and path.split("/")[0] not in {
        "login",
        "overview",
        "library",
        "chat",
        "retrieval",
        "research",
        "reports",
    }:
        raise HTTPException(404, "路径不存在")
    if not (frontend / "index.html").is_file():
        raise HTTPException(503, "前端尚未构建，请在 frontend 运行 npm ci 和 npm run build")
    return FileResponse(frontend / "index.html", headers={"Cache-Control": "no-cache"})
