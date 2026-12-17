"""registered_users.active is enforced at login; fs_uniquifier is unique

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-17 12:00:00.000000

Until now the "Active" flag was not checked at login. From now on a user with
active = false cannot log in. Users without a value (NULL) keep their access.

The session cookie now holds fs_uniquifier (it changes when the password
changes or the user is deactivated), so it must identify one user.

"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("UPDATE registered_users SET active = true WHERE active IS NULL")
    # a new random value for any fs_uniquifier shared by several users
    op.execute(
        """
        UPDATE registered_users SET fs_uniquifier = md5(random()::text || "user")
        WHERE fs_uniquifier IN (
            SELECT fs_uniquifier FROM registered_users
            GROUP BY fs_uniquifier HAVING count(*) > 1
        )
        """
    )
    with op.batch_alter_table("registered_users", schema=None) as batch_op:
        batch_op.alter_column(
            "active",
            existing_type=sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        )
        batch_op.create_unique_constraint(
            "registered_users_fs_uniquifier_key", ["fs_uniquifier"]
        )


def downgrade():
    with op.batch_alter_table("registered_users", schema=None) as batch_op:
        batch_op.drop_constraint("registered_users_fs_uniquifier_key", type_="unique")
        batch_op.alter_column(
            "active",
            existing_type=sa.Boolean(),
            nullable=True,
            server_default=None,
        )
