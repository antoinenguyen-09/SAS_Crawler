"""Test surface — helper thuần của phase-0 mount discovery."""
import importlib.util
import pathlib

_spec = importlib.util.spec_from_file_location(
    "surfacemod",
    pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/surface/surface.py")
surface = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(surface)


def test_mount_grid_cross_product():
    g = surface.mount_grid(["/api", "/rest"], ["version", "me"])
    assert "/api/version" in g and "/rest/me" in g and len(g) == 4


def test_extract_ids_tries_multiple_keys():
    recs = [{"id": "a1"}, {"number": 7}, {"username": "bob"}, {"nope": 1}]
    assert surface.extract_ids(recs) == ["a1", "7", "bob"]


def test_extract_ids_prefers_id_over_others():
    assert surface.extract_ids([{"id": "x", "username": "y"}]) == ["x"]


def test_extract_ids_non_list_safe():
    assert surface.extract_ids({"id": 1}) == [] and surface.extract_ids(None) == []


def test_mount_list_includes_site_prefixed(R4=None):
    # R4 (bench OpenEMR): API nằm dưới /apis/<site>/… — mount grid phải phủ.
    assert "/apis/default/api" in surface._MOUNTS
    assert "/apis/default/fhir" in surface._MOUNTS
    assert "/apis/default/portal" in surface._MOUNTS
    g = surface.mount_grid(surface._MOUNTS, surface._CANARIES)
    assert "/apis/default/api/patient" in g       # canary EMR dưới mount site-prefixed


def test_extract_ids_relay_edges():
    payload = {"edges": [{"node": {"id": "UHJvZHVjdDox"}}, {"node": {"id": "UHJvZHVjdDoy"}}]}
    assert surface.extract_ids(payload) == ["UHJvZHVjdDox", "UHJvZHVjdDoy"]


def test_extract_ids_nested_envelope():
    assert surface.extract_ids({"results": [{"id": 5}, {"uuid": "ab"}]}) == ["5", "ab"]
    assert surface.extract_ids({"data": {"items": [{"id": 1}]}}) == ["1"]
