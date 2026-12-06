from pathlib import Path

import pytest

from meal_bot.config import load_config, load_settings


def test_load_config_from_yaml(tmp_path: Path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        """
enabled: false
timezone: America/Recife
cutoff_hour: 17
lunch:
  enabled: true
dinner:
  enabled: false
skip_dates:
  - "2026-12-25"
max_retries: 2
retry_delay_seconds: 1
""",
        encoding="utf-8",
    )
    cfg = load_config(cfg_file)
    assert cfg.enabled is False
    assert cfg.cutoff_hour == 17
    assert cfg.lunch_enabled is True
    assert cfg.dinner_enabled is False
    assert "2026-12-25" in cfg.skip_dates
    assert cfg.max_retries == 2


def test_load_settings_handles_empty_github_secret_env(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "")
    monkeypatch.setenv("SMTP_PORT", "")
    monkeypatch.setenv("FORM_SEND_EMAIL_COPY", "")
    monkeypatch.setenv("STORAGE_STATE_PATH", "")
    settings = load_settings()
    assert settings.smtp_host == "smtp.gmail.com"
    assert settings.smtp_port == 587
    assert settings.send_email_copy is True
    assert settings.storage_state_path == "storage_state.json"


def test_load_settings_strips_quotes_and_rejects_bad_port(monkeypatch):
    monkeypatch.setenv("SMTP_PORT", '"465"')
    monkeypatch.setenv("SMTP_HOST", "'smtp.gmail.com'")
    settings = load_settings()
    assert settings.smtp_port == 465
    assert settings.smtp_host == "smtp.gmail.com"

    monkeypatch.setenv("SMTP_PORT", "not-a-port")
    with pytest.raises(ValueError, match="SMTP_PORT must be a numeric port"):
        load_settings()
