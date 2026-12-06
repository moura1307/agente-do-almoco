"""Target meal date calculation and run eligibility rules."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from meal_bot.config import AppConfig


def compute_target_meal_date(now: datetime, override_date: str | None = None) -> date | None:
    """Return the meal date to confirm for `now`.

    - Mon-Thu: confirms the next calendar day (Tue-Fri).
    - Fri: confirms next Monday (+3 days).
    - Sat-Sun: returns None unless `override_date` is provided.
    """
    if override_date and override_date.strip():
        return date.fromisoformat(override_date.strip())

    weekday = now.weekday()
    if weekday in (0, 1, 2, 3):
        return now.date() + timedelta(days=1)
    if weekday == 4:
        return now.date() + timedelta(days=3)
    return None


def check_run_eligibility(
    config: AppConfig,
    now: datetime,
    target_date: date | None,
    force: bool = False,
) -> tuple[bool, str | None]:
    """Determine whether the automation should proceed for the computed target date."""
    if not force and not config.enabled:
        return False, "Automation is disabled in config.yaml (enabled: false)."
    if target_date is None:
        return False, "No meal target scheduled for weekend runs (use --date to override)."
    if not force and target_date.isoformat() in config.skip_dates:
        return False, f"Target date {target_date.isoformat()} is listed in skip_dates."
    if not force and now.hour >= config.cutoff_hour:
        return (
            False,
            f"Current time ({now.strftime('%H:%M')}) is past the {config.cutoff_hour:02d}:00 cutoff.",
        )
    return True, None
