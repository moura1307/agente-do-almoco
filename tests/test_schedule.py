from datetime import date, datetime
from zoneinfo import ZoneInfo

from meal_bot.config import AppConfig
from meal_bot.schedule import check_run_eligibility, compute_target_meal_date

TZ = ZoneInfo("America/Recife")


def test_compute_target_meal_date_weekdays():
    # Monday -> Tuesday
    assert compute_target_meal_date(datetime(2026, 12, 7, 10, 30, tzinfo=TZ)) == date(2026, 12, 8)
    # Thursday -> Friday
    assert compute_target_meal_date(datetime(2026, 12, 10, 10, 30, tzinfo=TZ)) == date(2026, 12, 11)
    # Friday -> Monday
    assert compute_target_meal_date(datetime(2026, 12, 11, 10, 30, tzinfo=TZ)) == date(2026, 12, 14)


def test_compute_target_meal_date_weekend_and_override():
    # Saturday / Sunday -> None by default
    assert compute_target_meal_date(datetime(2026, 12, 5, 10, 30, tzinfo=TZ)) is None
    assert compute_target_meal_date(datetime(2026, 12, 6, 10, 30, tzinfo=TZ)) is None
    # Explicit override works any day
    assert compute_target_meal_date(datetime(2026, 12, 5, 10, 30, tzinfo=TZ), "2026-12-07") == date(2026, 12, 7)


def test_check_run_eligibility_guards():
    now_ok = datetime(2026, 12, 7, 10, 30, tzinfo=TZ)
    target = date(2026, 12, 8)

    assert check_run_eligibility(AppConfig(), now_ok, target) == (True, None)

    disabled = AppConfig(enabled=False)
    ok, reason = check_run_eligibility(disabled, now_ok, target)
    assert not ok and "disabled" in reason.lower()

    skipped = AppConfig(skip_dates=frozenset({"2026-12-08"}))
    ok, reason = check_run_eligibility(skipped, now_ok, target)
    assert not ok and "skip_dates" in reason

    late = datetime(2026, 12, 7, 18, 0, tzinfo=TZ)
    ok, reason = check_run_eligibility(AppConfig(), late, target)
    assert not ok and "cutoff" in reason.lower()

    # Force bypasses enabled, skip_dates, and cutoff
    assert check_run_eligibility(disabled, late, target, force=True) == (True, None)
    assert check_run_eligibility(skipped, late, target, force=True) == (True, None)
