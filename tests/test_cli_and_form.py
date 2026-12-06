import base64
from pathlib import Path

import pytest

from meal_bot.cli import resolve_storage_state_file
from meal_bot.config import SecretSettings
from meal_bot.google_form import MealResult, SubmissionStatus, submit_meal_with_retries


def _settings_with_b64(b64_val: str, path_val: str = "missing.json") -> SecretSettings:
    return SecretSettings(
        lunch_form_url="",
        dinner_form_url="",
        matricula="",
        nome="",
        curso="",
        send_email_copy=True,
        storage_state_path=path_val,
        auth_storage_state_b64=b64_val,
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        smtp_user="",
        smtp_password="",
        notify_email="",
    )


def test_resolve_storage_state_b64_roundtrip_and_cleanup():
    payload = b'{"cookies": []}'
    b64 = base64.b64encode(payload).decode("ascii")
    wrapped_b64 = f"{b64[:8]}\n  {b64[8:]}\n"
    with resolve_storage_state_file(_settings_with_b64(wrapped_b64)) as path:
        assert path.exists()
        assert path.read_bytes() == payload
        saved_path = path
    assert not saved_path.exists()


def test_resolve_storage_state_invalid_b64():
    with pytest.raises(ValueError, match="Base64"):
        with resolve_storage_state_file(_settings_with_b64("not-valid-b64!!!")):
            pass


def test_submit_meal_with_retries_retries_only_transient(monkeypatch):
    calls = []

    def fake_once(**kwargs):
        calls.append(kwargs.get("screenshot_dir"))
        if len(calls) < 2:
            return MealResult("Almoço", SubmissionStatus.FAILED, "transient")
        return MealResult("Almoço", SubmissionStatus.CONFIRMED, "ok")

    monkeypatch.setattr("meal_bot.google_form.submit_google_form_once", fake_once)
    monkeypatch.setattr("meal_bot.google_form.time.sleep", lambda _s: None)

    res = submit_meal_with_retries(
        context=None,  # type: ignore[arg-type]
        meal_name="Almoço",
        form_url="https://example.com",
        matricula="1",
        nome="A",
        curso="C",
        send_email_copy=True,
        dry_run=False,
        max_retries=3,
        retry_delay_seconds=1,
        screenshot_dir=Path("/tmp"),
    )
    assert res.status == SubmissionStatus.CONFIRMED
    assert res.attempts == 2
    assert calls == [None, None]


def test_submit_meal_with_retries_fails_fast_on_auth_expired(monkeypatch):
    calls = 0

    def fake_once(**kwargs):
        nonlocal calls
        calls += 1
        return MealResult("Jantar", SubmissionStatus.AUTH_EXPIRED, "login required")

    monkeypatch.setattr("meal_bot.google_form.submit_google_form_once", fake_once)
    res = submit_meal_with_retries(
        context=None,  # type: ignore[arg-type]
        meal_name="Jantar",
        form_url="https://example.com",
        matricula="1",
        nome="A",
        curso="C",
        send_email_copy=True,
        dry_run=False,
        max_retries=3,
    )
    assert res.status == SubmissionStatus.AUTH_EXPIRED
    assert calls == 1
