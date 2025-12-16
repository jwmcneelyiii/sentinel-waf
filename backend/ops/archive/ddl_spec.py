"""
Edit ONLY this file when you want a new tenant DDL migration.
Then run: python ops/make_and_apply_tenant_revision.py
"""

MESSAGE = "drop example and smoketest tables"

UP_SQL = r"""
DROP TABLE IF EXISTS example_table, zz_sw_smoketest_20251213;
"""


DOWN_SQL = r"""
-- Intentionally irreversible
-- These were example/smoketest tables and are not restored
"""

