"""Playwright automation for IFPB restaurant Google Forms."""

from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from playwright.sync_api import (
    BrowserContext,
    Error as PlaywrightError,
    Locator,
    Page,
    TimeoutError as PlaywrightTimeoutError,
)


class SubmissionStatus(str, Enum):
    CONFIRMED = "confirmed"
    DRY_RUN = "dry_run"
    SKIPPED = "skipped"
    CLOSED = "closed"
    AUTH_EXPIRED = "auth_expired"
    FAILED = "failed"


@dataclass(frozen=True)
class MealResult:
    meal_name: str
    status: SubmissionStatus
    message: str
    attempts: int = 1
    screenshot_path: Path | None = None


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(stripped.casefold().split())


def _find_question_item(page: Page, heading_keyword: str) -> Locator:
    target = _normalize(heading_keyword)
    items = page.locator('[role="listitem"]')
    count = items.count()
    for idx in range(count):
        item = items.nth(idx)
        heading_loc = item.locator('[role="heading"]').first
        raw_text = heading_loc.inner_text() if heading_loc.count() > 0 else item.inner_text()
        norm_text = _normalize(raw_text)
        if norm_text.startswith(target) or target in norm_text:
            return item
    raise RuntimeError(f"Form question '{heading_keyword}' not found on page.")


def _find_email_checkbox(page: Page) -> Locator | None:
    checkboxes = page.locator('[role="checkbox"]')
    for idx in range(checkboxes.count()):
        cb = checkboxes.nth(idx)
        aria_label = _normalize(cb.get_attribute("aria-label") or "")
        if "e-mail" in aria_label or "email" in aria_label:
            return cb
    return None


def _handle_email_checkbox(page: Page, send_email_copy: bool) -> None:
    checkbox = _find_email_checkbox(page)
    if checkbox is None:
        return
    expected = "true" if send_email_copy else "false"
    if checkbox.get_attribute("aria-checked") == expected:
        return
    checkbox.scroll_into_view_if_needed()
    checkbox.click()
    page.wait_for_timeout(300)
    if checkbox.get_attribute("aria-checked") != expected:
        checkbox.focus()
        page.keyboard.press("Space")
        page.wait_for_timeout(300)
    if checkbox.get_attribute("aria-checked") != expected:
        raise RuntimeError("Failed to toggle email recording checkbox.")


def _fill_text_question(page: Page, heading: str, value: str) -> None:
    item = _find_question_item(page, heading)
    field = item.locator('input[type="text"], textarea').first
    field.fill(value)
    if field.input_value() != value:
        raise RuntimeError(f"Value verification failed for '{heading}'.")


def _select_course_option(page: Page, curso: str) -> None:
    item = _find_question_item(page, "Curso")
    target = _normalize(curso)
    radios = item.locator('[role="radio"]')
    chosen: Locator | None = None
    other_radio: Locator | None = None

    for idx in range(radios.count()):
        radio = radios.nth(idx)
        data_val = radio.get_attribute("data-value") or ""
        aria_lbl = radio.get_attribute("aria-label") or ""
        if data_val == "__other_option__":
            other_radio = radio
            continue
        if _normalize(data_val) == target or _normalize(aria_lbl) == target:
            chosen = radio
            break

    if chosen is not None:
        chosen.scroll_into_view_if_needed()
        chosen.click()
        page.wait_for_timeout(150)
        if chosen.get_attribute("aria-checked") != "true":
            raise RuntimeError("Failed to select the configured Curso radio option.")
        return

    if other_radio is not None:
        other_radio.scroll_into_view_if_needed()
        other_radio.click()
        page.wait_for_timeout(150)
        other_input = item.locator('input[aria-label="Outra resposta"], input[type="text"]').first
        other_input.fill(curso)
        if other_radio.get_attribute("aria-checked") != "true" or other_input.input_value() != curso:
            raise RuntimeError("Failed to fill 'Outro' option for Curso.")
        return

    raise RuntimeError("Configured Curso option was not found and no 'Outro' field exists.")


def _detect_auth_required(page: Page) -> bool:
    if "accounts.google.com" in page.url:
        return True
    body_text = _normalize(page.locator("body").inner_text())
    return "faca login para continuar" in body_text or "sign in to continue" in body_text


def _detect_form_closed(page: Page) -> bool:
    body_text = _normalize(page.locator("body").inner_text())
    closed_markers = (
        "nao aceitamos mais respostas",
        "nao esta mais aceitando respostas",
        "no longer accepting responses",
        "formulario fechado",
    )
    return any(marker in body_text for marker in closed_markers)


def _find_submit_button(page: Page) -> Locator | None:
    btn = page.locator('[role="button"][aria-label="Enviar"]').first
    if btn.count() > 0:
        return btn
    fallback = page.get_by_role("button", name="Enviar").first
    if fallback.count() > 0:
        return fallback
    fallback_en = page.get_by_role("button", name="Submit").first
    if fallback_en.count() > 0:
        return fallback_en
    return None


