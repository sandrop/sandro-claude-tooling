"""Forecast-math tests for the ccu plugin."""

import datetime as dt
import math
from zoneinfo import ZoneInfo

import pytest
from config import Config
from forecast import active_seconds_between, forecast

NY = ZoneInfo("America/New_York")


def _cfg(blackouts=None):
    return Config(
        tz=NY,
        active_start=dt.time(9, 0),
        active_end=dt.time(23, 0),
        blackouts=blackouts or [],
    )


def test_active_seconds_excludes_off_hours_and_blackouts():
    # 48h window spanning two active days; the middle day is blacked out, so
    # only one 14h active window (08-10) is counted, not two.
    start = dt.datetime(2026, 8, 10, 0, 0, tzinfo=NY)
    end = dt.datetime(2026, 8, 12, 0, 0, tzinfo=NY)
    cfg = _cfg(blackouts=[(dt.date(2026, 8, 11), dt.date(2026, 8, 11))])
    secs = active_seconds_between(start, end, cfg)
    assert secs == pytest.approx(14 * 3600)


def test_active_seconds_no_blackout_counts_both_days():
    start = dt.datetime(2026, 8, 10, 0, 0, tzinfo=NY)
    end = dt.datetime(2026, 8, 12, 0, 0, tzinfo=NY)
    secs = active_seconds_between(start, end, _cfg())
    assert secs == pytest.approx(2 * 14 * 3600)


def test_forecast_emits_exhaustion_and_burndown():
    # Week 08-10 00:00 .. 08-17 00:00 (EDT, no DST change). `now` is placed so
    # exactly half the week's active seconds (49h of 98h) have elapsed.
    reset_dt = dt.datetime(2026, 8, 17, 0, 0, tzinfo=NY)
    now = dt.datetime(2026, 8, 13, 16, 0, tzinfo=NY)  # 49h active elapsed
    cfg = _cfg()

    fc = forecast(used_pct=50.0, reset_dt=reset_dt, now=now, cfg=cfg)

    assert fc.projected_pct == pytest.approx(100.0, abs=0.1)
    assert fc.frac_active_elapsed == pytest.approx(0.5, abs=0.001)
    assert fc.burn_down_pct_per_active_day == pytest.approx(50.0 / 3.5, abs=0.1)
    assert fc.exhaustion_dt is not None
    assert now <= fc.exhaustion_dt <= reset_dt
    # Exhaustion lands inside (or at the edge of) an active window.
    local = fc.exhaustion_dt.astimezone(NY)
    assert cfg.active_start <= local.timetz().replace(tzinfo=None) <= cfg.active_end


def test_forecast_no_exhaustion_when_under_pace():
    # Very low usage with half the week elapsed never reaches 100% before reset.
    reset_dt = dt.datetime(2026, 8, 17, 0, 0, tzinfo=NY)
    now = dt.datetime(2026, 8, 13, 16, 0, tzinfo=NY)
    fc = forecast(used_pct=1.0, reset_dt=reset_dt, now=now, cfg=_cfg())
    assert fc.exhaustion_dt is None
    assert fc.projected_pct == pytest.approx(2.0, abs=0.1)


def test_active_seconds_not_double_counted_across_dst_spring_forward():
    # NY spring-forward 2027-03-14 skips 02:00->03:00, so a whole-day
    # [00:00, 23:59) window is 22h59m of real time, not 23h59m. A naive
    # same-tzinfo subtraction would wrongly report 23h59m.
    full_day = Config(tz=NY, active_start=dt.time(0, 0), active_end=dt.time(23, 59))
    start = dt.datetime(2027, 3, 14, 0, 0, tzinfo=NY)
    end = dt.datetime(2027, 3, 15, 0, 0, tzinfo=NY)
    secs = active_seconds_between(start, end, full_day)
    assert secs == pytest.approx(22 * 3600 + 59 * 60)  # 82740, not 86340


