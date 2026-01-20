"""alter_waf_recommendations_client_ip_varchar

Revision ID: 0e09ef4b1e9a
Revises: 0d796ba7ae8b
Create Date: 2026-01-20 11:37:38.366477

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0e09ef4b1e9a'
down_revision: Union[str, Sequence[str], None] = '0d796ba7ae8b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """ALTER TABLE waf_recommendations
  DROP INDEX idx_recs_client_ip,
  MODIFY COLUMN client_ip VARCHAR(45) NULL,
  ADD INDEX idx_recs_client_ip (client_ip);"""
    )
    pass


def downgrade() -> None:
    op.execute(
        """ALTER TABLE waf_recommendations
  DROP INDEX idx_recs_client_ip,
  MODIFY COLUMN client_ip VARBINARY(16) NULL,
  ADD INDEX idx_recs_client_ip (client_ip);"""
    )
    pass
