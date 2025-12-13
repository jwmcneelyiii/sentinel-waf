"""create_waf_raw

Revision ID: 8e21bfee1ba9
Revises: 
Create Date: 2025-12-12 16:59:20.130928

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8e21bfee1ba9'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE `waf_raw` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,

  `action` VARCHAR(20) DEFAULT NULL,
  `http_method` VARCHAR(10) DEFAULT NULL,
  `host` VARCHAR(255) DEFAULT NULL,

  `uri` TEXT,
  `uri_hash` BINARY(16) NOT NULL,
  `query_string` TEXT,

  `client_ip` VARCHAR(45) NOT NULL,
  `client_ip_bin` VARBINARY(16) NOT NULL,
  `ip_net_bin` VARBINARY(16) NOT NULL,
  `ip_net_prefix` TINYINT UNSIGNED NOT NULL,
  `ip_version` TINYINT UNSIGNED NOT NULL,

  `user_agent` TEXT,
  `user_agent_hash` BINARY(16) DEFAULT NULL,
  `referer` TEXT,
  `accept_language` VARCHAR(255) DEFAULT NULL,
  `x_forwarded_for` VARCHAR(255) DEFAULT NULL,

  `ts` DATETIME(6) NOT NULL,
  `waf_ts_ms` BIGINT NOT NULL,

  `log_date` DATE GENERATED ALWAYS AS (CAST(`ts` AS DATE)) STORED,
  `log_hour` TINYINT GENERATED ALWAYS AS (HOUR(`ts`)) STORED,

  `country` CHAR(2) DEFAULT NULL,
  `terminatingruleid` VARCHAR(255) DEFAULT NULL,
  `nonterminatingmatchingrules_json` JSON DEFAULT NULL,

  PRIMARY KEY (`id`),

  UNIQUE KEY `uq_waf_raw_event` (`waf_ts_ms`,`client_ip_bin`,`http_method`,`uri_hash`),

  KEY `ix_waf_raw_logdate` (`log_date`),
  KEY `ix_waf_raw_logdate_action` (`log_date`,`action`),
  KEY `ix_waf_raw_logdate_host` (`log_date`,`host`),
  KEY `ix_waf_raw_logdate_rule` (`log_date`,`terminatingruleid`),
  KEY `ix_waf_raw_logdate_ipexact` (`log_date`,`client_ip_bin`),
  KEY `ix_waf_raw_logdate_ipnet` (`log_date`,`ip_net_prefix`,`ip_net_bin`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
""")
    pass


def downgrade() -> None:
    """DROP TABLE IF EXISTS `waf_raw`;"""
    pass
