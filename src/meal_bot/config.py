"""Configuration and secret loading utilities."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class AppConfig:
    enabled: bool = True
    timezone: str = "America/Recife"
    cutoff_hour: int = 18
    lunch_enabled: bool = True
    dinner_enabled: bool = True
    skip_dates: frozenset[str] = field(default_factory=frozenset)
    max_retries: int = 3
    retry_delay_seconds: int = 5


@dataclass(frozen=True)
class SecretSettings:
    lunch_form_url: str
    dinner_form_url: str
    matricula: str
    nome: str
    curso: str
    send_email_copy: bool
    storage_state_path: str
    auth_storage_state_b64: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    notify_email: str


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_port(raw: str | None, default: int = 587) -> int:
    cleaned = (raw or "").strip().strip("\"'")
    if not cleaned:
        return default
    try:
        return int(cleaned)
    except ValueError as exc:
        raise ValueError("SMTP_PORT must be a numeric port such as 587 or 465.") from exc


def load_config(path: Path) -> AppConfig:
    """Load non-secret schedule and toggle settings from YAML."""
    if not path.exists():
        return AppConfig()
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    lunch_cfg = data.get("lunch") or {}
    dinner_cfg = data.get("dinner") or {}
    raw_skips = data.get("skip_dates") or []
    return AppConfig(
        enabled=bool(data.get("enabled", True)),
        timezone=str(data.get("timezone", "America/Recife")),
        cutoff_hour=int(data.get("cutoff_hour", 18)),
        lunch_enabled=bool(lunch_cfg.get("enabled", True)),
        dinner_enabled=bool(dinner_cfg.get("enabled", True)),
        skip_dates=frozenset(str(d).strip() for d in raw_skips if str(d).strip()),
        max_retries=int(data.get("max_retries", 3)),
        retry_delay_seconds=int(data.get("retry_delay_seconds", 5)),
    )


def load_settings() -> SecretSettings:
    """Load sensitive URLs, respondent fields, session state, and SMTP settings from environment."""
    return SecretSettings(
        lunch_form_url=os.getenv("LUNCH_FORM_URL", "").strip(),
        dinner_form_url=os.getenv("DINNER_FORM_URL", "").strip(),
        matricula=os.getenv("FORM_MATRICULA", "").strip(),
        nome=os.getenv("FORM_NOME", "").strip(),
        curso=os.getenv("FORM_CURSO", "").strip(),
        send_email_copy=_parse_bool(os.getenv("FORM_SEND_EMAIL_COPY"), default=True),
        storage_state_path=(os.getenv("STORAGE_STATE_PATH") or "storage_state.json").strip(),
        auth_storage_state_b64=os.getenv("AUTH_STORAGE_STATE_B64", "").strip(),
        smtp_host=(os.getenv("SMTP_HOST") or "smtp.gmail.com").strip().strip("\"'"),
        smtp_port=_parse_port(os.getenv("SMTP_PORT"), default=587),
        smtp_user=os.getenv("SMTP_USER", "").strip(),
        smtp_password=os.getenv("SMTP_PASSWORD", "").strip(),
        notify_email=os.getenv("NOTIFY_EMAIL", "").strip(),
    )
