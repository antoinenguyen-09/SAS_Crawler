"""endpoint_normalizer id_hints — prefix ID riêng của site (từ target.json)."""

from apidiscovery.models.endpoint import Endpoint, Method
from apidiscovery.skills.endpoint_normalizer import EndpointNormalizer


def _ep(url):
    return Endpoint(method=Method.GET, url=url)


def test_prefixed_id_not_detected_without_hint():
    # Mặc định: 'req_ab12' không bị coi là ID -> giữ literal (nguy cơ lệch).
    t = EndpointNormalizer().templatize(_ep("https://x/api/requests/req_ab12"))
    assert t.path_template == "/api/requests/req_ab12"


def test_prefixed_id_detected_with_hint():
    t = EndpointNormalizer(id_hints=["req_"]).templatize(
        _ep("https://x/api/requests/req_ab12"))
    assert t.path_template == "/api/requests/{id}"


def test_multiple_hints_and_numeric_still_work():
    n = EndpointNormalizer(id_hints=["req_", "ord-"])
    assert n.templatize(_ep("https://x/o/ord-99/items/5")).path_template == "/o/{id}/items/{id}"


def test_hint_not_matching_prefix_kept():
    # 'reqlist' không có dấu phân tách -> vẫn bị match vì startswith('req')? KHÔNG:
    # hint là 'req_' nên 'reqlist' không khớp.
    t = EndpointNormalizer(id_hints=["req_"]).templatize(_ep("https://x/api/reqlist"))
    assert t.path_template == "/api/reqlist"
