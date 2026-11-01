"""세션 쿠키 값(서명된 토큰). 서버에 세션 표를 두지 않는다.

값 = base64url(JSON {uid, ver, exp}) + "." + base64url(HMAC-SHA256)
- ver 은 app.users.session_version. 비밀번호를 바꾸거나 막으면 올라가 옛 쿠키가 무효가 된다
- 서명 키는 WATT_SESSION_SECRET. 바꾸면 모든 사용자가 다시 로그인한다
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass

COOKIE_NAME = "watt_session"


@dataclass(frozen=True)
class SessionClaims:
    user_id: int
    version: int
    expires_at: int  # unix 초


def issue(claims: SessionClaims, secret: str) -> str:
    body = _b64(json.dumps({"uid": claims.user_id, "ver": claims.version, "exp": claims.expires_at}).encode())
    return f"{body}.{_sign(body, secret)}"


def read(token: str, secret: str, now: int) -> SessionClaims | None:
    """서명·만료가 맞으면 내용, 아니면 None."""
    try:
        body, signature = token.split(".")
        if not hmac.compare_digest(signature, _sign(body, secret)):
            return None
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        claims = SessionClaims(int(data["uid"]), int(data["ver"]), int(data["exp"]))
    except (ValueError, KeyError, TypeError):
        return None
    return claims if claims.expires_at > now else None


def _sign(body: str, secret: str) -> str:
    return _b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")
