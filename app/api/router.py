"""聚合路由；具体 HTTP 适配位于 api/v1，业务逻辑位于 services。"""

from fastapi import APIRouter

from app.api.v1 import auth, chat, conversations, documents, metrics, research, retrieval

router = APIRouter(prefix="/api/v1")

router.include_router(auth.router)
router.include_router(documents.router)
router.include_router(conversations.router)
router.include_router(retrieval.router)
router.include_router(chat.router)
router.include_router(research.router)
router.include_router(metrics.router)
