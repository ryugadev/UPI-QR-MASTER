"""
test/check_upi_full_flow.py — Full UPI 0$ bypass flow.
1. IN Proxy -> /checkout
2. JP Proxy -> /checkout/update
3. IN Proxy -> Stripe /init (extract stripe_hosted_url)
4. Camoufox (IN Proxy) -> open hosted url and screenshot.
"""
from __future__ import annotations

import asyncio
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from curl_cffi.requests import AsyncSession
from payment_link import _call_chatgpt_checkout, _call_stripe_init_data
from session_phase import get_session_pure_request
from user_agent_profile import CURL_IMPERSONATE_PRIMARY as _IMPERSONATE
from camoufox.async_api import AsyncCamoufox

EMAIL    = "bistros.align_4a+3n8x2m@icloud.com"
PASSWORD = "Chatgpt3011@"
TOTP_KEY = "OQOFJYSHCGH6ADWBVQDWGE2J7PO4J4TV"

def _build_proxy(raw: str) -> str:
    parts = raw.split(":")
    return f"http://{parts[2]}:{parts[3]}@{parts[0]}:{parts[1]}"

PROXY_IN = _build_proxy("us.cliproxy.io:3010:2tzw1219422-region-IN-sid-testin1-t-5:gjdtrgs8")
PROXY_JP = _build_proxy("us.cliproxy.io:3010:2tzw1219422-region-JP-sid-testjp1-t-5:gjdtrgs8")

def _sep(title: str) -> None:
    print(f"\n{'=' * 70}")
    print(f"  {title}")
    print("=" * 70)

async def login_pure(proxy: str) -> str:
    data = await get_session_pure_request(
        email=EMAIL, password=PASSWORD, secret=TOTP_KEY,
        proxy=proxy, log=lambda *args: None,
    )
    return data.get("accessToken", "")

async def call_update(sess: AsyncSession, token: str, cs_id: str, entity: str):
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Referer": f"https://chatgpt.com/checkout/{entity}/{cs_id}"
    }
    payload = {
        "checkout_session_id": cs_id,
        "processor_entity": entity,
        "plan_name": "chatgptplusplan",
        "price_interval": "month",
        "seat_quantity": 1,
        "promo_campaign": {
            "promo_campaign_id": "plus-1-month-free",
            "is_coupon_from_query_param": False
        }
    }
    res = await sess.post(
        "https://chatgpt.com/backend-api/payments/checkout/update",
        headers=headers,
        json=payload
    )
    return res.status_code, res.json()

async def open_in_camoufox(url: str, proxy: str):
    print(f"  [Camoufox] Launching browser...")
    server = proxy.split("@")[1]
    username = proxy.split("//")[1].split(":")[0]
    password = proxy.split(":")[2].split("@")[0]
    proxy_server = f"http://{server}"

    try:
        async with AsyncCamoufox(
            headless=True,
            proxy={"server": proxy_server, "username": username, "password": password}
        ) as browser:
            page = await browser.new_page()
            print(f"  [Camoufox] Navigating to Stripe Hosted URL...")
            await page.goto(url, timeout=60000)
            
            # Wait for page to load fully
            await page.wait_for_timeout(5000)
            
            # Take screenshot
            screenshot_path = os.path.join(os.path.dirname(__file__), "stripe_upi_0.png")
            await page.screenshot(path=screenshot_path, full_page=True)
            print(f"  [Camoufox] ✅ Screenshot saved to: {screenshot_path}")
            
            content = await page.content()
            if "UPI" in content or "upi" in content:
                print("  [Camoufox] 🎉 Found 'UPI' text on the page!")
            else:
                print("  [Camoufox] ⚠️ Could not find 'UPI' text on the page.")
    except Exception as e:
        print(f"  [Camoufox] Error: {e}")

async def main():
    _sep("LOGIN — IN proxy")
    try:
        access_token = await login_pure(PROXY_IN)
        print(f"  → token: {access_token[:30]}...")
    except Exception as e:
        print(f"Login fail: {e}")
        return

    _sep("STEP 1: CHECKOUT — IN proxy + IN/INR")
    proxies_in = {"http": PROXY_IN, "https": PROXY_IN}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess_in:
        checkout = await _call_chatgpt_checkout(
            sess_in, access_token, region="IN", promo_campaign=True
        )
        print(f"  cs_id: {checkout.checkout_session_id}")
        
    _sep("STEP 2: UPDATE — JP proxy (Promo eligible)")
    proxies_jp = {"http": PROXY_JP, "https": PROXY_JP}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_jp) as sess_jp:
        status, data = await call_update(sess_jp, access_token, checkout.checkout_session_id, "openai_llc")
        print(f"  [Update JP] Status: {status}, Data: {data}")

    _sep("STEP 3: STRIPE INIT — IN proxy")
    hosted_url = ""
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess_in:
        init_3 = await _call_stripe_init_data(sess_in, checkout.checkout_session_id, checkout.publishable_key)
        pm_3 = init_3.get("payment_method_types", [])
        amount_3 = (init_3.get("elements_options") or {}).get("amount")
        hosted_url = init_3.get("stripe_hosted_url", "")
        
        print(f"  [Init 3 - IN] PM: {pm_3}, amount: {amount_3}")
        print(f"  [Init 3 - IN] Hosted URL: {hosted_url}")

        if "upi" in pm_3 and amount_3 == 0:
            print("  🎯🎯🎯 BINGO! PROMO + UPI SUCCESS!")
        else:
            print("  ⚠️ Something went wrong.")

    if hosted_url:
        _sep("STEP 4: CAMOUFOX BROWSER VERIFICATION")
        await open_in_camoufox(hosted_url, PROXY_IN)

if __name__ == "__main__":
    asyncio.run(main())
