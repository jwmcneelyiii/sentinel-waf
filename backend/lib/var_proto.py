"""prototype file with no dangerous data to be pushed to github.
This file should be copied to var.py and filled in with actual working values"""

# backend/lib/var_proto.py

# DB_CONNECT = {
#     "dev_local_tunnel": {
#         "driver": "mysql+pymysql",
#         "host": "127.0.0.1",
#         "port": 3307,
#         "user": "admin",
#         "password": "REPLACE_ME",
#     }
# }

# backend/lib/var_proto.py
DB_CONNECT = {
    "dev": {
        "driver": "mysql+pymysql",
        "host": "127.0.0.1",
        "port": 3307,
        "user": "admin",
        "password": "password",
    },
    "stg": {
        "driver": "mysql+pymysql",
        "host": "127.0.0.1",
        "port": 3308,
        "user": "admin",
        "password": "password",
    },
    "prd": {
        "driver": "mysql+pymysql",
        "host": "127.0.0.1",
        "port": 3309,
        "user": "admin",
        "password": "password",
    },
}
