"""同步模型在独立线程工作，SSE 只负责消费事件；断线不会重发付费请求。"""

import asyncio
import json
import time
from queue import Empty, Full, Queue
from threading import Event, Thread

from fastapi.responses import StreamingResponse

from app.core.exceptions import AppError
from app.utils.sse import sse


class StreamCancelled(Exception):
    pass


def event_response(work):
    queue = Queue(maxsize=128)
    cancelled = Event()
    finished = Event()

    started = time.perf_counter()

    def emit(kind, data):
        if kind in {"done", "error"}:
            elapsed = round((time.perf_counter() - started) * 1000)
            emit(
                "progress",
                {
                    "stage": "request",
                    "status": "completed" if kind == "done" else "failed",
                    "message": "本次请求已完成" if kind == "done" else "本次请求未完成",
                    "elapsed_ms": elapsed,
                    "duration_ms": elapsed,
                },
            )
        # 序列化后再入队，避免业务随后修改 diagnostics 导致事件内容变化。
        value = sse(kind, json.loads(json.dumps(data, ensure_ascii=False)))
        while not cancelled.is_set():
            try:
                queue.put(value, timeout=0.2)
                return
            except Full:
                continue
        raise StreamCancelled()

    def produce():
        try:
            emit(
                "progress",
                {
                    "stage": "request",
                    "status": "running",
                    "message": "请求已接收，准备检索",
                    "elapsed_ms": 0,
                },
            )
            work(emit)
        except StreamCancelled:
            pass
        except Exception as exc:
            message = (
                exc.message if isinstance(exc, AppError) else "执行失败，请检查服务日志后手动重试"
            )
            try:
                emit("error", {"message": message, "code": getattr(exc, "status", 500)})
            except StreamCancelled:
                pass
        finally:
            finished.set()

    async def consume():
        Thread(target=produce, daemon=True, name="researchflow-stream").start()
        try:
            while not finished.is_set() or not queue.empty():
                try:
                    yield queue.get_nowait()
                except Empty:
                    await asyncio.sleep(0.025)
        finally:
            cancelled.set()

    return StreamingResponse(
        consume(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
