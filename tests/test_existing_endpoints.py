from __future__ import annotations

import pytest

from backend.knowledge_service import contains_khmer


@pytest.mark.parametrize(
    "path",
    ["/api/health", "/api/drone/status", "/api/drone/samples", "/api/telegram/config", "/"],
)
def test_existing_get_endpoints(app_client, path):
    assert app_client.get(path).status_code == 200


def test_analyze_current_adds_khmer_fields(app_client):
    resp = app_client.post("/api/analyze/current", json={})
    assert resp.status_code == 200
    data = resp.json()
    for key in (
        "top_label", "raw_top_label", "top_confidence", "is_uncertain", "threshold",
        "probabilities", "advisory", "cropped_size", "cropped_image_b64", "inference_ms", "telegram",
    ):
        assert key in data, key
    assert set(data["advisory"]) >= {"severity", "summary", "action"}
    adv_kh = data["advisory_kh"]
    assert set(adv_kh) >= {"name", "severity", "summary", "action"}
    assert contains_khmer(adv_kh["severity"])
    for item in data["probabilities"]:
        assert {"label", "confidence", "label_kh"} <= set(item)
        assert contains_khmer(item["label_kh"]), item
