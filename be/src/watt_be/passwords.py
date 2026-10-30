"""비밀번호 해시(scrypt, 표준 라이브러리). 원문은 저장하지 않는다.

저장 형식: scrypt$<n>$<r>$<p>$<salt base64>$<hash base64>

관리자 make user-add 가 해시를 만들 때도 이 모듈을 쓴다(구현을 한 곳에 둔다):
    printf '%s' "$pw" | uv run --package watt-be python -m watt_be.passwords
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import sys

N, R, P, DKLEN = 2**14, 8, 1, 64
MIN_LENGTH = 8


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, dklen=DKLEN)
    return "$".join(["scrypt", str(N), str(R), str(P), _b64(salt), _b64(digest)])


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt, digest = stored.split("$")
        if kind != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(
            password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=len(expected)
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# 없는 사용자에도 같은 시간을 쓰게 하는 해시(사용자 존재 여부가 응답 시간으로 드러나지 않게)
DUMMY_HASH = hash_password("watt-dummy-password")


def main() -> int:
    password = sys.stdin.read()
    if len(password) < MIN_LENGTH:
        print(f"PASSWORD_TOO_SHORT: {MIN_LENGTH}자 이상", file=sys.stderr)
        return 2
    print(hash_password(password))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
