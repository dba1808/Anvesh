from __future__ import annotations

from anvesh.app.services.trail_service import TrailService


def test_trail_service_recording(test_settings):
    TrailService.record("searched", "GraphRAG architectures", detail="OpenAlex")
    TrailService.record("opened", "Attention Is All You Need", target_id="doc-123")

    recent = TrailService.recent(10)
    assert len(recent) == 2
    assert recent[0]["action"] == "opened"
    assert recent[0]["target_title"] == "Attention Is All You Need"
    assert recent[1]["action"] == "searched"
    assert recent[1]["target_title"] == "GraphRAG architectures"
