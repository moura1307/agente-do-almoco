"""SMTP email reporting for daily meal automation runs."""

from __future__ import annotations

import html
import smtplib
from datetime import date
from email.message import EmailMessage

from meal_bot.config import SecretSettings
from meal_bot.google_form import MealResult, SubmissionStatus


_STATUS_ICONS = {
    SubmissionStatus.CONFIRMED: "✅",
    SubmissionStatus.DRY_RUN: "🧪",
    SubmissionStatus.SKIPPED: "⏭️",
    SubmissionStatus.CLOSED: "⚠️",
    SubmissionStatus.AUTH_EXPIRED: "🔑",
    SubmissionStatus.FAILED: "❌",
}


def build_email_subject(target_date: date | None, results: list[MealResult], skip_reason: str | None, dry_run: bool) -> str:
    date_label = target_date.isoformat() if target_date else "N/A"
    prefix = "[Meal Bot - DRY RUN]" if dry_run else "[Meal Bot]"

    if skip_reason:
        return f"{prefix} ⏭️ Skipped ({date_label})"

    statuses = {r.status for r in results}
    if SubmissionStatus.AUTH_EXPIRED in statuses:
        return f"{prefix} 🔑 Google re-login needed ({date_label})"
    if SubmissionStatus.FAILED in statuses:
        return f"{prefix} ❌ Meal confirmation failed ({date_label})"
    if SubmissionStatus.CLOSED in statuses:
        return f"{prefix} ⚠️ Form closed ({date_label})"
    if dry_run:
        return f"{prefix} 🧪 Dry-run passed ({date_label})"
    return f"{prefix} ✅ Meals confirmed for {date_label}"


def send_email_report(
    settings: SecretSettings,
    target_date: date | None,
    results: list[MealResult],
    skip_reason: str | None = None,
    dry_run: bool = False,
) -> None:
    """Send a summary email via SMTP (STARTTLS or SSL) with any failure screenshots attached."""
    if not (settings.smtp_user and settings.smtp_password and settings.notify_email):
        raise ValueError("SMTP_USER, SMTP_PASSWORD, and NOTIFY_EMAIL must be configured to send email.")

    subject = build_email_subject(target_date, results, skip_reason, dry_run)
    date_label = target_date.isoformat() if target_date else "N/A"

    lines = [
        f"Target meal date: {date_label}",
        f"Mode: {'DRY RUN (not submitted)' if dry_run else 'LIVE'}",
        "",
    ]
    if skip_reason:
        lines.append(f"Run skipped: {skip_reason}")
    else:
        for r in results:
            icon = _STATUS_ICONS.get(r.status, "•")
            lines.append(f"- {icon} {r.meal_name}: {r.status.value.upper()} (attempts: {r.attempts}) — {r.message}")

    if any(r.status == SubmissionStatus.AUTH_EXPIRED for r in results):
        lines.extend([
            "",
            "Action required before 18:00 BRT:",
            "1. Run `.venv/bin/python scripts/auth_session.py` on your computer and sign into Google.",
            "2. Update GitHub Secret AUTH_STORAGE_STATE_B64 with the new storage_state.json.b64.",
        ])

    plain_body = "\n".join(lines)

    rows_html = ""
    if skip_reason:
        rows_html = f"<p><strong>Run skipped:</strong> {html.escape(skip_reason)}</p>"
    else:
        items = []
        for r in results:
            icon = _STATUS_ICONS.get(r.status, "•")
            items.append(
                f"<li><strong>{icon} {html.escape(r.meal_name)}</strong>: "
                f"{html.escape(r.status.value.upper())} (attempts: {r.attempts}) — "
                f"{html.escape(r.message)}</li>"
            )
        rows_html = f"<ul>{''.join(items)}</ul>"

    html_body = (
        "<html><body>"
        f"<h3>Meal Automation Report ({html.escape(date_label)})</h3>"
        f"<p><strong>Mode:</strong> {'DRY RUN (not submitted)' if dry_run else 'LIVE'}</p>"
        f"{rows_html}"
        "</body></html>"
    )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_user
    msg["To"] = settings.notify_email
    msg.set_content(plain_body)
    msg.add_alternative(html_body, subtype="html")

    for r in results:
        if r.screenshot_path and r.screenshot_path.exists():
            msg.add_attachment(
                r.screenshot_path.read_bytes(),
                maintype="image",
                subtype="png",
                filename=r.screenshot_path.name,
            )

    if settings.smtp_port == 465:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=30) as server:
            server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
