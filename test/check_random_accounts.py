"""
test/check_random_accounts.py — Test random accounts to check IN proxy promo eligibility.
"""
from __future__ import annotations

import asyncio
import sys
import os
import random

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from curl_cffi.requests import AsyncSession
from payment_link import _call_chatgpt_checkout, _call_stripe_init_data
from session_phase import get_session_pure_request
from user_agent_profile import CURL_IMPERSONATE_PRIMARY as _IMPERSONATE

def _build_proxy(raw: str) -> str:
    parts = raw.split(":")
    return f"http://{parts[2]}:{parts[3]}@{parts[0]}:{parts[1]}"

PROXY_IN = _build_proxy("us.cliproxy.io:3010:2tzw1219422-region-IN-sid-bWNJinbE-t-5:gjdtrgs8")

def _sep(title: str) -> None:
    print(f"\n{'=' * 70}")
    print(f"  {title}")
    print("=" * 70)

async def login_account(email, pwd, totp, proxy):
    try:
        data = await get_session_pure_request(
            email=email, password=pwd, secret=totp,
            proxy=proxy, log=lambda *args: None,
        )
        return data.get("accessToken", "")
    except Exception as e:
        print(f"  [!] Login fail for {email}: {e}")
        return ""

async def test_account(email, token):
    proxies = {"http": PROXY_IN, "https": PROXY_IN}
    async with AsyncSession(impersonate=_IMPERSONATE, proxies=proxies) as sess:
        try:
            checkout = await _call_chatgpt_checkout(
                sess, token, region="IN", promo_campaign=True
            )
            init = await _call_stripe_init_data(
                sess, checkout.checkout_session_id, checkout.publishable_key
            )
            pm = init.get("payment_method_types", [])
            amount = (init.get("elements_options") or {}).get("amount")
            
            has_upi = "upi" in pm
            has_promo = amount == 0
            
            status = ""
            if has_upi and has_promo:
                status = "🎯 BOTH (Promo + UPI)"
            elif has_promo:
                status = "✅ Promo only (Amount=0)"
            elif has_upi:
                status = f"✅ UPI only (Amount={amount})"
            else:
                status = f"❌ None (PM={pm}, Amount={amount})"
                
            print(f"  [OK] {email[:25]:<25} -> {status}")
            return True # Successfully tested an unpaid account
        except Exception as e:
            msg = str(e)
            if "User is already paid" in msg:
                print(f"  [!] {email[:25]:<25} -> Already Paid (Skipping)")
                return False # Failed (already paid)
            else:
                print(f"  [!] Checkout fail {email[:25]:<25}: {e}")
                return False

async def main():
    _sep("TESTING RANDOM ACCOUNTS WITH IN PROXY")
    
    accounts_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "sessions", "accounts.txt")
    with open(accounts_file, "r") as f:
        all_accounts = [line.strip() for line in f if "|" in line]
        
    # We will pick randomly and test until we have 10 successful tests (not paid)
    random.shuffle(all_accounts)
    
    tested = 0
    for line in all_accounts:
        if tested >= 10:
            break
            
        parts = line.split("|")
        if len(parts) < 3:
            continue
        email, pwd, totp = parts[0], parts[1], parts[2]
        
        print(f"Logging in: {email} ...")
        token = await login_account(email, pwd, totp, PROXY_IN)
        if token:
            success = await test_account(email, token)
            if success:
                tested += 1
        else:
            print(f"  -> Failed to get token.")
            
    _sep("DONE")

if __name__ == "__main__":
    asyncio.run(main())
