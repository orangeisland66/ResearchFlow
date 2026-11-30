"""执行：python -m scripts.init_db；不在 import app.main 时隐式建表。"""

from pathlib import Path

from alembic import command
from alembic.config import Config

from app.agents.graph import checkpointer
from app.core.config import get_settings


def main():
    Path("storage").mkdir(exist_ok=True)
    get_settings().upload_dir.mkdir(parents=True, exist_ok=True)
    command.upgrade(Config("alembic.ini"), "head")
    with checkpointer() as saver:
        saver.setup()
    print("ResearchFlow 数据库和检查点表已初始化")


if __name__ == "__main__":
    main()
