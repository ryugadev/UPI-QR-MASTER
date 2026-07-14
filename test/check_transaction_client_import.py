"""Syntax + import sanity check cho `app.payments.ideal.transaction_client`.

Không phải PBT / unit test — chỉ verify AST parse OK, symbol import OK, và
class có signature đúng theo spec task 17.1.
"""

from __future__ import annotations

import ast
import inspect
import sys
from pathlib import Path

BACKEND_ROOT = (
    Path(__file__).resolve().parents[1] / "ideal_qr_tool" / "backend"
)
TARGET = BACKEND_ROOT / "app" / "payments" / "ideal" / "transaction_client.py"


def check_ast_parse() -> None:
    print(f"[1/4] AST parse: {TARGET}", flush=True)
    source = TARGET.read_text(encoding="utf-8")
    ast.parse(source, filename=str(TARGET))
    print("      [PASS] AST parse OK", flush=True)


def check_module_import() -> None:
    print("[2/4] Import module qua sys.path", flush=True)
    sys.path.insert(0, str(BACKEND_ROOT))
    try:
        from app.payments.ideal import transaction_client  # noqa: F401
    finally:
        # Không kill sys.path — pytest có thể reuse.
        pass
    print("      [PASS] Import transaction_client OK", flush=True)


def check_signature() -> None:
    print("[3/4] Kiểm tra signature TransactionClient", flush=True)
    from app.payments.ideal.transaction_client import TransactionClient

    init_sig = inspect.signature(TransactionClient.__init__)
    init_params = list(init_sig.parameters.keys())
    assert init_params == ["self", "http_client", "logger"], (
        f"TransactionClient.__init__ params sai: {init_params}"
    )

    initiate_sig = inspect.signature(TransactionClient.initiate)
    initiate_params = list(initiate_sig.parameters.keys())
    expected = ["self", "encoded_tx_url", "sig", "device_profile", "timeout_seconds"]
    assert initiate_params == expected, (
        f"initiate() params sai: {initiate_params}, expected: {expected}"
    )
    print("      [PASS] Signature khớp spec task 17.1", flush=True)


def check_exception_class() -> None:
    print("[4/4] Kiểm tra TransactionHttpError trong errors.py", flush=True)
    from app.payments.ideal.errors import (
        IdealFlowError,
        InvalidTransactionViewError,
        TransactionHttpError,
    )

    assert issubclass(TransactionHttpError, IdealFlowError), (
        "TransactionHttpError phải kế thừa IdealFlowError"
    )
    err = TransactionHttpError(http_status=500, detail="boom")
    assert err.error_code == "transaction_http_error"
    assert err.step == "initiate"
    assert err.http_status == 500

    view_err = InvalidTransactionViewError(actual_view="EXPIRED")
    assert view_err.actual_view == "EXPIRED"
    assert view_err.error_code == "invalid_transaction_view"
    print("      [PASS] Exception class OK", flush=True)


def main() -> int:
    check_ast_parse()
    check_module_import()
    check_signature()
    check_exception_class()
    print("\n[ALL PASS] transaction_client.py implementation task 17.1 OK", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
