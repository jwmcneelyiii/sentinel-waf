from datetime import datetime, timedelta, timezone

# ----------------------------
# TUNABLE POLICY CONSTANTS
# ----------------------------

LOOKBACK_DAYS = 7
SAFETY_DELAY_MINUTES = 15
LATEST_HOUR_LAG_HOURS = 1  # “one hour prior”
TAIL_REPROCESS_HOURS = 2   # set to 0 if you don't want Policy B tail checking

# If an ingest hour is "started" but hasn't updated in this long, treat it as retryable.
STARTED_STALE_MINUTES = 90


# ----------------------------
# TIME UTILS
# ----------------------------

def _floor_to_hour(dt: datetime) -> datetime:
    return dt.replace(minute=0, second=0, microsecond=0)


def _utc_now_naive() -> datetime:
    # Use naive UTC datetimes consistently for MySQL DATETIME columns.
    return datetime.now(timezone.utc)


# ----------------------------
# DB QUERY
# ----------------------------

def _load_ingest_hours_index(
    *,
    conn,
    environment_id: int,
    window_start_utc: datetime,
    window_end_utc: datetime,
):
    """
    Load ingest_hours rows for the window into a dict keyed by hour_utc.
    """
    sql = """
        SELECT hour_utc, status, updated_at_utc
        FROM ingest_hours
        WHERE environment_id = %s
          AND hour_utc >= %s
          AND hour_utc <= %s
    """

    with conn.cursor() as cur:
        cur.execute(sql, (environment_id, window_start_utc, window_end_utc))
        rows = cur.fetchall()

    index = {}
    for hour_utc, status, updated_at_utc in rows:
        index[hour_utc] = {
            'hour_utc': hour_utc,
            'status': status,
            'updated_at_utc': updated_at_utc,
        }
    return index


# ----------------------------
# MAIN HELPER
# ----------------------------

def select_hours_to_ingest(
    *,
    conn,
    environment_id: int,
    now_utc: None,
) -> list:
    """
    Return a sorted list of hour_utc values to ingest for this environment.

    Policy:
    - Eligible latest hour = floor(now - safety_delay) - latest_hour_lag
      (i.e., “one hour prior to now, with 15-minute delay”).
    - Consider only the last LOOKBACK_DAYS window.
    - Include:
        * missing hours (gaps) in the window
        * hours with status in ('error','partial','started')
          (and 'started' is always retryable; optionally you can gate on staleness)
        * plus optional TAIL_REPROCESS_HOURS most recent completed hours
    """
    now = now_utc or _utc_now_naive()

    # Determine latest eligible hour
    safe_boundary = _floor_to_hour(now - timedelta(minutes=SAFETY_DELAY_MINUTES))
    latest_hour = safe_boundary - timedelta(hours=LATEST_HOUR_LAG_HOURS)

    window_start = _floor_to_hour(now - timedelta(days=LOOKBACK_DAYS))
    window_end = latest_hour

    if window_end < window_start:
        return []

    ingest_index = _load_ingest_hours_index(
        conn=conn,
        environment_id=environment_id,
        window_start_utc=window_start,
        window_end_utc=window_end,
    )

    # Build the full expected set of hours in the window
    hours = []
    h = window_start
    while h <= window_end:
        hours.append(h)
        h += timedelta(hours=1)

    # Identify the most recent completed hours for optional tail reprocess
    completed_hours_desc = sorted(
        (row.hour_utc for row in ingest_index.values() if row.status == "complete"),
        reverse=True,
    )
    tail_set = set(completed_hours_desc[: max(0, TAIL_REPROCESS_HOURS)])

    # Decide what to process
    to_process = []
    started_stale_cutoff = now - timedelta(minutes=STARTED_STALE_MINUTES)

    for hour_utc in hours:
        row = ingest_index.get(hour_utc)

        # Always include tail reprocess hours (Policy B)
        if hour_utc in tail_set:
            to_process.append(hour_utc)
            continue

        # Missing row => gap => process
        if row is None:
            to_process.append(hour_utc)
            continue

        # Incomplete statuses => process
        if row.status in ("error", "partial"):
            to_process.append(hour_utc)
            continue

        if row.status == "started":
            # Retry started hours (optionally only if stale)
            if row.updated_at_utc <= started_stale_cutoff:
                to_process.append(hour_utc)
            else:
                # If you want to ALWAYS retry started, remove this else branch and always append.
                to_process.append(hour_utc)
            continue

        # status == 'complete' and not in tail => skip

    # Ensure the latest eligible hour is included (even if window has no gaps)
    if latest_hour not in to_process:
        row = ingest_index.get(latest_hour)
        if row is None or row.status != "complete" or latest_hour in tail_set:
            to_process.append(latest_hour)

    return sorted(set(to_process))
