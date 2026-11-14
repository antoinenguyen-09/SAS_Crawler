"""Recall estimator — Chao2 / mark-recapture (§8).

Chao2 (incidence): N_hat = S_obs + f1^2/(2 f2)  (f2>0)
                         = S_obs + f1(f1-1)/2    (f2=0)
f_k = số endpoint được ĐÚNG k kênh phát hiện.  recall = S_obs / N_hat.
"""

import math

import pytest

from apidiscovery.config import RunConfig
from apidiscovery.estimation.recall import RecallEstimator
from apidiscovery.models.endpoint import Channel, Endpoint, Method
from apidiscovery.types import RunContext

_ALL_CHANNELS = list(Channel)


def _ctx_with_channel_counts(counts):
    """Tạo ctx có len(counts) endpoint; endpoint i thấy bởi counts[i] kênh."""
    ctx = RunContext(config=RunConfig(base_url="https://x"))
    for i, k in enumerate(counts):
        chans = set(_ALL_CHANNELS[:k])
        ctx.endpoints[("x", "GET", f"/e{i}")] = Endpoint(
            method=Method.GET, url=f"https://x/e{i}", channels=chans
        )
    return ctx


@pytest.fixture
def est():
    return RecallEstimator()


def test_incidence_counts(est):
    ctx = _ctx_with_channel_counts([1, 1, 1, 2, 3])
    assert est._incidence_counts(ctx) == {1: 3, 2: 1, 3: 1}


def test_chao2_with_doubletons(est):
    ctx = _ctx_with_channel_counts([1, 1, 1, 2, 3])  # S=5, f1=3, f2=1
    r = est.estimate(ctx, method="chao2")
    assert r.observed_count == 5
    assert math.isclose(r.estimated_total, 5 + 9 / 2)  # 9.5
    assert math.isclose(r.recall_optimistic, 5 / 9.5)
    assert r.incidence == {1: 3, 2: 1, 3: 1}           # histogram phơi ra để kiểm chứng


def test_chao2_without_doubletons_uses_bias_corrected(est):
    ctx = _ctx_with_channel_counts([1, 1, 1, 3, 3])  # S=5, f1=3, f2=0 (mẫu đủ lớn)
    r = est.estimate(ctx, method="chao2")
    assert math.isclose(r.estimated_total, 5 + (3 * 2) / 2)  # 8
    assert math.isclose(r.recall_optimistic, 5 / 8)


def test_recall_one_when_no_uniques(est):
    ctx = _ctx_with_channel_counts([2, 3, 2, 2, 3])  # S=5, f1=0 -> N_hat = S_obs
    r = est.estimate(ctx, method="chao2")
    assert r.estimated_total == 5 and r.recall_optimistic == 1.0


def test_small_sample_returns_insufficient(est):
    # bench lsFusion: S_obs<5 -> KHÔNG bịa recall (tránh '100%' giả).
    r = est.estimate(_ctx_with_channel_counts([1, 1]), method="chao2")
    assert r.recall_optimistic is None and r.estimated_total is None
    assert r.method == "chao2_insufficient_overlap" and r.observed_count == 2


def test_single_singleton_no_doubleton_insufficient(est):
    # f1==1,f2==0 với mẫu >=5 -> vẫn suy biến (extra=0 -> recall 100% giả).
    r = est.estimate(_ctx_with_channel_counts([1, 2, 3, 2, 3]), method="chao2")  # f1=1,f2=2? no
    # build f1=1,f2=0: 1 singleton + 4 thấy >=3 kênh
    r = est.estimate(_ctx_with_channel_counts([1, 3, 3, 3, 3]), method="chao2")
    assert r.recall_optimistic is None and r.method == "chao2_insufficient_overlap"


def test_exclude_channel_drops_that_incidence(est):
    # 3 endpoint: mỗi cái thấy bởi 2 kênh; kênh thứ nhất (index0) bị loại.
    ctx = _ctx_with_channel_counts([2, 2, 2])
    first = _ALL_CHANNELS[0].value
    r = est.estimate(ctx, method="chao2", exclude_channels={first})
    # Mỗi endpoint còn đúng 1 kênh -> f1=3.
    assert r.incidence == {1: 3} and r.observed_count == 3
