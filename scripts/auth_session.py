#!/usr/bin/env python3
"""Interactive browser login helper to save/refresh Google session state for meal forms."""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright


PROJECT_ROOT = Path(__file__).resolve().parent.parent
RECIFE_TZ = ZoneInfo("America/Recife")
AUTH_COOKIE_NAMES = {
    "SID",
    "HSID",
    "SSID",
    "APISID",
    "SAPISID",
    "__Secure-1PSID",
    "__Secure-3PSID",
}


def format_expiry(expires: float | int | None) -> str:
    if not expires or expires <= 0:
        return "session (expires when browser closes)"
    dt = datetime.fromtimestamp(expires, tz=timezone.utc).astimezone(RECIFE_TZ)
    days = (dt - datetime.now(RECIFE_TZ)).total_seconds() / 86400
    return f"{dt.strftime('%Y-%m-%d %H:%M %Z')} ({days:.1f} days remaining)"


def print_cookie_report(storage_state: dict) -> None:
    cookies = storage_state.get("cookies", [])
    google_cookies = [
        c
        for c in cookies
        if "google.com" in c.get("domain", "") and c.get("name") in AUTH_COOKIE_NAMES
    ]
    print("\n=== Google Session Cookie Lifetimes (values omitted) ===")
    if not google_cookies:
        print("No Google auth cookies found. Make sure you signed into your Google account.")
        return
    for c in google_cookies:
        print(f"  - {c['name']} ({c['domain']}): expires {format_expiry(c.get('expires'))}")


def main() -> int:
    load_dotenv(PROJECT_ROOT / ".env")

    parser = argparse.ArgumentParser(
        description="Sign into your institutional Google account in a visible browser and export storage_state."
    )
    parser.add_argument(
        "--form-url",
        default=os.getenv("LUNCH_FORM_URL") or os.getenv("DINNER_FORM_URL", "https://accounts.google.com"),
        help="Form URL (or Google login URL) to open in the browser.",
    )
    parser.add_argument(
        "--out",
        default=os.getenv("STORAGE_STATE_PATH", "storage_state.json"),
        help="Output path for Playwright storage_state JSON.",
    )
    args = parser.parse_args()

    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = PROJECT_ROOT / out_path

    launch_args = []
    if not os.environ.get("DISPLAY") and os.environ.get("WAYLAND_DISPLAY"):
        launch_args.append("--ozone-platform=wayland")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,
            args=launch_args,
            ignore_default_args=["--enable-automation"],
        )
        context_kwargs: dict = {"locale": "pt-BR"}
        if out_path.exists():
            context_kwargs["storage_state"] = str(out_path)
            print(f"Loaded existing session state from {out_path}")

        context = browser.new_context(**context_kwargs)
        page = context.new_page()
        page.goto(args.form_url, wait_until="domcontentloaded", timeout=30000)

        print("\n" + "=" * 70)
        print("Browser opened. Please sign into your institutional Google account")
        print("(click 'FAZER LOGIN' if prompted) and confirm the form loads logged in.")
        print("Do NOT submit the form unless you want to record a meal right now.")
        print("=" * 70)
        input("\nPress ENTER here once logged in and ready... ")

        storage_state = context.storage_state(path=str(out_path))
        os.chmod(out_path, 0o600)

        b64_path = Path(f"{out_path}.b64")
        b64_data = base64.b64encode(out_path.read_bytes()).decode("ascii")
        b64_path.write_text(b64_data, encoding="utf-8")
        os.chmod(b64_path, 0o600)

        print(f"\nSaved session state to: {out_path} (chmod 600)")
        print(f"Saved Base64 secret to: {b64_path} (chmod 600)")
        print("Copy the contents of storage_state.json.b64 into GitHub Secret AUTH_STORAGE_STATE_B64.")
        print_cookie_report(storage_state)

        context.close()
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
