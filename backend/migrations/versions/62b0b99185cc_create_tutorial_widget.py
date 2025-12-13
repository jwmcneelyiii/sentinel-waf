"""create tutorial_widget

Revision ID: 62b0b99185cc
Revises: 8e21bfee1ba9
Create Date: 2025-12-13 06:17:16.438037

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '62b0b99185cc'
down_revision: Union[str, Sequence[str], None] = '8e21bfee1ba9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.execute("""
        CREATE TABLE tutorial_widget (
            id BIGINT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(100) NOT NULL
        );
    """)

def downgrade():
    op.execute("DROP TABLE tutorial_widget;")

