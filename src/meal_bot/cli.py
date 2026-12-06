"""CLI entrypoint for weekday meal registration automation."""

from __future__ import annotations

import argparse
import base64
import binascii
import os
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

from meal_bot.config import SecretSettings, load_config, load_settings
from meal_bot.google_form import MealResult, SubmissionStatus, submit_meal_with_retries
from meal_bot.notifier import send_email_report
from meal_bot.schedule import check_run_eligibility, compute_target_meal_date

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


@contextmanager
def resolve_storage_state_file(settings: SecretSettings) -> Iterator[Path]:
    """Yield a readable storage_state JSON path, decoding Base64 into a temp file if provided."""
    if settings.auth_storage_state_b64:
        compact_b64 = "".join(settings.auth_storage_state_b64.split())
        try:
            decoded = base64.b64decode(compact_b64, validate=True)
        except binascii.Error as exc:
            raise ValueError("AUTH_STORAGE_STATE_B64 is not valid Base64.") from exc

        tmp = tempfile.NamedTemporaryFile(prefix="storage_state_", suffix=".json", delete=False)
        tmp_path = Path(tmp.name)
        try:
            tmp.write(decoded)
            tmp.flush()
            tmp.close()
            os.chmod(tmp_path, 0o600)
            yield tmp_path
        finally:
            tmp_path.unlink(missing_ok=True)
        return

    path = Path(settings.storage_state_path)
    if not path.is_absolute() and not path.exists():
        candidate = PROJECT_ROOT / path
        if candidate.exists():
            path = candidate
    if not path.exists():
        raise FileNotFoundError(
            "Session state file not found. Run scripts/auth_session.py or configure AUTH_STORAGE_STATE_B64."
        )
    yield path


def _validate_required_settings(settings: SecretSettings, run_lunch: bool, run_dinner: bool) -> list[str]:
    missing: list[str] = []
    if run_lunch and not settings.lunch_form_url:
        missing.append("LUNCH_FORM_URL")
    if run_dinner and not settings.dinner_form_url:
        missing.append("DINNER_FORM_URL")
    if (run_lunch or run_dinner):
        if not settings.matricula:
            missing.append("FORM_MATRICULA")
        if not settings.nome:
            missing.append("FORM_NOME")
        if not settings.curso:
            missing.append("FORM_CURSO")
    return missing


def _should_notify(settings: SecretSettings, no_email: bool) -> bool:
    if no_email:
        return False
    return bool(settings.smtp_user and settings.smtp_password and settings.notify_email)


def main(argv: list[str] | None = None) -> int:
    load_dotenv(PROJECT_ROOT / ".env")
    load_dotenv()

    parser = argparse.ArgumentParser(description="Confirm IFPB campus meals on Google Forms.")
    parser.add_argument("--config", default=str(PROJECT_ROOT / "config.yaml"), help="Path to YAML config file.")
    parser.add_argument("--date", default=None, help="Explicit target meal date (YYYY-MM-DD).")
    parser.add_argument("--meal", choices=("both", "lunch", "dinner"), default="both", help="Which meals to process.")
    parser.add_argument("--dry-run", action="store_true", help="Fill and validate forms without submitting.")
    parser.add_argument("--force", action="store_true", help="Ignore config.yaml enabled/skip_dates/cutoff guards.")
    parser.add_argument("--no-email", action="store_true", help="Skip sending SMTP email summary.")
    args = parser.parse_args(argv)

    config = load_config(Path(args.config))
    settings = load_settings()
    now = datetime.now(ZoneInfo(config.timezone))
    target_date = compute_target_meal_date(now, override_date=args.date)
    eligible, skip_reason = check_run_eligibility(config, now, target_date, force=args.force)

    print(f"Run time ({config.timezone}): {now.strftime('%Y-%m-%d %H:%M')}")
    print(f"Target meal date: {target_date.isoformat() if target_date else 'None'}")
    print(f"Mode: {'dry-run' if args.dry_run else 'live'}")

    results: list[MealResult] = []
    exit_code = 0

    if not eligible:
        print(f"Skipped: {skip_reason}")
        if _should_notify(settings, args.no_email):
            send_email_report(settings, target_date, results, skip_reason=skip_reason, dry_run=args.dry_run)
            print("Email notification sent.")
        return 0

    run_lunch = args.meal in ("both", "lunch") and (config.lunch_enabled or args.force)
    run_dinner = args.meal in ("both", "dinner") and (config.dinner_enabled or args.force)

    if not run_lunch and not run_dinner:
        skip_msg = "Both lunch and dinner are disabled for this run."
        print(f"Skipped: {skip_msg}")
        if _should_notify(settings, args.no_email):
            send_email_report(settings, target_date, results, skip_reason=skip_msg, dry_run=args.dry_run)
            print("Email notification sent.")
        return 0

    missing = _validate_required_settings(settings, run_lunch, run_dinner)
    if missing:
        msg = f"Missing required environment variables: {', '.join(missing)}"
        print(msg, file=sys.stderr)
        results.append(MealResult(meal_name="Configuration", status=SubmissionStatus.FAILED, message=msg))
        if _should_notify(settings, args.no_email):
            send_email_report(settings, target_date, results, dry_run=args.dry_run)
        return 1

    meals: list[tuple[str, str]] = []
    if run_lunch:
        meals.append(("Almoço", settings.lunch_form_url))
    if run_dinner:
        meals.append(("Jantar", settings.dinner_form_url))

    with tempfile.TemporaryDirectory(prefix="meal_shots_") as tmp_dir:
        screenshot_dir = Path(tmp_dir)
        try:
            with resolve_storage_state_file(settings) as state_path:
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True)
                    context = browser.new_context(locale="pt-BR", storage_state=str(state_path))
                    try:
                        for meal_name, form_url in meals:
                            res = submit_meal_with_retries(
                                context=context,
                                meal_name=meal_name,
                                form_url=form_url,
                                matricula=settings.matricula,
                                nome=settings.nome,
                                curso=settings.curso,
                                send_email_copy=settings.send_email_copy,
                                dry_run=args.dry_run,
                                max_retries=config.max_retries,
                                retry_delay_seconds=config.retry_delay_seconds,
                                screenshot_dir=screenshot_dir,
                            )
                            results.append(res)
                            print(f"[{res.meal_name}] status={res.status.value} attempts={res.attempts} msg={res.message}")
                    finally:
                        context.close()
                        browser.close()
        except (FileNotFoundError, ValueError) as exc:
            results.append(
                MealResult(
                    meal_name="Session",
                    status=SubmissionStatus.AUTH_EXPIRED,
                    message=str(exc),
                )
            )
            print(f"[Session] status=auth_expired msg={exc}")

        if _should_notify(settings, args.no_email):
            send_email_report(settings, target_date, results, dry_run=args.dry_run)
            print("Email notification sent.")

    if any(r.status in (SubmissionStatus.FAILED, SubmissionStatus.AUTH_EXPIRED) for r in results):
        exit_code = 1

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
