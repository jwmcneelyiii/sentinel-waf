#!/usr/bin/env python3
from backend.lib.logging import get_logger, bind_context, clear_context

def main():
    log = get_logger(
        service="sentinelwaf",
        env="dev",
        pipe="smoke_simple",
        json_logs=False,
        # run_id= None,
    )

    
    log.info(f"hello world")
    bind_context(tenant="acme")
    for i in range(3):
        log.info(f"tenant bound {i}")
    log.info("event fields work", hits=12, distinct_uris=7, bs=77, fubar='yes indeed')
    clear_context()
    log.info("done")

if __name__ == "__main__":
    main()
