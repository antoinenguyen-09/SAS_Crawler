"""Endpoint / EndpointTemplate: khoá dedup + gộp quan sát (§3.1, §3.3)."""

from apidiscovery.models.endpoint import (
    Channel,
    ConfidenceTier,
    Endpoint,
    EndpointTemplate,
    Method,
)


def test_template_key_is_host_method_path():
    t = EndpointTemplate(method=Method.GET, path_template="/users/{id}", host="api.x")
    assert t.key == ("api.x", "GET", "/users/{id}")


def test_template_key_normalizes_none_host_to_empty():
    t = EndpointTemplate(method=Method.POST, path_template="/orders")
    assert t.key == ("", "POST", "/orders")


def test_merge_unions_channels():
    a = Endpoint(method=Method.GET, url="https://x/a", channels={Channel.STATIC_JS})
    b = Endpoint(method=Method.GET, url="https://x/a", channels={Channel.UI_CRAWL})
    merged = a.merge(b)
    assert merged.channels == {Channel.STATIC_JS, Channel.UI_CRAWL}


def test_merge_keeps_highest_confidence():
    # CONFIRMED_LIVE là tầng cao nhất; merge phải giữ nó, không tụt xuống CANDIDATE.
    a = Endpoint(
        method=Method.GET, url="https://x/a", confidence=ConfidenceTier.CONFIRMED_LIVE
    )
    b = Endpoint(
        method=Method.GET, url="https://x/a", confidence=ConfidenceTier.CANDIDATE
    )
    assert a.merge(b).confidence == ConfidenceTier.CONFIRMED_LIVE
    assert b.merge(a).confidence == ConfidenceTier.CONFIRMED_LIVE