def test_forecast_zero_usage_projects_zero_not_inf():
    # At week start no active time has elapsed; 0% used must project to 0%,
    # not the vacuous inf that would print "Far over budget" at zero usage.
    reset_dt = dt.datetime(2026, 8, 17, 0, 0, tzinfo=NY)
    week_start = reset_dt - dt.timedelta(days=7)
    fc = forecast(used_pct=0.0, reset_dt=reset_dt, now=week_start, cfg=_cfg())
    assert fc.projected_pct == pytest.approx(0.0)
    assert fc.exhaustion_dt is None


# Early-week blend: the projection is pulled toward a 100% prior while less
# than one seventh of the active week has elapsed.
WEEK_START = dt.datetime(2026, 8, 10, 9, 0, tzinfo=NY)
RESET = WEEK_START + dt.timedelta(days=7)


def _screenshot_case(used_pct):
    cfg = Config(tz=NY, active_start=dt.time(7, 0), active_end=dt.time(22, 0))
    now = dt.datetime(2026, 12, 8, 7, 38, 5, tzinfo=NY)
    reset_dt = now + dt.timedelta(days=6, hours=17, minutes=23)
    return now, forecast(used_pct, reset_dt, now, cfg)


def test_forecast_early_week_screenshot_case_is_bounded():
    _, fc = _screenshot_case(2.0)
    assert fc.frac_active_elapsed < 1 / 7
    expected = 2.0 * 7 + (1 - 7 * fc.frac_active_elapsed) * 100.0
    assert fc.projected_pct == pytest.approx(expected, abs=0.01)
    assert 2.0 <= fc.projected_pct < 120.0


def test_forecast_zero_active_elapsed_with_usage_is_finite():
    fc = forecast(2.0, RESET, WEEK_START, _cfg())
    assert fc.projected_pct == pytest.approx(114.0)


def test_forecast_first_minute_after_reset_is_bounded():
    now = WEEK_START + dt.timedelta(minutes=1)
    fc = forecast(1.0, RESET, now, _cfg())
    assert 1.0 <= fc.projected_pct < 110.0


def test_forecast_early_week_burn_down_and_exhaustion_follow_blend():
    now, fc = _screenshot_case(2.0)
    day = 15 * 3600
    rate = (fc.projected_pct - 2.0) / fc.remaining_active_seconds
    assert fc.burn_down_pct_per_active_day == pytest.approx(rate * day, rel=1e-6)
    assert fc.exhaustion_dt is not None
    assert fc.exhaustion_dt > now + dt.timedelta(days=5)

    _, idle = _screenshot_case(0.0)
    assert idle.burn_down_pct_per_active_day == 0.0
    assert idle.exhaustion_dt is None


def test_forecast_early_week_over_pace_stays_above_100_after_blend():
    # 1% used after 30 active minutes: the raw projection is about 196%, the
    # blend damps it to about 103.4%, but it stays above 100% (the verdict text
    # may soften to "Right at the line", the over/under side does not flip).
    now = WEEK_START + dt.timedelta(minutes=30)
    fc = forecast(1.0, RESET, now, _cfg())
    naive = 1.0 / fc.frac_active_elapsed
    assert naive > 100.0
    assert 100.0 < fc.projected_pct < 105.0


def test_forecast_early_week_under_pace_keeps_raw_projection():
    # 2% used after half an active day (frac = 1/14) is under pace: the raw
    # projection (28%) is below the blend, so the min keeps the raw value and
    # burn-down and exhaustion match the naive rate.
    now = WEEK_START + dt.timedelta(hours=7)
    fc = forecast(2.0, RESET, now, _cfg())
    assert fc.frac_active_elapsed < 1 / 7
    assert fc.projected_pct == pytest.approx(2.0 / fc.frac_active_elapsed)
    assert fc.projected_pct == pytest.approx(28.0)
    naive_rate = 2.0 / (7 * 3600)
    assert fc.burn_down_pct_per_active_day == pytest.approx(naive_rate * 14 * 3600)
    assert fc.exhaustion_dt is None


