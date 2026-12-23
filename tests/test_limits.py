from nova.limits import Limits, VisitorQuota


def test_per_session_cap():
    lim, q = Limits(per_session=2, per_minute=100, daily_budget_usd=10), VisitorQuota()
    assert lim.check(q, now=0) is None and lim.check(q, now=1) is None
    assert "per visit" in lim.check(q, now=2)


def test_per_minute_cap_resets():
    lim, q = Limits(per_session=100, per_minute=2, daily_budget_usd=10), VisitorQuota()
    assert lim.check(q, now=0) is None and lim.check(q, now=1) is None
    assert "quickly" in lim.check(q, now=2)
    assert lim.check(q, now=70) is None


def test_daily_budget_shared_across_visitors():
    lim = Limits(per_session=100, per_minute=100, daily_budget_usd=0.01)
    lim.record_cost(0.02)
    assert "budget" in lim.check(VisitorQuota(), now=0)
