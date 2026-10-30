from watt_be.sessions import SessionClaims, issue, read


def test_round_trip_and_expiry():
    claims = SessionClaims(user_id=3, version=2, expires_at=1000)
    token = issue(claims, "k" * 32)
    assert read(token, "k" * 32, now=999) == claims
    assert read(token, "k" * 32, now=1000) is None
    assert read(token, "j" * 32, now=999) is None
    assert read("garbage", "k" * 32, now=0) is None
