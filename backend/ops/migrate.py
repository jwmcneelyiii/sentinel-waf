#!/usr/bin/env python3
import os
import subprocess

# ==== EDIT HERE (once) ====
DB_USER = "nisqually"
DB_PASS = "not-the-real-one-yet"
DB_NAME = "t_env"
# ==========================

os.environ["DB_USER"] = DB_USER
os.environ["DB_PASS"] = DB_PASS
os.environ["DB_NAME"] = DB_NAME

subprocess.run(
    ["alembic", "-c", "alembic/tenant/dev.ini", "upgrade", "head"],
    check=True,
)
