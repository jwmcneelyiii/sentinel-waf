"""ALTER waf_recommendations_add_updated_at

Revision ID: 0d796ba7ae8b
Revises: 69d34eb91544
Create Date: 2026-01-20 09:14:44.519434

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0d796ba7ae8b'
down_revision: Union[str, Sequence[str], None] = '69d34eb91544'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """ALTER TABLE waf_recommendations
  ADD COLUMN updated_at datetime(6) NOT NULL
    DEFAULT CURRENT_TIMESTAMP(6)
    ON UPDATE CURRENT_TIMESTAMP(6),
  ADD INDEX idx_recs_status_updated (status, updated_at);"""
    )
    pass


def downgrade() -> None:
    op.execute(
        """ALTER TABLE waf_recommendations
  DROP INDEX idx_recs_status_updated,
  DROP COLUMN updated_at;"""
    )
    pass
