"""create tenants

Revision ID: 2ce5fc4d9633
Revises: 
Create Date: 2025-12-13 07:32:23.549462

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2ce5fc4d9633'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


from alembic import op

def upgrade():
    op.execute("""
        CREATE TABLE tenants (
            id BIGINT NOT NULL AUTO_INCREMENT,
            shortcode VARCHAR(32) NOT NULL,
            schema_name VARCHAR(64) NOT NULL,
            display_name VARCHAR(255) DEFAULT NULL,
            is_active TINYINT(1) NOT NULL DEFAULT 1,
            created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
            updated_at DATETIME(6) NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP(6),
            PRIMARY KEY (id),
            UNIQUE KEY uq_tenants_shortcode (shortcode),
            UNIQUE KEY uq_tenants_schema_name (schema_name)
        ) ENGINE=InnoDB;
    """)

def downgrade():
    op.execute("DROP TABLE tenants;")

