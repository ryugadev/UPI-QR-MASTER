"""
test/check_jp_in_stripe.py — Toàn diện test split-proxy Stripe checkout.

Ý TƯỞNG THỬ:
  1. JP checkout API → Stripe /init bằng IN proxy (đã test, fail)
  2. JP checkout API → lấy hosted URL → mở Camoufox IN proxy → xem page render UPI?
  3. Thử checkout payload: country=IN nhưng gửi bằng IN proxy có promo không?
  4. JP checkout → lấy cs_live session → hack Stripe /init bằng cách thay
     browser_timezone/locale thành India khi gọi Stripe
  5. JP checkout → thay đổi payment_pages init params (thêm upi vào elements hints)
  6. Mở chatgpt.com/plus bằng Camoufox JP → click subscribe → intercept Stripe redirect
     → đổi proxy IN → tiếp tục checkout

Chạy: .venv/bin/python test/check_jp_in_stripe.py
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
    _replace_stripe_host,
    _STRIPE_INIT_URL_TPL,
    CheckoutResponse,
)
from user_agent_profile import (
    CURL_IMPERSONATE_PRIMARY as _IMPERSONATE,
    WINDOWS_USER_AGENT,
    SEC_CH_UA,
    SEC_CH_UA_MOBILE,
    SEC_CH_UA_PLATFORM,
)

# ── Credentials ──────────────────────────────────────────────────────────────
EMAIL    = "bistros.align_4a+3n8x2m@icloud.com"
PASSWORD = "Chatgpt3011@"
TOTP_KEY = "OQOFJYSHCGH6ADWBVQDWGE2J7PO4J4TV"


def _build_proxy(raw: str) -> str:
    parts = raw.split(":")
    return f"http://{parts[2]}:{parts[3]}@{parts[0]}:{parts[1]}"


PROXY_JP = _build_proxy("us.cliproxy.io:3010:2tzw1219422-region-JP-sid-UzvP1YGS-t-5:gjdtrgs8")
PROXY_IN = _build_proxy("us.cliproxy.io:3010:2tzw1219422-region-IN-sid-bWNJinbE-t-5:gjdtrgs8")


def _sep(title: str) -> None:
    print(f"\n{'=' * 70}")
    print(f"  {title}")
    print("=" * 70)


# ── Login ────────────────────────────────────────────────────────────────────

async def login_pure_request(proxy: str) -> tuple[str, list]:
    """Login HTTP-only → (access_token, cookies)."""
    from session_phase import get_session_pure_request
    data = await get_session_pure_request(
        email=EMAIL, password=PASSWORD, secret=TOTP_KEY,
        proxy=proxy, log=print,
    )
    token = data.get("accessToken", "")
    cookies = data.get("__cookies", [])
    print(f"  → token: {token[:30]}...")
    return token, cookies


# ── Stripe init variants ─────────────────────────────────────────────────────

async def stripe_init_custom(
    session: AsyncSession,
    checkout_session_id: str,
    publishable_key: str,
    *,
    browser_locale: str = "en-US",
    browser_timezone: str = "Asia/Saigon",
    referrer_host: str = "chatgpt.com",
    timeout: float = 30.0,
) -> dict:
    """Gọi Stripe /init với custom locale/timezone — test xem nó ảnh hưởng PM types không."""
    url = _STRIPE_INIT_URL_TPL.format(session_id=checkout_session_id)
    form_data = {
        "browser_locale": browser_locale,
        "browser_timezone": browser_timezone,
        "elements_session_client[client_betas][0]": "custom_checkout_server_updates_1",
        "elements_session_client[client_betas][1]": "custom_checkout_manual_approval_1",
        "elements_session_client[elements_init_source]": "custom_checkout",
        "elements_session_client[referrer_host]": referrer_host,
        "elements_session_client[stripe_js_id]": str(uuid.uuid4()),
        "elements_session_client[locale]": browser_locale,
        "elements_session_client[is_aggregation_expected]": "false",
        "elements_options_client[saved_payment_method][enable_save]": "never",
        "elements_options_client[saved_payment_method][enable_redisplay]": "never",
        "key": publishable_key,
        "_stripe_version": "2025-03-31.basil; checkout_server_update_beta=v1; checkout_manual_approval_preview=v1",
    }
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
        "Origin": "https://js.stripe.com",
        "Referer": "https://js.stripe.com/",
    }
    resp = await session.post(url, headers=headers, data=form_data, timeout=timeout)
    return resp.json()


def _print_init(data: dict, label: str) -> None:
    pm = data.get("payment_method_types", [])
    eo = data.get("elements_options") or {}
    sd = data.get("subscription_data") or {}
    trial_days = sd.get("trial_period_days") or sd.get("display_trial_period_days")
    print(f"  [{label}] PM types:  {pm}")
    print(f"  [{label}] currency:  {eo.get('currency')}, amount: {eo.get('amount')}")
    print(f"  [{label}] trial_days: {trial_days}")
    # Check for promo/discount info
    for key in ("discount", "promotion_code", "coupon", "total_details"):
        val = data.get(key)
        if val:
            print(f"  [{label}] {key}: {str(val)[:150]}")
    return pm


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 1: JP checkout → Stripe init với IN locale/timezone
# ─────────────────────────────────────────────────────────────────────────────

async def idea1_custom_locale(access_token: str) -> None:
    _sep("IDEA 1: JP checkout → Stripe init IN locale/timezone")
    proxies_jp = {"http": PROXY_JP, "https": PROXY_JP}

    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_jp) as sess:
        checkout = await _call_chatgpt_checkout(
            sess, access_token, region="IN", promo_campaign=True
        )
        print(f"  session_id: {checkout.checkout_session_id}")

        # Standard init (baseline)
        data_std = await _call_stripe_init_data(
            sess, checkout.checkout_session_id, checkout.publishable_key
        )
        _print_init(data_std, "standard JP")

    # Init lại bằng IN proxy + IN locale
    proxies_in = {"http": PROXY_IN, "https": PROXY_IN}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess:
        data_in = await stripe_init_custom(
            sess, checkout.checkout_session_id, checkout.publishable_key,
            browser_locale="en-IN",
            browser_timezone="Asia/Kolkata",
        )
        _print_init(data_in, "IN proxy+locale")


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 2: Mở hosted checkout URL trong Camoufox IN proxy
# ─────────────────────────────────────────────────────────────────────────────

async def idea2_camoufox_hosted(access_token: str) -> None:
    _sep("IDEA 2: JP checkout → hosted URL → Camoufox IN proxy")
    proxies_jp = {"http": PROXY_JP, "https": PROXY_JP}

    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_jp) as sess:
        checkout = await _call_chatgpt_checkout(
            sess, access_token, region="IN", promo_campaign=True
        )
        print(f"  session_id: {checkout.checkout_session_id}")

        # Lấy hosted URL
        data = await _call_stripe_init_data(
            sess, checkout.checkout_session_id, checkout.publishable_key
        )
        hosted_url = data.get("stripe_hosted_url") or checkout.url
        _print_init(data, "JP API")

    if not hosted_url:
        # Build hosted URL thủ công
        hosted_url = f"https://checkout.stripe.com/c/pay/{checkout.checkout_session_id}"
    print(f"  hosted_url: {hosted_url[:100]}")

    # Replace host → pay.openai.com (hoặc giữ nguyên checkout.stripe.com)
    # Mở bằng Camoufox IN proxy
    from camoufox.async_api import AsyncCamoufox

    proxy_parts = PROXY_IN.replace("http://", "").split("@")
    user_pass = proxy_parts[0].split(":")
    host_port = proxy_parts[1].split(":")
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
        print(f"  → opening hosted URL with IN proxy Camoufox...")
        await page.goto(hosted_url, wait_until="networkidle", timeout=30000)
        await asyncio.sleep(3)

        # Check page content cho UPI
        content = await page.content()
        title = await page.title()
        print(f"  page title: {title}")
        print(f"  page URL: {page.url}")

        # Tìm UPI references
        has_upi = "upi" in content.lower()
        has_card = "card" in content.lower()
        print(f"  UPI in page? {has_upi}")
        print(f"  Card in page? {has_card}")

        # Tìm payment method elements
        upi_elements = await page.query_selector_all('[data-testid*="upi"], [class*="upi"], [id*="upi"]')
        print(f"  UPI DOM elements: {len(upi_elements)}")

        # Screenshot
        screenshot_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "screenshot_idea2_hosted.png"
        )
        await page.screenshot(path=screenshot_path, full_page=True)
        print(f"  Screenshot saved: {screenshot_path}")

        # Intercept Stripe /init calls from page
        # Re-check: khi page load Stripe JS, nó gọi /init lại
        # Chờ thêm 5s cho JS load xong
        await asyncio.sleep(5)
        content2 = await page.content()
        has_upi2 = "upi" in content2.lower()
        print(f"  UPI after JS load? {has_upi2}")

        # Dump relevant text
        text = await page.inner_text("body")
        print(f"  Page text (first 500): {text[:500]}")


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 3: IN checkout với IN proxy — xem promo có hoạt động khi country/IP match
# ─────────────────────────────────────────────────────────────────────────────

async def idea3_in_proxy_promo(access_token: str) -> None:
    _sep("IDEA 3: IN proxy + IN region + promo → promo có apply không?")
    proxies_in = {"http": PROXY_IN, "https": PROXY_IN}

    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess:
        checkout = await _call_chatgpt_checkout(
            sess, access_token, region="IN", promo_campaign=True
        )
        print(f"  session_id: {checkout.checkout_session_id}")
        data = await _call_stripe_init_data(
            sess, checkout.checkout_session_id, checkout.publishable_key
        )
        pm = _print_init(data, "IN+promo")

    # IN proxy + promo=False → compare
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess:
        checkout2 = await _call_chatgpt_checkout(
            sess, access_token, region="IN", promo_campaign=False
        )
        data2 = await _call_stripe_init_data(
            sess, checkout2.checkout_session_id, checkout2.publishable_key
        )
        _print_init(data2, "IN+no_promo")

    print("  → Nếu amount=0 ở cả 2 case → promo apply ở IN.")
    print("  → Nếu amount>0 ở promo case → promo KHÔNG apply khi IP=IN.")


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 4: Full Camoufox flow: JP login → chatgpt.com/plus → intercept network
# ─────────────────────────────────────────────────────────────────────────────

async def idea4_camoufox_full_flow(access_token: str, cookies: list) -> None:
    _sep("IDEA 4: Camoufox JP → chatgpt.com → click Subscribe → intercept")
    from camoufox.async_api import AsyncCamoufox

    proxy_parts = PROXY_JP.replace("http://", "").split("@")
    user_pass = proxy_parts[0].split(":")
    pw_proxy = {
        "server": f"http://{proxy_parts[1]}",
        "username": user_pass[0],
        "password": user_pass[1],
    }

    intercepted_urls = []
    checkout_responses = []

    async with AsyncCamoufox(
        headless=True,
        persistent_context=False,
        geoip=True,
        block_webrtc=True,
        proxy=pw_proxy,
    ) as browser:
        page = await browser.new_page()

        # Intercept network requests
        async def on_response(response):
            url = response.url
            if "payments/checkout" in url:
                try:
                    body = await response.json()
                    checkout_responses.append(body)
                    print(f"  [intercept] checkout response: {json.dumps(body, indent=2)[:300]}")
                except Exception:
                    pass
            if "checkout.stripe.com" in url or "pay.openai.com" in url:
                intercepted_urls.append(url)
                print(f"  [intercept] stripe URL: {url[:120]}")
            if "payment_pages" in url and "init" in url:
                try:
                    body = await response.json()
                    pm = body.get("payment_method_types", [])
                    print(f"  [intercept] stripe init PM: {pm}")
                except Exception:
                    pass

        page.on("response", on_response)

        # Set cookies cho chatgpt.com
        if cookies:
            for c in cookies:
                if isinstance(c, dict) and c.get("name") and c.get("value"):
                    try:
                        await browser.contexts[0].add_cookies([{
                            "name": c["name"],
                            "value": c["value"],
                            "domain": c.get("domain", ".chatgpt.com"),
                            "path": c.get("path", "/"),
                        }])
                    except Exception:
                        pass

        # Navigate
        print("  → chatgpt.com...")
        await page.goto("https://chatgpt.com/", wait_until="domcontentloaded", timeout=30000)
        await asyncio.sleep(3)

        # Thử navigate thẳng đến pricing page
        print("  → chatgpt.com/?promo_campaign=plus-1-month-free...")
        await page.goto(
            "https://chatgpt.com/?promo_campaign=plus-1-month-free",
            wait_until="domcontentloaded",
            timeout=30000,
        )
        await asyncio.sleep(5)

        screenshot_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "screenshot_idea4_chatgpt.png"
        )
        await page.screenshot(path=screenshot_path, full_page=True)
        print(f"  Screenshot: {screenshot_path}")

        # Check text for upgrade/subscribe buttons
        text = await page.inner_text("body")
        print(f"  Body text (300c): {text[:300]}")

        print(f"\n  Intercepted checkout responses: {len(checkout_responses)}")
        print(f"  Intercepted stripe URLs: {len(intercepted_urls)}")


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 5: Gọi checkout API với payload hack — thêm "upi" vào hints
# ─────────────────────────────────────────────────────────────────────────────

async def idea5_checkout_payload_hack(access_token: str) -> None:
    _sep("IDEA 5: Checkout API custom payload — test thêm payment_method_types hint")
    proxies_jp = {"http": PROXY_JP, "https": PROXY_JP}

    # Gửi checkout request thủ công với extra fields
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_jp) as sess:
        payload = {
            "entry_point": "all_plans_pricing_modal",
            "plan_name": "chatgptplusplan",
            "billing_details": {"country": "IN", "currency": "INR"},
            "checkout_ui_mode": "hosted",
            "promo_campaign": {
                "promo_campaign_id": "plus-1-month-free",
                "is_coupon_from_query_param": False,
            },
            # Thử thêm hints — OpenAI có thể ignore nhưng đáng thử
            "payment_method_types": ["card", "upi"],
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
        resp = await sess.post(
            "https://chatgpt.com/backend-api/payments/checkout",
            headers=headers, json=payload, timeout=30,
        )
        print(f"  Status: {resp.status_code}")
        try:
            data = resp.json()
            print(f"  Response: {json.dumps(data, indent=2)[:300]}")
            sid = data.get("checkout_session_id")
            pk = data.get("publishable_key")
        except Exception:
            print(f"  Body: {resp.text[:300]}")
            return

    if sid and pk:
        async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_jp) as sess:
            init_data = await _call_stripe_init_data(sess, sid, pk)
            _print_init(init_data, "custom payload")


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 6: Xem full Stripe init response — tìm tất cả fields liên quan
# ─────────────────────────────────────────────────────────────────────────────

async def idea6_dump_full_init(access_token: str) -> None:
    _sep("IDEA 6: Full Stripe init dump — so sánh JP vs IN")

    # JP session
    proxies_jp = {"http": PROXY_JP, "https": PROXY_JP}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_jp) as sess:
        checkout_jp = await _call_chatgpt_checkout(
            sess, access_token, region="IN", promo_campaign=True
        )
        init_jp = await _call_stripe_init_data(
            sess, checkout_jp.checkout_session_id, checkout_jp.publishable_key
        )

    # IN session
    proxies_in = {"http": PROXY_IN, "https": PROXY_IN}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess:
        checkout_in = await _call_chatgpt_checkout(
            sess, access_token, region="IN", promo_campaign=True
        )
        init_in = await _call_stripe_init_data(
            sess, checkout_in.checkout_session_id, checkout_in.publishable_key
        )

    # Dump interesting differences
    dump_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stripe_init_dump.json")
    with open(dump_path, "w") as f:
        json.dump({
            "jp_proxy": {
                "payment_method_types": init_jp.get("payment_method_types"),
                "currency": (init_jp.get("elements_options") or {}).get("currency"),
                "amount": (init_jp.get("elements_options") or {}).get("amount"),
                "subscription_data": init_jp.get("subscription_data"),
                "invoice": init_jp.get("invoice"),
                "total_details": init_jp.get("total_details"),
                "discount": init_jp.get("discount"),
                "payment_method_specs": init_jp.get("payment_method_specs"),
                "all_keys": sorted(init_jp.keys()),
            },
            "in_proxy": {
                "payment_method_types": init_in.get("payment_method_types"),
                "currency": (init_in.get("elements_options") or {}).get("currency"),
                "amount": (init_in.get("elements_options") or {}).get("amount"),
                "subscription_data": init_in.get("subscription_data"),
                "invoice": init_in.get("invoice"),
                "total_details": init_in.get("total_details"),
                "discount": init_in.get("discount"),
                "payment_method_specs": init_in.get("payment_method_specs"),
                "all_keys": sorted(init_in.keys()),
            },
        }, f, indent=2, default=str)
    print(f"  Full dump saved: {dump_path}")

    # So sánh key-level
    jp_keys = set(init_jp.keys())
    in_keys = set(init_in.keys())
    only_jp = jp_keys - in_keys
    only_in = in_keys - jp_keys
    if only_jp:
        print(f"  Keys only in JP: {only_jp}")
    if only_in:
        print(f"  Keys only in IN: {only_in}")

    # So sánh payment_method_specs (quan trọng)
    jp_specs = init_jp.get("payment_method_specs") or []
    in_specs = init_in.get("payment_method_specs") or []
    jp_spec_types = {s.get("type") for s in jp_specs if isinstance(s, dict)}
    in_spec_types = {s.get("type") for s in in_specs if isinstance(s, dict)}
    print(f"  JP spec types: {jp_spec_types}")
    print(f"  IN spec types: {in_spec_types}")

    # Payment intent details
    for tag, data in [("JP", init_jp), ("IN", init_in)]:
        pi = data.get("payment_intent") or {}
        print(f"  {tag} payment_intent.status: {pi.get('status')}")
        print(f"  {tag} payment_intent.amount: {pi.get('amount')}")
        # subscription info
        sub = data.get("subscription")
        if sub:
            print(f"  {tag} subscription: {str(sub)[:200]}")


# ─────────────────────────────────────────────────────────────────────────────
#  IDEA 7: ChatGPT checkout với region=JP → có promo → rồi update Stripe
#          session billing country sang IN trực tiếp qua Stripe API
# ─────────────────────────────────────────────────────────────────────────────

async def idea7_update_stripe_billing(access_token: str) -> None:
    _sep("IDEA 7: JP checkout → update Stripe session billing → IN")
    proxies_jp = {"http": PROXY_JP, "https": PROXY_JP}

    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_jp) as sess:
        checkout = await _call_chatgpt_checkout(
            sess, access_token, region="IN", promo_campaign=True
        )
        print(f"  session_id: {checkout.checkout_session_id}")
        init_data = await _call_stripe_init_data(
            sess, checkout.checkout_session_id, checkout.publishable_key
        )
        _print_init(init_data, "before update")

    # Thử update billing qua Stripe API
    proxies_in = {"http": PROXY_IN, "https": PROXY_IN}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess:
        update_url = f"https://api.stripe.com/v1/payment_pages/{checkout.checkout_session_id}/update"
        form_data = {
            "billing_details[address][country]": "IN",
            "key": checkout.publishable_key,
            "_stripe_version": "2025-03-31.basil; checkout_server_update_beta=v1; checkout_manual_approval_preview=v1",
        }
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "Origin": "https://js.stripe.com",
            "Referer": "https://js.stripe.com/",
        }
        try:
            resp = await sess.post(update_url, headers=headers, data=form_data, timeout=30)
            print(f"  Update status: {resp.status_code}")
            body = resp.text[:500]
            print(f"  Update response: {body}")
        except Exception as e:
            print(f"  Update failed: {e}")

        # Re-init sau update
        data_after = await stripe_init_custom(
            sess, checkout.checkout_session_id, checkout.publishable_key,
            browser_locale="en-IN", browser_timezone="Asia/Kolkata",
        )
        _print_init(data_after, "after update")


# ─────────────────────────────────────────────────────────────────────────────
#  MAIN
# ─────────────────────────────────────────────────────────────────────────────

async def main() -> None:
    # Login
    _sep("LOGIN — JP proxy")
    try:
        access_token, cookies = await login_pure_request(PROXY_JP)
    except Exception as e:
        print(f"Login thất bại: {e}")
        print("Nhập access_token thủ công:")
        access_token = input("> ").strip()
        cookies = []

    # Chạy lần lượt
    ideas = [
        ("IDEA 1", idea1_custom_locale),
        ("IDEA 3", idea3_in_proxy_promo),
        ("IDEA 5", idea5_checkout_payload_hack),
        ("IDEA 6", idea6_dump_full_init),
        ("IDEA 7", idea7_update_stripe_billing),
        ("IDEA 2", idea2_camoufox_hosted),
    ]

    for name, fn in ideas:
        try:
            if fn == idea4_camoufox_full_flow:
                await fn(access_token, cookies)
            else:
                await fn(access_token)
        except Exception as e:
            print(f"  ❌ {name} ERROR: {type(e).__name__}: {e}")

    # IDEA 4 cuối cùng (cần cookies)
    try:
        await idea4_camoufox_full_flow(access_token, cookies)
    except Exception as e:
        print(f"  ❌ IDEA 4 ERROR: {type(e).__name__}: {e}")

    _sep("XONG — xem kết quả ở trên")


if __name__ == "__main__":
    asyncio.run(main())
