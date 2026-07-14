"""Check feature: Proxy pool riêng cho Reg (2026-07).

Test cases:
- TC-01: AST parse web/proxy_pool.py, web/manager.py, web/server.py, db/repositories.py
- TC-02: get_proxy_pool(name) hỗ trợ multi-instance, get_reg_proxy_pool() trả pool "reg"
- TC-03: get_proxy_pool("default") != get_reg_proxy_pool() (2 instance riêng biệt)
- TC-04: DB _EXACT_KEYS có "proxy.reg_pool" + "proxy.reg_rotation_mode"
- TC-05: DB validator chấp nhận proxy.reg_pool (list) + proxy.reg_rotation_mode (enum)
- TC-06: DB validator reject giá trị sai type cho 2 key mới
- TC-07: web/manager.py JobManager._resolve_proxy_for_job dùng pool_name="reg"
- TC-08: web/manager.py có _hydrate_reg_proxy_pool_from_settings riêng biệt
- TC-09: web/server.py có endpoint GET/POST /api/reg/proxy/pool + POST /api/reg/proxy/test-all
- TC-10: index.html có modal #reg-proxy-modal + nút #btn-reg-proxy-config
- TC-11: reg_proxy.js tồn tại + được include trong index.html
- TC-12: Session/Link manager KHÔNG bị đổi (vẫn dùng get_proxy_pool() default)

Chạy: python3 test/check_reg_proxy_pool_feature.py
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent

PROXY_POOL = (ROOT / "web" / "proxy_pool.py").read_text(encoding="utf-8")
MANAGER = (ROOT / "web" / "manager.py").read_text(encoding="utf-8")
SERVER = (ROOT / "web" / "server.py").read_text(encoding="utf-8")
REPOS = (ROOT / "db" / "repositories.py").read_text(encoding="utf-8")
INDEX_HTML = (ROOT / "web" / "static" / "index.html").read_text(encoding="utf-8")


def _log(tc: str, name: str, passed: bool, detail: str = "") -> None:
    tag = "[PASS]" if passed else "[FAIL]"
    line = f"{tag} {tc} — {name}"
    if detail:
        line += f" :: {detail}"
    print(line, flush=True)


def check_tc01() -> bool:
    files = [
        ROOT / "web" / "proxy_pool.py",
        ROOT / "web" / "manager.py",
        ROOT / "web" / "server.py",
        ROOT / "db" / "repositories.py",
    ]
    all_ok = True
    for f in files:
        try:
            ast.parse(f.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            _log("TC-01", f"AST parse {f.name}", False, str(exc))
            all_ok = False
    if all_ok:
        _log("TC-01", "AST parse tất cả file sửa đổi", True)
    return all_ok


def check_tc02() -> bool:
    sys.path.insert(0, str(ROOT))
    from web.proxy_pool import get_proxy_pool, get_reg_proxy_pool
    pool_named = get_proxy_pool("reg")
    pool_via_helper = get_reg_proxy_pool()
    ok = pool_named is pool_via_helper
    _log("TC-02", "get_reg_proxy_pool() trả cùng instance get_proxy_pool('reg')", ok)
    return ok


def check_tc03() -> bool:
    sys.path.insert(0, str(ROOT))
    from web.proxy_pool import get_proxy_pool, get_reg_proxy_pool
    default_pool = get_proxy_pool()
    reg_pool = get_reg_proxy_pool()
    ok = default_pool is not reg_pool
    # Verify configure độc lập — set reg pool không ảnh hưởng default
    default_pool.configure(["a:1:u:p"], mode="round_robin")
    reg_pool.configure(["b:2:u:p", "c:3:u:p"], mode="round_robin")
    ok = ok and default_pool.entries == ["a:1:u:p"] and reg_pool.entries == ["b:2:u:p", "c:3:u:p"]
    _log("TC-03", "default pool và reg pool độc lập (entries khác nhau)", ok,
         f"default={default_pool.entries} reg={reg_pool.entries}")
    return ok


def check_tc04() -> bool:
    ok = '"proxy.reg_pool"' in REPOS and '"proxy.reg_rotation_mode"' in REPOS
    _log("TC-04", "_EXACT_KEYS có proxy.reg_pool + proxy.reg_rotation_mode", ok)
    return ok


def check_tc05() -> bool:
    sys.path.insert(0, str(ROOT))
    from db.repositories import _validate_type_constraint
    try:
        _validate_type_constraint("proxy.reg_pool", ["a:1:u:p", "b:2:u:p"])
        _validate_type_constraint("proxy.reg_rotation_mode", "round_robin")
        ok = True
    except Exception as exc:
        ok = False
        _log("TC-05", "validator chấp nhận giá trị hợp lệ", False, str(exc))
        return False
    _log("TC-05", "validator chấp nhận proxy.reg_pool (list) + proxy.reg_rotation_mode (enum)", ok)
    return ok


def check_tc06() -> bool:
    sys.path.insert(0, str(ROOT))
    from db.repositories import _validate_type_constraint, RepositoryError
    bad1 = False
    bad2 = False
    try:
        _validate_type_constraint("proxy.reg_pool", "not-a-list")
    except RepositoryError:
        bad1 = True
    try:
        _validate_type_constraint("proxy.reg_rotation_mode", "invalid_mode")
    except RepositoryError:
        bad2 = True
    ok = bad1 and bad2
    _log("TC-06", "validator reject sai type/enum", ok, f"reg_pool_reject={bad1} mode_reject={bad2}")
    return ok


def check_tc07() -> bool:
    m = re.search(
        r'async def _resolve_proxy_for_job[\s\S]{0,1500}?pool_name="reg"',
        MANAGER,
    )
    ok = m is not None
    _log("TC-07", "JobManager._resolve_proxy_for_job dùng pool_name='reg'", ok)
    return ok


def check_tc08() -> bool:
    ok = "_hydrate_reg_proxy_pool_from_settings" in MANAGER
    has_call_in_apply = bool(re.search(
        r'_hydrate_reg_proxy_pool_from_settings\(settings\)', MANAGER,
    ))
    ok = ok and has_call_in_apply
    _log("TC-08", "_hydrate_reg_proxy_pool_from_settings defined + called", ok)
    return ok


def check_tc09() -> bool:
    has_get = '@app.get("/api/reg/proxy/pool")' in SERVER
    has_post = '@app.post("/api/reg/proxy/pool")' in SERVER
    has_test = '@app.post("/api/reg/proxy/test-all")' in SERVER
    ok = has_get and has_post and has_test
    _log("TC-09", "endpoints Reg proxy pool tồn tại", ok,
         f"get={has_get} post={has_post} test_all={has_test}")
    return ok


def check_tc10() -> bool:
    has_modal = 'id="reg-proxy-modal"' in INDEX_HTML
    has_btn = 'id="btn-reg-proxy-config"' in INDEX_HTML
    ok = has_modal and has_btn
    _log("TC-10", "index.html có modal + nút mở modal", ok,
         f"modal={has_modal} btn={has_btn}")
    return ok


def check_tc11() -> bool:
    js_exists = (ROOT / "web" / "static" / "reg_proxy.js").exists()
    included = "reg_proxy.js" in INDEX_HTML
    ok = js_exists and included
    _log("TC-11", "reg_proxy.js tồn tại + included", ok,
         f"exists={js_exists} included={included}")
    return ok


def check_tc12() -> bool:
    """Session/Link manager KHÔNG đổi — vẫn get_proxy_pool() default (no args
    hoặc pool_name mặc định 'default'), KHÔNG dùng 'reg'."""
    # Tìm _begin_job_proxy của SessionJobManager (class SessionJobManager)
    session_block = re.search(
        r'class SessionJobManager:[\s\S]*?class LinkJobManager:', MANAGER,
    )
    if not session_block:
        _log("TC-12", "tìm SessionJobManager block", False, "regex miss")
        return False
    block_src = session_block.group(0)
    has_resolve_call = "_resolve_job_proxy(log, knobs=knobs)" in block_src
    no_reg_pool_name = 'pool_name="reg"' not in block_src
    ok = has_resolve_call and no_reg_pool_name
    _log("TC-12", "SessionJobManager giữ nguyên (default pool, không đổi)", ok,
         f"has_call={has_resolve_call} no_reg_override={no_reg_pool_name}")
    return ok


def main() -> int:
    print("=" * 74, flush=True)
    print("Check feature: Proxy pool riêng cho Reg (2026-07)", flush=True)
    print("=" * 74, flush=True)

    results = [
        check_tc01(), check_tc02(), check_tc03(), check_tc04(),
        check_tc05(), check_tc06(), check_tc07(), check_tc08(),
        check_tc09(), check_tc10(), check_tc11(), check_tc12(),
    ]
    passed = sum(1 for r in results if r)
    total = len(results)
    print("=" * 74, flush=True)
    print(f"Result: {passed}/{total} passed", flush=True)
    print("=" * 74, flush=True)
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
