"""alter_environments_id_autoincrement

Revision ID: 423b4e4bc275
Revises: 513742adb752
Create Date: 2025-12-22 11:56:40.222004

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '423b4e4bc275'
down_revision: Union[str, Sequence[str], None] = '513742adb752'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE environments
  MODIFY COLUMN id int NOT NULL AUTO_INCREMENT;
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE environments
  MODIFY COLUMN id int NOT NULL;
        """
    )
    pass
