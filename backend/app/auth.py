"""One shared password that locks the whole API, so only people you give it to can spend your AI credits.
The password comes from config/access.json or the FABLEFEST_PASSWORD env var; it is never sent to the browser or logged.
A correct password sets a signed, HTTP-only cookie. Changing the password signs everyone out."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
import time

from .config import DATA_DIR, is_placeholder, load_json

COOKIE = "ff_session"
TTL = 30 * 86400
_lock = threading.Lock()
_fails: dict[str, list[float]] = {}   # ip -> [failure count, locked until]


def enabled() -> bool:
    return os.environ.get("FABLEFEST_AUTH", "on").lower() != "off"


def password() -> str | None:
    pw = os.environ.get("FABLEFEST_PASSWORD") or load_json("access.json").get("password")
    return None if is_placeholder(pw) else str(pw)


def _secret() -> bytes:
    f = DATA_DIR / ".auth_secret"
    try:
        return bytes.fromhex(f.read_text().strip())
    except (OSError, ValueError):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        s = secrets.token_hex(32)
        f.write_text(s)
        try:
            f.chmod(0o600)
        except OSError:
            pass
        return bytes.fromhex(s)


def _sig(ts: str, pw: str) -> str:
    return hmac.new(_secret(), f"{ts}:{hashlib.sha256(pw.encode()).hexdigest()}".encode(), hashlib.sha256).hexdigest()


def make_token() -> str:
    ts = str(int(time.time()))
    return f"{ts}.{_sig(ts, password() or '')}"


def valid(token: str | None) -> bool:
    pw = password()
    if not pw or not token or "." not in token:
        return False
    ts, sig = token.split(".", 1)
    try:
        if time.time() - int(ts) > TTL:
            return False
    except ValueError:
        return False
    return hmac.compare_digest(sig, _sig(ts, pw))


def locked_out(ip: str) -> int:
    """Seconds left on a lockout after too many wrong passwords (0 = free to try)."""
    with _lock:
        n, until = _fails.get(ip, [0, 0.0])
        return max(0, int(until - time.time())) if n >= 5 else 0


def attempt(ip: str, given: str) -> bool:
    pw = password()
    ok = bool(pw) and hmac.compare_digest(hashlib.sha256(given.encode()).digest(), hashlib.sha256(pw.encode()).digest())
    with _lock:
        if ok:
            _fails.pop(ip, None)
        else:
            n = _fails.get(ip, [0, 0.0])[0] + 1
            _fails[ip] = [n, time.time() + min(300, 15 * 2 ** max(0, n - 5)) if n >= 5 else 0.0]
    return ok
