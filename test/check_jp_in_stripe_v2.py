"""
test/check_jp_in_stripe_v2.py — Round 2: thử bypass sâu hơn.

IDEA 2b: Camoufox IN proxy mở hosted URL (fix timeout)
IDEA 8:  Tạo UPI payment method thủ công trên JP session (amount=0)
         → confirm payment → xem Stripe accept không
IDEA 9:  Thử gọi Stripe /init trên JP session VỚI UPI forced vào
         elements_session_client params
IDEA 10: Mở checkout.stripe.com URL trực tiếp (không qua pay.openai.com)
         bằng IN Camoufox
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
import os
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from curl_cffi.requests import AsyncSession
from payment_link import (
    _call_chatgpt_checkout,
    _call_stripe_init_data,
    _STRIPE_INIT_URL_TPL,
)
from user_agent_profile import (
    CURL_IMPERSONATE_PRIMARY as _IMPERSONATE,
    WINDOWS_USER_AGENT,
    SEC_CH_UA,
    SEC_CH_UA_MOBILE,
    SEC_CH_UA_PLATFORM,
)

EMAIL    = "bistros.align_4a+3n8x2m@icloud.com"
PASSWORD = "Chatgpt3011@"
TOTP_KEY = "OQOFJYSHCGH6ADWBVQDWGE2J7PO4J4TV"


def _build_proxy(raw: str) -> str:
    parts = raw.split(":")
    return f"http://{parts[2]}:{parts[3]}@{parts[0]}:{parts[1]}"


PROXY_JP = _build_proxy("us.cliproxy.io:3010:2tzw1219422-region-JP-sid-UzvP1YGS-t-5:gjdtrgs8")
PROXY_IN = _build_proxy("us.cliproxy.io:3010:2tzw1219422-region-IN-sid-bWNJinbE-t-5:gjdtrgs8")

_STRIPE_PM_URL     = "https://api.stripe.com/v1/payment_methods"
_STRIPE_CONFIRM_TPL = "https://api.stripe.com/v1/payment_pages/{session_id}/confirm"
_STRIPE_VERSION     = "2020-08-27;custom_checkout_beta=v1"


def _sep(title: str) -> None:
    print(f"\n{'=' * 70}")
    print(f"  {title}")
    print("=" * 70)


async def login_pure(proxy: str) -> str:
    from session_phase import get_session_pure_request
    data = await get_session_pure_request(
        email=EMAIL, password=PASSWORD, secret=TOTP_KEY,
        proxy=proxy, log=print,
    )
    token = data.get("accessToken", "")
    print(f"  → token: {token[:30]}...")
    return token


async def get_jp_promo_session(access_token: str) -> tuple[str, str, dict]:
    """Tạo checkout session qua JP proxy → có promo, amount=0. Return (cs_id, pk, init_data)."""
    proxies = {"http": PROXY_JP, "https": PROXY_JP}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies) as sess:
        checkout = await _call_chatgpt_checkout(
            sess, access_token, region="IN", promo_campaign=True
        )
        init_data = await _call_stripe_init_data(
            sess, checkout.checkout_session_id, checkout.publishable_key
        )
    print(f"  cs_id:   {checkout.checkout_session_id}")
    print(f"  pk:      {checkout.publishable_key[:25]}...")
    pm = init_data.get("payment_method_types", [])
    amount = (init_data.get("elements_options") or {}).get("amount")
    print(f"  PM:      {pm}")
    print(f"  amount:  {amount}")
    return checkout.checkout_session_id, checkout.publishable_key, init_data


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 2b: Camoufox IN proxy → mở hosted URL (fix timeout)
# ─────────────────────────────────────────────────────────────────────────────

async def idea2b_camoufox_hosted(access_token: str) -> None:
    _sep("IDEA 2b: Camoufox IN → hosted URL từ JP session")
    cs_id, pk, init_data = await get_jp_promo_session(access_token)
    hosted_url = init_data.get("stripe_hosted_url") or \
        f"https://checkout.stripe.com/c/pay/{cs_id}"
    print(f"  hosted_url: {hosted_url[:100]}")

    from camoufox.async_api import AsyncCamoufox

    proxy_parts = PROXY_IN.replace("http://", "").split("@")
    user_pass = proxy_parts[0].split(":")
    pw_proxy = {
        "server": f"http://{proxy_parts[1]}",
        "username": user_pass[0],
        "password": user_pass[1],
    }

    stripe_init_intercepted = []

    async with AsyncCamoufox(
        headless=True,
        persistent_context=False,
        geoip=True,
        block_webrtc=True,
        proxy=pw_proxy,
    ) as browser:
        page = await browser.new_page()

        # Intercept mọi network response từ stripe
        async def on_response(response):
            if "payment_pages" in response.url and "init" in response.url:
                try:
                    body = await response.json()
                    pm = body.get("payment_method_types", [])
                    stripe_init_intercepted.append(pm)
                    print(f"  [browser-intercept] PM types from Stripe /init: {pm}")
                except Exception:
                    pass

        page.on("response", on_response)

        # Dùng domcontentloaded thay networkidle + timeout dài hơn
        print(f"  → Mở hosted URL...")
        try:
            await page.goto(hosted_url, wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            print(f"  goto failed: {e}")

        # Đợi JS load
        await asyncio.sleep(10)

        # Screenshot
        ss = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ss_idea2b.png")
        await page.screenshot(path=ss, full_page=True)
        print(f"  Screenshot: {ss}")

        # Check for UPI
        content = await page.content()
        has_upi = "upi" in content.lower()
        print(f"  UPI in page HTML? {has_upi}")

        # Text
        try:
            text = await page.inner_text("body")
            print(f"  Page text: {text[:400]}")
        except Exception:
            pass

        print(f"  Intercepted Stripe /init calls: {stripe_init_intercepted}")


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 8: Force UPI payment method creation on JP promo session
# ─────────────────────────────────────────────────────────────────────────────

async def idea8_force_upi_on_jp_session(access_token: str) -> None:
    _sep("IDEA 8: Force UPI PM creation on JP promo session (amount=0)")
    cs_id, pk, init_data = await get_jp_promo_session(access_token)

    # Extract context from init
    config_id = init_data.get("config_id", "")
    init_checksum = init_data.get("init_checksum", "")
    eid = init_data.get("eid", "")
    amount = (init_data.get("elements_options") or {}).get("amount", 0)

    guid = uuid.uuid4().hex + "b41d9b"
    muid = uuid.uuid4().hex + "f10cae"
    sid  = uuid.uuid4().hex + "6babdc"
    client_session_id = str(uuid.uuid4())

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
        "Origin": "https://pay.openai.com",
        "Referer": "https://pay.openai.com/",
        "User-Agent": WINDOWS_USER_AGENT,
        "sec-ch-ua": SEC_CH_UA,
        "sec-ch-ua-mobile": SEC_CH_UA_MOBILE,
        "sec-ch-ua-platform": SEC_CH_UA_PLATFORM,
    }

    # Tạo UPI payment method bằng IN proxy
    proxies_in = {"http": PROXY_IN, "https": PROXY_IN}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess:
        # Step 1: Create UPI payment method
        pm_data = {
            "type": "upi",
            "billing_details[name]": "Test User",
            "billing_details[email]": EMAIL,
            "billing_details[address][country]": "IN",
            "billing_details[address][line1]": "123 MG Road",
            "billing_details[address][city]": "Mumbai",
            "billing_details[address][postal_code]": "400001",
            "billing_details[address][state]": "Maharashtra",
            "guid": guid,
            "muid": muid,
            "sid": sid,
            "_stripe_version": _STRIPE_VERSION,
            "key": pk,
            "payment_user_agent": "stripe.js/922d612e68; stripe-js-v3/922d612e68; checkout",
            "client_attribution_metadata[client_session_id]": client_session_id,
            "client_attribution_metadata[checkout_session_id]": cs_id,
            "client_attribution_metadata[merchant_integration_source]": "checkout",
            "client_attribution_metadata[merchant_integration_version]": "hosted_checkout",
            "client_attribution_metadata[payment_method_selection_flow]": "automatic",
            "client_attribution_metadata[checkout_config_id]": config_id,
        }

        print(f"  → Creating UPI payment method via IN proxy...")
        resp = await sess.post(_STRIPE_PM_URL, headers=headers, data=pm_data, timeout=30)
        print(f"  PM create status: {resp.status_code}")
        body = resp.text
        print(f"  PM create response: {body[:400]}")

        if resp.status_code != 200:
            print("  ❌ Cannot create UPI PM on this session")
            return

        pm_result = resp.json()
        pm_id = pm_result.get("id")
        if not pm_id:
            print(f"  ❌ No PM id in response")
            return
        print(f"  ✅ PM created: {pm_id}")

        # Step 2: Confirm payment
        return_url = (
            f"https://pay.openai.com/c/pay/{cs_id}"
            f"?redirect_pm_type=upi&lid={uuid.uuid4()}&ui_mode=hosted"
        )
        confirm_data = {
            "eid": eid,
            "payment_method": pm_id,
            "expected_amount": str(amount),
            "consent[terms_of_service]": "accepted",
            "expected_payment_method_type": "upi",
            "return_url": return_url,
            "_stripe_version": _STRIPE_VERSION,
            "guid": guid,
            "muid": muid,
            "sid": sid,
            "key": pk,
            "version": "922d612e68",
            "init_checksum": init_checksum,
            "client_attribution_metadata[client_session_id]": client_session_id,
            "client_attribution_metadata[checkout_session_id]": cs_id,
            "client_attribution_metadata[merchant_integration_source]": "checkout",
            "client_attribution_metadata[merchant_integration_version]": "hosted_checkout",
            "client_attribution_metadata[payment_method_selection_flow]": "automatic",
            "client_attribution_metadata[checkout_config_id]": config_id,
            "link_brand": "link",
        }

        confirm_url = _STRIPE_CONFIRM_TPL.format(session_id=cs_id)
        print(f"  → Confirming payment with UPI method...")
        resp = await sess.post(confirm_url, headers=headers, data=confirm_data, timeout=30)
        print(f"  Confirm status: {resp.status_code}")
        body = resp.text
        print(f"  Confirm response: {body[:600]}")

        # Check for UPI instructions URL
        upi_match = re.search(r'https://payments\.stripe\.com/upi/[^\s"]+', body)
        if upi_match:
            print(f"  ✅ UPI INSTRUCTIONS URL: {upi_match.group(0)}")
        else:
            redirect_match = re.search(r'https://pm-redirects\.stripe\.com/[^\s"]+', body)
            if redirect_match:
                print(f"  → Redirect URL: {redirect_match.group(0)}")


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 9: Stripe /init với forced UPI hints
# ─────────────────────────────────────────────────────────────────────────────

async def idea9_init_with_upi_hint(access_token: str) -> None:
    _sep("IDEA 9: Stripe /init với forced UPI hints trong params")
    cs_id, pk, _ = await get_jp_promo_session(access_token)

    proxies_in = {"http": PROXY_IN, "https": PROXY_IN}
    url = _STRIPE_INIT_URL_TPL.format(session_id=cs_id)

    form_data = {
        "browser_locale": "en-IN",
        "browser_timezone": "Asia/Kolkata",
        "elements_session_client[client_betas][0]": "custom_checkout_server_updates_1",
        "elements_session_client[client_betas][1]": "custom_checkout_manual_approval_1",
        "elements_session_client[elements_init_source]": "custom_checkout",
        "elements_session_client[referrer_host]": "chatgpt.com",
        "elements_session_client[stripe_js_id]": str(uuid.uuid4()),
        "elements_session_client[locale]": "en-IN",
        "elements_session_client[is_aggregation_expected]": "false",
        # Force UPI hints
        "elements_session_client[expected_payment_method_types][0]": "card",
        "elements_session_client[expected_payment_method_types][1]": "upi",
        "elements_options_client[saved_payment_method][enable_save]": "never",
        "elements_options_client[saved_payment_method][enable_redisplay]": "never",
        "key": pk,
        "_stripe_version": "2025-03-31.basil; checkout_server_update_beta=v1; checkout_manual_approval_preview=v1",
    }

    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
        "Origin": "https://js.stripe.com",
        "Referer": "https://js.stripe.com/",
    }

    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess:
        resp = await sess.post(url, headers=headers, data=form_data, timeout=30)
        data = resp.json()
        pm = data.get("payment_method_types", [])
        amount = (data.get("elements_options") or {}).get("amount")
        print(f"  PM types: {pm}")
        print(f"  amount:   {amount}")
        print(f"  UPI present? {'upi' in pm}")


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 10: Camoufox IN → checkout.stripe.com trực tiếp
# ─────────────────────────────────────────────────────────────────────────────

async def idea10_camoufox_stripe_direct(access_token: str) -> None:
    _sep("IDEA 10: Camoufox IN → checkout.stripe.com trực tiếp (không pay.openai.com)")
    cs_id, pk, init_data = await get_jp_promo_session(access_token)
    hosted_url = init_data.get("stripe_hosted_url") or \
        f"https://checkout.stripe.com/c/pay/{cs_id}"
    print(f"  URL: {hosted_url[:100]}")

    from camoufox.async_api import AsyncCamoufox

    proxy_parts = PROXY_IN.replace("http://", "").split("@")
    user_pass = proxy_parts[0].split(":")
    pw_proxy = {
        "server": f"http://{proxy_parts[1]}",
        "username": user_pass[0],
        "password": user_pass[1],
    }

    async with AsyncCamoufox(
        headless=True,
        persistent_context=False,
        geoip=True,
        block_webrtc=True,
        proxy=pw_proxy,
    ) as browser:
        page = await browser.new_page()

        # Intercept init calls
        init_results = []
        async def on_response(response):
            if "payment_pages" in response.url and "init" in response.url:
                try:
                    body = await response.json()
                    pm = body.get("payment_method_types", [])
                    init_results.append({"pm": pm, "amount": (body.get("elements_options") or {}).get("amount")})
                    print(f"  [intercept] PM: {pm}, amount: {(body.get('elements_options') or {}).get('amount')}")
                except Exception as e:
                    print(f"  [intercept] parse failed: {e}")

        page.on("response", on_response)

        try:
            await page.goto(hosted_url, wait_until="load", timeout=60000)
        except Exception as e:
            print(f"  goto: {e}")

        await asyncio.sleep(15)

        ss = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ss_idea10.png")
        await page.screenshot(path=ss, full_page=True)
        print(f"  Screenshot: {ss}")

        content = await page.content()
        has_upi = "upi" in content.lower()
        print(f"  UPI in page? {has_upi}")

        try:
            text = await page.inner_text("body")
            print(f"  Text: {text[:500]}")
        except Exception:
            pass

        print(f"  Init intercepts: {init_results}")


# ─────────────────────────────────────────────────────────────────────────────
#  MAIN
# ─────────────────────────────────────────────────────────────────────────────

async def main() -> None:
    _sep("LOGIN — JP proxy")
    try:
        access_token = await login_pure(PROXY_JP)
    except Exception as e:
        print(f"Login fail: {e}")
        print("Paste access_token:")
        access_token = input("> ").strip()

    ideas = [
        ("IDEA 9",  idea9_init_with_upi_hint),
        ("IDEA 8",  idea8_force_upi_on_jp_session),
        ("IDEA 2b", idea2b_camoufox_hosted),
        ("IDEA 10", idea10_camoufox_stripe_direct),
    ]

    for name, fn in ideas:
        try:
            await fn(access_token)
        except Exception as e:
            print(f"  ❌ {name} ERROR: {type(e).__name__}: {e}")


if __name__ == "__main__":
    asyncio.run(main())
