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


def test_retry_after_counts_down_to_unblock():
    limiter = LoginLimiter(max_failures=2, window_s=60)
    limiter.record_failure("u", 0)
    assert limiter.retry_after("u", 1) == 0  # 아직 한 번
    limiter.record_failure("u", 10)
    assert limiter.retry_after("u", 10) == 50  # 첫 실패(0초)가 창 밖으로 나가는 60초까지
    assert limiter.retry_after("u", 59.5) == 1
    assert limiter.retry_after("u", 60) == 0
