"""create_customers

Revision ID: 255b34b939b9
Revises: 7595ca16b0f3
Create Date: 2025-12-23 06:33:42.580150

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '255b34b939b9'
down_revision: Union[str, Sequence[str], None] = '7595ca16b0f3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS g_sw.customers (
  customer_id        BIGINT NOT NULL AUTO_INCREMENT,
  customer_name      VARCHAR(200) NOT NULL,
  created_at_utc     DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at_utc     DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
                                   ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (customer_id),
  UNIQUE KEY uq_customers_customer_name (customer_name)
) ENGINE=InnoDB;
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE g_sw.customers;
        """
    )
    pass
