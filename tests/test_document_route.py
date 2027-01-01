import pytest

from contextdock import assistant, document_evidence


def test_document_lookup_is_local_only(monkeypatch):
    path = "/api/personal/document_evidence"
    assert path in assistant.ROUTES
    payload = {"action": "preview", "items": ["oc:" + "a" * 32 + ":" + "b" * 32]}
    calls = []
    monkeypatch.setattr(document_evidence, "run", calls.append)
    with pytest.raises(ValueError, match="local computer"):
        assistant.mutate(None, path, payload, "phone")
    assert calls == []
    assistant.mutate(None, path, payload, "desktop", local=True)
    assert calls == [payload]
