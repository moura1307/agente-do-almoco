from datetime import date
from pathlib import Path

from meal_bot.config import SecretSettings
from meal_bot.google_form import MealResult, SubmissionStatus
from meal_bot.notifier import build_email_subject, send_email_report


def _dummy_settings() -> SecretSettings:
    return SecretSettings(
        lunch_form_url="",
        dinner_form_url="",
        matricula="",
        nome="",
        curso="",
        send_email_copy=True,
        storage_state_path="storage_state.json",
        auth_storage_state_b64="",
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_user="sender@example.com",
        smtp_password="secret",
        notify_email="dest@example.com",
    )


def test_build_email_subject_variants():
    d = date(2026, 12, 7)
    ok = [MealResult("Almoço", SubmissionStatus.CONFIRMED, "ok")]
    assert "✅" in build_email_subject(d, ok, None, dry_run=False)

    dry = [MealResult("Almoço", SubmissionStatus.DRY_RUN, "ok")]
    assert "DRY RUN" in build_email_subject(d, dry, None, dry_run=True)

    auth = [MealResult("Jantar", SubmissionStatus.AUTH_EXPIRED, "expired")]
    assert "🔑" in build_email_subject(d, auth, None, dry_run=False)

    fail = [MealResult("Jantar", SubmissionStatus.FAILED, "boom")]
    assert "❌" in build_email_subject(d, fail, None, dry_run=False)

    closed = [MealResult("Almoço", SubmissionStatus.CLOSED, "closed")]
    assert "⚠️" in build_email_subject(d, closed, None, dry_run=False)

    assert "⏭️" in build_email_subject(d, [], "Holiday", dry_run=False)


def test_send_email_report_attaches_screenshot(monkeypatch, tmp_path: Path):
    sent_messages = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=30):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            pass

        def starttls(self):
            pass

        def login(self, user, password):
            assert user == "sender@example.com"

        def send_message(self, msg):
            sent_messages.append(msg)

    monkeypatch.setattr("meal_bot.notifier.smtplib.SMTP", FakeSMTP)
    shot = tmp_path / "almoco_status.png"
    shot.write_bytes(b"\x89PNG\r\n\x1a\n")

    results = [
        MealResult("Almoço", SubmissionStatus.FAILED, "timeout", attempts=3, screenshot_path=shot),
        MealResult("Jantar", SubmissionStatus.CONFIRMED, "ok", attempts=1),
    ]
    send_email_report(_dummy_settings(), date(2026, 12, 7), results, dry_run=False)

    assert len(sent_messages) == 1
    msg = sent_messages[0]
    assert msg["To"] == "dest@example.com"
    attachments = list(msg.iter_attachments())
    assert len(attachments) == 1
    assert attachments[0].get_filename() == "almoco_status.png"