@pytest.mark.parametrize("minutes", [1, 30, 120, 360, 600, 839])
@pytest.mark.parametrize("pace", [0.0, 0.5, 0.99, 1.01, 2.0, 7.0])
def test_forecast_early_week_blend_keeps_pace_side(minutes, pace):
    # Sweep early-week fractions (the first 14h active day is frac < 1/7) and
    # usage chosen so the raw projection is pace * 100%, including values just
    # either side of 100%. The blend may damp the size but never flips the side.
    now = WEEK_START + dt.timedelta(minutes=minutes)
    frac = forecast(0.0, RESET, now, _cfg()).frac_active_elapsed
    assert 0 < frac < 1 / 7
    used_pct = pace * 100.0 * frac
    assert 0.0 <= used_pct <= 100.0
    fc = forecast(used_pct, RESET, now, _cfg())
    naive = used_pct / frac
    assert (naive > 100.0) == (fc.projected_pct > 100.0)
    assert (naive < 100.0) == (fc.projected_pct < 100.0)
    assert used_pct <= fc.projected_pct <= naive + 1e-9


def _active_offset(days):
    # Walk whole 14h active days, then a fraction of one, from the 09:00 start.
    whole = int(days)
    return WEEK_START + dt.timedelta(days=whole, hours=(days - whole) * 14)


@pytest.mark.parametrize("offset", [0, 0.5, 1, 2, 3.5, 6.9])
@pytest.mark.parametrize("used_pct", [0.0, 1.0, 2.0, 10.0, 50.0, 100.0])
def test_forecast_invariants_across_week(offset, used_pct):
    fc = forecast(used_pct, RESET, _active_offset(offset), _cfg())
    assert used_pct <= fc.projected_pct < float("inf")
    if fc.frac_active_elapsed >= 1 / 7 and used_pct > 0:
        assert fc.projected_pct == pytest.approx(used_pct / fc.frac_active_elapsed)


def test_forecast_blend_is_continuous_at_boundary():
    # One 14h active day (frac == 1/7) ends at 08-10 23:00. At 30% used the
    # naive projection near the boundary is about 210%, above the 100% prior,
    # so the first call takes the blend and the second the naive value.
    a = forecast(30.0, RESET, dt.datetime(2026, 8, 10, 22, 59, tzinfo=NY), _cfg())
    b = forecast(30.0, RESET, dt.datetime(2026, 8, 11, 9, 1, tzinfo=NY), _cfg())
    assert a.frac_active_elapsed < 1 / 7 < b.frac_active_elapsed
    blended = 30.0 * 7 + (1 - 7 * a.frac_active_elapsed) * 100.0
    assert a.projected_pct == pytest.approx(blended)
    assert a.projected_pct < 30.0 / a.frac_active_elapsed
    assert b.projected_pct == pytest.approx(30.0 / b.frac_active_elapsed)
    assert abs(a.projected_pct - b.projected_pct) < 0.5


def test_forecast_early_step_moves_pace_at_most_seven_points():
    _, lo = _screenshot_case(2.0)
    _, hi = _screenshot_case(3.0)
    assert hi.projected_pct - lo.projected_pct <= 7.0 + 1e-9


@pytest.mark.parametrize("used_pct, expected", [(2.0, float("inf")), (0.0, 0.0)])
def test_forecast_fully_blacked_out_week_unchanged(used_pct, expected):
    cfg = _cfg(blackouts=[(WEEK_START.date(), RESET.date())])
    now = WEEK_START + dt.timedelta(days=3)
    fc = forecast(used_pct, RESET, now, cfg)
    assert fc.projected_pct == expected
    assert fc.burn_down_pct_per_active_day == 0.0
    assert fc.exhaustion_dt is None


@pytest.mark.parametrize("used_pct", [100.0, 101.0])
def test_forecast_early_week_full_usage(used_pct):
    now = WEEK_START + dt.timedelta(minutes=1)
    fc = forecast(used_pct, RESET, now, _cfg())
    assert fc.exhaustion_dt == now
    assert math.isfinite(fc.projected_pct)
    # Bounded by the blend ceiling, not the naive ~588000% of the first minute.
    assert 100.0 <= fc.projected_pct <= used_pct * 7 + 100.0
