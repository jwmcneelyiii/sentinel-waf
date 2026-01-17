"""alter_tenant_environments_add_mysql_ck_schema

Revision ID: 69d34eb91544
Revises: 9517b9ad205e
Create Date: 2026-01-13 20:45:29.518834

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '69d34eb91544'
down_revision: Union[str, Sequence[str], None] = '9517b9ad205e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """ALTER TABLE environments
  ADD COLUMN mysql_connect_key varchar(32)  NOT NULL DEFAULT 'local',
  ADD COLUMN mysql_schema      varchar(128) NOT NULL,
  ADD KEY idx_env_mysql_connect_key (mysql_connect_key);
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """ALTER TABLE environments
  DROP INDEX idx_environments_cmysql_connect_key,
  DROP COLUMN mysql_schema,
  DROP COLUMN mysql_connect_key;
        """
    )
    pass
