from alembic import context

import app.models  # noqa: F401
from app.core.database import Base, get_engine


def run():
    with get_engine().connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=Base.metadata,
            compare_type=True,
            include_object=lambda obj, name, type_, reflected, compare_to: (
                not (name.startswith("checkpoint") or name == "idx_chunks_embedding_hnsw")
            ),
        )
        with context.begin_transaction():
            context.run_migrations()


run()
