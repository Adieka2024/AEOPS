"""plugin lifecycle columns

Existing rows keep working: installed, permissions reviewed and everything requested granted, so
plugins that were enabled before this migration behave exactly as before.
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "a1b2c3d4e5f6"
down_revision = "6c7af0be1f8b"
branch_labels = None
depends_on = None


_NEW_VOCAB = {
    "github": ["read:repo", "write:workspace", "write:branch"],
    "aws": [
        "read:ec2",
        "read:cloudwatch",
        "write:ec2.start",
        "write:ec2.reboot",
        "write:sg.ingress",
    ],
    "database": ["read:database", "write:index.create", "write:backend.cancel"],
}


def upgrade() -> None:
    with op.batch_alter_table("plugins") as b:
        b.add_column(
            sa.Column("installed", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        b.add_column(
            sa.Column(
                "permissions_reviewed", sa.Boolean(), nullable=False, server_default=sa.false()
            )
        )
        b.add_column(
            sa.Column("granted_permissions", sa.JSON(), nullable=False, server_default="[]")
        )
        b.add_column(sa.Column("validated_at", sa.DateTime(), nullable=True))
        b.add_column(sa.Column("validation_detail", sa.String(120), nullable=True))
    op.execute(
        "UPDATE plugins SET installed = 1, permissions_reviewed = 1, granted_permissions = permissions"
    )
    # ONE-SHOT translation of the old permission vocabulary for the built-in plugins, so a plugin that
    # was active before this migration keeps exactly its old capabilities. Later startups only ever
    # intersect grants with the manifest (see sync_plugins); they never widen them.
    conn = op.get_bind()
    for name, granted in _NEW_VOCAB.items():
        row = conn.execute(
            sa.text("SELECT permissions FROM plugins WHERE name = :n"), {"n": name}
        ).fetchone()
        if row is None:
            continue
        old = json.loads(row[0]) if isinstance(row[0], str) else list(row[0] or [])
        if old and not any(p.startswith(("read:", "write:")) for p in old):
            conn.execute(
                sa.text("UPDATE plugins SET granted_permissions = :g WHERE name = :n"),
                {"g": json.dumps(granted), "n": name},
            )


def downgrade() -> None:
    with op.batch_alter_table("plugins") as b:
        for col in (
            "validation_detail",
            "validated_at",
            "granted_permissions",
            "permissions_reviewed",
            "installed",
        ):
            b.drop_column(col)
