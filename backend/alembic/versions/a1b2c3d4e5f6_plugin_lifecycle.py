"""plugin lifecycle columns

Existing rows keep working: installed, permissions reviewed and everything requested granted, so
plugins that were enabled before this migration behave exactly as before.
"""

import sqlalchemy as sa
from alembic import op

revision = "a1b2c3d4e5f6"
down_revision = "6c7af0be1f8b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("plugins") as b:
        b.add_column(sa.Column("installed", sa.Boolean(), nullable=False, server_default=sa.false()))
        b.add_column(
            sa.Column("permissions_reviewed", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        b.add_column(sa.Column("granted_permissions", sa.JSON(), nullable=False, server_default="[]"))
        b.add_column(sa.Column("validated_at", sa.DateTime(), nullable=True))
        b.add_column(sa.Column("validation_detail", sa.String(120), nullable=True))
    op.execute(
        "UPDATE plugins SET installed = 1, permissions_reviewed = 1, granted_permissions = permissions"
    )


def downgrade() -> None:
    with op.batch_alter_table("plugins") as b:
        for col in ("validation_detail", "validated_at", "granted_permissions",
                    "permissions_reviewed", "installed"):
            b.drop_column(col)
