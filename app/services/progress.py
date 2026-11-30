"""只报告真实阶段和计数，耗时与百分比不是同一回事。"""

import time
from contextlib import contextmanager


class ProgressReporter:
    def __init__(self, callback=None):
        self.callback = callback or (lambda value: None)
        self.started = time.perf_counter()
        self.timings = {}

    def emit(self, stage, status, message, **counts):
        self.callback(
            {
                "stage": stage,
                "status": status,
                "message": message,
                "elapsed_ms": round((time.perf_counter() - self.started) * 1000),
                **counts,
            }
        )

    @contextmanager
    def stage(self, name, message):
        self.emit(name, "running", message)
        start = time.perf_counter()
        counts = {}
        try:
            yield counts
        except Exception:
            self.emit(name, "failed", message + "未完成")
            raise
        else:
            self.timings[name] = round((time.perf_counter() - start) * 1000)
            self.emit(name, "completed", message + "完成", duration_ms=self.timings[name], **counts)
