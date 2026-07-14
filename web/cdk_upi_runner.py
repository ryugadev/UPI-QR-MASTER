"""UPI-CDK runner: submit one access token + one UPI CDK to Capybara."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


CAPYBARA_UPI_URL = "https://pix.capybara.cv/dev/upi"
LogFn = Callable[[str], None]


class CdkUpiError(Exception):
    """Fatal Capybara UPI QR generation error."""


@dataclass
class CdkUpiResult:
    ok: bool
    email: str
    amount: int = 0
    qr_path: str | None = None
    qr_source: str | None = None
    payment_link: str | None = None
    qr_reason: str | None = None
    error: str | None = None
    elapsed_seconds: float = 0.0


async def run_cdk_upi_qr(
    *,
    email: str,
    session_data: dict[str, Any],
    cdk: str,
    qr_out_path: Path,
    log: LogFn,
    headless: bool = True,
    timeout_ms: int = 120_000,
) -> CdkUpiResult:
    """Generate a UPI QR with one ChatGPT access token and one UPI CDK."""
    started = time.monotonic()
    cdk_clean = cdk.strip()
    access_token = _extract_access_token(session_data)
    if not cdk_clean:
        raise CdkUpiError("UPI/CDK trống")
    if not access_token:
        raise CdkUpiError("session JSON thiếu accessToken")

    from playwright.async_api import async_playwright

    qr_out_path.parent.mkdir(parents=True, exist_ok=True)
    pw = await async_playwright().start()
    browser = None
    try:
        browser = await pw.firefox.launch(headless=headless)
        page = await browser.new_page(
            viewport={"width": 1440, "height": 1100}, locale="en-US"
        )
        log("[capybara] open UPI QR Studio")
        await page.goto(
            CAPYBARA_UPI_URL,
            wait_until="domcontentloaded",
            timeout=timeout_ms,
        )

        await page.locator("#raw").fill(access_token, timeout=10_000)
        await page.locator("#token").wait_for(state="attached", timeout=10_000)
        await page.wait_for_function(
            """() => {
                const token = document.querySelector('#token');
                return Boolean(token && token.value && token.value.startsWith('eyJ'));
            }""",
            timeout=10_000,
        )
        log("[capybara] pasted access_token")

        await page.locator("#cdkCode").fill(cdk_clean, timeout=10_000)
        log("[capybara] pasted UPI/CDK")
        await page.locator("#goBtn").click(timeout=10_000)
        log("[capybara] Generate UPI QR clicked")

        amount, payment_link, qr_source = await _wait_and_capture_result(
            page,
            qr_out_path,
            cdk=cdk_clean,
            timeout_ms=timeout_ms,
            log=log,
        )
        log(f"[capybara] QR ready: {qr_out_path.name}")
        return CdkUpiResult(
            ok=True,
            email=email,
            amount=amount,
            qr_path=str(qr_out_path),
            qr_source=qr_source,
            payment_link=payment_link,
            elapsed_seconds=time.monotonic() - started,
        )
    except CdkUpiError:
        raise
    except Exception as exc:
        raise CdkUpiError(f"{type(exc).__name__}: {exc}") from exc
    finally:
        if browser is not None:
            try:
                await browser.close()
            except Exception:
                pass
        await pw.stop()


def _extract_access_token(session_data: dict[str, Any]) -> str:
    if not isinstance(session_data, dict):
        return ""
    value = session_data.get("accessToken") or session_data.get("access_token")
    return value.strip() if isinstance(value, str) else ""


def _redact_remote_text(value: str, *, cdk: str) -> str:
    """Keep upstream diagnostics useful without leaking UPI/CDK or token."""
    text = " ".join((value or "").split())
    if cdk:
        text = text.replace(cdk, "[redacted-upi]")
    text = re.sub(
        r"eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}",
        "[redacted-token]",
        text,
    )
    return text[:500]


async def _wait_and_capture_result(
    page: Any,
    path: Path,
    *,
    cdk: str,
    timeout_ms: int,
    log: LogFn,
) -> tuple[int, str | None, str]:
    deadline = time.monotonic() + timeout_ms / 1000
    last_remote_line = ""
    result_card = page.locator("#resultCard")
    qr = page.locator("#qrImg")
    amount_node = page.locator("#amount")
    hosted_node = page.locator("#hostedURL")
    stage_node = page.locator("#stageLabel")
    error_node = page.locator("#errorMsg")

    while time.monotonic() < deadline:
        try:
            card_visible = await result_card.is_visible(timeout=2_000)
            qr_visible = await qr.is_visible(timeout=2_000)
            src = (await qr.get_attribute("src", timeout=2_000) or "").strip()
            if card_visible and qr_visible and src:
                amount_text = (await amount_node.inner_text(timeout=2_000)).strip()
                amount_match = re.search(r"\d+", amount_text)
                amount = int(amount_match.group(0)) if amount_match else 0
                if amount != 0:
                    raise CdkUpiError(
                        f"reject QR amount {amount} INR (chỉ cho phép 0 INR)"
                    )

                hosted = (await hosted_node.inner_text(timeout=2_000)).strip()
                payment_link = None if hosted in {"", "—", "-"} else hosted
                await qr.screenshot(path=str(path), timeout=10_000)
                source = (
                    "capybara_inline_qr" if src.startswith("data:") else "capybara_qr"
                )
                return amount, payment_link, source
        except CdkUpiError:
            raise
        except Exception:
            # Result nodes can detach while Capybara swaps progress/result cards.
            pass

        stage_text = ""
        error_text = ""
        try:
            stage_text = _redact_remote_text(
                await stage_node.inner_text(timeout=2_000), cdk=cdk
            )
            if await error_node.is_visible(timeout=1_000):
                error_text = _redact_remote_text(
                    await error_node.inner_text(timeout=2_000), cdk=cdk
                )
        except Exception:
            pass

        remote_line = error_text or stage_text
        if remote_line and remote_line != last_remote_line:
            log(f"[capybara] {remote_line}")
            last_remote_line = remote_line
        if error_text:
            raise CdkUpiError(error_text)

        await page.wait_for_timeout(1_000)

    detail = f"; last={last_remote_line!r}" if last_remote_line else ""
    raise CdkUpiError(f"timeout chờ Capybara trả UPI QR{detail}")