"""alter_tenants_add_customer_cluster_fields

Revision ID: 6de398336b11
Revises: f1cb2b671d44
Create Date: 2025-12-23 08:02:27.818203

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6de398336b11'
down_revision: Union[str, Sequence[str], None] = 'f1cb2b671d44'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE g_sw.tenants
  ADD COLUMN customer_id BIGINT AFTER id,
  ADD COLUMN cluster_id  VARCHAR(32) NULL AFTER schema_name,

  ADD KEY idx_tenants_customer_id (customer_id),
  ADD KEY idx_tenants_cluster_id (cluster_id),

  ADD CONSTRAINT fk_tenants_customer
    FOREIGN KEY (customer_id)
    REFERENCES g_sw.customers(customer_id)
      ON DELETE RESTRICT
      ON UPDATE RESTRICT;
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE g_sw.tenants
  DROP FOREIGN KEY fk_tenants_customer,
  DROP INDEX idx_tenants_cluster_id,
  DROP INDEX idx_tenants_customer_id,
  DROP COLUMN cluster_id,
  DROP COLUMN customer_id;
        """
    )
    pass
