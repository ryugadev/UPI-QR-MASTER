"""
test/check_pt_in_stripe.py — Test PT proxy thay JP.

Test:
  1. PT proxy + IN region + promo → PM types + amount
  2. IN proxy + IN region + promo → PM types + amount (baseline)
  3. PT checkout → Stripe /init bằng IN proxy (cross-proxy)
  4. Force UPI PM + confirm trên PT session
  5. PT proxy + nhiều region/billing combos
  6. PT proxy: setup_intent / payment_intent check
  7. Camoufox IN mở hosted URL từ PT session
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
    _CHECKOUT_URL,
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


PROXY_PT = _build_proxy("us.cliproxy.io:3010:2tzw1219422-region-PT-sid-7pe6ECjK-t-5:gjdtrgs8")
PROXY_IN = _build_proxy("us.cliproxy.io:3010:2tzw1219422-region-IN-sid-bWNJinbE-t-5:gjdtrgs8")

_STRIPE_PM_URL      = "https://api.stripe.com/v1/payment_methods"
_STRIPE_CONFIRM_TPL = "https://api.stripe.com/v1/payment_pages/{session_id}/confirm"
_STRIPE_VERSION     = "2020-08-27;custom_checkout_beta=v1"


def _sep(title: str) -> None:
    print(f"\n{'=' * 70}")
    print(f"  {title}")
    print("=" * 70)


def _stripe_headers() -> dict:
    return {
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
        "Origin": "https://pay.openai.com",
        "Referer": "https://pay.openai.com/",
        "User-Agent": WINDOWS_USER_AGENT,
        "sec-ch-ua": SEC_CH_UA,
        "sec-ch-ua-mobile": SEC_CH_UA_MOBILE,
        "sec-ch-ua-platform": SEC_CH_UA_PLATFORM,
    }


async def login_pure(proxy: str) -> str:
    from session_phase import get_session_pure_request
    data = await get_session_pure_request(
        email=EMAIL, password=PASSWORD, secret=TOTP_KEY,
        proxy=proxy, log=print,
    )
    return data.get("accessToken", "")


def _print_init(init: dict, label: str) -> list:
    pm = init.get("payment_method_types", [])
    eo = init.get("elements_options") or {}
    auto = init.get("automatic_payment_method_types")
    ordered = init.get("ordered_payment_method_types")
    sd = init.get("subscription_data") or {}
    inv = init.get("invoice") or {}
    disc = inv.get("total_discount_amounts", [])
    coupon_name = ""
    if disc:
        for d in disc:
            c = d.get("coupon") or {}
            coupon_name = c.get("name", "")
            if coupon_name:
                break

    print(f"  [{label}] PM types:    {pm}")
    print(f"  [{label}] auto PM:     {auto}")
    print(f"  [{label}] ordered:     {ordered}")
    print(f"  [{label}] currency:    {eo.get('currency')}, amount: {eo.get('amount')}")
    if coupon_name:
        print(f"  [{label}] coupon:      {coupon_name}")
    print(f"  [{label}] inv.total:   {inv.get('total')}, amount_due: {inv.get('amount_due')}")

    si = init.get("setup_intent")
    pi = init.get("payment_intent")
    if si:
        print(f"  [{label}] setup_intent: id={si.get('id')}, pm_types={si.get('payment_method_types')}")
    if pi:
        print(f"  [{label}] payment_intent: id={pi.get('id')}, pm_types={pi.get('payment_method_types')}")
    if not si and not pi:
        print(f"  [{label}] NO intent (deferred)")
    return pm


# ─────────────────────────────────────────────────────────────────────────────
#  TEST 1: PT vs IN baseline
# ─────────────────────────────────────────────────────────────────────────────

async def test1_baseline(access_token: str) -> tuple[str, str, dict]:
    _sep("TEST 1: PT vs IN baseline (region=IN, promo=ON)")

    results = {}
    for label, proxy in [("PT", PROXY_PT), ("IN", PROXY_IN)]:
        proxies = {"http": proxy, "https": proxy}
        async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies) as sess:
            checkout = await _call_chatgpt_checkout(
                sess, access_token, region="IN", promo_campaign=True
            )
            init = await _call_stripe_init_data(
                sess, checkout.checkout_session_id, checkout.publishable_key
            )
        print(f"\n  --- {label} proxy ---")
        print(f"  cs_id: {checkout.checkout_session_id}")
        _print_init(init, label)
        results[label] = (checkout.checkout_session_id, checkout.publishable_key, init)

    # Return PT session for further tests
    return results["PT"]


# ─────────────────────────────────────────────────────────────────────────────
#  TEST 2: Cross-proxy init (PT checkout → IN Stripe /init)
# ─────────────────────────────────────────────────────────────────────────────

async def test2_cross_proxy(access_token: str) -> None:
    _sep("TEST 2: PT checkout → Stripe /init bằng IN proxy")
    proxies_pt = {"http": PROXY_PT, "https": PROXY_PT}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_pt) as sess:
        checkout = await _call_chatgpt_checkout(
            sess, access_token, region="IN", promo_campaign=True
        )
        print(f"  PT cs_id: {checkout.checkout_session_id}")
        init_pt = await _call_stripe_init_data(
            sess, checkout.checkout_session_id, checkout.publishable_key
        )
    _print_init(init_pt, "PT-init")

    # Init lại bằng IN proxy
    proxies_in = {"http": PROXY_IN, "https": PROXY_IN}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess:
        init_in = await _call_stripe_init_data(
            sess, checkout.checkout_session_id, checkout.publishable_key
        )
    _print_init(init_in, "IN-init")


# ─────────────────────────────────────────────────────────────────────────────
#  TEST 3: Force UPI PM + confirm trên PT session
# ─────────────────────────────────────────────────────────────────────────────

async def test3_force_upi(access_token: str) -> None:
    _sep("TEST 3: Force UPI PM + confirm trên PT promo session")
    proxies_pt = {"http": PROXY_PT, "https": PROXY_PT}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_pt) as sess:
        checkout = await _call_chatgpt_checkout(
            sess, access_token, region="IN", promo_campaign=True
        )
        init = await _call_stripe_init_data(
            sess, checkout.checkout_session_id, checkout.publishable_key
        )
    cs_id = checkout.checkout_session_id
    pk = checkout.publishable_key
    config_id = init.get("config_id", "")
    init_checksum = init.get("init_checksum", "")
    eid = init.get("eid", "")
    amount = (init.get("elements_options") or {}).get("amount", 0)

    pm = init.get("payment_method_types", [])
    print(f"  cs_id: {cs_id}")
    print(f"  PM: {pm}, amount: {amount}")

    guid = uuid.uuid4().hex + "b41d9b"
    muid = uuid.uuid4().hex + "f10cae"
    sid = uuid.uuid4().hex + "6babdc"
    client_session_id = str(uuid.uuid4())

    proxies_in = {"http": PROXY_IN, "https": PROXY_IN}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess:
        # Create UPI PM
        pm_data = {
            "type": "upi",
            "billing_details[name]": "Test User",
            "billing_details[email]": EMAIL,
            "billing_details[address][country]": "IN",
            "billing_details[address][line1]": "123 MG Road",
            "billing_details[address][city]": "Mumbai",
            "billing_details[address][postal_code]": "400001",
            "billing_details[address][state]": "Maharashtra",
            "guid": guid, "muid": muid, "sid": sid,
            "_stripe_version": _STRIPE_VERSION,
            "key": pk,
        }
        resp = await sess.post(_STRIPE_PM_URL, headers=_stripe_headers(), data=pm_data, timeout=30)
        print(f"  UPI PM create: {resp.status_code}")
        if resp.status_code != 200:
            print(f"  Body: {resp.text[:200]}")
            return
        pm_id = resp.json().get("id")
        print(f"  PM id: {pm_id}")

        # Confirm
        return_url = f"https://pay.openai.com/c/pay/{cs_id}?redirect_pm_type=upi&lid={uuid.uuid4()}&ui_mode=hosted"
        confirm_data = {
            "eid": eid,
            "payment_method": pm_id,
            "expected_amount": str(amount),
            "consent[terms_of_service]": "accepted",
            "expected_payment_method_type": "upi",
            "return_url": return_url,
            "_stripe_version": _STRIPE_VERSION,
            "guid": guid, "muid": muid, "sid": sid,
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
        resp = await sess.post(confirm_url, headers=_stripe_headers(), data=confirm_data, timeout=30)
        print(f"  Confirm status: {resp.status_code}")
        body = resp.text
        print(f"  Confirm: {body[:500]}")

        upi_match = re.search(r'https://payments\.stripe\.com/upi/[^\s"\\]+', body)
        if upi_match:
            print(f"  ✅✅✅ UPI URL: {upi_match.group(0)}")


# ─────────────────────────────────────────────────────────────────────────────
#  TEST 4: PT proxy + multiple regions
# ─────────────────────────────────────────────────────────────────────────────

async def test4_pt_regions(access_token: str) -> None:
    _sep("TEST 4: PT proxy + multiple billing regions")
    combos = [
        ("IN", "INR"), ("VN", "VND"), ("US", "USD"), ("JP", "JPY"),
        ("ID", "IDR"), ("PT", "EUR"), ("DE", "EUR"), ("GB", "GBP"),
        ("BR", "BRL"), ("SG", "SGD"), ("PK", "PKR"), ("MY", "MYR"),
    ]
    proxies_pt = {"http": PROXY_PT, "https": PROXY_PT}

    for country, currency in combos:
        try:
            async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_pt) as sess:
                payload = {
                    "entry_point": "all_plans_pricing_modal",
                    "plan_name": "chatgptplusplan",
                    "billing_details": {"country": country, "currency": currency},
                    "checkout_ui_mode": "hosted",
                    "promo_campaign": {
                        "promo_campaign_id": "plus-1-month-free",
                        "is_coupon_from_query_param": False,
                    },
                }
                headers = {
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                    "Accept": "*/*",
                    "Origin": "https://chatgpt.com",
                    "Referer": "https://chatgpt.com/?promo_campaign=plus-1-month-free",
                    "x-openai-target-path": "/backend-api/payments/checkout",
                    "x-openai-target-route": "/backend-api/payments/checkout",
                }
                resp = await sess.post(_CHECKOUT_URL, headers=headers, json=payload, timeout=30)
                if resp.status_code != 200:
                    print(f"  PT/{country}/{currency}: HTTP {resp.status_code}")
                    continue
                data = resp.json()
                cs_id = data.get("checkout_session_id")
                pk = data.get("publishable_key")
                if not cs_id:
                    print(f"  PT/{country}/{currency}: no session")
                    continue
                init = await _call_stripe_init_data(sess, cs_id, pk)
                pm = init.get("payment_method_types", [])
                amount = (init.get("elements_options") or {}).get("amount")
                cur = (init.get("elements_options") or {}).get("currency")
                auto = init.get("automatic_payment_method_types")
                has_upi = "upi" in pm
                has_promo = amount == 0
                marker = ""
                if has_upi and has_promo:
                    marker = " 🎯🎯🎯 BOTH!!!"
                elif has_promo:
                    marker = " ✅promo"
                elif has_upi:
                    marker = " ✅UPI"
                print(f"  PT/{country}/{currency}: PM={pm}, amount={amount}, {cur}, auto={auto}{marker}")
        except Exception as e:
            print(f"  PT/{country}/{currency}: ERROR — {str(e)[:80]}")


# ─────────────────────────────────────────────────────────────────────────────
#  TEST 5: Camoufox IN → hosted URL từ PT session
# ─────────────────────────────────────────────────────────────────────────────

async def test5_camoufox(access_token: str) -> None:
    _sep("TEST 5: Camoufox IN → hosted URL từ PT promo session")
    proxies_pt = {"http": PROXY_PT, "https": PROXY_PT}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_pt) as sess:
        checkout = await _call_chatgpt_checkout(
            sess, access_token, region="IN", promo_campaign=True
        )
        init = await _call_stripe_init_data(
            sess, checkout.checkout_session_id, checkout.publishable_key
        )
    hosted_url = init.get("stripe_hosted_url") or \
        f"https://checkout.stripe.com/c/pay/{checkout.checkout_session_id}"
    pm_api = init.get("payment_method_types", [])
    amount = (init.get("elements_options") or {}).get("amount")
    print(f"  API PM: {pm_api}, amount: {amount}")
    print(f"  URL: {hosted_url[:100]}")

    from camoufox.async_api import AsyncCamoufox
    proxy_parts = PROXY_IN.replace("http://", "").split("@")
    user_pass = proxy_parts[0].split(":")
    pw_proxy = {
        "server": f"http://{proxy_parts[1]}",
        "username": user_pass[0],
        "password": user_pass[1],
    }

    init_intercepts = []

    async with AsyncCamoufox(
        headless=True, persistent_context=False,
        geoip=True, block_webrtc=True, proxy=pw_proxy,
    ) as browser:
        page = await browser.new_page()

        async def on_response(response):
            if "payment_pages" in response.url and "init" in response.url:
                try:
                    body = await response.json()
                    pm = body.get("payment_method_types", [])
                    amt = (body.get("elements_options") or {}).get("amount")
                    init_intercepts.append({"pm": pm, "amount": amt})
                    print(f"  [intercept] PM: {pm}, amount: {amt}")
                except Exception:
                    pass

        page.on("response", on_response)

        try:
            await page.goto(hosted_url, wait_until="load", timeout=60000)
        except Exception as e:
            print(f"  goto: {e}")

        await asyncio.sleep(12)

        ss = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ss_pt_in.png")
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

        print(f"  Intercepts: {init_intercepts}")


# ─────────────────────────────────────────────────────────────────────────────
#  MAIN
# ─────────────────────────────────────────────────────────────────────────────

async def main() -> None:
    _sep("LOGIN — PT proxy")
    try:
        access_token = await login_pure(PROXY_PT)
        print(f"  → token: {access_token[:30]}...")
    except Exception as e:
        print(f"Login fail: {e}")
        print("Paste access_token:")
        access_token = input("> ").strip()

    for name, fn in [
        ("TEST 1", test1_baseline),
        ("TEST 2", test2_cross_proxy),
        ("TEST 3", test3_force_upi),
        ("TEST 4", test4_pt_regions),
        ("TEST 5", test5_camoufox),
    ]:
        try:
            await fn(access_token)
        except Exception as e:
            print(f"  ❌ {name} ERROR: {type(e).__name__}: {e}")

    _sep("DONE")


if __name__ == "__main__":
    asyncio.run(main())
