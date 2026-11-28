"""The schedule rules: when the worker starts which kind of run. Pure, no database, no clock."""

from datetime import UTC, datetime, time, timedelta

from app.sync.schedule import RunFacts, ScheduleConfig, decide, last_boundary

CFG = ScheduleConfig(light_minutes=20, full_at=time(2, 0), tz="Asia/Riyadh", full_window_hours=6, retry_minutes=10)


def utc(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=UTC)


def riyadh(y, mo, d, h, mi=0):
    """Riyadh is UTC+3 all year."""
    return utc(y, mo, d, h, mi) - timedelta(hours=3)


def facts(last=None, failed=False, full_ok=None, any_run=True):
    return RunFacts(any_run=any_run, last_started=last, last_failed=failed, last_full_ok_started=full_ok)


NOON = riyadh(2026, 11, 29, 12, 0)  # well outside the night window


def test_a_request_wins_over_everything_even_with_no_run_before():
    d = decide(NOON, facts(any_run=False), CFG, "full")
    assert (d.kind, d.reason) == ("full", "requested")


def test_the_first_load_is_never_automatic_unless_switched_on():
    assert decide(NOON, RunFacts(), CFG) is None
    auto = ScheduleConfig(auto_bootstrap=True)
    assert decide(NOON, RunFacts(), auto).kind == "bootstrap"


def test_light_runs_every_twenty_minutes():
    last = NOON - timedelta(minutes=19)
    assert decide(NOON, facts(last, full_ok=riyadh(2026, 11, 29, 2, 10)), CFG) is None
    d = decide(NOON + timedelta(minutes=1), facts(last, full_ok=riyadh(2026, 11, 29, 2, 10)), CFG)
    assert (d.kind, d.reason) == ("light", "interval")


def test_after_a_failed_run_it_waits_the_retry_gap_not_the_light_interval():
    last = NOON - timedelta(minutes=5)
    assert decide(NOON, facts(last, failed=True, full_ok=riyadh(2026, 11, 29, 2, 10)), CFG) is None
    again = decide(NOON + timedelta(minutes=5), facts(last, failed=True, full_ok=riyadh(2026, 11, 29, 2, 10)), CFG)
    assert again.kind == "light"  # 10 minutes after the failure, sooner than the 20-minute rhythm


def test_the_nightly_full_pass_is_due_after_two_in_the_morning_riyadh_time_and_beats_the_light_interval():
    now = riyadh(2026, 11, 29, 2, 5)
    d = decide(now, facts(now - timedelta(minutes=3), full_ok=riyadh(2026, 11, 28, 2, 10)), CFG)
    assert (d.kind, d.reason) == ("full", "nightly")  # a light run began 3 minutes ago; the night pass does not wait


def test_one_minute_before_two_it_is_still_yesterdays_pass():
    now = riyadh(2026, 11, 29, 1, 59)
    done_yesterday = riyadh(2026, 11, 28, 2, 10)
    d = decide(now, facts(now - timedelta(minutes=30), full_ok=done_yesterday), CFG)
    assert d.kind == "light"  # outside the window and nothing owed


def test_the_nightly_pass_runs_once_per_night():
    now = riyadh(2026, 11, 29, 3, 0)
    ran = decide(now, facts(now - timedelta(minutes=30), full_ok=riyadh(2026, 11, 29, 2, 1)), CFG)
    assert ran.kind == "light"  # done tonight: only the normal rhythm is left


def test_a_failed_nightly_pass_is_retried_inside_the_window_but_not_after_it():
    failed_at = riyadh(2026, 11, 29, 2, 1)
    yesterday = riyadh(2026, 11, 28, 2, 10)
    retry = decide(riyadh(2026, 11, 29, 2, 20), facts(failed_at, failed=True, full_ok=yesterday), CFG)
    assert (retry.kind, retry.reason) == ("full", "nightly")
    late = decide(riyadh(2026, 11, 29, 8, 30), facts(failed_at, failed=True, full_ok=yesterday), CFG)
    assert late.kind == "light"  # past the 6-hour window: wait for tomorrow night rather than a heavy pass at midday


def test_a_missed_night_is_not_caught_up_at_midday():
    d = decide(NOON, facts(NOON - timedelta(minutes=25), full_ok=riyadh(2026, 11, 27, 2, 5)), CFG)
    assert d.kind == "light"


def test_the_window_can_cross_midnight():
    cfg = ScheduleConfig(full_at=time(23, 30), full_window_hours=6)
    now = riyadh(2026, 11, 30, 0, 10)
    assert last_boundary(now, cfg.full_at, cfg.tz) == riyadh(2026, 11, 29, 23, 30).astimezone(last_boundary(now, cfg.full_at, cfg.tz).tzinfo)
    d = decide(now, facts(now - timedelta(minutes=5), full_ok=riyadh(2026, 11, 29, 2, 0)), cfg)
    assert d.kind == "full"


def test_the_boundary_follows_the_clients_time_zone_not_utc():
    # 23:30 UTC on the 28th is 02:30 on the 29th in Riyadh: the 29th's pass is due
    now = utc(2026, 11, 28, 23, 30)
    d = decide(now, facts(now - timedelta(minutes=30), full_ok=utc(2026, 11, 27, 23, 10)), CFG)
    assert d.kind == "full"


def test_until_one_full_load_has_succeeded_the_worker_retries_a_full_load_not_a_light_run():
    failed_load = facts(NOON - timedelta(minutes=11), failed=True, full_ok=None)
    d = decide(NOON, failed_load, CFG)
    assert (d.kind, d.reason) == ("full", "load_incomplete")
    assert decide(NOON - timedelta(minutes=5), failed_load, CFG) is None  # but not before the retry gap
    light_only = facts(NOON - timedelta(minutes=30), full_ok=None)  # only light runs ever happened
    assert decide(NOON, light_only, CFG).kind == "full"
