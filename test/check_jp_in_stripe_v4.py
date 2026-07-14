"""
test/check_jp_in_stripe_v4.py — Round 4: focus vào SetupIntent confirm bypass.

Kết quả round trước:
  - JP proxy: automatic_payment_method_types=False, PM=[card,link], amount=0
  - IN proxy: automatic_payment_method_types=True,  PM=[card,upi], amount=169407
  - IN proxy + non-IN billing → card only, no UPI, no promo
  - Force UPI PM trên JP session → tạo PM OK nhưng confirm reject "payment_method_types_mismatch"

Round 4 ideas:
  A. JP session có setup_intent không? (amount=0 thường dùng SetupIntent)
     → Nếu có → confirm SetupIntent trực tiếp (PM enforcement có thể khác)
  B. Dùng payment_pages/confirm với type=card nhưng cheat payment_method_type
  C. Thử confirm bằng card PM trên JP session → nếu OK thì flow card $0 hoạt động
  D. IN proxy + scan thêm countries/currencies cho promo
  E. Thử embedded checkout → xem PM types khác không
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


async def get_full_init(access_token: str, proxy: str, region: str, promo: bool) -> tuple[str, str, dict]:
    """Return (cs_id, pk, full_init_data)."""
    proxies = {"http": proxy, "https": proxy}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies) as sess:
        checkout = await _call_chatgpt_checkout(
            sess, access_token, region=region, promo_campaign=promo
        )
        init = await _call_stripe_init_data(
            sess, checkout.checkout_session_id, checkout.publishable_key
        )
    return checkout.checkout_session_id, checkout.publishable_key, init


# ─────────────────────────────────────────────────────────────────────────────
#  A. Full init dump: setup_intent vs payment_intent
# ─────────────────────────────────────────────────────────────────────────────

async def test_a_intent_details(access_token: str) -> None:
    _sep("A: Full intent details — JP promo session")
    cs_id, pk, init = await get_full_init(access_token, PROXY_JP, "IN", True)

    print(f"  cs_id: {cs_id}")
    print(f"  PM types: {init.get('payment_method_types')}")
    print(f"  amount: {(init.get('elements_options') or {}).get('amount')}")
    print(f"  mode: {init.get('mode')}")

    # Setup intent
    si = init.get("setup_intent")
    pi = init.get("payment_intent")
    print(f"\n  setup_intent present? {si is not None}")
    if si:
        print(f"    id: {si.get('id')}")
        print(f"    client_secret: {(si.get('client_secret') or '')[:40]}...")
        print(f"    status: {si.get('status')}")
        print(f"    payment_method_types: {si.get('payment_method_types')}")
        print(f"    usage: {si.get('usage')}")
        print(f"    all keys: {list(si.keys())[:15]}")

    print(f"\n  payment_intent present? {pi is not None}")
    if pi:
        print(f"    id: {pi.get('id')}")
        print(f"    client_secret: {(pi.get('client_secret') or '')[:40]}...")
        print(f"    status: {pi.get('status')}")
        print(f"    payment_method_types: {pi.get('payment_method_types')}")
        print(f"    amount: {pi.get('amount')}")
        print(f"    all keys: {list(pi.keys())[:15]}")

    # Nếu có setup_intent → thử confirm bằng UPI PM
    if si and si.get("id") and si.get("client_secret"):
        print(f"\n  → SetupIntent found! Thử confirm bằng UPI PM...")
        proxies_in = {"http": PROXY_IN, "https": PROXY_IN}
        guid = uuid.uuid4().hex + "b41d9b"
        muid = uuid.uuid4().hex + "f10cae"
        sid = uuid.uuid4().hex + "6babdc"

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
            if resp.status_code != 200:
                print(f"    PM create failed: {resp.text[:200]}")
                return
            pm_id = resp.json().get("id")
            print(f"    UPI PM: {pm_id}")

            # SetupIntent confirm
            si_url = f"https://api.stripe.com/v1/setup_intents/{si['id']}/confirm"
            confirm_data = {
                "payment_method": pm_id,
                "return_url": f"https://pay.openai.com/c/pay/{cs_id}?redirect_pm_type=upi&ui_mode=hosted",
                "client_secret": si["client_secret"],
                "key": pk,
                "_stripe_version": _STRIPE_VERSION,
            }
            resp = await sess.post(si_url, headers=_stripe_headers(), data=confirm_data, timeout=30)
            print(f"    SI confirm status: {resp.status_code}")
            body = resp.text
            print(f"    SI confirm response: {body[:600]}")

            upi_match = re.search(r'https://payments\.stripe\.com/upi/[^\s"\\]+', body)
            if upi_match:
                print(f"    ✅✅✅ UPI INSTRUCTIONS URL: {upi_match.group(0)}")
            else:
                print(f"    No UPI URL found in response")

    # Nếu có payment_intent
    if pi and pi.get("id") and pi.get("client_secret"):
        print(f"\n  → PaymentIntent found! Thử confirm bằng UPI PM...")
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
                print(f"    PM create failed: {resp.text[:200]}")
                return
            pm_id = resp.json().get("id")
            print(f"    UPI PM: {pm_id}")

            pi_url = f"https://api.stripe.com/v1/payment_intents/{pi['id']}/confirm"
            confirm_data = {
                "payment_method": pm_id,
                "return_url": f"https://pay.openai.com/c/pay/{cs_id}?redirect_pm_type=upi&ui_mode=hosted",
                "client_secret": pi["client_secret"],
                "key": pk,
                "_stripe_version": _STRIPE_VERSION,
            }
            resp = await sess.post(pi_url, headers=_stripe_headers(), data=confirm_data, timeout=30)
            print(f"    PI confirm status: {resp.status_code}")
            body = resp.text
            print(f"    PI confirm response: {body[:600]}")

            upi_match = re.search(r'https://payments\.stripe\.com/upi/[^\s"\\]+', body)
            if upi_match:
                print(f"    ✅✅✅ UPI INSTRUCTIONS URL: {upi_match.group(0)}")


# ─────────────────────────────────────────────────────────────────────────────
#  B. IN proxy + more country scan for promo
# ─────────────────────────────────────────────────────────────────────────────

async def test_b_in_country_scan(access_token: str) -> None:
    _sep("B: IN proxy — thêm South/Southeast Asian countries + promo")

    countries = [
        ("BD", "BDT"), ("NP", "NPR"), ("PK", "PKR"), ("LK", "LKR"),
        ("SG", "SGD"), ("MY", "MYR"), ("TH", "THB"), ("PH", "PHP"),
        ("AE", "AED"), ("SA", "SAR"), ("KE", "KES"), ("NG", "NGN"),
        ("ZA", "ZAR"), ("BR", "BRL"), ("MX", "MXN"), ("AR", "ARS"),
        ("GB", "GBP"), ("DE", "EUR"), ("FR", "EUR"), ("AU", "AUD"),
    ]
    proxies_in = {"http": PROXY_IN, "https": PROXY_IN}

    for country, currency in countries:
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
                    print(f"  IN/{country}: HTTP {resp.status_code}")
                    continue
                data = resp.json()
                cs_id = data.get("checkout_session_id")
                pk = data.get("publishable_key")
                if not cs_id:
                    continue
                init = await _call_stripe_init_data(sess, cs_id, pk)
                pm = init.get("payment_method_types", [])
                amount = (init.get("elements_options") or {}).get("amount")
                cur = (init.get("elements_options") or {}).get("currency")
                has_upi = "upi" in pm
                has_promo = amount == 0
                marker = ""
                if has_upi and has_promo:
                    marker = " 🎯🎯🎯 BOTH!!!"
                elif has_promo:
                    marker = " (promo)"
                elif has_upi:
                    marker = " (UPI)"
                print(f"  IN/{country}/{currency}: PM={pm}, amount={amount}, {cur}{marker}")
        except Exception as e:
            print(f"  IN/{country}: ERROR — {type(e).__name__}: {str(e)[:80]}")


# ─────────────────────────────────────────────────────────────────────────────
#  C. embedded checkout mode
# ─────────────────────────────────────────────────────────────────────────────

async def test_c_embedded(access_token: str) -> None:
    _sep("C: checkout_ui_mode=embedded — JP proxy + promo")
    proxies_jp = {"http": PROXY_JP, "https": PROXY_JP}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_jp) as sess:
        payload = {
            "entry_point": "all_plans_pricing_modal",
            "plan_name": "chatgptplusplan",
            "billing_details": {"country": "IN", "currency": "INR"},
            "checkout_ui_mode": "embedded",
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
        print(f"  Status: {resp.status_code}")
        try:
            data = resp.json()
            cs_id = data.get("checkout_session_id")
            pk = data.get("publishable_key")
            cs = data.get("client_secret")
            print(f"  tag: {data.get('tag')}")
            print(f"  checkout_ui_mode: {data.get('checkout_ui_mode')}")
            print(f"  client_secret: {(cs or '')[:40]}...")

            if cs_id and pk:
                init = await _call_stripe_init_data(sess, cs_id, pk)
                pm = init.get("payment_method_types", [])
                auto = init.get("automatic_payment_method_types")
                amount = (init.get("elements_options") or {}).get("amount")
                print(f"  PM types: {pm}")
                print(f"  auto PM: {auto}")
                print(f"  amount: {amount}")
        except Exception as e:
            print(f"  Parse error: {e}, body: {resp.text[:200]}")


# ─────────────────────────────────────────────────────────────────────────────
#  D. payment_pages/confirm bằng card type (on JP promo session)
# ─────────────────────────────────────────────────────────────────────────────

async def test_d_card_confirm_jp(access_token: str) -> None:
    _sep("D: Confirm JP promo session bằng CARD payment method")
    cs_id, pk, init = await get_full_init(access_token, PROXY_JP, "IN", True)

    config_id = init.get("config_id", "")
    init_checksum = init.get("init_checksum", "")
    eid = init.get("eid", "")
    amount = (init.get("elements_options") or {}).get("amount", 0)
    print(f"  cs_id: {cs_id}, amount: {amount}")

    guid = uuid.uuid4().hex + "b41d9b"
    muid = uuid.uuid4().hex + "f10cae"
    sid = uuid.uuid4().hex + "6babdc"
    client_session_id = str(uuid.uuid4())

    # Dùng JP proxy luôn (card type OK trên JP session)
    proxies_jp = {"http": PROXY_JP, "https": PROXY_JP}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_jp) as sess:
        # Create card PM (test card)
        pm_data = {
            "type": "card",
            "card[number]": "4242424242424242",
            "card[exp_month]": "12",
            "card[exp_year]": "2030",
            "card[cvc]": "123",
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
        print(f"  Card PM status: {resp.status_code}")
        if resp.status_code != 200:
            print(f"  Body: {resp.text[:300]}")
            return
        pm_id = resp.json().get("id")
        print(f"  Card PM: {pm_id}")

        # Confirm
        return_url = f"https://pay.openai.com/c/pay/{cs_id}?redirect_pm_type=card&lid={uuid.uuid4()}&ui_mode=hosted"
        confirm_data = {
            "eid": eid,
            "payment_method": pm_id,
            "expected_amount": str(amount),
            "consent[terms_of_service]": "accepted",
            "expected_payment_method_type": "card",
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
        print(f"  Confirm response: {body[:600]}")

        if resp.status_code == 200:
            try:
                result = resp.json()
                status = result.get("status")
                next_action = result.get("next_action")
                print(f"  status: {status}")
                print(f"  next_action: {str(next_action)[:200]}")
                if status == "complete":
                    print(f"  ✅✅✅ CARD CONFIRM THÀNH CÔNG! Account nên được upgrade.")
            except Exception:
                pass


# ─────────────────────────────────────────────────────────────────────────────
#  MAIN
# ─────────────────────────────────────────────────────────────────────────────

async def main() -> None:
    _sep("LOGIN — JP proxy")
    try:
        access_token = await login_pure(PROXY_JP)
        print(f"  → token: {access_token[:30]}...")
    except Exception as e:
        print(f"Login fail: {e}")
        print("Paste access_token:")
        access_token = input("> ").strip()

    for name, fn in [
        ("A", test_a_intent_details),
        ("C", test_c_embedded),
        ("D", test_d_card_confirm_jp),
        ("B", test_b_in_country_scan),
    ]:
        try:
            await fn(access_token)
        except Exception as e:
            print(f"  ❌ Test {name} ERROR: {type(e).__name__}: {e}")

    _sep("DONE")


if __name__ == "__main__":
    asyncio.run(main())
