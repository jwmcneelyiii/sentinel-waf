#!/bin/bash
python3 - <<'PY'
import secrets
print("sentinelwaf-envisiondata-dev-" + secrets.token_urlsafe(18).replace("_","-"))
PY