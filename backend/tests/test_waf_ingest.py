from __future__ import annotations

from datetime import datetime, timezone

from backend.lib.ingest.waf_ingest import (
    render_hourly_prefix,
    _plan_target_hours,
    parse_log_event,
)


def test_render_hourly_prefix_renders_tokens_and_trailing_slash() -> None:
    hour = datetime(2025, 12, 22, 5, 0, 0, tzinfo=timezone.utc)
    tmpl = "waf-logs/waf-logs-envision/{yyyy}/{mm}/{dd}/{hh}/"
    out = render_hourly_prefix(tmpl, hour)
    assert out == "waf-logs/waf-logs-envision/2025/12/22/05/"


def test_plan_target_hours_always_includes_prev_and_now_and_bounded() -> None:
    now = datetime(2025, 12, 23, 4, 0, 0, tzinfo=timezone.utc)
    prev = datetime(2025, 12, 23, 3, 0, 0, tzinfo=timezone.utc)
    window_start = datetime(2025, 12, 23, 0, 0, 0, tzinfo=timezone.utc)

    present = {window_start, prev, now}
    noncomplete = set()
    out = _plan_target_hours(
        now_hour=now,
        prev_hour=prev,
        window_start=window_start,
        window_end=now,
        present_hours=present,
        noncomplete_hours=noncomplete,
        max_hours=2,
    )

    assert out == [prev, now]  # fixed + bounded


def test_parse_log_event_produces_stable_event_hash_and_ip_bytes() -> None:
    event = {
        "timestamp": 1734843787000,
        "action": "BLOCK",
        "terminatingRuleId": "AWS#ManagedRule",
        "httpRequest": {
            "clientIp": "20.78.177.7",
            "country": "US",
            "httpMethod": "GET",
            "uri": "/wp-login.php",
            "headers": [
                {"name": "Host", "value": "example.com"},
                {"name": "User-Agent", "value": "FWAS-1.0"},
            ],
        },
    }

    row1 = parse_log_event(event)
    row2 = parse_log_event(event)
    assert row1 is not None
    assert row2 is not None

    # event_hash is last column, binary(32)
    assert row1[-1] == row2[-1]
    assert isinstance(row1[-1], (bytes, bytearray))
    assert len(row1[-1]) == 32

    # client_ip packed is 2nd column in our tuple (after log_timestamp)
    ip_packed = row1[1]
    assert isinstance(ip_packed, (bytes, bytearray))
    assert len(ip_packed) == 4
