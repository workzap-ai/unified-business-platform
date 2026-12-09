"""pi memory: a corrected memory keeps the one it replaced (version trail)

Revision ID: 0085_pi_memory_versions
Revises: 0084_pi_meeting_room_recording

Additive: two columns on `pi_memories`. `replaces_id` points at the earlier version of the same
memory (null for a first version) and `version` counts them (1 for a first version). Existing rows
become version 1 with no link. A staff correction now archives the old row and adds a new one that
replaces it, instead of overwriting the text in place.
Apply 0085 BEFORE deploying the code that reads it (the ORM selects every column). Rollback:
downgrade drops the index and both columns (the version trail is lost; the current memories stay).
"""

import sqlalchemy as sa
from alembic import op

revision = "0085_pi_memory_versions"
down_revision = "0084_pi_meeting_room_recording"
branch_labels = None
depends_on = None

TABLE = "pi_memories"
INDEX = "ix_pi_memories_replaces"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("replaces_id", sa.Uuid(), nullable=True))
    op.add_column(TABLE, sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.create_index(INDEX, TABLE, ["tenant_id", "environment_id", "replaces_id"])


def downgrade() -> None:
    op.drop_index(INDEX, table_name=TABLE)
    op.drop_column(TABLE, "version")
    op.drop_column(TABLE, "replaces_id")
