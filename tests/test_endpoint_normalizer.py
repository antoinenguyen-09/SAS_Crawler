"""endpoint-normalizer: template hoá URL + dedup (§2)."""

import pytest

from apidiscovery.models.endpoint import Channel, Endpoint, Method
from apidiscovery.skills.endpoint_normalizer import EndpointNormalizer
from apidiscovery.types import RunContext
from apidiscovery.config import RunConfig


@pytest.fixture
def norm():
    return EndpointNormalizer()


def _ep(url, method=Method.GET, **kw):
    return Endpoint(method=method, url=url, **kw)


def test_numeric_id_becomes_placeholder(norm):
    t = norm.templatize(_ep("https://api.x/users/123"))
    assert t.path_template == "/users/{id}"
    assert t.host == "api.x"
    assert t.method == Method.GET


def test_multiple_ids_all_replaced(norm):
    t = norm.templatize(_ep("https://api.x/users/123/orders/456"))
    assert t.path_template == "/users/{id}/orders/{id}"


def test_uuid_segment_becomes_placeholder(norm):
    t = norm.templatize(_ep("https://api.x/items/550e8400-e29b-41d4-a716-446655440000"))
    assert t.path_template == "/items/{id}"


def test_version_segment_is_kept(norm):
    # /v1, /v2 là version namespace, KHÔNG phải id -> giữ nguyên.
    t = norm.templatize(_ep("https://api.x/api/v1/users/9"))
    assert t.path_template == "/api/v1/users/{id}"


def test_query_string_stripped(norm):
    t = norm.templatize(_ep("https://api.x/search?q=foo&page=2"))
    assert t.path_template == "/search"


def test_run_dedups_and_merges_channels(norm):
    ctx = RunContext(config=RunConfig(base_url="https://api.x"))
    e1 = _ep("https://api.x/users/1", channels={Channel.STATIC_JS})
    e2 = _ep("https://api.x/users/2", channels={Channel.UI_CRAWL})  # same template
    for e in (e1, e2):
        key_before = e.url
        ctx.endpoints[key_before] = e  # provisional keying before normalize
    import asyncio
    asyncio.run(norm.run(ctx))
    # Sau normalize: keyed theo template.key, 2 endpoint gộp thành 1.
    assert len(ctx.endpoints) == 1
    (only,) = ctx.endpoints.values()
    assert only.template.path_template == "/users/{id}"
    assert only.channels == {Channel.STATIC_JS, Channel.UI_CRAWL}
