"""alter_environments_add_ch_fields

Revision ID: 9517b9ad205e
Revises: 1e98c98c3325
Create Date: 2026-01-11 10:45:13.762348

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9517b9ad205e'
down_revision: Union[str, Sequence[str], None] = '1e98c98c3325'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """ALTER TABLE environments
  ADD COLUMN ch_connect_key varchar(32)  NOT NULL DEFAULT 'local',
  ADD COLUMN ch_schema      varchar(128) NOT NULL,
  ADD KEY idx_env_ch_connect_key (ch_connect_key);
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """ALTER TABLE environments
  DROP INDEX idx_environments_ch_connect_key,
  DROP COLUMN ch_schema,
  DROP COLUMN ch_connect_key;
        """
    )
    pass
