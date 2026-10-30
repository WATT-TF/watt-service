from watt_be.login_limit import LoginLimiter


def test_window_and_reset():
    limiter = LoginLimiter(max_failures=2, window_s=10)
    limiter.record_failure("u", 0)
    limiter.record_failure("u", 1)
    assert limiter.blocked("u", 5) and not limiter.blocked("other", 5)
    assert not limiter.blocked("u", 11)  # 창이 지나면 풀린다
    limiter.record_failure("u", 12)
    limiter.reset("u")
    assert not limiter.blocked("u", 12)
