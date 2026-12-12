from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import current_user
from app.schemas.common import ok
from app.services.metrics_service import load_metrics
from app.services.read_cache import cached_read

router = APIRouter()


@router.get("/metrics", tags=["Observability"])
def metrics(response: Response, user=Depends(current_user), db: Session = Depends(get_db)):
    settings = get_settings()
    if not settings.metrics_cache:
        return ok(load_metrics(db, user.id))
    user_id = user.id
    # 认证查询已完成。归还连接，等待热点缓存时避免占住数据库连接池。
    db.close()
    key = f"researchflow:metrics:v1:{settings.llm_provider}:{user_id}"
    snapshot, status = cached_read(
        settings.query_cache_url or settings.redis_url,
        key,
        settings.metrics_cache_ttl,
        lambda: load_metrics(db, user_id),
        lambda value: isinstance(value, dict) and "task_execution" in value,
    )
    response.headers["X-ResearchFlow-Cache"] = status
    return ok(snapshot)
