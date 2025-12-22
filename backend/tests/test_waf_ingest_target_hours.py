from datetime import datetime, timedelta, timezone

from backend.lib.ingest.waf_ingest import _plan_target_hours


def _h(y, m, d, hh):
    return datetime(y, m, d, hh, 0, 0, 0, tzinfo=timezone.utc)


def test_plan_includes_prev_and_now_even_if_everything_complete():
    now = _h(2025, 12, 22, 5)
    prev = _h(2025, 12, 22, 4)
    start = _h(2025, 12, 22, 0)
    end = now

    present = { _h(2025,12,22,h) for h in range(0,6) }  # all present
    noncomplete = set()  # none partial/error

    out = _plan_target_hours(
        now_hour=now,
        prev_hour=prev,
        window_start=start,
        window_end=end,
        present_hours=present,
        noncomplete_hours=noncomplete,
        max_hours=24,
    )
    assert out[0] == prev
    assert out[1] == now
    assert len(out) == 2


def test_plan_gapfills_missing_hours_in_window_oldest_first():
    now = _h(2025, 12, 22, 5)
    prev = _h(2025, 12, 22, 4)
    start = _h(2025, 12, 22, 0)
    end = now

    # Missing hour 2 entirely
    present = {_h(2025,12,22,0), _h(2025,12,22,1), _h(2025,12,22,3), _h(2025,12,22,4), _h(2025,12,22,5)}
    noncomplete = set()

    out = _plan_target_hours(
        now_hour=now,
        prev_hour=prev,
        window_start=start,
        window_end=end,
        present_hours=present,
        noncomplete_hours=noncomplete,
        max_hours=10,
    )
    assert out[:2] == [prev, now]
    assert _h(2025,12,22,2) in out
    # Only one missing, so total should be 3
    assert len(out) == 3


def test_plan_gapfills_partial_and_error_hours():
    now = _h(2025, 12, 22, 5)
    prev = _h(2025, 12, 22, 4)
    start = _h(2025, 12, 22, 0)
    end = now

    present = { _h(2025,12,22,h) for h in range(0,6) }
    noncomplete = {_h(2025,12,22,1), _h(2025,12,22,3)}

    out = _plan_target_hours(
        now_hour=now,
        prev_hour=prev,
        window_start=start,
        window_end=end,
        present_hours=present,
        noncomplete_hours=noncomplete,
        max_hours=10,
    )
    assert out[:2] == [prev, now]
    assert _h(2025,12,22,1) in out
    assert _h(2025,12,22,3) in out
    assert len(out) == 4  # prev + now + 2 gapfill


def test_plan_respects_max_hours_without_dropping_prev_now():
    now = _h(2025, 12, 22, 5)
    prev = _h(2025, 12, 22, 4)
    start = _h(2025, 12, 22, 0)
    end = now

    present = {_h(2025,12,22,0), _h(2025,12,22,5)}  # lots missing
    noncomplete = set()

    out = _plan_target_hours(
        now_hour=now,
        prev_hour=prev,
        window_start=start,
        window_end=end,
        present_hours=present,
        noncomplete_hours=noncomplete,
        max_hours=3,
    )
    # must keep fixed
    assert out[0] == prev
    assert out[1] == now
    assert len(out) == 3
    # third should be oldest missing (hour 1)
    assert out[2] == _h(2025,12,22,1)