def _capture_screenshot(page: Page, screenshot_dir: Path | None, meal_name: str) -> Path | None:
    if screenshot_dir is None:
        return None
    screenshot_dir.mkdir(parents=True, exist_ok=True)
    safe_name = _normalize(meal_name).replace(" ", "_")
    path = screenshot_dir / f"{safe_name}_status.png"
    try:
        page.screenshot(path=str(path), full_page=True)
        return path
    except Exception:
        return None


def submit_google_form_once(
    context: BrowserContext,
    meal_name: str,
    form_url: str,
    matricula: str,
    nome: str,
    curso: str,
    send_email_copy: bool,
    dry_run: bool,
    screenshot_dir: Path | None = None,
) -> MealResult:
    """Open, validate, fill, and optionally submit one meal Google Form."""
    page = context.new_page()
    try:
        resp = page.goto(form_url, wait_until="domcontentloaded", timeout=30000)
        try:
            page.wait_for_load_state("networkidle", timeout=15000)
        except PlaywrightTimeoutError:
            page.wait_for_timeout(1500)

        if resp is not None and resp.status >= 400:
            raise RuntimeError(f"HTTP error {resp.status} loading form.")

        if _detect_auth_required(page):
            return MealResult(
                meal_name=meal_name,
                status=SubmissionStatus.AUTH_EXPIRED,
                message="Google session expired or requires sign-in. Re-run scripts/auth_session.py.",
            )

        if _detect_form_closed(page):
            return MealResult(
                meal_name=meal_name,
                status=SubmissionStatus.CLOSED,
                message="Form is currently closed / not accepting responses.",
            )

        submit_btn = _find_submit_button(page)
        if submit_btn is None:
            raise RuntimeError("Submit button ('Enviar') not found on form page.")

        _handle_email_checkbox(page, send_email_copy)
        _fill_text_question(page, "Matrícula", matricula)
        _fill_text_question(page, "Nome", nome)
        _select_course_option(page, curso)

        if dry_run:
            return MealResult(
                meal_name=meal_name,
                status=SubmissionStatus.DRY_RUN,
                message="Dry-run succeeded: all fields filled and validated (not submitted).",
            )

        submit_btn.click()
        page.wait_for_load_state("domcontentloaded", timeout=20000)
        page.wait_for_timeout(1500)

        body_norm = _normalize(page.locator("body").inner_text())
        confirmed_markers = (
            "sua resposta foi registrada",
            "your response has been recorded",
            "enviar outra resposta",
            "submit another response",
        )
        if any(marker in body_norm for marker in confirmed_markers):
            return MealResult(
                meal_name=meal_name,
                status=SubmissionStatus.CONFIRMED,
                message="Form submitted and confirmation message verified.",
            )

        if "esta pergunta e obrigatoria" in body_norm or "this is a required question" in body_norm:
            raise RuntimeError("Form validation rejected submission (missing required field).")

        raise RuntimeError("Submitted form but confirmation message was not detected.")
    except (PlaywrightTimeoutError, RuntimeError) as exc:
        shot = _capture_screenshot(page, screenshot_dir, meal_name)
        safe_msg = re.sub(r"https?://\S+", "<URL>", str(exc).splitlines()[0])
        return MealResult(
            meal_name=meal_name,
            status=SubmissionStatus.FAILED,
            message=safe_msg,
            screenshot_path=shot,
        )
    except PlaywrightError as exc:
        shot = _capture_screenshot(page, screenshot_dir, meal_name)
        safe_msg = re.sub(r"https?://\S+", "<URL>", str(exc).splitlines()[0])
        return MealResult(
            meal_name=meal_name,
            status=SubmissionStatus.FAILED,
            message=f"Browser error: {safe_msg[:180]}",
            screenshot_path=shot,
        )
    except Exception as exc:
        shot = _capture_screenshot(page, screenshot_dir, meal_name)
        return MealResult(
            meal_name=meal_name,
            status=SubmissionStatus.FAILED,
            message=f"Unexpected error: {type(exc).__name__}",
            screenshot_path=shot,
        )
    finally:
        page.close()


def submit_meal_with_retries(
    context: BrowserContext,
    meal_name: str,
    form_url: str,
    matricula: str,
    nome: str,
    curso: str,
    send_email_copy: bool,
    dry_run: bool,
    max_retries: int = 3,
    retry_delay_seconds: int = 5,
    screenshot_dir: Path | None = None,
) -> MealResult:
    """Retry transient failures with exponential backoff; fail fast on auth/closed/dry-run."""
    attempts = max(1, max_retries)
    last_result: MealResult | None = None

    for attempt in range(1, attempts + 1):
        result = submit_google_form_once(
            context=context,
            meal_name=meal_name,
            form_url=form_url,
            matricula=matricula,
            nome=nome,
            curso=curso,
            send_email_copy=send_email_copy,
            dry_run=dry_run,
            screenshot_dir=screenshot_dir if attempt == attempts else None,
        )
        last_result = MealResult(
            meal_name=result.meal_name,
            status=result.status,
            message=result.message,
            attempts=attempt,
            screenshot_path=result.screenshot_path,
        )
        if result.status != SubmissionStatus.FAILED:
            return last_result
        if attempt < attempts:
            time.sleep(retry_delay_seconds * (2 ** (attempt - 1)))

    assert last_result is not None
    return last_result
