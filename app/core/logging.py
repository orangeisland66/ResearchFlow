import json
import logging
import time
import uuid

from fastapi import FastAPI, Request

logger = logging.getLogger("researchflow")


def install_logging(app: FastAPI):
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    @app.middleware("http")
    async def trace_request(request: Request, call_next):
        request_id = str(uuid.uuid4())
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            json.dumps(
                {
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                }
            )
        )
        return response
