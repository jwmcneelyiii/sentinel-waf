"""
Edit ONLY this file when you want a new tenant DDL migration.
Then run: python ops/make_and_apply_tenant_revision.py
"""

MESSAGE = "create waf_flattened"

UP_SQL = r"""
-- put your UPGRADE DDL here
-- example:
-- CREATE TABLE example_table (
--   id BIGINT NOT NULL AUTO_INCREMENT,
--   PRIMARY KEY (id)
-- ) ENGINE=InnoDB;
"""

DOWN_SQL = r"""
-- put your DOWNGRADE DDL here
-- example:
-- DROP TABLE example_table;
"""
