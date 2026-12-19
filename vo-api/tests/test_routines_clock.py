"""When a routine is due (app/routines/clock.py): pure functions, no waiting, no database."""

import datetime as dt

import pytest

from app.routines.clock import CATCH_UP, DEFAULT_WEEKDAYS, due_slot, last_slot, next_slot

UTC = dt.UTC
RIYADH = "Asia/Riyadh"  # UTC+3 all year
THU_0730 = dt.datetime(2026, 12, 17, 4, 30, tzinfo=UTC)  # Thursday 17 Dec, 07:30 in Riyadh
FRI_0730 = dt.datetime(2026, 12, 18, 4, 30, tzinfo=UTC)
SAT_0730 = dt.datetime(2026, 12, 19, 4, 30, tzinfo=UTC)
LONG_AGO = dt.datetime(2026, 12, 1, tzinfo=UTC)


def due(now, *, weekdays=DEFAULT_WEEKDAYS, at="07:30", since=LONG_AGO):
    return due_slot(now, weekdays=weekdays, at_local=at, tz=RIYADH, active_since=since)


def test_the_default_week_is_saturday_to_thursday():
    assert sorted(DEFAULT_WEEKDAYS) == [0, 1, 2, 3, 5, 6]  # Friday (4) is not a default


def test_0730_riyadh_is_0430_utc():
    slot = due(THU_0730 + dt.timedelta(seconds=10))
    assert slot.at == THU_0730 and slot.at.tzinfo == UTC and slot.missed is False


def test_nothing_is_due_before_the_time_of_the_day():
    # 07:29 on Thursday: the newest slot is Wednesday's, a day old, so it counts as missed (the runner finds Wednesday's run already there)
    slot = due(THU_0730 - dt.timedelta(minutes=1))
    assert slot.at == THU_0730 - dt.timedelta(days=1) and slot.missed is True


def test_friday_is_skipped_by_default():
    # on Friday morning the newest slot is still Thursday's: there is no Friday slot
    assert last_slot(FRI_0730 + dt.timedelta(minutes=5), DEFAULT_WEEKDAYS, "07:30", RIYADH) == THU_0730
    # and after Thursday's run the next one is Saturday's
    assert next_slot(THU_0730 + dt.timedelta(minutes=1), weekdays=DEFAULT_WEEKDAYS, at_local="07:30", tz=RIYADH) == SAT_0730


def test_friday_runs_when_it_is_chosen():
    every_day = range(7)
    slot = due(FRI_0730 + dt.timedelta(minutes=5), weekdays=every_day)
    assert slot.at == FRI_0730 and slot.missed is False
    assert next_slot(THU_0730 + dt.timedelta(minutes=1), weekdays=every_day, at_local="07:30", tz=RIYADH) == FRI_0730


@pytest.mark.parametrize("late,missed", [
    (dt.timedelta(0), False),
    (dt.timedelta(hours=6), False),  # exactly 6 hours late still runs
    (dt.timedelta(hours=6, seconds=1), True),  # later than that is recorded as missed and not run
    (dt.timedelta(hours=20), True),
])
def test_the_catch_up_edge_is_six_hours(late, missed):
    assert CATCH_UP == dt.timedelta(hours=6)
    slot = due(THU_0730 + late)
    assert slot.at == THU_0730 and slot.missed is missed


def test_nothing_before_active_since():
    approved_at_11 = THU_0730 + dt.timedelta(hours=3, minutes=30)  # approved at 11:00 Riyadh
    assert due(approved_at_11 + dt.timedelta(minutes=1), since=approved_at_11) is None  # the 07:30 slot of that day never runs
    # the next run is Saturday's (Friday is not in the week), not the slot already passed
    assert next_slot(approved_at_11, weekdays=DEFAULT_WEEKDAYS, at_local="07:30", tz=RIYADH, active_since=approved_at_11) == SAT_0730
    # approved before the slot: it runs
    assert due(THU_0730 + dt.timedelta(seconds=5), since=THU_0730 - dt.timedelta(minutes=5)).at == THU_0730


def test_a_routine_never_approved_is_never_due():
    assert due(THU_0730 + dt.timedelta(minutes=1), since=None) is None


def test_no_weekday_means_no_slot():
    assert last_slot(THU_0730, [], "07:30", RIYADH) is None
    assert next_slot(THU_0730, weekdays=[], at_local="07:30", tz=RIYADH) is None


def test_a_late_evening_slot_belongs_to_its_own_local_day():
    # 23:30 on Saturday in Riyadh is 20:30 UTC the same day; at 00:10 Sunday local (21:10 UTC Saturday) it is Saturday's slot that is due
    sat_2330 = dt.datetime(2026, 12, 19, 20, 30, tzinfo=UTC)
    slot = due(sat_2330 + dt.timedelta(minutes=40), at="23:30", weekdays=[5])
    assert slot.at == sat_2330 and slot.missed is False


def test_the_time_takes_ascii_digits_only():
    # "0٧:30" (an Arabic-Indic seven) passed the first pattern, because \d matches every Unicode digit.
    import re

    from app.routines.clock import AT_LOCAL_PATTERN

    assert re.match(AT_LOCAL_PATTERN, "07:30") and re.match(AT_LOCAL_PATTERN, "23:59")
    for bad in ("0٧:30", "٠٧:٣٠", "24:00", "7:30", "07:60"):
        assert not re.match(AT_LOCAL_PATTERN, bad), bad


def test_a_setting_that_is_not_a_finite_number_is_refused():
    from app.routines.registry import KINDS, clean_params

    kind = KINDS["collections_followup"]
    for bad in (float("nan"), float("inf")):
        with pytest.raises(ValueError):
            clean_params(kind, {"owner_id": "00000000-0000-0000-0000-000000000001", "min_amount_sar": bad})
