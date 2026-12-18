from app.rate_limit import SlidingWindowLimiter


def test_limiter_blocks_after_max_attempts_and_resets() -> None:
    limiter = SlidingWindowLimiter(max_attempts=2, window_seconds=60)
    assert limiter.retry_after("k") == 0
    limiter.record_failure("k")
    assert limiter.retry_after("k") == 0
    limiter.record_failure("k")
    assert limiter.retry_after("k") > 0
    assert limiter.retry_after("other") == 0
    limiter.reset("k")
    assert limiter.retry_after("k") == 0


def test_limiter_forgets_old_attempts(monkeypatch) -> None:
    import app.rate_limit as module

    now = [1000.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: now[0])
    limiter = SlidingWindowLimiter(max_attempts=1, window_seconds=10)
    limiter.record_failure("k")
    assert limiter.retry_after("k") > 0
    now[0] += 11
    assert limiter.retry_after("k") == 0
