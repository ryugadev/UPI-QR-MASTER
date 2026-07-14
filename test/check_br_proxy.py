"""
test/check_br_proxy.py — Test exact flow from the provided log.
Mục tiêu: Dùng proxy Brazil (BR) để gọi checkout (billing IN/INR), sau đó xem session trả về có Promo và UPI hay không.
"""
from __future__ import annotations

import asyncio
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from curl_cffi.requests import AsyncSession
from payment_link import _call_chatgpt_checkout, _call_stripe_init_data
from session_phase import get_session_pure_request
from user_agent_profile import CURL_IMPERSONATE_PRIMARY as _IMPERSONATE

EMAIL    = "bistros.align_4a+3n8x2m@icloud.com"
PASSWORD = "Chatgpt3011@"
TOTP_KEY = "OQOFJYSHCGH6ADWBVQDWGE2J7PO4J4TV"

def _build_proxy(raw: str) -> str:
    parts = raw.split(":")
    return f"http://{parts[2]}:{parts[3]}@{parts[0]}:{parts[1]}"

PROXY_BR = _build_proxy("us.cliproxy.io:3010:2tzw1219422-region-BR-sid-vg8TDXdB-t-5:gjdtrgs8")
PROXY_IN = _build_proxy("us.cliproxy.io:3010:2tzw1219422-region-IN-sid-testin1-t-5:gjdtrgs8")

def _sep(title: str) -> None:
    print(f"\n{'=' * 70}")
    print(f"  {title}")
    print("=" * 70)

async def login_pure(proxy: str) -> str:
    data = await get_session_pure_request(
        email=EMAIL, password=PASSWORD, secret=TOTP_KEY,
        proxy=proxy, log=print,
    )
    return data.get("accessToken", "")

async def main():
    _sep("CHECKING PROXY IP")
    try:
        proxies_br = {"http": PROXY_BR, "https": PROXY_BR}
        async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_br) as sess:
            res = await sess.get("https://ipinfo.io/json")
            data = res.json()
            print(f"  → Proxy IP: {data.get('ip')} - Country: {data.get('country')}")
    except Exception as e:
        print(f"  → Fail to check IP: {e}")

    _sep("LOGIN — BR proxy")
    try:
        access_token = await login_pure(PROXY_BR)
        print(f"  → token: {access_token[:30]}...")
    except Exception as e:
        print(f"Login fail: {e}")
        access_token = input("> token: ").strip()

    _sep("CHECKOUT — BR proxy + IN/INR")
    proxies_br = {"http": PROXY_BR, "https": PROXY_BR}
    
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_br) as sess:
        checkout = await _call_chatgpt_checkout(
            sess, access_token, region="IN", promo_campaign=True
        )
        print(f"  cs_id: {checkout.checkout_session_id}")
        
        # Thử init bằng BR proxy
        init_br = await _call_stripe_init_data(sess, checkout.checkout_session_id, checkout.publishable_key)
        pm_br = init_br.get("payment_method_types", [])
        amount = (init_br.get("elements_options") or {}).get("amount")
        print(f"  [Init BR] PM: {pm_br}, amount: {amount}")

    _sep("INIT — IN proxy")
    proxies_in = {"http": PROXY_IN, "https": PROXY_IN}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies_in) as sess:
        init_in = await _call_stripe_init_data(sess, checkout.checkout_session_id, checkout.publishable_key)
        pm_in = init_in.get("payment_method_types", [])
        amount_in = (init_in.get("elements_options") or {}).get("amount")
        print(f"  [Init IN] PM: {pm_in}, amount: {amount_in}")

        if "upi" in pm_in and amount_in == 0:
            print("  🎯🎯🎯 BINGO! PROMO + UPI SUCCESS!")
        elif amount_in == 0:
            print("  ✅ PROMO SUCCESS, but NO UPI")
        elif "upi" in pm_in:
            print("  ✅ UPI SUCCESS, but NO PROMO")
            
if __name__ == "__main__":
    asyncio.run(main())
