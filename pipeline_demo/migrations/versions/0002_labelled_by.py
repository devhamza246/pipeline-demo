"""Record who labelled each document. NULL = labelled before this was recorded, so it is retried."""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.add_column("documents", sa.Column("labelled_by", sa.String(20), nullable=True))


def downgrade() -> None:
    op.drop_column("documents", "labelled_by")
