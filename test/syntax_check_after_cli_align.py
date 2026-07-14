"""AST parse cli.py + các file bị đụng để verify syntax OK."""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent

FILES = [
    ROOT / "cli.py",
    ROOT / "web" / "server.py",
    ROOT / "web" / "manager.py",
    ROOT / "browser_phase.py",
    ROOT / "request_phase.py",
    ROOT / "session_phase.py",
    ROOT / "models.py",
    ROOT / "mail_providers.py",
    ROOT / "signup.py",
]

ok = True
for f in FILES:
    try:
        ast.parse(f.read_text(encoding="utf-8"))
        print(f"[PASS] {f.name}", flush=True)
    except SyntaxError as exc:
        print(f"[FAIL] {f.name} :: {exc}", flush=True)
        ok = False

sys.exit(0 if ok else 1)
