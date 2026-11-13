"""SaturationController — quyết định CONTINUE/STOP/ADD_CHANNEL (§3.3)."""

import pytest

from apidiscovery.config import RunConfig
from apidiscovery.engine.saturation import LoopDecision, SaturationController
from apidiscovery.models.discovery import RecallEstimate, SaturationMetrics
from apidiscovery.types import RunContext


class FakeEstimator:
    """Estimator giả: trả recall cố định để test nhánh STOP vs ADD_CHANNEL."""

    def __init__(self, recall: float):
        self._recall = recall

    def estimate(self, ctx, method="chao2") -> RecallEstimate:
        return RecallEstimate(
            observed_count=10,
            estimated_total=10 / self._recall if self._recall else 1,
            recall_lower_bound=self._recall,
        )


def _ctx():
    return RunContext(config=RunConfig(base_url="https://x"))


def _m(round_index, new):
    return SaturationMetrics(
        round_index=round_index, new_endpoints_this_round=new, total_endpoints=100
    )


def test_empty_history_continues():
    c = SaturationController(FakeEstimator(0.5), patience=3)
    assert c.decide(_ctx(), []) == LoopDecision.CONTINUE


def test_not_enough_zero_rounds_continues():
    c = SaturationController(FakeEstimator(0.99), patience=3)
    history = [_m(0, 5), _m(1, 0), _m(2, 0)]  # chỉ 2 vòng 0 liên tiếp < patience 3
    assert c.decide(_ctx(), history) == LoopDecision.CONTINUE


def test_recent_new_endpoints_continues():
    c = SaturationController(FakeEstimator(0.99), patience=2)
    history = [_m(0, 0), _m(1, 0), _m(2, 3)]  # vòng mới nhất vẫn ra endpoint
    assert c.decide(_ctx(), history) == LoopDecision.CONTINUE


def test_saturated_and_high_recall_stops():
    c = SaturationController(FakeEstimator(0.95), patience=3, recall_target=0.9)
    history = [_m(0, 0), _m(1, 0), _m(2, 0)]
    assert c.decide(_ctx(), history) == LoopDecision.STOP


def test_saturated_but_low_recall_adds_channel():
    c = SaturationController(FakeEstimator(0.4), patience=3, recall_target=0.9)
    history = [_m(0, 0), _m(1, 0), _m(2, 0)]
    assert c.decide(_ctx(), history) == LoopDecision.ADD_CHANNEL
