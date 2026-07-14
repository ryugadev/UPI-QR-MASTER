"""
test/check_jp_in_stripe_v3.py — Round 3: mở rộng IDEA 8 + hướng mới.

IDEA 8b: Confirm JP session (amount=0) bằng CARD thay vì UPI
         → vì amount=0, chỉ cần card valid → subscribe free
IDEA 11: checkout_ui_mode=custom → lấy client_secret →
         dùng PaymentIntent confirm API (khác payment_pages confirm)
IDEA 12: Scan tất cả country codes → tìm country nào vừa có promo vừa có UPI
IDEA 13: Full dump automatic_payment_method_types từ JP vs IN session
IDEA 14: Thử confirm JP session bằng PaymentIntent API (dùng client_secret)
         thay vì payment_pages API
IDEA 15: Thử tạo checkout từ IN proxy NHƯNG với VN billing country/currency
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


PROXY_JP = _build_proxy("us.cliproxy.io:3010:2tzw1219422-region-JP-sid-UzvP1YGS-t-5:gjdtrgs8")
PROXY_IN = _build_proxy("us.cliproxy.io:3010:2tzw1219422-region-IN-sid-bWNJinbE-t-5:gjdtrgs8")

_STRIPE_PM_URL      = "https://api.stripe.com/v1/payment_methods"
_STRIPE_CONFIRM_TPL = "https://api.stripe.com/v1/payment_pages/{session_id}/confirm"
_STRIPE_PI_CONFIRM  = "https://api.stripe.com/v1/payment_intents/{pi_id}/confirm"
_STRIPE_SI_CONFIRM  = "https://api.stripe.com/v1/setup_intents/{si_id}/confirm"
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


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 11: checkout_ui_mode=custom → client_secret
# ─────────────────────────────────────────────────────────────────────────────

async def idea11_custom_checkout_mode(access_token: str) -> None:
    _sep("IDEA 11: checkout_ui_mode=custom → client_secret")

    # Test cả JP và IN proxy
    for label, proxy in [("JP", PROXY_JP), ("IN", PROXY_IN)]:
        proxies = {"http": proxy, "https": proxy}
        async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies) as sess:
            payload = {
                "entry_point": "all_plans_pricing_modal",
                "plan_name": "chatgptplusplan",
                "billing_details": {"country": "IN", "currency": "INR"},
                "checkout_ui_mode": "custom",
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
            print(f"\n  [{label}] Status: {resp.status_code}")
            try:
                data = resp.json()
                print(f"  [{label}] tag: {data.get('tag')}")
                print(f"  [{label}] checkout_ui_mode: {data.get('checkout_ui_mode')}")
                print(f"  [{label}] client_secret: {(data.get('client_secret') or '')[:40]}...")
                print(f"  [{label}] session_id: {data.get('checkout_session_id')}")
                print(f"  [{label}] url: {(data.get('url') or '')[:80]}")

                # Nếu có client_secret → dùng nó init
                cs_id = data.get("checkout_session_id")
                pk = data.get("publishable_key")
                client_secret = data.get("client_secret")
                if cs_id and pk:
                    init = await _call_stripe_init_data(sess, cs_id, pk)
                    pm = init.get("payment_method_types", [])
                    auto_pm = init.get("automatic_payment_method_types", [])
                    amount = (init.get("elements_options") or {}).get("amount")
                    print(f"  [{label}] PM types: {pm}")
                    print(f"  [{label}] auto PM types: {auto_pm}")
                    print(f"  [{label}] amount: {amount}")

                    # Check setup_intent vs payment_intent
                    si = init.get("setup_intent")
                    pi = init.get("payment_intent")
                    print(f"  [{label}] setup_intent: {str(si)[:200] if si else None}")
                    print(f"  [{label}] payment_intent: {str(pi)[:200] if pi else None}")
            except Exception as e:
                print(f"  [{label}] Parse error: {e}")
                print(f"  [{label}] Body: {resp.text[:300]}")


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 12: Scan countries → tìm promo + UPI
# ─────────────────────────────────────────────────────────────────────────────

async def idea12_scan_countries(access_token: str) -> None:
    _sep("IDEA 12: Scan countries — tìm promo + UPI combo")

    # Thử các country codes với IN proxy (để có UPI potential)
    # và JP proxy (để có promo potential)
    test_combos = [
        # (proxy, country, currency, label)
        (PROXY_IN, "IN", "INR", "IN-proxy/IN"),
        (PROXY_IN, "VN", "VND", "IN-proxy/VN"),
        (PROXY_IN, "JP", "JPY", "IN-proxy/JP"),
        (PROXY_IN, "US", "USD", "IN-proxy/US"),
        (PROXY_IN, "ID", "IDR", "IN-proxy/ID"),
        (PROXY_JP, "IN", "INR", "JP-proxy/IN"),
        (PROXY_JP, "JP", "JPY", "JP-proxy/JP"),
        (PROXY_JP, "VN", "VND", "JP-proxy/VN"),
    ]

    results = []
    for proxy, country, currency, label in test_combos:
        proxies = {"http": proxy, "https": proxy}
        try:
            async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies) as sess:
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
                data = resp.json()
                cs_id = data.get("checkout_session_id")
                pk = data.get("publishable_key")

                if cs_id and pk:
                    init = await _call_stripe_init_data(sess, cs_id, pk)
                    pm = init.get("payment_method_types", [])
                    amount = (init.get("elements_options") or {}).get("amount")
                    cur = (init.get("elements_options") or {}).get("currency")
                    has_upi = "upi" in pm
                    has_promo = amount == 0

                    result = {
                        "label": label,
                        "pm": pm,
                        "amount": amount,
                        "currency": cur,
                        "has_upi": has_upi,
                        "has_promo": has_promo,
                    }
                    results.append(result)
                    marker = ""
                    if has_upi and has_promo:
                        marker = " ✅✅ BOTH!"
                    elif has_promo:
                        marker = " ✅ promo"
                    elif has_upi:
                        marker = " ✅ UPI"
                    print(f"  {label}: PM={pm}, amount={amount}, {cur}{marker}")
                else:
                    print(f"  {label}: FAILED — {resp.text[:100]}")
        except Exception as e:
            print(f"  {label}: ERROR — {e}")

    # Summary
    print("\n  --- SUMMARY ---")
    for r in results:
        if r["has_upi"] and r["has_promo"]:
            print(f"  🎯 {r['label']}: PM={r['pm']}, amount={r['amount']} — HAS BOTH!")


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 13: Full dump automatic_payment_method_types
# ─────────────────────────────────────────────────────────────────────────────

async def idea13_auto_pm_types(access_token: str) -> None:
    _sep("IDEA 13: automatic_payment_method_types dump")

    for label, proxy in [("JP", PROXY_JP), ("IN", PROXY_IN)]:
        proxies = {"http": proxy, "https": proxy}
        async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies) as sess:
            checkout = await _call_chatgpt_checkout(
                sess, access_token, region="IN", promo_campaign=True
            )
            init = await _call_stripe_init_data(
                sess, checkout.checkout_session_id, checkout.publishable_key
            )
            auto_pm = init.get("automatic_payment_method_types")
            ordered_pm = init.get("ordered_payment_method_types")
            use_pm = init.get("use_payment_methods")
            lpm = init.get("lpm_settings")
            pm_options = init.get("payment_method_options")
            pm_collection = init.get("payment_method_collection")
            mode = init.get("mode")
            setup_future = init.get("setup_future_usage")

            print(f"\n  [{label}]")
            print(f"    payment_method_types:           {init.get('payment_method_types')}")
            print(f"    automatic_payment_method_types:  {auto_pm}")
            print(f"    ordered_payment_method_types:    {ordered_pm}")
            print(f"    use_payment_methods:             {use_pm}")
            print(f"    lpm_settings:                    {str(lpm)[:200]}")
            print(f"    payment_method_options:           {str(pm_options)[:200]}")
            print(f"    payment_method_collection:        {pm_collection}")
            print(f"    mode:                             {mode}")
            print(f"    setup_future_usage:               {setup_future}")
            print(f"    setup_future_for_pm_type:         {init.get('setup_future_usage_for_payment_method_type')}")

            # Check if setup_intent exists (for amount=0)
            si = init.get("setup_intent")
            pi = init.get("payment_intent")
            if si:
                print(f"    setup_intent.id:   {si.get('id')}")
                print(f"    setup_intent.pm_types: {si.get('payment_method_types')}")
                print(f"    setup_intent.status: {si.get('status')}")
            if pi:
                print(f"    payment_intent.id:    {pi.get('id')}")
                print(f"    payment_intent.pm_types: {pi.get('payment_method_types')}")
                print(f"    payment_intent.status:  {pi.get('status')}")


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 14: PaymentIntent / SetupIntent confirm API trực tiếp
# ─────────────────────────────────────────────────────────────────────────────

async def idea14_intent_confirm(access_token: str) -> None:
    _sep("IDEA 14: PaymentIntent/SetupIntent confirm API trực tiếp")

    # Tạo JP promo session
    proxies_jp = {"http": PROXY_JP, "https": PROXY_JP}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_jp) as sess:
        checkout = await _call_chatgpt_checkout(
            sess, access_token, region="IN", promo_campaign=True
        )
        init = await _call_stripe_init_data(
            sess, checkout.checkout_session_id, checkout.publishable_key
        )

    cs_id = checkout.checkout_session_id
    pk = checkout.publishable_key
    si = init.get("setup_intent") or {}
    pi = init.get("payment_intent") or {}

    print(f"  cs_id: {cs_id}")
    print(f"  setup_intent: {si.get('id')}")
    print(f"  payment_intent: {pi.get('id')}")
    print(f"  PM types: {init.get('payment_method_types')}")
    print(f"  amount: {(init.get('elements_options') or {}).get('amount')}")

    # Tạo UPI PM
    proxies_in = {"http": PROXY_IN, "https": PROXY_IN}
    guid = uuid.uuid4().hex + "b41d9b"
    muid = uuid.uuid4().hex + "f10cae"
    sid = uuid.uuid4().hex + "6babdc"

    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess:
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
        if resp.status_code != 200:
            print(f"  PM create failed: {resp.status_code}: {resp.text[:200]}")
            return
        pm_id = resp.json().get("id")
        print(f"  UPI PM created: {pm_id}")

        # Thử confirm qua SetupIntent API (nếu có)
        if si.get("id"):
            si_id = si["id"]
            si_secret = si.get("client_secret", "")
            print(f"\n  Trying SetupIntent confirm: {si_id}")
            confirm_data = {
                "payment_method": pm_id,
                "return_url": f"https://pay.openai.com/c/pay/{cs_id}?redirect_pm_type=upi",
                "key": pk,
                "_stripe_version": _STRIPE_VERSION,
                "client_secret": si_secret,
            }
            resp = await sess.post(
                _STRIPE_SI_CONFIRM.format(si_id=si_id),
                headers=_stripe_headers(),
                data=confirm_data, timeout=30,
            )
            print(f"  SI confirm status: {resp.status_code}")
            body = resp.text
            print(f"  SI confirm response: {body[:500]}")

            upi_match = re.search(r'https://payments\.stripe\.com/upi/[^\s"]+', body)
            if upi_match:
                print(f"  ✅ UPI URL: {upi_match.group(0)}")

        # Thử confirm qua PaymentIntent API (nếu có)
        if pi.get("id"):
            pi_id = pi["id"]
            pi_secret = pi.get("client_secret", "")
            print(f"\n  Trying PaymentIntent confirm: {pi_id}")
            confirm_data = {
                "payment_method": pm_id,
                "return_url": f"https://pay.openai.com/c/pay/{cs_id}?redirect_pm_type=upi",
                "key": pk,
                "_stripe_version": _STRIPE_VERSION,
                "client_secret": pi_secret,
            }
            resp = await sess.post(
                _STRIPE_PI_CONFIRM.format(pi_id=pi_id),
                headers=_stripe_headers(),
                data=confirm_data, timeout=30,
            )
            print(f"  PI confirm status: {resp.status_code}")
            body = resp.text
            print(f"  PI confirm response: {body[:500]}")

            upi_match = re.search(r'https://payments\.stripe\.com/upi/[^\s"]+', body)
            if upi_match:
                print(f"  ✅ UPI URL: {upi_match.group(0)}")


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 15: IN proxy + VN billing → xem server override gì
# ─────────────────────────────────────────────────────────────────────────────

async def idea15_cross_billing(access_token: str) -> None:
    _sep("IDEA 15: IN proxy + các billing country khác nhau")

    combos = [
        ("IN", "VN", "VND"),
        ("IN", "JP", "JPY"),
        ("IN", "US", "USD"),
        ("IN", "ID", "IDR"),
        ("IN", "SG", "SGD"),
        ("IN", "MY", "MYR"),
        ("IN", "TH", "THB"),
        ("IN", "BD", "BDT"),
        ("IN", "NP", "NPR"),
        ("IN", "PK", "PKR"),
        ("IN", "LK", "LKR"),
    ]

    proxies_in = {"http": PROXY_IN, "https": PROXY_IN}

    for region_label, country, currency in combos:
        try:
            async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess:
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
                    print(f"  IN/{country}/{currency}: HTTP {resp.status_code}")
                    continue
                data = resp.json()
                cs_id = data.get("checkout_session_id")
                pk = data.get("publishable_key")
                if not cs_id:
                    print(f"  IN/{country}/{currency}: no session_id — {resp.text[:100]}")
                    continue

                init = await _call_stripe_init_data(sess, cs_id, pk)
                pm = init.get("payment_method_types", [])
                amount = (init.get("elements_options") or {}).get("amount")
                cur = (init.get("elements_options") or {}).get("currency")
                has_upi = "upi" in pm
                has_promo = amount == 0
                marker = ""
                if has_upi and has_promo:
                    marker = " 🎯 BOTH!"
                elif has_promo:
                    marker = " (promo only)"
                elif has_upi:
                    marker = " (UPI only)"
                print(f"  IN/{country}/{currency}: PM={pm}, amount={amount}, actual_cur={cur}{marker}")
        except Exception as e:
            print(f"  IN/{country}/{currency}: ERROR — {e}")


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 16: Tạo JP session → dùng Elements API (Stripe.js)
#           thay vì payment_pages → có thể PM enforcement khác
# ─────────────────────────────────────────────────────────────────────────────

async def idea16_elements_session(access_token: str) -> None:
    _sep("IDEA 16: Stripe Elements Session API")

    proxies_jp = {"http": PROXY_JP, "https": PROXY_JP}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_jp) as sess:
        checkout = await _call_chatgpt_checkout(
            sess, access_token, region="IN", promo_campaign=True
        )
        cs_id = checkout.checkout_session_id
        pk = checkout.publishable_key

    # Thử Elements Session endpoint
    proxies_in = {"http": PROXY_IN, "https": PROXY_IN}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess:
        # /v1/elements/sessions endpoint
        elements_url = "https://api.stripe.com/v1/elements/sessions"
        form_data = {
            "type": "checkout_session",
            "client_secret": cs_id,
            "locale": "en-IN",
            "key": pk,
            "_stripe_version": "2025-03-31.basil; checkout_server_update_beta=v1",
        }
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "Origin": "https://js.stripe.com",
            "Referer": "https://js.stripe.com/",
        }
        resp = await sess.post(elements_url, headers=headers, data=form_data, timeout=30)
        print(f"  Elements Session status: {resp.status_code}")
        if resp.status_code == 200:
            data = resp.json()
            pm = data.get("payment_method_types", [])
            print(f"  PM types: {pm}")
            print(f"  Keys: {list(data.keys())[:20]}")
        else:
            print(f"  Body: {resp.text[:300]}")


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 17: Login bằng IN proxy → xem promo campaign different response
# ─────────────────────────────────────────────────────────────────────────────

async def idea17_login_in_then_checkout(access_token_jp: str) -> None:
    _sep("IDEA 17: Login bằng IN proxy → checkout → compare")

    # Login lại bằng IN proxy → lấy token mới
    try:
        access_token_in = await login_pure(PROXY_IN)
    except Exception as e:
        print(f"  Login IN failed: {e} — dùng JP token")
        access_token_in = access_token_jp

    # Checkout bằng IN proxy + IN token + promo
    proxies_in = {"http": PROXY_IN, "https": PROXY_IN}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess:
        checkout = await _call_chatgpt_checkout(
            sess, access_token_in, region="IN", promo_campaign=True
        )
        init = await _call_stripe_init_data(
            sess, checkout.checkout_session_id, checkout.publishable_key
        )
        pm = init.get("payment_method_types", [])
        amount = (init.get("elements_options") or {}).get("amount")
        print(f"  IN-token/IN-proxy: PM={pm}, amount={amount}")
        # Tìm discount info
        invoice = init.get("invoice") or {}
        disc = invoice.get("total_discount_amounts", [])
        print(f"  discount_amounts: {str(disc)[:200]}")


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
        ("IDEA 13", idea13_auto_pm_types),
        ("IDEA 12", idea12_scan_countries),
        ("IDEA 15", idea15_cross_billing),
        ("IDEA 11", idea11_custom_checkout_mode),
        ("IDEA 14", idea14_intent_confirm),
        ("IDEA 16", idea16_elements_session),
        ("IDEA 17", idea17_login_in_then_checkout),
    ]

    for name, fn in ideas:
        try:
            if fn == idea17_login_in_then_checkout:
                await fn(access_token)
            else:
                await fn(access_token)
        except Exception as e:
            print(f"  ❌ {name} ERROR: {type(e).__name__}: {e}")

    _sep("DONE")


if __name__ == "__main__":
    asyncio.run(main())
