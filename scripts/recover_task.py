"""运维确认 worker 已退出后，显式解除运行状态，随后在 API 中 resume。

执行示例：python -m scripts.recover_task UUID --confirm-worker-stopped
禁止对仍有活跃 worker 的任务执行，否则可能导致并发运行。
"""

import argparse
import uuid

from sqlalchemy import update

from app.core.database import session_factory
from app.models import AgentRun


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id", type=uuid.UUID)
    parser.add_argument("--confirm-worker-stopped", action="store_true", required=True)
    args = parser.parse_args()
    with session_factory()() as db:
        result = db.execute(
            update(AgentRun)
            .where(AgentRun.id == args.run_id, AgentRun.status == "running")
            .values(status="failed", error="运维确认执行器已停止，允许从检查点恢复")
        )
        db.commit()
        print(f"已解除 {result.rowcount} 个任务的运行状态，请使用 resume 接口继续。")


if __name__ == "__main__":
    main()
