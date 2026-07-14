"""Self-test cho lint rule task 34.2 — verify test THẬT SỰ detect vi phạm.

Tạo temporary fixture với 4 case:
  1. File TS ngoài whitelist gọi `localStorage.setItem` → phải bị flag.
  2. File TS ngoài whitelist gọi `localStorage["key"] = ...` (bracket) → phải bị flag.
  3. File TS ngoài whitelist có `localStorage.setItem` trong comment → KHÔNG flag.
  4. File `composables/useAuthToken.ts` gọi `localStorage.setItem` → KHÔNG flag.

Chạy: python3 test/check_task_34_2_selftest.py
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import types
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
TEST_MODULE_PATH = (
    REPO_ROOT
    / "ideal_qr_tool"
    / "backend"
    / "tests"
    / "unit"
    / "test_frontend_no_localstorage_config.py"
)


def _load_test_module_with_src_dir(src_dir: Path) -> types.ModuleType:
    """Load module test với `_FRONTEND_SRC_DIR` override sang thư mục fixture."""
    spec = importlib.util.spec_from_file_location(
        "test_frontend_no_localstorage_config_selftest", TEST_MODULE_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Load module (chưa exec)
    spec.loader.exec_module(module)
    # Override const trỏ tới fixture
    module._FRONTEND_SRC_DIR = src_dir  # type: ignore[attr-defined]
    return module


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def run_case(label: str, src_dir: Path, expect_violations: list[str]) -> bool:
    print(f"[{label}] chuẩn bị scan `{src_dir}`", flush=True)
    module = _load_test_module_with_src_dir(src_dir)
    violations = module._collect_violations()
    ok = True

    if expect_violations:
        # Mỗi expect fragment phải xuất hiện trong ít nhất 1 dòng violation.
        for fragment in expect_violations:
            hit = any(fragment in v for v in violations)
            if not hit:
                print(
                    f"  [FAIL] {label} — thiếu vi phạm chứa `{fragment}`. "
                    f"Got: {violations}",
                    flush=True,
                )
                ok = False
        # Không được có violation ngoài expected pool (soft-check qua count).
        if ok and len(violations) < len(expect_violations):
            print(
                f"  [FAIL] {label} — số violation ít hơn expected: "
                f"{len(violations)} < {len(expect_violations)}",
                flush=True,
            )
            ok = False
    else:
        if violations:
            print(
                f"  [FAIL] {label} — expected 0 violation nhưng có: {violations}",
                flush=True,
            )
            ok = False

    if ok:
        print(f"  [PASS] {label} — violations={violations}", flush=True)
    return ok


def main() -> int:
    total = 0
    passed = 0

    # === Case 1: setItem ngoài whitelist ===
    total += 1
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "src"
        _write(
            src / "composables" / "useAuthToken.ts",
            "// whitelist file, không có call\nexport const x = 1;\n",
        )
        _write(
            src / "components" / "BadWriter.ts",
            "export function bad() {\n"
            "  localStorage.setItem('reg.headless', 'true');\n"
            "}\n",
        )
        if run_case("case1_setitem_bad", src, ["components/BadWriter.ts:2"]):
            passed += 1

    # === Case 2: bracket notation ngoài whitelist ===
    total += 1
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "src"
        _write(
            src / "composables" / "useAuthToken.ts",
            "export const x = 1;\n",
        )
        _write(
            src / "utils" / "BracketWriter.vue",
            "<script setup lang=\"ts\">\n"
            "localStorage['config.key'] = 'value';\n"
            "</script>\n",
        )
        if run_case("case2_bracket_bad", src, ["utils/BracketWriter.vue:2"]):
            passed += 1

    # === Case 3: comment KHÔNG bị flag ===
    total += 1
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "src"
        _write(
            src / "composables" / "useAuthToken.ts",
            "export const x = 1;\n",
        )
        _write(
            src / "docs" / "CommentOnly.ts",
            "// Cấm dùng localStorage.setItem cho runtime config\n"
            "/* localStorage.setItem('x','y') — chỉ là comment */\n"
            " * localStorage['x'] = 'y'  // block comment continuation\n"
            "<!-- localStorage.setItem('x','y') trong template comment -->\n"
            "export const y = 2;\n",
        )
        if run_case("case3_comment_ok", src, []):
            passed += 1

    # === Case 4: whitelist file được phép ===
    total += 1
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "src"
        _write(
            src / "composables" / "useAuthToken.ts",
            "const KEY = 'IDEAL_QR_TOOL_AUTH_TOKEN';\n"
            "window.localStorage.setItem(KEY, 'token-value');\n"
            "localStorage['x'] = 'y';\n",
        )
        if run_case("case4_whitelist_ok", src, []):
            passed += 1

    print(f"\n=== Self-test summary: {passed}/{total} passed ===", flush=True)
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
