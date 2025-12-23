"""alter_environments_add_columns

Revision ID: 1e98c98c3325
Revises: 423b4e4bc275
Create Date: 2025-12-22 16:08:27.293541

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1e98c98c3325'
down_revision: Union[str, Sequence[str], None] = '423b4e4bc275'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE `environments`
        ADD COLUMN waf_role_arn varchar(255),
        ADD COLUMN waf_role_external_id varchar(128);
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE `environments`
        DROP COLUMN waf_role_arn,
        DROP COLUMN waf_role_external_id;
        """
    )
    pass
