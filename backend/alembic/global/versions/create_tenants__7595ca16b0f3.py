"""create_tenants

Revision ID: 7595ca16b0f3
Revises: 8a8d2ff72c9b
Create Date: 2025-12-15 20:52:46.286068

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7595ca16b0f3'
down_revision: Union[str, Sequence[str], None] = '8a8d2ff72c9b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE IF NOT EXISTS tenants (
      id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,

      -- identity & routing
      tenant_slug VARCHAR(63) NOT NULL,
      schema_name VARCHAR(64) NOT NULL,
      is_active TINYINT(1) NOT NULL DEFAULT 1,

      -- billing contact (global, operational)
      billing_name VARCHAR(255) NULL,
      billing_email VARCHAR(255) NULL,
      billing_address1 VARCHAR(255) NULL,
      billing_address2 VARCHAR(255) NULL,
      billing_city VARCHAR(128) NULL,
      billing_state VARCHAR(64) NULL,
      billing_postal_code VARCHAR(32) NULL,
      billing_country VARCHAR(64) NULL,

      -- enforcement (commercial / support control)
      enforcement_mode VARCHAR(32) NOT NULL DEFAULT 'normal',
      enforcement_reason VARCHAR(255) NULL,
      enforcement_set_at DATETIME(6) NULL,

      -- cost guardrail state (simple deterministic state)
      overage_state VARCHAR(16) NOT NULL DEFAULT 'ok',
      overage_state_changed_at DATETIME(6) NULL,

      created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
      updated_at DATETIME(6) NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP(6),

      PRIMARY KEY (id),
      UNIQUE KEY uq_tenants_tenant_slug (tenant_slug),
      UNIQUE KEY uq_tenants_schema_name (schema_name),
      KEY ix_tenants_is_active (is_active),
      KEY ix_tenants_overage_state (overage_state),
      KEY ix_tenants_enforcement_mode (enforcement_mode)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """)



def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS tenants;")
