"""alter_waf_recommendations_unique_index

Revision ID: 05c54bbf8ce7
Revises: 0e09ef4b1e9a
Create Date: 2026-01-21 09:02:28.972878

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '05c54bbf8ce7'
down_revision: Union[str, Sequence[str], None] = '0e09ef4b1e9a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """ALTER TABLE waf_recommendations
  ADD COLUMN rec_key BINARY(32)
    GENERATED ALWAYS AS (
      UNHEX(SHA2(CONCAT(target_type, CHAR(0), target_value), 256))
    ) STORED,
  ADD UNIQUE KEY uq_waf_recs_key (rec_key);"""
    )
    pass


def downgrade() -> None:
    op.execute(
        """ALTER TABLE waf_recommendations
  DROP INDEX uq_waf_recs_key,
  DROP COLUMN rec_key;"""
    )
    pass
