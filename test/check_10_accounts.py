"""
test/check_10_accounts.py — Test 10 accounts with IN proxy to check promo eligibility.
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

def _build_proxy(raw: str) -> str:
    parts = raw.split(":")
    return f"http://{parts[2]}:{parts[3]}@{parts[0]}:{parts[1]}"

PROXY_IN = _build_proxy("us.cliproxy.io:3010:2tzw1219422-region-IN-sid-bWNJinbE-t-5:gjdtrgs8")

def _sep(title: str) -> None:
    print(f"\n{'=' * 70}")
    print(f"  {title}")
    print("=" * 70)

ACCOUNTS = [
    "scripts.rack.3a+hqsf5l@icloud.com|Chatgpt3011@|C3JVNV535Q6QSS4BTDWCEHC3YVC2V3P6",
    "agar-muses5i+26hwrm@icloud.com|Chatgpt3011@|M6Z6BRYGL7WSHWFLS3G6PS64SENCMVCB",
    "gambier.diva.70+nujjph@icloud.com|Chatgpt3011@|PQQCJEU3SQAWXEAWBFS3Y46JXATWK47M",
    "scripts.rack.3a+awkpls@icloud.com|C2jcdifojil#|HPUDM5CWBLR7XFHFH5NTAN27MSEQKKNH",
    "leash-terms7t+xzy03w@icloud.com|K0std3jwonf#|6CRKO5KCVIMBBYSMKGYYDXXNQXPN2GEC",
    "rapper_upshot.2k+ocuyi2@icloud.com|L9huujvg3w0#|DRUBYWRYZUUHV5WMSE6W7GEJES7ZBJPU",
    "agar-muses5i+2xah5y@icloud.com|L1xt28wbxj1@|W7CNJQCR7PEGILVU4WAAY6AD7FWLE2CL",
    "leash-terms7t+2d71k3@icloud.com|Ht64179mzkt@|742XG43A4B5AVOEPEE46VHBQVJ6IDXVG",
    "rapper_upshot.2k+srtvso@icloud.com|Tbkrm84y02z#|XRLACQUVIR57I2KJOANFT4WVLIQBACD3",
    "agar-muses5i+6fw7uc@icloud.com|Tyzaj09f6ni#|ZS7GXU5XRHSUBCKCYV2JB7ORLHG5FW7Y"
]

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
        except Exception as e:
            print(f"  [!] Checkout fail {email[:25]:<25}: {e}")

async def main():
    _sep("TESTING 10 ACCOUNTS WITH IN PROXY")
    
    for line in ACCOUNTS:
        parts = line.split("|")
        if len(parts) < 3:
            continue
        email, pwd, totp = parts[0], parts[1], parts[2]
        
        print(f"Logging in: {email} ...")
        token = await login_account(email, pwd, totp, PROXY_IN)
        if token:
            await test_account(email, token)
        else:
            print(f"  -> Failed to get token.")
            
    _sep("DONE")

if __name__ == "__main__":
    asyncio.run(main())
