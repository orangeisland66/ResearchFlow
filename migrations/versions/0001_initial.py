"""Initial schema. Frozen metadata avoids future model changes altering old migrations."""

from alembic import op
from sqlalchemy import text

from migrations.schema_v1 import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    if connection.dialect.name == "postgresql":
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(connection)


def downgrade():
    Base.metadata.drop_all(op.get_bind())
