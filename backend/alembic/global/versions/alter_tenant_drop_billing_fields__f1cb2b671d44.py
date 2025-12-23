"""alter_tenant_drop_billing_fields

Revision ID: f1cb2b671d44
Revises: 7dacfc49d1c7
Create Date: 2025-12-23 07:55:02.703859

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f1cb2b671d44'
down_revision: Union[str, Sequence[str], None] = '7dacfc49d1c7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE g_sw.tenants
  DROP INDEX ix_tenants_overage_state,
  DROP INDEX ix_tenants_enforcement_mode,
  DROP COLUMN billing_name,
  DROP COLUMN billing_email,
  DROP COLUMN billing_address1,
  DROP COLUMN billing_address2,
  DROP COLUMN billing_city,
  DROP COLUMN billing_state,
  DROP COLUMN billing_postal_code,
  DROP COLUMN billing_country,
  DROP COLUMN enforcement_mode,
  DROP COLUMN enforcement_reason,
  DROP COLUMN enforcement_set_at,
  DROP COLUMN overage_state,
  DROP COLUMN overage_state_changed_at;

        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """ALTER TABLE g_sw.tenants
  ADD COLUMN billing_name           VARCHAR(255) DEFAULT NULL,
  ADD COLUMN billing_email          VARCHAR(255) DEFAULT NULL,
  ADD COLUMN billing_address1       VARCHAR(255) DEFAULT NULL,
  ADD COLUMN billing_address2       VARCHAR(255) DEFAULT NULL,
  ADD COLUMN billing_city           VARCHAR(128) DEFAULT NULL,
  ADD COLUMN billing_state          VARCHAR(64)  DEFAULT NULL,
  ADD COLUMN billing_postal_code    VARCHAR(32)  DEFAULT NULL,
  ADD COLUMN billing_country        VARCHAR(64)  DEFAULT NULL,

  ADD COLUMN enforcement_mode       VARCHAR(32)  NOT NULL DEFAULT 'normal',
  ADD COLUMN enforcement_reason     VARCHAR(255) DEFAULT NULL,
  ADD COLUMN enforcement_set_at     DATETIME(6)  DEFAULT NULL,

  ADD COLUMN overage_state          VARCHAR(16)  NOT NULL DEFAULT 'ok',
  ADD COLUMN overage_state_changed_at DATETIME(6) DEFAULT NULL,

  ADD INDEX ix_tenants_enforcement_mode (enforcement_mode),
  ADD INDEX ix_tenants_overage_state (overage_state);
        """
    )
    pass
