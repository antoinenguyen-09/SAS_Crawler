"""probe.classify — map HTTP status -> Outcome (§6.1). Hàm thuần."""

import pytest

from apidiscovery.models.observation import Outcome
from apidiscovery.httpkit import classify


@pytest.mark.parametrize("status,expected", [
    (200, Outcome.OK_2XX),
    (204, Outcome.OK_2XX),
    (401, Outcome.DENIED),
    (403, Outcome.DENIED),
    (404, Outcome.NOT_FOUND),
    (409, Outcome.PRECOND_FAIL),
    (422, Outcome.PRECOND_FAIL),
    (429, Outcome.RATE_LIMIT),
    (500, Outcome.BUG),
    (502, Outcome.BUG),
])
def test_classify(status, expected):
    assert classify(status) == expected
