import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


class AppError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        self.message = message


def install_handlers(app: FastAPI):
    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        logging.getLogger("researchflow").error(
            "Unhandled error type=%s path=%s", type(exc).__name__, request.url.path
        )
        return JSONResponse(
            {"code": 500, "message": "服务暂时不可用，请检查服务日志", "data": None},
            status_code=500,
        )

    @app.exception_handler(AppError)
    async def domain_error(request: Request, exc: AppError):
        return JSONResponse(
            {"code": exc.status, "message": exc.message, "data": None}, status_code=exc.status
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        return JSONResponse(
            {"code": exc.status_code, "message": str(exc.detail), "data": None},
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # 不回显密码等请求输入。
        errors = [
            {"field": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()
        ]
        return JSONResponse(
            {"code": 422, "message": "参数校验失败", "data": errors}, status_code=422
        )
